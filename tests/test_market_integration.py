import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
import sys
from companion.services.market_personal import mutate, read_records, catalog_names, PersonalMarketError, WATCH, HOLDING
from companion.services.market_cached_overview import trend_and_spark, cached_overview, DAY

CAT={'groups':[{'id':i,'name':name,'category':'medicine','records':[{'id':i}]} for i,name in ((100,'Potion'),(101,'Rare Candy'))]}
NOW=1797264000

class Storage:
    def __init__(self,path):
        self.conn=sqlite3.connect(path)
        self.conn.row_factory=sqlite3.Row
        self.conn.execute('CREATE TABLE IF NOT EXISTS documents(kind TEXT,id TEXT,name TEXT,data TEXT,created_at TEXT,updated_at TEXT,PRIMARY KEY(kind,id))')
        self.conn.commit()
    @contextmanager
    def tx(self):
        self.conn.execute('BEGIN IMMEDIATE')
        try:yield self.conn;self.conn.commit()
        except Exception:self.conn.rollback();raise
    def list_documents(self,kind):
        return [{**dict(r),'data':json.loads(r['data'])} for r in self.conn.execute('SELECT * FROM documents WHERE kind=?',(kind,))]

class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'profile.sqlite';self.db=Storage(self.path)
    def tearDown(self):self.db.conn.close();self.temp.cleanup()
    def action(self,**body):mutate(self.db,CAT,body)
    def read(self,catalog=CAT):return read_records(self.db,catalog)
    def save(self,**overrides):self.action(**dict({'action':'save','item_id':100,'quantity':2,'unit_cost':500},**overrides))
    def test_watch_toggle_idempotent(self):
        self.action(action='watch',item_id=100);self.action(action='watch',item_id=100)
        self.assertEqual(len(self.read()['watch']),1)
        self.action(action='unwatch',item_id=100);self.assertEqual(self.read()['watch'],[])
    def test_holding_create_edit_remove(self):
        self.save();row=self.read()['holdings'][0];self.save(id=row['id'],quantity=9)
        self.assertEqual(self.read()['holdings'][0]['quantity'],9)
        self.action(action='remove',id=row['id']);self.assertEqual(self.read()['holdings'],[])
    def test_independent_lots(self):
        self.save();self.save(unit_cost=600)
        self.assertEqual(len(self.read()['holdings']),2)
    def test_reopen_persists(self):
        self.save();self.action(action='watch',item_id=101);self.db.conn.close();self.db=Storage(self.path)
        self.assertEqual(self.read()['holdings'][0]['quantity'],2);self.assertEqual(self.read()['watch'][0]['item_id'],101)
    def test_profiles_isolated(self):
        self.save();other=Storage(Path(self.temp.name)/'other.sqlite')
        try:self.assertEqual(read_records(other,CAT),{'watch':[],'holdings':[]})
        finally:other.conn.close()
    def test_identity_change(self):
        self.save();self.assertFalse(self.read({'groups':[]})['holdings'][0]['identity_matches'])
    def test_invalid_inputs_rollback(self):
        for val in (0,-1,True,1.5,'1',10**13):
            with self.subTest(val=val),self.assertRaises(PersonalMarketError):self.save(quantity=val)
        self.assertEqual(self.read()['holdings'],[])
    def test_safe_integer_arithmetic(self):
        with self.assertRaises(PersonalMarketError):self.save(quantity=10**12,unit_cost=10**12)
    def test_unknown_item_and_fake_edit(self):
        with self.assertRaises(PersonalMarketError):self.save(item_id=999)
        with self.assertRaises(PersonalMarketError):self.save(id='a'*32)
    def test_cap_allows_existing_update(self):
        with self.db.tx() as c:
            for i in range(250):
                c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?)',(HOLDING,f'{i:032x}','Potion',json.dumps({'item_id':100,'item_name':'Potion','quantity':1,'unit_cost':1}),'a','a'))
        with self.assertRaises(PersonalMarketError):self.save()
        self.save(id='0'*32,quantity=3)
        self.assertEqual(len(self.read()['holdings']),250)
    def test_ambiguous_canonical_identity(self):
        cat={'groups':CAT['groups']+[CAT['groups'][0]]};self.assertNotIn(100,catalog_names(cat))
    def test_invalid_backup_record_ignored(self):
        with self.db.tx() as c:c.execute('INSERT INTO documents VALUES(?,?,?,?,?,?)',(HOLDING,'bad','bad',json.dumps({'item_id':100,'item_name':'Potion','quantity':0,'unit_cost':1}),'a','a'))
        self.assertEqual(self.read()['holdings'],[])

class TrendTests(unittest.TestCase):
    def test_rise_and_fall(self):
        self.assertEqual(trend_and_spark([[NOW-DAY,100],[NOW,120]],NOW,1)['trend']['percent'],20)
        self.assertEqual(trend_and_spark([[NOW-DAY,100],[NOW,80]],NOW,1)['trend']['direction'],'down')
    def test_stale_not_trend(self):
        self.assertIsNone(trend_and_spark([[NOW-7*DAY,100],[NOW-3*DAY,120]],NOW,7)['trend'])
    def test_conflict_not_trend(self):
        self.assertIsNone(trend_and_spark([[NOW-DAY,100],[NOW-DAY,101],[NOW,120]],NOW,1)['trend'])
    def test_zero_not_price(self):
        self.assertEqual(trend_and_spark([[NOW-DAY,0],[NOW,120]],NOW,1)['spark'],[[[NOW,120]]])
    def test_bounded_actual_points(self):
        rows=[[NOW-3600+i,i+1] for i in range(1000)]
        points=[tuple(p) for seg in trend_and_spark(rows,NOW,1)['spark'] for p in seg]
        self.assertLessEqual(len(points),64);self.assertTrue(set(points)<=set(map(tuple,rows)))
    def test_gap_and_conflict_split(self):
        rows=[[NOW-30*DAY,100],[NOW-29*DAY,110],[NOW-2*DAY,90],[NOW-2*DAY,91],[NOW,120]]
        self.assertEqual(len(trend_and_spark(rows,NOW,30)['spark']),2)
    def test_cache_no_provider_calls(self):
        from types import SimpleNamespace as N
        market=N(_lock=threading.RLock(),_enabled=True,_closed=False,_clock=lambda:NOW,mapping=N(resolve=lambda _: {100:500,101:501}),history=N(_generation=0,entries={500:{'fetched_at':NOW,'price':[[NOW-DAY,100],[NOW,120]]}}))
        result=cached_overview(market,CAT,1);self.assertEqual(set(result['items']),{'100'})
        market._enabled=False;self.assertEqual(cached_overview(market,CAT,1),{'items':{}})

if __name__=='__main__':unittest.main()

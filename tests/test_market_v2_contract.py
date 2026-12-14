import sys
import unittest
from pathlib import Path
from companion.services.market_v2_contract import ContractError, snapshot_rows, history_series

AT='2026-12-14T12:00:00Z'
NOW=1797253200

class ContractTests(unittest.TestCase):
    def test_snapshot(self):
        row=snapshot_rows([dict(itemId=42,tradable=True,latest=dict(minPrice=500,listings=0,quantity=0,at=AT))],NOW)[0]
        self.assertEqual((row['item_id'],row['price'],row['listings'],row['quantity']),(42,500,0,0))
        self.assertIsInstance(row['last_updated'],int)
    def test_missing_latest(self):
        for latest in ({},None):
            row=snapshot_rows([dict(itemId=42,tradable=True,latest=latest)],NOW)[0]
            self.assertIsNone(row['price']);self.assertIsNone(row['quantity']);self.assertIsNone(row['last_updated'])
    def test_invalid_metric(self):
        for value in (True,-1,1.2,'100',10**12+1):
            with self.assertRaises(ContractError):snapshot_rows([dict(itemId=42,tradable=True,latest=dict(minPrice=value))],NOW)
    def test_conflicting_snapshot(self):
        with self.assertRaises(ContractError):snapshot_rows([dict(itemId=42,tradable=True),dict(itemId=42,tradable=False)],NOW)
    def test_duplicate_snapshot(self):
        row=dict(itemId=42,tradable=True);self.assertEqual(len(snapshot_rows([row,row],NOW)),1)
    def test_timestamp_offset(self):
        a=snapshot_rows([dict(itemId=42,tradable=True,latest=dict(at=AT))],NOW)[0]
        b=snapshot_rows([dict(itemId=42,tradable=True,latest=dict(at='2026-12-14T13:00:00+01:00'))],NOW)[0]
        self.assertEqual(a,b)
    def test_bad_timestamps(self):
        for stamp in ('2026-12-14T12:00:00','garbage','2099-12-14T12:00:00Z',42):
            with self.assertRaises(ContractError):snapshot_rows([dict(itemId=42,tradable=True,latest=dict(at=stamp))],NOW)
    def test_shared_history(self):
        p=dict(at=AT,minPrice=5,quantity=0)
        data=history_series([dict(itemId=42,points=[p,p,dict(at=AT,minPrice=6)])],[42,43],NOW)
        self.assertNotIn(43,data);self.assertEqual([x[1] for x in data[42]['price']],[5,6]);self.assertEqual(data[42]['quantity'][0][1],0);self.assertEqual(data[42]['listings'],[])
    def test_null_values_and_empty(self):
        data=history_series([dict(itemId=42,points=[dict(at=AT,minPrice=None,quantity=None)]),dict(itemId=43,points=[])],[42,43,44],NOW)
        self.assertEqual(data[42],data[43]);self.assertNotIn(44,data)
    def test_mismatch_and_duplicate(self):
        row=dict(itemId=42,points=[])
        for data,ids in (([row],[43]),([row,row],[42,43])):
            with self.assertRaises(ContractError):history_series(data,ids,NOW)
    def test_invalid_envelope(self):
        for data in ({},[dict(itemId=42,points=None)],[dict(itemId=42,points=[dict(at=AT,minPrice=-2)])]):
            with self.assertRaises(ContractError):history_series(data,[42],NOW)
    def test_request_bound(self):
        with self.assertRaises(ContractError):history_series([],range(101),NOW)

if __name__=='__main__':unittest.main()

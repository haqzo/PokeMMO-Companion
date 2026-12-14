"""Local-only market records in the existing profile documents table."""
from collections import Counter
import json
import re
import uuid
from datetime import datetime, timezone

WATCH = 'market_watch'
HOLDING = 'market_holding'
LIMIT = 250
MAX = 10**12
SAFE = 2**53-1

class PersonalMarketError(ValueError):
    pass

def catalog_names(catalog):
    groups = (catalog or {}).get('groups', [])
    counts = Counter(g.get('id') for g in groups)
    raw_counts = Counter(r.get('id') for g in groups for r in g.get('records', []) if type(r.get('id')) is int)
    return {g['id']: g['name'] for g in groups if type(g.get('id')) is int and g['id'] > 0
            and counts[g['id']] == 1 and raw_counts[g['id']] == 1 and g.get('category') != 'placeholder'
            and isinstance(g.get('name'), str) and any(r.get('id') == g['id'] for r in g.get('records', []))}

def valid_id(value):
    return type(value) is int and 0 < value <= 2**31-1

def normalize_holding(body, names):
    if not isinstance(body, dict) or set(body) != {'item_id','quantity','unit_cost'}:
        raise PersonalMarketError('Invalid holding fields')
    iid, quantity, unit = (body[k] for k in ('item_id','quantity','unit_cost'))
    if not valid_id(iid) or iid not in names:
        raise PersonalMarketError('Unknown item identity')
    if any(type(n) is not int or not 1 <= n <= MAX for n in (quantity,unit)) or quantity*unit > SAFE:
        raise PersonalMarketError('Invalid quantity or acquisition cost')
    return {**body, 'item_name':names[iid]}

def read_records(storage, catalog):
    names = catalog_names(catalog)
    out = {'watch':[], 'holdings':[]}
    for kind, key in ((WATCH,'watch'),(HOLDING,'holdings')):
        for row in storage.list_documents(kind):
            d = row['data']
            if not isinstance(d,dict) or not valid_id(d.get('item_id')) or not isinstance(d.get('item_name'),str):
                continue
            if kind == WATCH and row['id'] != str(d['item_id']):
                continue
            if kind == HOLDING:
                if not re.fullmatch(r'[0-9a-f]{12,32}', row['id']):
                    continue
                try:
                    normalize_holding({k:d.get(k) for k in ('item_id','quantity','unit_cost')},{d['item_id']:d['item_name']})
                except PersonalMarketError:
                    continue
            out[key].append({'id':row['id'], **{k:d[k] for k in ('item_id','item_name')},
                             **({k:d[k] for k in ('quantity','unit_cost')} if kind==HOLDING else {}),
                             'identity_matches':names.get(d['item_id']) == d['item_name']})
    return out

def mutate(storage, catalog, body):
    if not isinstance(body,dict):
        raise PersonalMarketError('Invalid market record')
    names = catalog_names(catalog)
    action = body.get('action')
    now = datetime.now(timezone.utc).isoformat()
    with storage.tx() as c:
        if action in ('watch','unwatch'):
            if set(body) != {'action','item_id'} or not valid_id(body.get('item_id')):
                raise PersonalMarketError('Invalid watch item')
            iid = body['item_id']; doc_id = str(iid); kind = WATCH
            if action == 'unwatch':
                c.execute('DELETE FROM documents WHERE kind=? AND id=?',(kind,doc_id))
                return
            if iid not in names: raise PersonalMarketError('Unknown item identity')
            data = {'item_id':iid,'item_name':names[iid]}
        elif action == 'remove':
            if set(body) != {'action','id'} or not isinstance(body.get('id'),str) or not re.fullmatch(r'[0-9a-f]{12,32}',body['id']):
                raise PersonalMarketError('Invalid holding ID')
            c.execute('DELETE FROM documents WHERE kind=? AND id=?',(HOLDING,body['id']))
            return
        elif action == 'save':
            if set(body) - {'action','id','item_id','quantity','unit_cost'}:
                raise PersonalMarketError('Invalid holding fields')
            kind = HOLDING
            data = normalize_holding({k:body.get(k) for k in ('item_id','quantity','unit_cost')},names)
            doc_id = body.get('id')
            if doc_id is None:
                doc_id = uuid.uuid4().hex
            elif not isinstance(doc_id,str) or not re.fullmatch(r'[0-9a-f]{12,32}',doc_id) or not c.execute('SELECT 1 FROM documents WHERE kind=? AND id=?',(kind,doc_id)).fetchone():
                raise PersonalMarketError('Unknown holding ID')
        else:
            raise PersonalMarketError('Unknown market action')
        existing = c.execute('SELECT 1 FROM documents WHERE kind=? AND id=?',(kind,doc_id)).fetchone()
        if not existing and c.execute('SELECT COUNT(*) FROM documents WHERE kind=?',(kind,)).fetchone()[0] >= LIMIT:
            raise PersonalMarketError('Market record limit reached')
        c.execute('INSERT INTO documents(kind,id,name,data,created_at,updated_at) VALUES(?,?,?,?,?,?) '
                  'ON CONFLICT(kind,id) DO UPDATE SET name=excluded.name,data=excluded.data,updated_at=excluded.updated_at',
                  (kind,doc_id,data['item_name'],json.dumps(data),now,now))

"""Hub PR #27. Production uses only the observed all range via the shared transport."""
from urllib.parse import urlencode
from .market_v2_contract import ContractError, snapshot_rows, history_series

BASE='https://apis.fiereu.de/pokemmoprices/v2'
MAX_VISIBLE_BATCH=16
# Provider OpenAPI v1.0.1 permits all and day counts. Keep a narrow allowlist.
CANDIDATE_RANGES=frozenset(('all','1d','7d','30d'))

def history_url(ids, span, approved):
    if not isinstance(ids,(list,tuple)) or not ids or len(ids)>MAX_VISIBLE_BATCH*4:
        raise ContractError('invalid visible history batch size')
    if any(type(i) is not int or i not in approved for i in ids):
        raise ContractError('unapproved history identity')
    unique=list(dict.fromkeys(ids))
    if not unique or len(unique)>MAX_VISIBLE_BATCH:
        raise ContractError('invalid visible history batch size')
    if span not in CANDIDATE_RANGES:
        raise ContractError('unverified range')
    return BASE+'/history?'+urlencode({'itemIds':','.join(map(str,unique)),'range':span}),unique

def fetch_snapshot_v2(fetch_json, now):
    return snapshot_rows(fetch_json(BASE+'/items'),now)

def fetch_history_v2(fetch_json, ids, span, approved, now):
    url,unique=history_url(ids,span,approved)
    # One response provides price and supply together. Missing IDs stay missing.
    return history_series(fetch_json(url),unique,now)

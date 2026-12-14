"""Conservative candidate adapter for Hub's PR #27 wire format.

Live-checked items and all-range history, 14 December 2026. Keep v1 on-disk format.
"""
from datetime import datetime
import math

MAX_NUMBER = 10**12  # existing Companion market limit
MAX_ROWS = 10000
MAX_POINTS = 20000
MAX_ID = 2**31 - 1
MIN_TIME = 1325376000


class ContractError(ValueError):
    pass


def _item_id(value):
    if type(value) is not int or not 0 <= value <= MAX_ID:
        raise ContractError('invalid item id')
    return value


def _metric(value):
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= MAX_NUMBER:
        raise ContractError('invalid metric')
    return value


def _price(value):
    # The OpenAPI type is number. Keep exact whole Pokéyen only.
    if type(value) is float and value.is_integer():
        value = int(value)
    return _metric(value)


def _stamp(value, now):
    if not isinstance(value, str) or not 0 < len(value) <= 64:
        raise ContractError('invalid timestamp')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError('missing offset')
        stamp = parsed.timestamp()
    except (ValueError, TypeError, OverflowError, OSError) as exc:
        raise ContractError('invalid timestamp') from exc
    if not math.isfinite(stamp) or not MIN_TIME <= stamp <= now + 300:
        raise ContractError('timestamp out of range')
    # The established history cache represents UTC seconds. Distinct prices at
    # one second are kept as contradictory samples by its existing normalizer.
    return int(stamp)


def snapshot_rows(data, now):
    """Adapt PR #27 /items into existing legacy cache shape. No HTTP."""
    if not isinstance(data, list) or not 0 < len(data) <= MAX_ROWS:
        raise ContractError('invalid snapshot')
    rows = {}
    originals = {}
    for item in data:
        if not isinstance(item, dict):
            raise ContractError('invalid item')
        iid = _item_id(item.get('itemId'))
        tradable = item.get('tradable')
        if tradable is not None and type(tradable) is not bool:
            raise ContractError('invalid tradability')
        latest = item.get('latest')
        if latest is None:
            latest = {}
        if not isinstance(latest, dict):
            raise ContractError('invalid latest')
        stamp = latest.get('at')
        row = dict(item_id=iid, tradable=tradable,
                   price=_price(latest.get('minPrice')),
                   listings=_metric(latest.get('listings')),
                   quantity=_metric(latest.get('quantity')),
                   last_updated=None if stamp is None else _stamp(stamp, now))
        if iid in originals and originals[iid] != item:
            raise ContractError('conflicting item rows')
        originals[iid] = item
        rows[iid] = row
    if not any(row['tradable'] is not None for row in rows.values()):
        raise ContractError('missing tradability')
    return list(rows.values())


def history_series(data, requested_ids, now):
    """Decode one bounded /history response without fabricating absent series.

    Return only itemIds actually present. Missing itemId is distinct from a
    present item with zero points. The caller must handle partial batches, use
    the existing approved ID mapping, TTL, rate limiting, and error state.
    """
    ids = set(requested_ids)
    if not ids or len(ids) > 100:
        raise ContractError('invalid requested id count')
    for iid in ids:
        _item_id(iid)
    if not isinstance(data, list) or len(data) > len(ids):
        raise ContractError('invalid history envelope')
    out = {}
    for row in data:
        if not isinstance(row, dict):
            raise ContractError('invalid history row')
        iid = _item_id(row.get('itemId'))
        if iid not in ids or iid in out:
            raise ContractError('unexpected or duplicate history id')
        points = row.get('points', [])
        if not isinstance(points, list) or len(points) > MAX_POINTS:
            raise ContractError('invalid points')
        values = {metric: set() for metric in ('price', 'quantity', 'listings')}
        for point in points:
            if not isinstance(point, dict):
                raise ContractError('invalid point')
            stamp = _stamp(point.get('at'), now)
            for wire, metric in (('minPrice', 'price'), ('quantity', 'quantity'), ('listings', 'listings')):
                value = (_price if metric == 'price' else _metric)(point.get(wire))
                if value is not None:
                    values[metric].add((stamp, value))
        # Some responses omit points or individual metrics.
        out[iid] = {key: [list(pair) for pair in sorted(series)] for key, series in values.items()}
    return out

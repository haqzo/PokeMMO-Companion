from datetime import datetime, timezone
from io import BytesIO
from PIL import Image
import pytest
from companion.services.market_v2_contract import history_series, snapshot_rows
from companion.services.market_mapping import approved_ids
from tools.beta_market_phenomena_fixture import BASE, ITEMS, market_fixture, picture_fixture


def test_qa_contract_fixture_is_decodable():
    now = datetime.now(timezone.utc)
    assert set(ITEMS) <= approved_ids()
    snapshot = snapshot_rows(market_fixture(BASE + '/items', now), now.timestamp())
    assert {r['item_id'] for r in snapshot} == set(ITEMS)
    history = history_series(market_fixture(BASE + '/history?itemIds=4683%2C4723&range=all', now), ITEMS, now.timestamp())
    assert set(history) == set(ITEMS)
    for series in history.values():
        assert all(len(series[key]) == 211 for key in ('price', 'quantity', 'listings'))
    with pytest.raises(AssertionError):
        market_fixture('https://example.com/items', now)


def test_qa_rasters_are_distinct_bounded_pngs():
    first, second = picture_fixture('grass'), picture_fixture('dust')
    assert first != second
    for data in (first, second):
        with Image.open(BytesIO(data)) as img:
            img.load()
            assert img.format == 'PNG' and img.size == (480, 320)

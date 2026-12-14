"""Synthetic, deterministic-shape private QA data; never provider observations."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw

BASE = 'https://apis.fiereu.de/pokemmoprices/v2'
ITEMS = {4683: (400, 480, 900), 4723: (11900, 235, 335)}


def market_fixture(url, now):
    """Strictly emulate the two observed v2 operations, no network fallback."""
    def point(item_id, days):
        price, listings, quantity = ITEMS[item_id]
        return {'at': (now - timedelta(days=days, minutes=5)).isoformat(),
                'minPrice': price + (days % 17) * 10,
                'listings': listings + days % 13,
                'quantity': quantity + days % 23}
    if url == BASE + '/items':
        return [{'itemId': item_id, 'tradable': True, 'latest': point(item_id, 0)}
                for item_id in ITEMS]
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'apis.fiereu.de' or parsed.path != '/pokemmoprices/v2/history' or parsed.fragment:
        raise AssertionError(f'Unexpected QA transport URL: {url}')
    query = parse_qs(parsed.query, strict_parsing=True)
    if set(query) != {'range', 'itemIds'} or query['range'] != ['all'] or len(query['itemIds']) != 1:
        raise AssertionError(f'Unexpected QA history query: {url}')
    ids = [int(i) for i in query['itemIds'][0].split(',')]
    if not 1 <= len(ids) <= 4 or len(ids) != len(set(ids)):
        raise AssertionError(f'Unexpected QA batch: {ids}')
    return [{'itemId': i, 'points': [point(i, d) for d in range(210, -1, -1)] if i in ITEMS else []}
            for i in ids]


def picture_fixture(kind):
    """Clearly labelled synthetic raster, no actual callout art or names."""
    if kind not in ('dust', 'grass'):
        raise AssertionError('Unknown QA picture')
    palette = {'dust': ('#635043', '#bca06e'), 'grass': ('#28533b', '#68a36b')}
    background, foreground = palette[kind]
    img = Image.new('RGB', (480, 320), background)
    draw = ImageDraw.Draw(img)
    for y in range(50, 320, 32):
        for x in range(0, 480, 32):
            if (x // 32 + y // 32) % 2:
                draw.rectangle((x, y, x + 24, y + 24), fill=foreground)
    draw.rectangle((200, 125, 280, 205), outline='#fff2a1', width=4)
    draw.rectangle((0, 0, 480, 45), fill='#151922')
    draw.text((10, 10), f'SYNTHETIC QA ONLY - {kind.upper()}', fill='white')
    draw.text((10, 25), 'Not an actual in-game location', fill='white')
    out = BytesIO(); img.save(out, format='PNG'); return out.getvalue()

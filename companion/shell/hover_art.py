"""Resolve existing local UI sprite URLs for native hover painting.

No network access, no arbitrary filesystem URLs, no active image markup.
Callers must pass the same asset roots as the running application.
"""
from pathlib import Path
from urllib.parse import urlsplit, unquote

MAX_ART = 6
MAX_FILE_BYTES = 2 * 1024 * 1024


def resolve_hover_art(url, *, library_root, private_root, item_root):
    if not isinstance(url, str) or len(url) > 1024 or not url.startswith('/assets/'):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or parts.fragment:
            return None
        path = unquote(parts.path, errors='strict')
        segments = path.split('/')
        if any(s in ('.', '..') or '\\' in s or '\x00' in s for s in segments):
            return None
        if len(segments) == 5 and segments[:3] == ['', 'assets', 'library']:
            if segments[3] not in ('static', 'static-shiny', 'ani', 'ani-shiny'):
                return None
            root, rel = library_root, segments[3:]
        elif len(segments) == 5 and segments[:3] == ['', 'assets', 'private']:
            if segments[3] not in ('icons', 'battle'):
                return None
            root, rel = private_root, segments[3:]
        elif len(segments) == 4 and segments[:3] == ['', 'assets', 'item-icons']:
            root, rel = item_root, segments[3:]
        else:
            return None
        if not root or any(not s or ':' in s or s.rstrip(' .') != s for s in rel):
            return None
        base = Path(root).resolve(strict=True)
        candidate = base.joinpath(*rel).resolve(strict=True)
        if not candidate.is_relative_to(base) or candidate.suffix.lower() not in ('.png', '.gif', '.webp'):
            return None
        if not candidate.is_file() or not 0 < candidate.stat().st_size <= MAX_FILE_BYTES:
            return None
        return candidate
    except (OSError, ValueError, UnicodeError, RuntimeError):
        return None


def resolve_hover_art_list(urls, **roots):
    if not isinstance(urls, (list, tuple)):
        return []
    result = []
    for url in urls[:MAX_ART]:
        path = resolve_hover_art(url, **roots)
        if path is not None and path not in result:
            result.append(path)
    return result

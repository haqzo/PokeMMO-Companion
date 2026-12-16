"""Select and validate private PokeMMO dump archives without extracting or uploading them."""
from __future__ import annotations
import hashlib
import io
import re
import zipfile
from pathlib import Path, PurePosixPath

DUMP_PATTERNS = {
    'pokedex': re.compile(r'pokedex.*data.*\.zip$', re.I),
    'icons': re.compile(r'icons?dump.*\.zip$|monstericons.*\.zip$|^pokemon[-_ ]?icons(?:\s*\(\d+\))?\.zip$', re.I),
    'battle': re.compile(r'battle.*sprites?.*\.zip$', re.I),
    'items': re.compile(r'item.*sprite.*\.zip$|^item[-_ ]?icons(?:\s*\(\d+\))?\.zip$', re.I),
    'strings': re.compile(r'xml.?strings.*\.zip$', re.I),
}
COMBINED_NAME = re.compile(r'pokemmo.?dumps|^fresh[-_ ]?dumps?[-_ ]?(?:[a-z]{3}\d{1,2}(?:st|nd|rd|th)?|\d{4}[-_]?\d{2}[-_]?\d{2})(?:\s*\(\d+\))?\.zip$', re.I)
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_ENTRIES = 40000
MAX_EXPANDED_BYTES = 512 * 1024 * 1024


class DumpArchiveError(ValueError):
    pass


def archive_kind(name):
    return next((k for k, rx in DUMP_PATTERNS.items() if rx.search(name)), None)


def check_zip(z):
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_EXPANDED_BYTES:
        raise DumpArchiveError("Dump archive exceeds import limits")
    seen = set()
    for i in infos:
        path = PurePosixPath(i.filename)
        if path.is_absolute() or '..' in path.parts or '\\' in i.filename or ':' in i.filename or i.filename in seen:
            raise DumpArchiveError("Unsafe or duplicate path in dump archive")
        if i.file_size > MAX_MEMBER_BYTES:
            raise DumpArchiveError("Dump member exceeds import limits")
        seen.add(i.filename)
    return infos


def validate_kind(z, kind):
    infos = check_zip(z)
    names = {i.filename for i in infos if not i.is_dir()}
    if kind == 'pokedex':
        found = {PurePosixPath(n).name for n in names if '/' not in n or n.split('/')[-2] == 'info'}
        if not {'monsters.json', 'skills.json', 'items.json'} <= found:
            raise DumpArchiveError("Selected Pokédex archive lacks required data")
        for required in ('monsters.json', 'skills.json', 'items.json'):
            if sum(PurePosixPath(n).name == required for n in names if '/' not in n or n.split('/')[-2] == 'info') != 1:
                raise DumpArchiveError("Ambiguous Pokédex data files")
    elif kind == 'strings':
        if not any(PurePosixPath(n).name.startswith('dump_strings_') and n.endswith('.xml') for n in names):
            raise DumpArchiveError("Selected strings archive lacks XML tables")
    else:
        prefix = {'icons':'sprites/monstericons/', 'battle':'sprites/battlesprites/', 'items':'sprites/itemicons/'}[kind]
        if not any(n.startswith(prefix) and n.endswith('.png') for n in names):
            raise DumpArchiveError(f"Selected {kind} archive lacks expected sprite files")
    return z


def open_individual(path, kind):
    path = Path(path)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise DumpArchiveError("Dump archive exceeds import limits")
    z = zipfile.ZipFile(path)
    try:
        return validate_kind(z, kind)
    except BaseException:
        z.close()
        raise


def open_combined(path):
    path = Path(path)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise DumpArchiveError("Combined dump exceeds import limits")
    result = {}
    try:
        with zipfile.ZipFile(path) as outer:
            for i in check_zip(outer):
                if i.is_dir():
                    continue
                kind = archive_kind(PurePosixPath(i.filename).name)
                if kind is None:
                    continue
                if kind in result:
                    raise DumpArchiveError(f"Multiple {kind} archives in selected combined dump")
                data = outer.read(i)
                nested = zipfile.ZipFile(io.BytesIO(data))
                try:
                    result[kind] = validate_kind(nested, kind)
                    nested.companion_source_name = PurePosixPath(i.filename).name
                    nested.companion_source_sha256 = hashlib.sha256(data).hexdigest()
                except BaseException:
                    nested.close()
                    raise
        if 'pokedex' not in result:
            raise DumpArchiveError("Combined dump lacks Pokédex data")
        return result
    except BaseException:
        for z in result.values():
            z.close()
        raise


def discover_zip_candidates(paths):
    """Filename-only discovery; do not open unrelated archives during background scan."""
    found = {}
    combined = []
    for p in paths:
        p = Path(p)
        if p.suffix.lower() != '.zip':
            continue
        kind = archive_kind(p.name)
        if kind:
            if kind in found and found[kind] != str(p):
                raise DumpArchiveError(f"Multiple {kind} archives; select one dump separately")
            found[kind] = str(p)
        elif COMBINED_NAME.search(p.name):
            combined.append(str(p))
    if len(combined) > 1 or (combined and set(found) - {'strings'}):
        raise DumpArchiveError("Multiple dump sources; select one combined archive or one dedicated folder")
    return found, combined

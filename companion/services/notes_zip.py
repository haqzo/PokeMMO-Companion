"""Bounded portable Notes ZIP copies. Never extract user-controlled paths."""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
import re
import uuid
import zipfile
import zlib

from . import backup, library_guides
from .image_validation import ImageValidationError, validate_image
from .library import LibraryError, MAX_MEDIA, MEDIA_TYPES, prepare_notes_archive
from ..storage import utcnow

MAX_ZIP = 12_000_000
MAX_METADATA = 5_000_000
MAX_IMAGES = 250
MAX_ARCHIVE_DECODE_PIXELS = 256 * 1024 * 1024
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
IMAGE = re.compile(r"^!\[((?:\\[\\\[\]]|[^\]\\\r\n]){1,400})\]\(/media/([a-f0-9]{12})\)$")
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})([^\r\n\u2028\u2029]*)$")
# ECMAScript trim whitespace, not Python's broader/different Unicode isspace().
JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def image_blocks(body):
    """Match the standalone local image grammar used by note-media.js, outside fences."""
    lines = body.split("\n")
    opened = None
    for i, original in enumerate(lines):
        line = original.removesuffix("\r")
        fence = FENCE.fullmatch(line)
        if fence:
            run, suffix = fence.groups()
            if opened:
                if run[0] == opened[0] and len(run) >= len(opened) and not suffix.strip(JS_SPACE):
                    opened = None
            elif run[0] != "\x60" or "\x60" not in suffix:
                opened = run
            continue
        if opened or (i and lines[i - 1].strip(JS_SPACE)) or (i + 1 < len(lines) and lines[i + 1].strip(JS_SPACE)):
            continue
        match = IMAGE.fullmatch(line)
        if match:
            # JavaScript's regex counts UTF-16 code units (escaped punctuation is one token).
            label = image_caption(line)
            if len(label.encode("utf-16-le", errors="surrogatepass")) // 2 <= 400:
                yield i, match.group(2), match.span(2)


def image_caption(line):
    return re.sub(r"\\([\\\[\]])", r"\1", IMAGE.fullmatch(line.removesuffix("\r")).group(1))


def image_ids(documents):
    return {mid for doc in documents for _, mid, _ in image_blocks(doc["body"])}


def remap_images(body, mapping):
    lines = body.split("\n")
    for i, mid, (start, end) in image_blocks(body):
        lines[i] = lines[i][:start] + mapping[mid] + lines[i][end:]
    return "\n".join(lines)


def reject_text_images(documents):
    # Plain imports have no attachment bytes: never interpret a foreign local ID.
    if isinstance(documents, list) and any(
            isinstance(doc, dict) and isinstance(doc.get("body"), str)
            and next(image_blocks(doc["body"]), None) is not None for doc in documents):
        raise LibraryError("This import contains local picture references but no picture files. Export a Notes ZIP from the original profile instead.")


def reject_plain_images(archive):
    reject_text_images(prepare_notes_archive(archive))


def _media_record(row):
    if not isinstance(row, dict):
        raise LibraryError("Invalid Notes ZIP image metadata")
    mid, mime = row.get("id"), row.get("mime")
    if (not isinstance(mid, str) or not re.fullmatch(r"[a-f0-9]{12}", mid)
            or not isinstance(mime, str) or mime not in EXTENSIONS
            or type(row.get("bytes")) is not int or not 1 <= row["bytes"] <= MAX_MEDIA
            or not isinstance(row.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
        raise LibraryError("Invalid Notes ZIP image metadata")
    # Older valid media rows may have a NULL label; it means no caption.
    record = {**row, "label": "" if row.get("label") is None else row["label"]}
    for field in ("filename", "label"):
        value = record.get(field)
        if not isinstance(value, str) or len(value) > 200 or "\0" in value:
            raise LibraryError("Invalid Notes ZIP image metadata")
    return {key: record[key] for key in ("id", "mime", "bytes", "sha256", "filename", "label")}


def _member(row):
    return "media/" + row["id"] + "." + EXTENSIONS[row["mime"]]


def _validate_bytes(row, data):
    kind = next((v for k, v in MEDIA_TYPES.items() if data.startswith(k)), None)
    if not kind and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = ("image/webp", "webp")
    if (not kind or kind[0] != row["mime"] or len(data) != row["bytes"]
            or hashlib.sha256(data).hexdigest() != row["sha256"]):
        raise LibraryError("Notes ZIP image is missing, altered or has an invalid type")


def _consume_decode_budget(row, raw, remaining_pixels):
    try:
        info = validate_image(raw, row["mime"], pixel_budget=remaining_pixels)
    except ImageValidationError as exc:
        raise LibraryError("Portable ZIP picture rejected: " + str(exc)) from exc
    return remaining_pixels - info.decoded_pixels


def export_zip(notes, media, *, library=False):
    with backup.MEDIA_IO_LOCK:
        return _export_zip(notes, media, library=library)


def _export_zip(notes, media, *, library=False):
    with notes.db.tx():
        records = notes.list(state="all")["notes"]
        archive = {"format": "pokemmo-companion-notes", "notes": [
            {key: n[key] for key in ("id", "title", "body", "tags", "pinned", "colour", "links")}
            for n in records]}
        guides = library_guides.snapshot(notes.db) if library else []
        if library:
            for doc, original in zip(archive["notes"], records):
                doc["folder"] = original["folder"]
        docs = prepare_notes_archive(archive) if records or not guides else []
        ids = image_ids(docs)
        if library:
            ids.update(library_guides.validate(copy.deepcopy(guides), docs))
        if len(ids) > MAX_IMAGES:
            raise LibraryError("A Notes ZIP can contain at most 250 pictures")
        rows = []
        for mid in sorted(ids):
            row = notes.db.query_one("SELECT * FROM media WHERE id=?", (mid,))
            if not row:
                raise LibraryError("A registered note picture is missing. Restore the picture before exporting.")
            rows.append(_media_record(row))
        manifest = {"format": "pokemmo-companion-notes-zip", "version": 1, "archive": archive, "media": rows}
        if library:
            manifest.update(format="pokemmo-companion-library-zip", version=2, guides=guides)
        metadata = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
        if len(metadata) > MAX_METADATA or len(metadata) + sum(row["bytes"] for row in rows) > MAX_ZIP:
            raise LibraryError("Notes ZIP exceeds the 12 MB limit")
        result = io.BytesIO()
        with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as out:
            out.writestr("manifest.json", metadata)
            remaining_pixels = MAX_ARCHIVE_DECODE_PIXELS
            for row in rows:
                path = media.dir / _member(row).split("/", 1)[1]
                try:
                    with path.open("rb") as stream:
                        data = stream.read(MAX_MEDIA + 1)
                except OSError:
                    raise LibraryError("A registered note picture is missing or unreadable") from None
                _validate_bytes(row, data)
                try:
                    remaining_pixels = _consume_decode_budget(row, data, remaining_pixels)
                except LibraryError as exc:
                    raise LibraryError("Cannot create a transferable Library ZIP. " + str(exc)
                                       + ". Keep the original data; full-profile backup preserves original picture bytes.") from exc
                out.writestr(_member(row), data)
        data = result.getvalue()
        if len(data) > MAX_ZIP:
            raise LibraryError("Notes ZIP exceeds the 12 MB limit")
    return base64.b64encode(data).decode("ascii")


def _read_zip(encoded):
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_ZIP + 2) // 3):
        raise LibraryError("Choose a Notes ZIP up to 12 MB")
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_ZIP:
            raise LibraryError("Choose a Notes ZIP up to 12 MB")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = {info.filename for info in entries}
            if (not 1 <= len(entries) <= MAX_IMAGES + 1 or len(names) != len(entries)
                    or "manifest.json" not in names or sum(info.file_size for info in entries) > MAX_ZIP
                    or any(info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                           for info in entries)):
                raise LibraryError("Invalid or oversized Notes ZIP")
            def read(name, limit):
                info = archive.getinfo(name)
                if info.file_size > limit:
                    raise LibraryError("Notes ZIP member exceeds its size limit")
                with archive.open(info) as stream:
                    raw = stream.read(limit + 1)
                if len(raw) != info.file_size or len(raw) > limit:
                    raise LibraryError("Invalid Notes ZIP member size")
                return raw
            manifest = json.loads(read("manifest.json", MAX_METADATA).decode("utf-8"))
            library = isinstance(manifest, dict) and manifest.get("format") == "pokemmo-companion-library-zip"
            if (not isinstance(manifest, dict) or (not library and manifest.get("format") != "pokemmo-companion-notes-zip")
                    or type(manifest.get("version")) is not int or manifest["version"] != (2 if library else 1)
                    or not isinstance(manifest.get("media"), list) or len(manifest["media"]) > MAX_IMAGES):
                raise LibraryError("Unsupported Notes ZIP format")
            guides = manifest.get("guides") if library else []
            source = manifest.get("archive")
            docs = [] if guides and source == {"format": "pokemmo-companion-notes", "notes": []} else prepare_notes_archive(source)
            required = image_ids(docs) | library_guides.validate(guides, docs)
            rows = [_media_record(row) for row in manifest["media"]]
            ids = {row["id"] for row in rows}
            if (len(ids) != len(rows) or ids != required
                    or names != {"manifest.json", *(_member(row) for row in rows)}):
                raise LibraryError("Notes ZIP picture references and files do not match")
            pictures = []
            remaining_pixels = MAX_ARCHIVE_DECODE_PIXELS
            for row in rows:
                raw = read(_member(row), MAX_MEDIA)
                _validate_bytes(row, raw)
                remaining_pixels = _consume_decode_budget(row, raw, remaining_pixels)
                pictures.append((row, raw))
            return docs, pictures, guides, library
    except LibraryError:
        raise
    except (ValueError, KeyError, OverflowError, TypeError, zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error, RecursionError):
        raise LibraryError("The file could not be read as a Notes ZIP") from None


def read_zip(encoded):
    """Preserve the v1 service contract without silently dropping guide data."""
    docs, pictures, _, library = _read_zip(encoded)
    if library:
        raise LibraryError("Choose a Notes ZIP for this operation")
    return docs, pictures


def _skip_plan(c, docs, guides):
    """Exclude ID collisions and their dependants. Never redirect a foreign link locally."""
    refs = {("note", d["source_id"]): d["links"] for d in docs}
    refs.update({("custom_guide", g["id"]): [link for step in g["steps"] for link in step["links"]]
                 for g in guides})
    dependants = {}
    conflicts = set()
    for key, links in refs.items():
        table = "lib_notes" if key[0] == "note" else "custom_guides"
        if c.execute(f"SELECT 1 FROM {table} WHERE id=?", (key[1],)).fetchone():
            conflicts.add(key)
        for link in links:
            dependants.setdefault((link["kind"], link["ref"]), set()).add(key)
    skipped = conflicts.copy()
    pending = list(conflicts)
    while pending:
        for key in dependants.get(pending.pop(), ()):
            if key not in skipped:
                pending.append(key)
                skipped.add(key)
    return {kind + ":" + key: "existing" if (kind, key) in conflicts else "dependent"
            for kind, key in skipped}


def preview_zip(encoded, db=None):
    docs, pictures, guides, library = _read_zip(encoded)
    plan = {}
    if db is not None:
        with db.tx() as c:
            plan = _skip_plan(c, docs, guides)
    return {"skip_plan": plan, "library": library, "guides": [{"id": g["id"], "title": g["title"], "folder": g["folder"], "steps": len(g["steps"]),
            "cycles": len(g["cycles"]), "omitted_links": len(g["omitted_links"]),
            "omitted_link_details": g["omitted_links"], "linked_team": g["linked_team"],
            "detached_timer_count": sum(len(group) for group in g.get("detached_step_timers", {}).values())} for g in guides],
            "notes": [{**doc, "body": doc["body"][:1200]} for doc in docs],
            "media_files": len(pictures)}


def import_zip(notes, media, encoded, *, include_guides=False, skip_plan=None):
    with backup.MEDIA_IO_LOCK:
        return _import_zip(notes, media, encoded, include_guides=include_guides, skip_plan=skip_plan)


def _import_zip(notes, media, encoded, *, include_guides=False, skip_plan=None):
    docs, pictures, guides, library = _read_zip(encoded)
    if library and not include_guides:
        raise LibraryError("Review this Library ZIP before copying guides")
    created = []
    try:
        with notes.db.tx() as c:
            if c.execute("SELECT 1 FROM meta WHERE key='pending_archive_restore'").fetchone():
                raise LibraryError("Finish the pending profile restore before importing")
            if skip_plan is not None:
                if not skip_plan or skip_plan != _skip_plan(c, docs, guides):
                    raise LibraryError("Library conflicts changed. Review the ZIP again before importing.")
                docs = [d for d in docs if "note:" + d["source_id"] not in skip_plan]
                guides = [g for g in guides if "custom_guide:" + g["id"] not in skip_plan]
                if not docs and not guides:
                    raise LibraryError("All records would be skipped. No changes were made.")
                needed = image_ids(docs) | {s.get("media_id") for g in guides for s in g["steps"]}
                pictures = [(row, raw) for row, raw in pictures if row["id"] in needed]
            picture_map = {}
            now = utcnow()
            for row, raw in pictures:
                mid = uuid.uuid4().hex[:12]
                path = media.dir / (mid + "." + EXTENSIONS[row["mime"]])
                with path.open("xb") as stream:
                    created.append(path)
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                c.execute("INSERT INTO media(id, filename, mime, bytes, sha256, label, created_at) VALUES(?,?,?,?,?,?,?)",
                          (mid, row["filename"], row["mime"], row["bytes"], row["sha256"], row["label"], now))
                picture_map[row["id"]] = mid
            mapping = {doc["source_id"]: notes._create(c, {**doc, "links": [],
                       "body": remap_images(doc["body"], picture_map)}) for doc in docs}
            guide_ids = library_guides.copy_guides(c, guides, mapping, picture_map)
            for doc in docs:
                for link in doc["links"]:
                    target = library_guides.remap(link, mapping, guide_ids)["ref"]
                    c.execute("INSERT OR IGNORE INTO note_links(note_id, kind, ref, label, created_at) VALUES(?,?,?,?,?)",
                              (mapping[doc["source_id"]], link["kind"], target, link["label"], now))
            result = [notes.get(mapping[doc["source_id"]]) for doc in docs]
    except Exception as exc:
        for path in created:
            path.unlink(missing_ok=True)
        if isinstance(exc, OSError):
            raise LibraryError("Could not save Notes ZIP pictures; no notes were imported") from exc
        raise
    return (result, list(guide_ids.values())) if include_guides else result

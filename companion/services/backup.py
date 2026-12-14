"""Backups of everything the player created.

* JSON export/import (format v2): every table of personal data + settings (incl. window positions).
* Complete backup archive (.zip): the JSON plus the image files it references (Box photos, guide pictures) and a
  manifest with SHA-256 checksums. Automatic archives are written in the background at an interval and pruned.
* Restore: preview first (counts, conflicts, versions); a safety copy of the database is always taken; merge
  remaps ids so links between records survive (runs → progress, storyline timers and guide extras; teams →
  guides that use them); replace wipes personal data first. An interrupted restore is finished or rolled back
  on the next start (restore marker).

Never contains imported PokeMMO client data, ROMs or dumps (those stay in private/).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path

from .. import __version__
from ..storage import SCHEMA_VERSION, Storage, utcnow
from ..storage import StorageClosedError

FORMAT = "pokemmo-companion-backup"
FORMAT_VERSION = 2
log = logging.getLogger("companion.backup")
# documents whose id is a natural key (one per region / guide): merge keeps the newer one instead of copying
SINGLETON_KINDS = {"map_layout", "map_draft", "guide_extras", "market_watch", "market_holding"}
MAX_ARCHIVE_ENTRIES = 20000
MAX_ARCHIVE_UNCOMPRESSED = 1_000_000_000      # 1 GB
MAX_JSON_BYTES = 200_000_000
# All registered media file mutations, portable archives and full profile
# restores use the same lock before taking the Storage transaction lock.
# Restore calls import_all while already holding this lock.
MEDIA_IO_LOCK = threading.RLock()
_RESTORE_LOCK = MEDIA_IO_LOCK
_RESTORE_META = "pending_archive_restore"
MEDIA_NAME = re.compile(r"^media/([0-9a-f]{12})\.(png|jpg|gif|webp)$")
KEEP_AUTO = 7
KEEP_OTHER = 10
KEEP_SQLITE = 15
TABLES = ["runs", "run_regions", "step_status", "favourites", "notes", "documents", "legendary_progress",
          "cave_observations", "dex_progress", "roster_checks", "character_milestones",
          # v3 connected tools
          "note_drafts", "lib_notes", "note_links", "item_user", "owned_pokemon", "showcases", "guide_drafts", "custom_guides", "custom_guide_steps",
          "guide_cycles", "guide_cycle_marks", "media", "dex_observations", "bookmarks"]
# Tables copied verbatim on import (stable string ids; merge keeps existing rows with the same key).
GENERIC = {"lib_notes": ("id",), "note_drafts": ("note_id", "id"), "note_links": ("note_id", "kind", "ref"), "item_user": ("item_id",),
           "owned_pokemon": ("id",), "showcases": ("id",), "custom_guides": ("id",), "guide_drafts": ("guide_id", "id"), "custom_guide_steps": ("id",),
           "guide_cycles": ("id",), "guide_cycle_marks": ("cycle_id", "step_id"), "media": ("id",), "dex_observations": ("id",),
           "bookmarks": ("id",)}


def export_all(db: Storage) -> dict:
    # Take one coherent database snapshot, not independent table reads while
    # another window can edit the profile. File I/O is outside this transaction.
    with db.tx():
        data = {t: db.query(f"SELECT * FROM {t}") for t in TABLES}
        settings = {k: v for k, v in db.all_settings().items() if not k.startswith("news.")}
    return {"format": FORMAT, "format_version": FORMAT_VERSION,
            "media_note": "A .json export holds no image files; a complete backup (.zip) contains them.",
            "app_version": __version__, "schema": SCHEMA_VERSION, "exported_at": utcnow(), "tables": data, "settings": settings}


def import_all(db: Storage, payload: dict, mode: str = "merge", *, pending_restore: dict | None = None) -> dict:
    with MEDIA_IO_LOCK:
        return _import_all(db, payload, mode, pending_restore=pending_restore)


def _import_all(db: Storage, payload: dict, mode: str, *, pending_restore: dict | None = None) -> dict:
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("Not a PokeMMO Companion backup file")
    if int(payload.get("format_version", 0)) > FORMAT_VERSION:
        raise ValueError("Backup was made by a newer Companion version")
    if mode not in ("merge", "replace"):
        raise ValueError("mode must be merge or replace")
    tables = payload.get("tables", {})
    safety = str(db.backup(f"before-import-{mode}"))
    stats: dict = {"mode": mode, "safety_backup": safety, "runs_added": 0, "runs_renamed": 0}
    with db.tx() as c:
        # Never discard the recovery record from a database commit whose media
        # stage has not finished. This also protects it against JSON imports.
        if c.execute("SELECT 1 FROM meta WHERE key=?", (_RESTORE_META,)).fetchone():
            raise ValueError("A previous backup restore is unfinished. Open Backup & recovery to finish it before importing again.")
        if pending_restore is not None and mode == "merge":
            for media in tables.get("media", []):
                local = c.execute("SELECT mime, bytes, sha256 FROM media WHERE id=?", (media["id"],)).fetchone()
                if local is not None and tuple(local) != (media["mime"], media["bytes"], media["sha256"]):
                    raise ValueError(f"Backup media conflicts with existing local media: {media['id']}")
        if mode == "replace":
            for t in TABLES:
                c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM settings WHERE key NOT LIKE 'news.%'")
        id_map: dict[str, str] = {}
        existing = {r[0] for r in c.execute("SELECT id FROM runs").fetchall()}
        for r in tables.get("runs", []):
            rid = r["id"]
            if rid in existing:  # never silently overwrite another run: import as a copy
                new = uuid.uuid4().hex[:12]
                id_map[rid] = new
                r = {**r, "id": new, "run_label": (r.get("run_label") or "") + " (imported)"}
                stats["runs_renamed"] += 1
            c.execute("INSERT INTO runs(id, character_name, run_label, last_region, created_at, updated_at, deleted_at) "
                      "VALUES(?,?,?,?,?,?,?)", (r["id"], r["character_name"], r.get("run_label", ""),
                                                r.get("last_region", "kanto"), r["created_at"], r["updated_at"],
                                                r.get("deleted_at")))
            stats["runs_added"] += 1

        def rid(x: str) -> str:
            return id_map.get(x, x)
        for r in tables.get("run_regions", []):
            c.execute("INSERT OR REPLACE INTO run_regions(run_id, region, source, active_step_id, show_optional, updated_at, manual_step) "
                      "VALUES(?,?,?,?,?,?,?)", (rid(r["run_id"]), r["region"], r["source"], r.get("active_step_id"),
                                                r.get("show_optional", 1), r["updated_at"], r.get("manual_step")))
        for r in tables.get("step_status", []):
            c.execute("INSERT OR REPLACE INTO step_status(run_id, step_id, status, text_hash, updated_at) VALUES(?,?,?,?,?)",
                      (rid(r["run_id"]), r["step_id"], r["status"], r.get("text_hash"), r["updated_at"]))
        for r in tables.get("legendary_progress", []):
            c.execute("INSERT OR REPLACE INTO legendary_progress(run_id, species_id, caught, updated_at) VALUES(?,?,?,?)",
                      (rid(r["run_id"]), r["species_id"], r["caught"], r["updated_at"]))
        for r in tables.get("character_milestones", []):
            c.execute("INSERT OR REPLACE INTO character_milestones(run_id,region,milestone,updated_at) VALUES(?,?,?,?)",
                      (rid(r["run_id"]), r["region"], r["milestone"], r["updated_at"]))
        for r in tables.get("favourites", []):
            c.execute("INSERT OR IGNORE INTO favourites(species_id, added_at) VALUES(?,?)", (r["species_id"], r["added_at"]))
        for r in tables.get("notes", []):
            c.execute("INSERT OR REPLACE INTO notes(species_id, body, updated_at) VALUES(?,?,?)",
                      (r["species_id"], r["body"], r["updated_at"]))
        # Documents: teams, timers, timer presets, guide extras, map layouts, … Pass 1 decides every new id,
        # pass 2 rewrites references inside the documents and inserts them, so links survive a merge.
        doc_map: dict[tuple[str, str], str] = {}
        plan = []
        for r in tables.get("documents", []):
            data = r["data"] if not isinstance(r["data"], str) else json.loads(r["data"] or "null")
            kind, doc_id = r["kind"], r["id"]
            if kind == "guide_extras":
                doc_id = _remap_guide_key(doc_id, id_map)
            if kind == "timer" and isinstance(data, dict) and data.get("owner"):
                data = {**data, "owner": _remap_owner(data["owner"], id_map)}
            have = c.execute("SELECT data, updated_at FROM documents WHERE kind=? AND id=?", (kind, doc_id)).fetchone()
            if mode == "merge" and have:
                same = json.loads(have[0] or "null") == data
                if same:
                    stats["documents_unchanged"] = stats.get("documents_unchanged", 0) + 1
                    continue
                if kind in SINGLETON_KINDS:
                    if (have[1] or "") >= (r.get("updated_at") or ""):
                        stats["documents_kept_newer"] = stats.get("documents_kept_newer", 0) + 1
                        continue
                else:
                    new = uuid.uuid4().hex[:12]
                    doc_map[(kind, r["id"])] = new
                    doc_id = new
                    stats["documents_copied"] = stats.get("documents_copied", 0) + 1
            plan.append((kind, doc_id, r, data))
        for kind, doc_id, r, data in plan:
            if kind == "guide_extras" and isinstance(data, dict) and data.get("team_id"):
                data = {**data, "team_id": doc_map.get(("team", data["team_id"]), data["team_id"])}
            if kind == "timer" and isinstance(data, dict):
                data = {**data, "id": doc_id}
            name = r["name"] + (" (imported)" if (kind, r["id"]) in doc_map and kind == "team" else "")
            c.execute("INSERT OR REPLACE INTO documents(kind, id, name, data, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                      (kind, doc_id, name, json.dumps(data), r["created_at"], r["updated_at"]))
            stats["documents"] = stats.get("documents", 0) + 1
        for r in tables.get("dex_progress", []):
            c.execute("INSERT OR REPLACE INTO dex_progress(run_id, species_id, status, caught_alpha, owned_shiny, "
                      "owned_costume, updated_at) VALUES(?,?,?,?,?,?,?)",
                      (rid(r["run_id"]), r["species_id"], r["status"], r.get("caught_alpha", 0),
                       r.get("owned_shiny", 0), r.get("owned_costume", 0), r["updated_at"]))
        for r in tables.get("roster_checks", []):
            c.execute("INSERT OR REPLACE INTO roster_checks(species_id, in_dex, checked_at, note) VALUES(?,?,?,?)",
                      (r["species_id"], r["in_dex"], r["checked_at"], r.get("note")))
        for r in tables.get("cave_observations", []):
            c.execute("INSERT OR IGNORE INTO cave_observations(id, observed_at, crystal, species, method, notes, source, created_at) "
                      "VALUES(?,?,?,?,?,?,?,?)", (r["id"], r["observed_at"], r.get("crystal"), r.get("species"),
                                                 r.get("method"), r.get("notes"), r["source"], r["created_at"]))
        for t, keys in GENERIC.items():
            cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})").fetchall()]
            for r in tables.get(t, []):
                row = {k: v for k, v in r.items() if k in cols}
                if "run_id" in row and row["run_id"]:
                    row["run_id"] = rid(row["run_id"])
                if t in ("lib_notes", "custom_guides"):
                    # An editor open across restore must compare against a new revision.
                    row["revision"] = uuid.uuid4().hex
                verb = "INSERT OR REPLACE" if mode == "replace" else "INSERT OR IGNORE"
                c.execute(f"{verb} INTO {t}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", tuple(row.values()))
                stats[t] = stats.get(t, 0) + 1
        if mode == "replace":
            for k, v in payload.get("settings", {}).items():
                if k == "guides.active_run" and isinstance(v, str):
                    v = id_map.get(v, v)
                c.execute("INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES(?,?,?)",
                          (k, json.dumps(v), utcnow()))
        if pending_restore is not None:
            record = {**pending_restore, "safety_backup": safety}
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                      (_RESTORE_META, json.dumps(record)))
    return stats


def _remap_guide_key(key: str, run_map: dict[str, str]) -> str:
    if key.startswith("story:"):
        parts = key.split(":")
        if len(parts) == 3 and parts[1] in run_map:
            return f"story:{run_map[parts[1]]}:{parts[2]}"
    return key


def _remap_owner(owner: dict, run_map: dict[str, str]) -> dict:
    o = dict(owner)
    if o.get("run") in run_map:
        o["run"] = run_map[o["run"]]
    if isinstance(o.get("guide"), str):
        o["guide"] = _remap_guide_key(o["guide"], run_map)
    return o


# ------------------------------------------------------------------ preview
def preview(db: Storage, payload: dict) -> dict:
    """What a restore would do, without changing anything."""
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("Not a PokeMMO Companion backup file")
    tables = payload.get("tables", {})
    counts = {t: len(v) for t, v in tables.items() if isinstance(v, list) and v}
    runs_existing = {r["id"] for r in db.query("SELECT id FROM runs")}
    doc_conflicts = 0
    kinds: dict[str, int] = {}
    for r in tables.get("documents", []):
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        if db.query_one("SELECT 1 AS x FROM documents WHERE kind=? AND id=?", (r["kind"], r["id"])):
            doc_conflicts += 1
    return {"app_version": payload.get("app_version"), "schema": payload.get("schema"), "exported_at": payload.get("exported_at"),
            "format_version": payload.get("format_version"), "newer": int(payload.get("format_version", 0)) > FORMAT_VERSION,
            "counts": counts, "document_kinds": kinds, "runs_conflicting": sum(1 for r in tables.get("runs", []) if r["id"] in runs_existing),
            "documents_conflicting": doc_conflicts, "settings": len(payload.get("settings", {})),
            "media_files": len(payload.get("_media", [])),
            "media_missing": len(payload.get("_missing_media", []))}


# ------------------------------------------------------------------ complete archives (.zip with images)
def has_pending_restore(db: Storage) -> bool:
    """A committed database restore still needs its image files."""
    return db.query_one("SELECT value FROM meta WHERE key=?", (_RESTORE_META,)) is not None


def write_archive(db: Storage, media_dir: Path, dest_dir: Path, label: str = "manual") -> Path:
    """Write a complete backup archive atomically, never during an incomplete restore."""
    with _RESTORE_LOCK:
        if has_pending_restore(db):
            raise ValueError("Finish the pending backup restore before creating a complete backup")
        return _write_archive(db, media_dir, dest_dir, label)


def _media_records(payload: dict) -> dict[str, dict]:
    """Canonical filenames and integrity metadata; legacy archives can lack media rows."""
    tables = payload.get("tables")
    if not isinstance(tables, dict) or not isinstance(tables.get("media", []), list):
        raise ValueError("Invalid backup media metadata")
    records = {}
    ids = set()
    extensions = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
    for row in tables.get("media", []):
        if not isinstance(row, dict):
            raise ValueError("Invalid backup media metadata")
        mid, mime = row.get("id"), row.get("mime")
        if (not isinstance(mid, str) or not re.fullmatch(r"[a-f0-9]{12}", mid)
                or not isinstance(mime, str) or mime not in extensions
                or type(row.get("bytes")) is not int or row["bytes"] <= 0
                or not isinstance(row.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
            raise ValueError("Invalid backup media metadata")
        name = f"{mid}.{extensions[mime]}"
        if mid in ids:
            raise ValueError("Duplicate backup media identifier")
        ids.add(mid)
        records[name] = row
    return records


def _check_media_record(name: str, data: bytes, row: dict) -> None:
    if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError(f"Backup image does not match registered media metadata: {name}")


def _write_archive(db: Storage, media_dir: Path, dest_dir: Path, label: str) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    payload = export_all(db)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # Separate simultaneous/manual backups, including their temporary files.
    # Keep the label suffix stable for retention and the backup list.
    target = dest_dir / f"companion-backup-{stamp}-{uuid.uuid4().hex[:12]}-{label}.zip"
    tmp = target.with_suffix(".zip.part")
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "created_at": utcnow(),
                "label": label, "files": {}, "media_complete": True}
    records = _media_records(payload)
    # A backup written here must fit the same limits as the restore reader.
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    manifest["files"]["backup.json"] = hashlib.sha256(body).hexdigest()
    manifest["files"].update({f"media/{name}": row["sha256"] for name, row in records.items()})
    manifest_body = json.dumps(manifest, indent=1).encode("utf-8")
    if len(body) > MAX_JSON_BYTES or len(manifest_body) > MAX_JSON_BYTES:
        raise ValueError("Backup data is too large")
    if (len(records) + 2 > MAX_ARCHIVE_ENTRIES
            or len(body) + len(manifest_body) + sum(row["bytes"] for row in records.values())
            > MAX_ARCHIVE_UNCOMPRESSED):
        raise ValueError("Backup archive is too large")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("backup.json", body)
            for name, row in records.items():
                src = Path(media_dir) / name
                if not src.is_file():
                    raise ValueError(f"Cannot create complete backup: missing registered image {name}")
                if src.stat().st_size != row["bytes"]:
                    raise ValueError(f"Backup image does not match registered media metadata: {name}")
                # Bound the read even if another process replaces or grows the file.
                with src.open("rb") as image_file:
                    data = image_file.read(row["bytes"] + 1)
                _check_media_record(name, data, row)
                z.writestr(f"media/{name}", data, compress_type=zipfile.ZIP_STORED)
            z.writestr("manifest.json", manifest_body)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def read_archive(path: Path) -> tuple[dict, dict[str, bytes]]:
    """Validate and read a backup archive: size limits, safe names, checksums. Returns (payload, media files)."""
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES or sum(i.file_size for i in infos) > MAX_ARCHIVE_UNCOMPRESSED:
            raise ValueError("Backup archive is too large")
        names = {i.filename for i in infos}
        if len(names) != len(infos):
            raise ValueError("Backup archive contains duplicate file names")
        if "backup.json" not in names or "manifest.json" not in names:
            raise ValueError("Not a PokeMMO Companion backup archive")
        if any(z.getinfo(name).file_size > MAX_JSON_BYTES for name in ("backup.json", "manifest.json")):
            raise ValueError("Backup data is too large")
        manifest = json.loads(z.read("manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise ValueError("Not a PokeMMO Companion backup archive")
        body = z.read("backup.json")
        if len(body) > MAX_JSON_BYTES:
            raise ValueError("Backup data is too large")
        sums = manifest.get("files", {})
        if not isinstance(sums, dict):
            raise ValueError("Not a PokeMMO Companion backup archive")
        if any(name.startswith("media/") and name not in names for name in sums):
            raise ValueError("Backup archive is missing a listed image file")
        if sums.get("backup.json") != hashlib.sha256(body).hexdigest():
            raise ValueError("Backup archive is damaged (checksum mismatch in backup.json)")
        media: dict[str, bytes] = {}
        for i in infos:
            if i.filename.startswith("media/"):
                if not MEDIA_NAME.match(i.filename):
                    raise ValueError(f"Unexpected file in backup archive: {i.filename[:80]}")
                data = z.read(i)
                if sums.get(i.filename) != hashlib.sha256(data).hexdigest():
                    raise ValueError(f"Backup archive is damaged (checksum mismatch in {i.filename})")
                media[i.filename[len("media/"):]] = data
    payload = json.loads(body)
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("Not a PokeMMO Companion backup archive")
    records = _media_records(payload)
    for name, data in media.items():
        if name not in records:
            raise ValueError(f"Backup archive contains an unregistered image: {name}")
        _check_media_record(name, data, records[name])
    # Old format-v2 writers sometimes omitted missing images. Retain recovery of
    # their remaining personal data, but new complete archives must be complete.
    missing = sorted(set(records) - set(media))
    if manifest.get("media_complete") is True and missing:
        raise ValueError("Complete backup archive is missing a registered image file")
    payload["_media"] = sorted(media)
    payload["_missing_media"] = missing
    return payload, media


def restore_archive(db: Storage, media_dir: Path, path: Path, mode: str = "merge", marker: Path | None = None) -> dict:
    """Record pending media in the same transaction as the restored database."""
    with _RESTORE_LOCK:
        payload, media = read_archive(path)
        if mode not in ("merge", "replace"):
            raise ValueError("mode must be merge or replace")
        if mode == "merge":
            _check_merge_media(Path(media_dir), media)
        record = {"archive": str(path.resolve()), "stage": "media", "mode": mode,
                  "media_checksums": _media_checksums(media)}
        stats = import_all(db, payload, mode, pending_restore=record)
        stats["media_files"] = _write_media(Path(media_dir), media, mode=mode)
        if marker:
            marker.unlink(missing_ok=True)
        db.execute("DELETE FROM meta WHERE key=?", (_RESTORE_META,))
        return stats


def _media_checksums(media: dict[str, bytes]) -> dict[str, str]:
    return {name: hashlib.sha256(data).hexdigest() for name, data in media.items()}


def _same_media(dst: Path, data: bytes) -> bool:
    return dst.is_file() and dst.stat().st_size == len(data) and dst.read_bytes() == data


def _check_merge_media(media_dir: Path, media: dict[str, bytes]) -> None:
    for name, data in media.items():
        dst = media_dir / name
        if dst.exists() and not _same_media(dst, data):
            raise ValueError(f"Backup media conflicts with existing local media: {name}")


def _write_media(media_dir: Path, media: dict[str, bytes], *, mode: str) -> int:
    if mode == "merge":
        _check_merge_media(media_dir, media)
    media_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for name, data in media.items():
        dst = media_dir / name
        if _same_media(dst, data):
            continue
        tmp = dst.with_suffix(dst.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(dst)
        n += 1
    return n


def finish_interrupted(db: Storage, media_dir: Path, marker: Path, *,
                       archive_path: Path | None = None) -> dict | None:
    """Retry only the image stage, optionally using a verified copy of the original archive."""
    with _RESTORE_LOCK:
        return _finish_interrupted(db, media_dir, marker, archive_path)


def _finish_interrupted(db: Storage, media_dir: Path, marker: Path,
                        archive_path: Path | None) -> dict | None:
    pending = db.query_one("SELECT value FROM meta WHERE key=?", (_RESTORE_META,))
    if not pending and not marker.is_file():
        return None
    if archive_path is not None and not pending:
        return {"recovered": False, "reason": "A verified pending archive restore is required to choose another file"}
    try:
        info = json.loads(pending["value"] if pending else marker.read_text(encoding="utf-8"))
        if not isinstance(info, dict) or info.get("stage") not in ("database", "media"):
            raise ValueError("invalid restore record")
    except (OSError, ValueError):
        return {"recovered": False, "reason": "unreadable marker"}
    result = {"stage": info.get("stage"), "recovered": True}
    if info.get("stage") == "media":
        try:
            archive_name = str(archive_path.resolve()) if archive_path is not None else info.get("archive")
            if not isinstance(archive_name, str) or not Path(archive_name).is_file():
                raise ValueError("The restore archive is missing")
            _, media = read_archive(Path(archive_name))
            if pending and _media_checksums(media) != info.get("media_checksums"):
                raise ValueError("The restore archive's image files have changed")
            if pending and archive_path is not None:
                # The replacement source is only accepted after comparing the
                # committed checksums. Retain its path if another write fails.
                info["archive"] = archive_name
                db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(info), _RESTORE_META))
            # Older markers did not record whether the user authorized replacement.
            mode = "replace" if info.get("mode") == "replace" else "merge"
            result["media_files"] = _write_media(media_dir, media, mode=mode)
        except Exception as exc:
            # A damaged or removed archive must not prevent the profile from opening.
            result.update(recovered=False, reason=str(exc)[:200])
    elif info.get("stage") == "database":
        # Legacy file markers could survive either side of the database commit.
        result.update(recovered=False, reason="The database restore could not be verified")
    if result["recovered"]:
        marker.unlink(missing_ok=True)
        if pending:
            db.execute("DELETE FROM meta WHERE key=?", (_RESTORE_META,))
    log.warning("Interrupted restore status: %s", result)
    return result


# ------------------------------------------------------------------ automatic backups + retention
def list_backups(dest_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(dest_dir).glob("companion-*"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.suffix in (".zip", ".sqlite3"):
            kind = "archive" if p.suffix == ".zip" else "database copy"
            label = "automatic" if p.stem.endswith("-auto") else "safety copy" if "before-" in p.stem or "pre-migration" in p.stem else "manual"
            out.append({"name": p.name, "bytes": p.stat().st_size, "kind": kind, "label": label,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(p.stat().st_mtime))})
    return out


def prune(dest_dir: Path, db: Storage | None = None) -> int:
    """Keep the normal retention limits, but protect recovery sources and safety copies."""
    with _RESTORE_LOCK:
        if db is not None and has_pending_restore(db):
            return 0
        return _prune(dest_dir)


def _prune(dest_dir: Path) -> int:
    removed = 0
    files = sorted(Path(dest_dir).glob("companion-*"), key=lambda x: x.stat().st_mtime, reverse=True)
    groups = {"auto": [f for f in files if f.suffix == ".zip" and f.stem.endswith("-auto")],
              "zip": [f for f in files if f.suffix == ".zip" and not f.stem.endswith("-auto")],
              "sqlite": [f for f in files if f.suffix == ".sqlite3"]}
    for key, keep in (("auto", KEEP_AUTO), ("zip", KEEP_OTHER), ("sqlite", KEEP_SQLITE)):
        for f in groups[key][keep:]:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


class AutoBackup:
    """Background automatic archives (never on the UI thread): at start-up if the last one is older than the
    interval, then re-checked hourly. Setting backup.auto_hours (0 = off)."""

    def __init__(self, db: Storage, media_dir: Path, dest_dir: Path, settings):
        self.db, self.media_dir, self.dest_dir, self.settings = db, Path(media_dir), Path(dest_dir), settings
        row = db.query_one("SELECT value FROM meta WHERE key='auto_backup_failure'")
        self.failure = row["value"] if row else None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def due(self, now: float | None = None) -> bool:
        hours = float(self.settings.get("backup.auto_hours") or 0)
        if hours <= 0:
            return False
        autos = sorted(self.dest_dir.glob("companion-backup-*-auto.zip"), key=lambda x: x.stat().st_mtime)
        last = autos[-1].stat().st_mtime if autos else 0
        return (now or time.time()) - last >= hours * 3600

    def run_once(self) -> Path | None:
        try:
            if has_pending_restore(self.db) or not self.due():
                return None
            p = write_archive(self.db, self.media_dir, self.dest_dir, "auto")
        except StorageClosedError:
            raise
        except Exception:
            # Keep the warning in memory even if a full disk prevents persistence.
            # Don't expose paths, filenames or exception text in the UI.
            self.failure = utcnow()
            try:
                self.db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('auto_backup_failure',?)", (self.failure,))
            except Exception:
                log.warning("Could not persist automatic backup status")
            raise
        if self.failure:
            self.db.execute("DELETE FROM meta WHERE key='auto_backup_failure'")
            self.failure = None
        prune(self.dest_dir, self.db)
        return p

    def start(self) -> None:
        if self._thread:
            return

        def loop():
            if self._stop.wait(60):
                return
            while not self._stop.is_set():
                try:
                    self.run_once()
                except StorageClosedError:
                    if self._stop.is_set():      # Companion is closing: stop here, nothing left to save
                        return
                    raise
                except Exception:  # pragma: no cover
                    log.exception("automatic backup failed")
                if self._stop.wait(3600):
                    return
        self._thread = threading.Thread(target=loop, name="auto-backup", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

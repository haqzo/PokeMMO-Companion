"""Non-executing preparation of signed release packages.

No installation, external process launch, arbitrary extraction or user-data
migration. The future installer must reverify the original signed payload and
use a separate transaction/health handshake before activating any files.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from ..release import parse_version, release_channel, package_names
from .refdata import _verify_signature

MAX_PACKAGE = 600_000_000
MAX_EXPANDED = 2_500_000_000
MAX_MEMBERS = 30_000
MAX_SIGNATURE = 10_000
MAX_SUMS = 1_000_000
WINDOWS_ROOT = "pokemmo-companion"


def signed_digest(sums: bytes, signature: bytes, public_key: str, name: str) -> str:
    """Return one unambiguous digest from a verified checksum document."""
    if not public_key or len(sums) > MAX_SUMS or len(signature) > MAX_SIGNATURE:
        raise ValueError("Missing or oversized release verification data")
    try:
        valid = _verify_signature(sums, signature.decode("ascii").strip(), public_key)
    except (UnicodeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("Checksum file signature is not valid")
    matches = []
    for line in sums.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            matches.append(parts[0].lower())
    if not matches:
        raise ValueError("The checksum file does not list this download")
    if len(matches) != 1 or not re.fullmatch(r"[a-f0-9]{64}", matches[0]):
        raise ValueError("Ambiguous or invalid signed package checksum")
    return matches[0]


def _copy_verified(src: Path, dest: Path, digest: str) -> None:
    if src.is_symlink() or not src.is_file() or src.stat().st_size > MAX_PACKAGE:
        raise ValueError("Invalid update package")
    h = hashlib.sha256()
    size = 0
    with src.open("rb") as f, dest.open("xb") as out:
        while chunk := f.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_PACKAGE:
                raise ValueError("Update package exceeds size limit")
            h.update(chunk)
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    if h.hexdigest() != digest:
        raise ValueError("Downloaded file does not match its checksum — deleted")


def _member_parts(info: zipfile.ZipInfo) -> tuple[str, ...]:
    name = info.orig_filename
    if name != info.filename or "\\" in name or name.startswith("/") or "\0" in name:
        raise ValueError("Unsafe update archive path")
    parts = tuple(name.rstrip("/").split("/"))
    if not parts or parts[0] != WINDOWS_ROOT:
        raise ValueError("Unexpected update archive root")
    for p in parts:
        if (not p or p in (".", "..") or p[-1] in " ." or
                any(ord(c) < 32 or c in '<>:"|?*' for c in p) or
                re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", p.split(".")[0])):
            raise ValueError("Unsafe update archive path")
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or (info.external_attr & 0x400):
        raise ValueError("Update archive contains a link or special file")
    if len(parts) == 1 and not info.is_dir():
        raise ValueError("Unexpected update archive root")
    if info.flag_bits & 1:
        raise ValueError("Encrypted update archive member")
    return parts


def _extract_windows(package: Path, folder: Path) -> Path:
    with zipfile.ZipFile(package) as z:
        infos = z.infolist()
        expanded = sum(i.file_size for i in infos)
        if len(infos) > MAX_MEMBERS or expanded > MAX_EXPANDED:
            raise ValueError("Update archive exceeds extraction limits")
        if shutil.disk_usage(folder).free < expanded + 16 * 1024 * 1024:
            raise ValueError("Not enough disk space to stage update")
        seen = {}
        entries = []
        for i in infos:
            parts = _member_parts(i)
            key = tuple(p.casefold() for p in parts)
            if key in seen:
                raise ValueError("Duplicate or case-conflicting update path")
            seen[key] = (parts, i.is_dir())
            entries.append((i, parts))
        # Also refuse directory aliases or a file used as a parent.
        prefixes = {}
        for _, parts in entries:
            for n in range(1, len(parts)+1):
                prefix = parts[:n]
                key = tuple(p.casefold() for p in prefix)
                if key in prefixes and prefixes[key] != prefix:
                    raise ValueError("Case-conflicting update directory")
                prefixes[key] = prefix
                if n < len(parts) and key in seen and not seen[key][1]:
                    raise ValueError("Update file used as directory")
        required = (WINDOWS_ROOT, "pokemmo-companion.exe")
        if required not in [p for i,p in entries if not i.is_dir()]:
            raise ValueError("Missing Companion executable")
        for i, parts in entries:
            target = folder.joinpath(*parts)
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with z.open(i) as inp, target.open("xb") as out:
                while chunk := inp.read(1024 * 1024):
                    written += len(chunk)
                    if written > i.file_size:
                        raise ValueError("Update archive expanded beyond declared size")
                    out.write(chunk)
            if written != i.file_size:
                raise ValueError("Incomplete update archive member")
    root = folder / WINDOWS_ROOT
    if not (root / "_internal").is_dir():
        raise ValueError("Missing Companion runtime")
    return root


def prepare_package(package: Path, stage_root: Path, *, sums: bytes, signature: bytes,
                    public_key: str, current: str, target: str, platform: str,
                    channel: str) -> dict:
    """Prepare an isolated, verified copy. No installed path is accepted or modified.

    Returns a temporary transaction directory for a future independent helper.
    The original package and proof must be checked again before activation.
    """
    old, new = parse_version(current), parse_version(target)
    if not old or not new or new <= old or platform not in ("linux", "windows"):
        raise ValueError("Incompatible or non-newer update")
    if channel not in ("stable", "prerelease") or (channel == "stable" and release_channel(target) != "stable"):
        raise ValueError("Update is not in the selected channel")
    package = Path(package)
    name = package.name
    if name not in {package_names(target.lstrip("v"))[platform], package_names("v"+target.lstrip("v"))[platform]}:
        raise ValueError("Wrong update version or platform")
    expected = signed_digest(sums, signature, public_key, name)
    stage_root = Path(stage_root).resolve()
    stage_root.mkdir(parents=True, exist_ok=True)
    if not package.is_file() or shutil.disk_usage(stage_root).free < package.stat().st_size + 16 * 1024 * 1024:
        raise ValueError("Missing package or insufficient staging space")
    work = Path(tempfile.mkdtemp(prefix="update-", dir=stage_root))
    try:
        verified = work / name
        _copy_verified(package, verified, expected)
        if platform == "windows":
            expanded = work / "expanded"
            expanded.mkdir()
            payload = _extract_windows(verified, expanded)
        else:
            with verified.open("rb") as inp:
                header = inp.read(12)
            if header[:4] != b"\x7fELF" or header[8:11] != b"AI\x02":
                raise ValueError("Not a Type 2 AppImage")
            verified.chmod(0o700)
            payload = verified
        (work / "SHA256SUMS").write_bytes(sums)
        (work / "SHA256SUMS.sig").write_bytes(signature)
        return {"stage": str(work), "payload": str(payload), "package": str(verified),
                "version": target, "platform": platform, "sha256": expected,
                "state": "prepared_not_installed"}
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise

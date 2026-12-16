"""Exact paths and SHA-256 contents of the approved public 0.8.0 and 1.0.0 showcases."""
import hashlib
import json
from pathlib import Path


def showcase_digest(name: str, content: bytes) -> str:
    # Git for Windows can check out this approved Markdown file with CRLF.
    # Only its line endings are canonicalized; every binary asset stays byte-exact.
    if name == "showcase/1.0.0/README.md":
        content = content.replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def approved_showcase_media(root: Path) -> set[str]:
    manifest = Path(__file__).with_name("fixtures") / "showcase-media.json"
    approved = json.loads(manifest.read_text(encoding="utf-8"))
    for name, digest in approved.items():
        asset = root / name
        assert asset.is_file() and not asset.is_symlink(), name
        assert showcase_digest(name, asset.read_bytes()) == digest, f"Unapproved showcase content: {name}"
    return set(approved)

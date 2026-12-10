"""Local-only reference delivery roundtrip; no signing key or package is published."""
import base64
import io
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from companion.config import BUNDLED_DATA_DIR
from companion.services.refdata import ReferenceUpdater, build_package, coverage, read_dataset

def main():
    source = BUNDLED_DATA_DIR / "reference"
    manifest = read_dataset(source)["manifest"]
    revision = int(manifest.get("dataset_revision") or 0) + 1
    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    package, entry = build_package(source, revision)
    index_url = "https://reference.example.invalid/index.json"
    entry["url"] = "https://reference.example.invalid/fixture.zip"
    body = json.dumps({"format": "pokemmo-companion-reference-index", "datasets": [entry]}, sort_keys=True).encode()
    envelope = json.dumps({"index": base64.b64encode(body).decode(), "signature": base64.b64encode(key.sign(body)).decode()}).encode()
    replies = {index_url: envelope, entry["url"]: package}
    with tempfile.TemporaryDirectory(prefix="companion-reference-qa-") as temp:
        updater = ReferenceUpdater(Path(temp) / "reference", opener=lambda url, timeout: io.BytesIO(replies[url]), index_url=index_url, public_key=pub)
        found = updater.check()
        assert found["ok"] and found["available"] == entry
        assert updater.install(found["available"])["installed"]
        active = updater.load_current()
        assert active["manifest"]["dump_date"] == manifest["dump_date"]
        actual = coverage(active)
        assert actual["species"] >= 649 and actual["skills"] >= 559 and actual["location_rows"] >= 33405
        assert active["seasonal"]
        updater.remove_download()
        assert updater.load_current() is None
        print(json.dumps({"result": "pass", "source_snapshot": manifest["dump_date"], "coverage": actual, "fixture_signed_install": True, "offline_fallback": True, "live_source_provisioned": False, "published": False}, sort_keys=True))
    return 0

if __name__ == "__main__":
    sys.exit(main())

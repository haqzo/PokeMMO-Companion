"""CI: exercise actual native health probe from source; never an owner profile."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion import __version__
from companion.services import update_health as health
from companion.storage import Storage, SCHEMA_VERSION

def main():
    with tempfile.TemporaryDirectory(prefix="update-health-ci-") as temp:
        root = Path(temp)
        db = root / "profile.sqlite3"
        storage = Storage(db, root / "backups")
        storage.set_settings({"test": "synthetic"})
        storage.close()
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        job, req = health.create_job(root, {"file": db.name, "schema": SCHEMA_VERSION, "sha256": before}, __version__)
        # A separate native process executes the same probe function used by
        # the frozen package. This is source-level native QA, not package QA.
        code = "import sys; from companion.services.update_health import probe; sys.exit(probe(__import__('pathlib').Path(sys.argv[1])))"
        subprocess.run([sys.executable, "-c", code, str(job)], check=True, timeout=100)
        report = health.confirm_report(job, req)
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before
        # Report no token, profile path, or contents.
        print(json.dumps({k: report[k] for k in ("version", "schema", "migration", "native")}))
    return 0

if __name__ == "__main__":
    sys.exit(main())

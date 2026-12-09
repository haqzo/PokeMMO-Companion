"""Real isolated OS credential store smoke. Only synthetic keys; no provider traffic.
Linux: disposable D-Bus session. Windows: unique temporary profile namespace.
"""
from __future__ import annotations
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion.services.credential_store import CredentialStore

def main():
    if len(sys.argv)==3:
        store=CredentialStore(Path(sys.argv[2]))
        if sys.argv[1]=="verify":
            assert store.read()==(8,"synthetic-vault-check-not-a-key")
            store.delete()
            assert store.read() is None
        else:
            assert store.read() is None
        return
    with tempfile.TemporaryDirectory(prefix="vault-check-") as tmp:
        store=CredentialStore(Path(tmp)/"profile")
        other=CredentialStore(Path(tmp)/"other")
        try:
            assert store.read() is None
            store.write(8,"synthetic-vault-check-not-a-key")
            assert other.read() is None
            subprocess.run([sys.executable,__file__,"verify",str(Path(tmp)/"profile")],check=True,timeout=20)
            subprocess.run([sys.executable,__file__,"absent",str(Path(tmp)/"profile")],check=True,timeout=20)
        finally:
            store.delete()
        print("Real OS credential store: cross-process write/read/delete and profile isolation passed.",flush=True)
if __name__=="__main__":main()

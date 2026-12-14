"""OS-protected personal authorization; no plaintext or third-party fallback.

An explicit backend is selected, never the environment/configured keyring
selector. Entries are isolated by canonical Companion profile directory,
including development profiles. Import/access the wallet only on request.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path


class CredentialError(Exception):
    """Sanitized failure; do not propagate backend exceptions or secret values."""


def valid_key(key):
    return (isinstance(key, str) and 8 <= len(key) <= 1024
            and all(33 <= ord(c) <= 126 for c in key))


class CredentialStore:
    username = "shinyboard-read-only"

    def __init__(self, root: Path):
        canonical = os.path.normcase(str(Path(root).resolve()))
        digest = hashlib.sha256(os.fsencode(canonical)).hexdigest()
        self.service = "PokeMMO Companion/ShinyBoard/" + digest

    @staticmethod
    def _backend():
        try:
            if sys.platform.startswith("linux"):
                from keyring.backends.SecretService import Keyring
                return Keyring()
            if sys.platform == "win32":
                from keyring.backends.Windows import WinVaultKeyring
                return WinVaultKeyring()
        except Exception:
            raise CredentialError("credential_unavailable") from None
        raise CredentialError("credential_unavailable")

    def read(self):
        try:
            raw = self._backend().get_password(self.service, self.username)
            if raw is None:
                return None
            value = json.loads(raw)
            if (not isinstance(value, dict) or type(value.get("account")) is not int
                    or not valid_key(value.get("key"))):
                raise CredentialError("credential_invalid")
            return value["account"], value["key"]
        except CredentialError:
            raise
        except Exception:
            raise CredentialError("credential_unavailable") from None

    def write(self, account, key):
        if type(account) is not int or not valid_key(key):
            raise CredentialError("credential_invalid")
        try:
            self._backend().set_password(self.service, self.username,
                                         json.dumps({"account": account, "key": key}, separators=(",", ":")))
        except Exception:
            raise CredentialError("credential_save_failed") from None

    def delete(self):
        try:
            backend = self._backend()
            if backend.get_password(self.service, self.username) is not None:
                backend.delete_password(self.service, self.username)
            if backend.get_password(self.service, self.username) is not None:
                raise CredentialError("credential_remove_failed")
        except Exception:
            raise CredentialError("credential_remove_failed") from None

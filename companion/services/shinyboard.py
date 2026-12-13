"""Opt-in read-only ShinyBoard integration. Optional OS-vault persistence; no provider writes.
API contract: https://shinyboard.net/developers/openapi.json (2026-12-09).
"""
from __future__ import annotations
import copy
import json
import os
import ssl
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from .credential_store import CredentialStore, CredentialError, valid_key

BASE = "https://shinyboard.net/api/v1/me"
LIMIT = 8 * 1024 * 1024
FIELDS = {
    "identity": "id name shinies",
    "shinies": "id pokemon_id pokemon character_id variant nickname location encounter_method encounter_count date_caught nature ivs pokeball status is_alpha secret_shiny shiny_charm_used",
    "hunts": "id pokemon_id pokemon variant method location encounters status completed_at",
    "goals": "id name priority completed total percent is_complete",
    "targets": "entry_id pokemon_id pokemon variant completed manually_completed",
    "characters": "id name is_alt",
}

class BoardError(Exception):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request_json(key, suffix):
    # Fixed origin only; reject redirects and never expose remote error bodies.
    req = Request(BASE + suffix, headers={"Authorization": "Bearer " + key,
        "Accept": "application/json", "User-Agent": "PokeMMO-Companion/read-only"})
    try:
        with build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context())).open(req, timeout=8) as response:
            raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise BoardError("invalid_response")
        body = json.loads(raw)
        if not isinstance(body, dict) or "data" not in body:
            raise BoardError("invalid_response")
        return body
    except HTTPError as exc:
        raise BoardError({401:"invalid_key",403:"permission",429:"rate_limit"}.get(exc.code,"unavailable")) from None
    except (URLError, OSError, TimeoutError):
        raise BoardError("offline") from None
    except (ValueError, UnicodeError):
        raise BoardError("invalid_response") from None

def clean(kind, row):
    if not isinstance(row, dict):
        raise BoardError("invalid_response")
    result = {k: v for k in FIELDS[kind].split() if (v := row.get(k)) is None or type(v) in (str,int,bool)}
    if kind == "identity":
        if type(result.get("id")) is not int or not isinstance(result.get("name"),str) or not result["name"] or type(result.get("shinies")) is not int or result["shinies"] < 0:
            raise BoardError("invalid_response")
    elif kind != "targets" and type(result.get("id")) is not int:
        raise BoardError("invalid_response")
    if kind == "goals":
        result["targets"] = rows("targets", row.get("targets"))
    return result

def base_name(row):
    """Only explicit base-name records; provider IDs are not Dex IDs."""
    variant = row.get("variant")
    name = row.get("pokemon")
    if variant is not None and (not isinstance(variant, str) or variant.strip().casefold() not in ("", "normal", "default", "base", "male")):
        return None
    return name.strip().casefold() if isinstance(name, str) and name.strip() else None


def clean_links(value):
    if not isinstance(value, dict):
        return {}
    return {k:v for k,v in value.items() if isinstance(k,str) and k.isdigit()
            and isinstance(v,str) and 0 < len(v) <= 80}


def rows(kind, data):
    if not isinstance(data,list) or len(data)>10000:
        raise BoardError("invalid_response")
    return [clean(kind,x) for x in data]

class ShinyBoard:
    def __init__(self, root: Path, *, vault=None):
        self.path = Path(root) / "shinyboard-cache.json"
        # Nonsecret ownership marker survives a lost/corrupt cache and interrupted
        # wallet operations. Never sufficient on its own to authorize restore.
        self.vault_marker = Path(root) / ".shinyboard-vault-owned"
        self.vault = vault if vault is not None else CredentialStore(root)
        self.credential_error = None
        self.key = None
        self.lock = threading.RLock()
        self.operation = threading.Lock()
        self.cache = {}
        self.error = None
        try:
            if self.path.is_file() and self.path.stat().st_size <= LIMIT:
                old = json.loads(self.path.read_text(encoding="utf-8"))
                self.cache = {"identity":clean("identity",old["identity"]), "updated_at":str(old["updated_at"]), "sections":{}}
                self.cache["links"] = clean_links(old.get("links"))
                self.cache["remembered"] = old.get("remembered") is True
                for kind in ("shinies","hunts","goals","characters"):
                    section = old.get("sections",{}).get(kind)
                    if isinstance(section,dict):
                        self.cache["sections"][kind] = {"data":rows(kind,section["data"]) if section.get("data") is not None else None,
                            "updated_at":section.get("updated_at"),"error":section.get("error")}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,BoardError):
            self.cache = {}
            self.error = "cache_invalid"

    def snapshot(self):
        with self.lock:
            return {**copy.deepcopy(self.cache),"authorized":self.key is not None,"error":self.error,
                    "remembered":self.cache.get("remembered") is True,
                    "credential_error":self.credential_error,
                    "wallet_cleanup":self.vault_marker.exists() and not self.cache.get("remembered") }

    def save(self,data):
        payload=json.dumps(data,ensure_ascii=False).encode("utf-8")
        if len(payload)>LIMIT:
            raise BoardError("cache_too_large")
        fd,name=tempfile.mkstemp(prefix=".shinyboard-",dir=self.path.parent)
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(payload)
            os.replace(name,self.path)
        finally:
            Path(name).unlink(missing_ok=True)

    def connect(self,key,remember=False):
        if not isinstance(key,str) or not valid_key(key.strip()):
            raise BoardError("invalid_key")
        if type(remember) is not bool:
            raise BoardError("invalid_response")
        return self._refresh(key.strip(),remember)

    def refresh(self):
        return self._refresh(None)

    def restore(self):
        # No wallet access or network request for unconnected/session-only users.
        with self.lock:
            if self.cache.get("remembered") is not True:
                return self.snapshot()
        return self.refresh()

    def _refresh(self,key,remember=None):
        if not self.operation.acquire(blocking=False):
            raise BoardError("busy")
        try:
            with self.lock:
                previously_saved=self.cache.get("remembered") is True
                possibly_saved=previously_saved or self.vault_marker.exists() or self.error=="cache_invalid"
                expected_account=self.cache.get("identity",{}).get("id")
                if key is None:
                    key=self.key
            explicit=remember is not None
            if key is None:
                if not previously_saved:
                    raise BoardError("key_required")
                saved=self.vault.read()
                if saved is None:
                    raise CredentialError("credential_missing")
                account,key=saved
                if account!=expected_account:
                    raise CredentialError("credential_mismatch")
            identity=clean("identity",request_json(key,"")["data"])
            if not explicit and previously_saved and identity["id"]!=expected_account:
                raise CredentialError("credential_mismatch")
            with self.lock:
                prior=copy.deepcopy(self.cache) if self.cache.get("identity",{}).get("id")==identity["id"] else {}
            now=datetime.now(timezone.utc).isoformat()
            data={"identity":identity,"updated_at":now,"sections":{},"links":clean_links(prior.get("links")),
                  "remembered":previously_saved if not explicit else remember}
            deadline=time.monotonic()+45
            for kind in ("shinies","hunts","goals","characters"):
                try:
                    if time.monotonic()>deadline:
                        raise BoardError("offline")
                    if kind=="shinies":
                        result,seen=[],set()
                        expected=None
                        for page in range(1,101):
                            if time.monotonic()>deadline:
                                raise BoardError("offline")
                            body=request_json(key,f"/shinies?page={page}&per_page=100")
                            pg=body.get("pagination")
                            if not isinstance(pg,dict) or pg.get("page")!=page or type(pg.get("last_page")) is not int or not page<=pg["last_page"]<=100 or type(pg.get("total")) is not int:
                                raise BoardError("invalid_response")
                            if expected is None:
                                expected=pg["total"]
                            elif expected!=pg["total"]:
                                raise BoardError("collection_changed")
                            for row in rows(kind,body["data"]):
                                if row["id"] in seen:
                                    raise BoardError("collection_changed")
                                seen.add(row["id"])
                                result.append(row)
                            if page==pg["last_page"]:
                                if len(result)!=expected:
                                    raise BoardError("collection_changed")
                                break
                    elif kind=="characters":
                        options=request_json(key,"/shiny-options")["data"]
                        if not isinstance(options,dict):
                            raise BoardError("invalid_response")
                        result=rows(kind,options.get("characters"))
                    else:
                        result=rows(kind,request_json(key,"/"+kind)["data"])
                    data["sections"][kind]={"data":result,"updated_at":now,"error":None}
                except BoardError as exc:
                    code=str(exc)
                    # A token rejected after the identity request is not a
                    # successful partial connection. Keep cache clearly stale.
                    if code=="invalid_key":
                        raise
                    previous=prior.get("sections",{}).get(kind,{}) if code not in ("permission","invalid_key") else {}
                    data["sections"][kind]={"data":previous.get("data"),"updated_at":previous.get("updated_at"),"error":code}
            chars = data["sections"].get("characters", {})
            if chars.get("data") is not None and chars.get("error") is None:
                known = {str(c["id"]) for c in chars["data"]}
                data["links"] = {k:v for k,v in data["links"].items() if k in known}
            elif chars.get("error") in ("permission", "invalid_key"):
                data["links"] = {}
            # Keep the existing connection if the requested secure-store operation
            # fails. No silent plaintext or session-only downgrade.
            wrote=False
            if explicit:
                if remember:
                    # Marker first: a process crash or failed cache write must
                    # not make an OS credential impossible to remove in the UI.
                    self.vault_marker.touch(mode=0o600,exist_ok=True)
                    self.vault.write(identity["id"],key)
                    wrote=True
                elif possibly_saved:
                    self.vault.delete()
                    self.vault_marker.unlink(missing_ok=True)
                    with self.lock:
                        self.key=None
            try:
                with self.lock:
                    self.save(data)
                    self.cache,self.key,self.error=data,key,None
                    self.credential_error=None
                    return self.snapshot()
            except (OSError,BoardError):
                if wrote:
                    # Do not leave a newly saved credential silently enabled
                    # after a failed cache/consent-marker write.
                    try:
                        self.vault.delete()
                        self.vault_marker.unlink(missing_ok=True)
                    except CredentialError:
                        with self.lock:
                            self.credential_error="credential_remove_failed"
                        raise
                raise
        except CredentialError as exc:
            with self.lock:
                self.credential_error=str(exc)
                if not explicit:
                    self.key=None
            raise BoardError(str(exc)) from None
        except BoardError as exc:
            with self.lock:
                self.error=str(exc)
                if self.key==key and self.error in ("invalid_key","permission"):
                    self.key=None
            raise
        except OSError:
            raise BoardError("cache_unavailable") from None
        finally:
            self.operation.release()

    def link_character(self, account_id, character_id, run_id, valid_runs):
        """Explicit local association only; never edits a guide or provider."""
        if type(account_id) is not int or type(character_id) is not int:
            raise BoardError("invalid_character_link")
        if run_id is not None and (not isinstance(run_id,str) or run_id not in valid_runs):
            raise BoardError("invalid_character_link")
        if not self.operation.acquire(blocking=False):
            raise BoardError("busy")
        try:
            with self.lock:
                if self.cache.get("identity",{}).get("id") != account_id:
                    raise BoardError("invalid_character_link")
                chars = self.cache.get("sections",{}).get("characters",{}).get("data") or []
                if not any(c["id"] == character_id for c in chars):
                    raise BoardError("invalid_character_link")
                data=copy.deepcopy(self.cache)
                links=clean_links(data.get("links"))
                if run_id is None:
                    links.pop(str(character_id),None)
                else:
                    links={k:v for k,v in links.items() if v != run_id}
                    links[str(character_id)]=run_id
                data["links"]=links
                self.save(data)
                self.cache=data
                return self.snapshot()
        except OSError:
            raise BoardError("cache_unavailable") from None
        finally:
            self.operation.release()

    def context(self):
        """Small account-wide index; only explicit owned and active records."""
        with self.lock:
            data=self.cache
            sections=data.get("sections",{})
            result={}
            for kind,status,field in (("shinies","owned","owned"),("hunts","active","hunts")):
                for row in sections.get(kind,{}).get("data") or []:
                    name=base_name(row)
                    if not name or row.get("status")!=status:
                        continue
                    entry=result.setdefault(name,{"owned":0,"hunts":0})
                    entry[field]+=1
            # Count a species once per explicitly incomplete goal.
            for goal in sections.get("goals", {}).get("data") or []:
                if goal.get("is_complete") is not False:
                    continue
                names = {base_name(target) for target in goal.get("targets", [])
                         if target.get("completed") is False and target.get("manually_completed") is not True}
                for name in names - {None}:
                    entry = result.setdefault(name, {"owned": 0, "hunts": 0})
                    entry["goals"] = entry.get("goals", 0) + 1
            return {"species":result,"authorized":self.key is not None,
                    "account":data.get("identity",{}).get("name"),
                    "sections":{k:{"updated_at":sections.get(k,{}).get("updated_at"),
                                   "error":sections.get(k,{}).get("error")} for k in ("shinies","hunts","goals")},
                    "error":self.error}

    def disconnect(self):
        if not self.operation.acquire(blocking=False):
            raise BoardError("busy")
        try:
            with self.lock:
                saved=self.cache.get("remembered") is True or self.vault_marker.exists() or self.error=="cache_invalid"
            if saved:
                self.vault.delete()
                self.vault_marker.unlink(missing_ok=True)
            with self.lock:
                self.key=None
                self.path.unlink(missing_ok=True)
                self.cache,self.error={},None
                self.credential_error=None
                return self.snapshot()
        except CredentialError as exc:
            with self.lock:
                self.credential_error=str(exc)
            raise BoardError(str(exc)) from None
        except OSError:
            raise BoardError("cache_unavailable") from None
        finally:
            self.operation.release()

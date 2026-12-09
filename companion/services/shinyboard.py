"""Opt-in read-only ShinyBoard integration. No key persistence or provider writes.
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

def rows(kind, data):
    if not isinstance(data,list) or len(data)>10000:
        raise BoardError("invalid_response")
    return [clean(kind,x) for x in data]

class ShinyBoard:
    def __init__(self, root: Path):
        self.path = Path(root) / "shinyboard-cache.json"
        self.key = None
        self.lock = threading.RLock()
        self.operation = threading.Lock()
        self.cache = {}
        self.error = None
        try:
            if self.path.is_file() and self.path.stat().st_size <= LIMIT:
                old = json.loads(self.path.read_text(encoding="utf-8"))
                self.cache = {"identity":clean("identity",old["identity"]), "updated_at":str(old["updated_at"]), "sections":{}}
                for kind in ("shinies","hunts","goals","characters"):
                    section = old.get("sections",{}).get(kind)
                    if isinstance(section,dict):
                        self.cache["sections"][kind] = {"data":rows(kind,section["data"]) if section.get("data") is not None else None,
                            "updated_at":section.get("updated_at"),"error":section.get("error")}
        except (OSError,ValueError,KeyError,TypeError,BoardError):
            self.cache = {}
            self.error = "cache_invalid"

    def snapshot(self):
        with self.lock:
            return {**copy.deepcopy(self.cache),"authorized":self.key is not None,"error":self.error}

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

    def connect(self,key):
        if not isinstance(key,str) or not 8<=len(key.strip())<=1024 or any(ord(c)<33 or ord(c)>126 for c in key.strip()):
            raise BoardError("invalid_key")
        return self._refresh(key.strip())

    def refresh(self):
        return self._refresh(None)

    def _refresh(self,key):
        if not self.operation.acquire(blocking=False):
            raise BoardError("busy")
        try:
            if key is None:
                with self.lock:
                    key=self.key
                if key is None:
                    raise BoardError("key_required")
            identity=clean("identity",request_json(key,"")["data"])
            with self.lock:
                prior=copy.deepcopy(self.cache) if self.cache.get("identity",{}).get("id")==identity["id"] else {}
            now=datetime.now(timezone.utc).isoformat()
            data={"identity":identity,"updated_at":now,"sections":{}}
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
                    previous=prior.get("sections",{}).get(kind,{}) if code not in ("permission","invalid_key") else {}
                    data["sections"][kind]={"data":previous.get("data"),"updated_at":previous.get("updated_at"),"error":code}
            with self.lock:
                self.save(data)
                self.cache,self.key,self.error=data,key,None
                return self.snapshot()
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

    def disconnect(self):
        if not self.operation.acquire(blocking=False):
            raise BoardError("busy")
        try:
            with self.lock:
                self.path.unlink(missing_ok=True)
                self.cache,self.key,self.error={},None,None
                return self.snapshot()
        except OSError:
            raise BoardError("cache_unavailable") from None
        finally:
            self.operation.release()

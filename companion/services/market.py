"""Optional read-only PokeMMO Hub market references, shared by every window.

Bulk snapshots and explicit per-item graph requests share the same fixed HTTPS origin.
No credentials, personal item records or automatic history polling.
"""
from __future__ import annotations
import datetime as dt
import email.utils
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.error
import urllib.request

from .. import __version__
from ..tls import live_https_context
from .market_mapping import HubIdentityMap

BASE_URL="https://apis.fiereu.de/pokemmoprices/v1/items"
SOURCE_URL="https://pokemmohub.com/"
USER_AGENT=f"PokeMMO-Companion/{__version__} (read-only market data)"
MAX_BYTES=4*1024*1024
MAX_ROWS=10000
MAX_NUMBER=10**12
TTL=3600
COOLDOWN=300
STALE_AGE=24*3600
REQUEST_DEADLINE=12
CACHE_SCHEMA=1
# Exact verified provider identities; only usable after the normal active
# catalog identity check. These are NOT arbitrary name-to-ID lookups.
BREEDING_REFERENCES={"Everstone":5229,"Power Bracer":5289,"Power Belt":5290,
                     "Power Lens":5291,"Power Band":5292,"Power Anklet":5293,"Power Weight":5294}

# Stable calculator keys; pinned provider item.json + apiItems.json crosswalk.
# Existing reviewed raw-ID set and active catalog identity remain authoritative.
# Master Ball has no approved provider ID.
CAPTURE_REFERENCES={"poke":5004,"great":5003,"ultra":5002,"net":5006,
                    "nest":5008,"dusk":5013,"quick":5015,"timer":5010,
                    "repeat":5009,"dive":5007,"dream":5576,
                    "premier":5012,"luxury":5011,"heal":5014}
TRAINING_REFERENCES={"macho_brace":5215}

class MarketError(Exception):
    def __init__(self,code,retry_after=0):
        super().__init__(code)
        self.code=code
        self.retry_after=retry_after

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def _retry_after(value,now):
    if not value:return 0
    try:
        seconds=int(value) if str(value).isdigit() else int(email.utils.parsedate_to_datetime(value).timestamp()-now)
        # Respect ordinary provider retry delays; an absurd far-future value
        # is clamped to 30 days, not retried on every click.
        return max(0,min(seconds,30*86400))
    except (ValueError,TypeError,OverflowError,AttributeError):
        return 0

def _strict_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError("duplicate JSON field")
        out[k]=v
    return out

def _invalid_constant(value):
    raise ValueError("nonfinite JSON value")

def decode_json(raw):
    if len(raw)>MAX_BYTES:raise MarketError("oversized")
    try:
        return json.loads(raw,object_pairs_hook=_strict_pairs,parse_constant=_invalid_constant)
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise MarketError("invalid_json") from exc

def _fetch_json(url):
    """Strict TLS and fixed HTTPS origin. Bound payload, individual reads and deadline.

    A service watchdog separately enforces a visible overall deadline, suppresses
    late completion and never launches a second request while OS DNS is blocked.
    """
    deadline=time.monotonic()+REQUEST_DEADLINE
    context=live_https_context()
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=context))
    req=urllib.request.Request(url,headers={"User-Agent":USER_AGENT,"Accept":"application/json","Accept-Encoding":"identity"},method="GET")
    try:
        with opener.open(req,timeout=5) as response:
            if response.status!=200 or response.geturl()!=url:raise MarketError("unexpected_http")
            if response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise MarketError("unexpected_encoding")
            content_type=response.headers.get("Content-Type","").split(";")[0].strip().lower()
            if content_type!="application/json":raise MarketError("unexpected_content")
            length=response.headers.get("Content-Length")
            if length:
                try:size=int(length)
                except ValueError:raise MarketError("unexpected_content") from None
                if size<0 or size>MAX_BYTES:raise MarketError("oversized")
            chunks=[];size=0
            while True:
                if time.monotonic()>deadline:raise MarketError("timeout")
                # read1 is at most one buffered/raw network read rather than
                # waiting for a full arbitrary-length body.
                part=response.read1(min(65536,MAX_BYTES+1-size))
                if not part:break
                size+=len(part)
                if size>MAX_BYTES:raise MarketError("oversized")
                chunks.append(part)
            if time.monotonic()>deadline:raise MarketError("timeout")
            return decode_json(b"".join(chunks))
    except urllib.error.HTTPError as exc:
        code=exc.code
        delay=_retry_after(exc.headers.get("Retry-After") if exc.headers else None,time.time())
        exc.close()
        if code==429:raise MarketError("rate_limited",delay) from None
        if code in (401,403):raise MarketError("access_denied",max(86400,delay)) from None
        if 300<=code<400:raise MarketError("redirect_refused",max(3600,delay)) from None
        raise MarketError("http_error",delay) from None
    except (TimeoutError,):
        raise MarketError("timeout") from None
    except (OSError,urllib.error.URLError):
        raise MarketError("network_error") from None

def fetch_snapshot():
    return _fetch_json(BASE_URL)

def fetch_history(pid,metric):
    from .market_mapping import approved_ids
    if type(pid) is not int or pid not in approved_ids() or metric not in ("min","quantity"):
        raise MarketError("invalid_history")
    return _fetch_json(BASE_URL.removesuffix("/items")+f"/graph/items/{pid}/{metric}")

def _integer(value):
    return value if type(value) is int and 0<=value<=MAX_NUMBER else None

def observation_epoch(value,now):
    # Only use absolute times when an offset or Unix epoch is present.
    # Hub's actual calendar-array values are handled separately below.
    try:
        if type(value) in (int,float) and math.isfinite(value):
            stamp=float(value)
        elif isinstance(value,str) and len(value)<=64:
            parsed=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
            if parsed.tzinfo is None:return None
            stamp=parsed.timestamp()
        else:return None
        return int(stamp) if 1325376000<=stamp<=now+300 else None
    except (ValueError,TypeError,OverflowError,OSError):
        return None

def source_calendar(value,now):
    """Observed Hub array: year, month, day, hour, minute[, second[, ns]].

    The provider does not include an offset. Validate the calendar and preserve
    its fields, never attach the machine's time zone or claim UTC. A generous
    26-hour comparison bound avoids rejecting an otherwise valid local time.
    """
    if not isinstance(value,list) or len(value) not in (5,6,7) or any(type(x) is not int for x in value):
        return None
    try:
        if len(value)==7 and not 0<=value[6]<10**9:return None
        stamp=dt.datetime(*value[:6],tzinfo=dt.timezone.utc)
        if not 1325376000<=stamp.timestamp()<=now+26*3600:return None
        return list(value)
    except (ValueError,TypeError,OverflowError,OSError):
        return None

def observation_fields(value,now):
    if isinstance(value,list):
        # The UTC attachment here is solely for a conservative age bound,
        # not a conversion or timestamp asserted to the UI.
        stamp=dt.datetime(*value[:6],tzinfo=dt.timezone.utc)
        old=now-stamp.timestamp()>=STALE_AGE+26*3600
        return {"observed_at":None,"source_time":stamp.strftime("%Y-%m-%d %H:%M"+(":%S" if len(value)>=6 else "")),
                "observation_state":"stale" if old else "time_unzoned"}
    return {"observed_at":value,"source_time":None,"observation_state":"unknown" if value is None else "stale" if now-value>=STALE_AGE else "observed"}

def normalize_snapshot(data,now):
    if not isinstance(data,list) or not data or len(data)>MAX_ROWS:raise MarketError("invalid_snapshot")
    rows={}
    raw_rows={}
    for item in data:
        if not isinstance(item,dict) or type(item.get("item_id")) is not int or not 0<=item["item_id"]<=2**31-1:
            raise MarketError("invalid_snapshot")
        iid=item["item_id"]
        row={"item_id":iid,"tradable":item.get("tradable") if type(item.get("tradable")) is bool else None,
             "price":_integer(item.get("price")),"listings":_integer(item.get("listings")),
             "quantity":_integer(item.get("quantity")),"last_updated":source_calendar(item.get("last_updated"),now) if isinstance(item.get("last_updated"),list) else observation_epoch(item.get("last_updated"),now)}
        if iid in raw_rows and raw_rows[iid]!=item:raise MarketError("conflicting_ids")
        raw_rows[iid]=item
        rows[iid]=row
    if not any(row["tradable"] is not None for row in rows.values()):raise MarketError("invalid_snapshot")
    return rows

class HubMarket:
    """One demand-driven cache. Workers never touch SQLite or the game client."""
    def __init__(self,root,bus,enabled=False,fetcher=None,clock=time.time,watchdog_seconds=REQUEST_DEADLINE+1):
        self.path=Path(root)/"hub-market-cache.json"
        self.bus=bus
        self.mapping=HubIdentityMap()
        self._clock=clock
        self._fetcher=fetcher or fetch_snapshot
        self._watchdog_seconds=watchdog_seconds
        self._lock=threading.RLock()
        self._thread=None
        self._watchdog=None
        self._closed=False
        self._enabled=enabled is True
        self._generation=0
        self._pending=False
        self._rows={}
        self._checked=None
        self._success=None
        self._next_allowed=0
        self._failures=0
        self._error=None
        self._disk_error=False
        self._load()
        from .market_history import HubHistory
        self.history=HubHistory(self,Path(root)/"hub-history-cache.json")

    def _load(self):
        try:
            if not self.path.exists():return
            with self.path.open("rb") as f:raw=f.read(MAX_BYTES+1)
            data=decode_json(raw)
            if not isinstance(data,dict) or data.get("schema")!=CACHE_SCHEMA:raise ValueError("cache schema")
            now=self._clock()
            def date(key):
                v=data.get(key)
                if v is None:return None
                if type(v) not in (int,float) or not math.isfinite(v) or not 1325376000<=v<=now+300:raise ValueError(key)
                return int(v)
            rows=normalize_snapshot(data["rows"],now) if data.get("rows") else {}
            checked,success=date("checked_at"),date("success_at")
            next_allowed=data.get("next_allowed_at",0)
            if type(next_allowed) not in (int,float) or not math.isfinite(next_allowed) or not 0<=next_allowed<=now+30*86400+300:raise ValueError("cooldown")
            if rows and success is None:raise ValueError("cache observation check missing")
            errors=("rate_limited","access_denied","redirect_refused","http_error","timeout","network_error","invalid_snapshot","invalid_json","oversized","unexpected_http","unexpected_encoding","unexpected_content","conflicting_ids","unavailable")
            failures=data.get("failures",0)
            if type(failures) is not int or not 0<=failures<=8:raise ValueError("failure count")
            error=data.get("error")
            if error is not None and error not in errors:raise ValueError("error code")
            self._rows=rows
            self._checked,self._success=checked,success
            self._next_allowed=int(next_allowed)
            self._failures=failures
            self._error=error
        except (OSError,ValueError,MarketError,TypeError,KeyError,OverflowError):
            self._disk_error=True

    def _persist_locked(self):
        fd=None;name=None
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(prefix=".hub-market-",dir=self.path.parent)
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                fd=None
                json.dump({"schema":CACHE_SCHEMA,"rows":list(self._rows.values()),"checked_at":self._checked,
                           "success_at":self._success,"next_allowed_at":self._next_allowed,
                           "failures":self._failures,"error":self._error},f,separators=(",",":"),allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name,self.path)
            self._disk_error=False
        except (OSError,ValueError):
            self._disk_error=True
        finally:
            if fd is not None:os.close(fd)
            if name:
                try:os.unlink(name)
                except FileNotFoundError:pass
                except OSError:pass

    def _status_locked(self):
        now=self._clock()
        cached=bool(self._rows) and (bool(self._error) or self._success is None or now-self._success>=TTL)
        state="disabled" if not self._enabled else "checking" if self._pending else "cached" if cached else "available" if self._rows else "unavailable"
        busy=(self._thread is not None and self._thread.is_alive()) or self.history.busy()
        next_allowed=max(self._next_allowed,self.history.backoff_until)
        return {"source":"PokeMMO Hub","website":SOURCE_URL,"enabled":self._enabled,
                "state":state,"checking":self._enabled and self._pending,"cached":self._enabled and cached,
                "checked_at":self._checked if self._enabled else None,"success_at":self._success if self._enabled else None,
                "next_allowed_at":next_allowed if self._enabled else None,
                "can_refresh":self._enabled and not self._closed and not busy and not self._pending and now>=next_allowed,
                "error":self._error if self._enabled else None,"disk_error":self._disk_error if self._enabled else False,
                "provider_rows":len(self._rows) if self._enabled else 0}

    def status(self):
        with self._lock:return self._status_locked()

    def _publish_locked(self):
        if not self._closed:self.bus.publish("market.hub",{"changed":True})

    def _cancel_locked(self):
        self._generation+=1
        self._pending=False
        if self._watchdog is not None:self._watchdog.cancel();self._watchdog=None

    def configure(self,enabled):
        with self._lock:
            if self._closed:return
            enabled=enabled is True
            if enabled==self._enabled:return
            self._cancel_locked()
            self._enabled=enabled
            self.history.cancel()
            self._publish_locked()

    def refresh(self,manual=False):
        with self._lock:
            now=self._clock()
            if (self._closed or not self._enabled or self._pending or
                (self._thread is not None and self._thread.is_alive()) or self.history.busy() or now<max(self._next_allowed,self.history.backoff_until) or
                (not manual and self._rows and self._success is not None and now-self._success<TTL and not self._error)):
                return self._status_locked()
            self._generation+=1
            gen=self._generation
            self._pending=True
            self._checked=int(now)
            self._next_allowed=int(now)+COOLDOWN
            # Persist the cooldown before I/O, so a restart is not a request storm.
            self._persist_locked()
            self._thread=threading.Thread(target=self._work,args=(gen,),name="hub-market",daemon=True)
            self._watchdog=threading.Timer(self._watchdog_seconds,self._timeout,args=(gen,))
            self._watchdog.daemon=True
            self._thread.start()
            self._watchdog.start()
            self._publish_locked()
            return self._status_locked()

    def _fail_locked(self,exc):
        self._failures=min(8,self._failures+1)
        self._error=exc.code
        backoff=(300,900,1800,3600)[min(self._failures-1,3)]
        self._next_allowed=max(self._next_allowed,int(self._clock())+max(backoff,exc.retry_after))
        self._persist_locked()

    def _timeout(self,gen):
        with self._lock:
            if self._closed or not self._enabled or not self._pending or gen!=self._generation:return
            self._cancel_locked()
            self._fail_locked(MarketError("timeout"))
            self._publish_locked()

    def _work(self,gen):
        try:
            rows=normalize_snapshot(self._fetcher(),self._clock())
            error=None
        except MarketError as exc:
            rows=None;error=exc
        except Exception:
            # Unknown transport errors are not user-facing exception strings
            # or raw response payloads.
            rows=None;error=MarketError("unavailable")
        with self._lock:
            if self._closed or not self._enabled or gen!=self._generation:
                self._thread=None
                if not self._closed and self._enabled:self._publish_locked()
                return
            self._cancel_locked()
            self._thread=None
            if error is not None:self._fail_locked(error)
            else:
                self._rows=rows
                self._success=int(self._clock())
                self._error=None
                self._failures=0
                self._persist_locked()
            self._publish_locked()

    def clear_cache(self):
        with self._lock:
            if self._closed:return self._status_locked()
            self._cancel_locked()
            self.history.clear()
            self._rows={}
            self._success=None
            # Keep provider cooldown and backoff even after explicit cache clear.
            self._persist_locked()
            self._publish_locked()
            return self._status_locked()

    def stop(self):
        with self._lock:
            self._closed=True
            self._cancel_locked()
            self.history.cancel()

    def snapshot(self,catalog):
        with self._lock:
            status=self._status_locked()
            if not self._enabled:return {"status":status,"items":{},"mapping_count":0}
            rows=self._rows.copy()
        mapped=self.mapping.resolve(catalog)
        now=self._clock()
        items={}
        for local,pid in mapped.items():
            row=rows.get(pid)
            if row is None:
                items[str(local)]={"state":"not_observed"}
                continue
            tradable=row["tradable"]
            price=row["price"]
            if tradable is False:state="not_tradable"
            elif tradable is not True or price is None or price==0 or row["listings"]==0 or row["quantity"]==0:state="no_price"
            else:state="price"
            items[str(local)]={"state":state,"price":price if state=="price" else None,
                "listings":row["listings"],"quantity":row["quantity"],**observation_fields(row["last_updated"],now)}
        with self._lock:
            # A concurrent disable or clear cannot leak a late snapshot to UI.
            if not self._enabled or self._closed:return {"status":self._status_locked(),"items":{},"mapping_count":0}
            if rows!=self._rows:return {"status":self._status_locked(),"items":{},"mapping_count":len(mapped)}
        by_provider={pid:local for local,pid in mapped.items()}
        def references(reviewed):
            return {key:{"local_id":by_provider[pid],**items[str(by_provider[pid])]}
                    for key,pid in reviewed.items() if pid in by_provider}
        return {"status":status,"items":items,"materials":references(BREEDING_REFERENCES),
                "capture":references(CAPTURE_REFERENCES),"training":references(TRAINING_REFERENCES),
                "mapping_count":len(mapped),"mapping_error":self.mapping.error}

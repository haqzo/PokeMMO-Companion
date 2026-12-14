"""Shared v2 observations with backwards-compatible offline series."""
from __future__ import annotations
import json
import os
import tempfile
import threading
from .market import MarketError, MAX_BYTES, MAX_NUMBER, REQUEST_DEADLINE, decode_json
from .market_mapping import approved_ids, ID_SHA256, SOURCE_REVISION

TTL=86400
COOLDOWN=300
MAX_ENTRIES=16
MAX_POINTS=20000
MIN_TIME=1325376000

def normalize_history(data,now):
    if not isinstance(data,list) or len(data)>MAX_POINTS:
        raise MarketError("invalid_history")
    points=set()
    for row in data:
        if not isinstance(row,dict):raise MarketError("invalid_history")
        x,y=row.get("x"),row.get("y")
        if type(x) is not int or type(y) is not int or not MIN_TIME<=x<=now+300 or not 0<=y<=MAX_NUMBER:
            raise MarketError("invalid_history")
        points.add((x,y))
    return [list(p) for p in sorted(points)]

class HubHistory:
    def __init__(self,parent,path):
        self.parent,self.path=parent,path
        self.entries={}
        self.next_allowed=self.backoff_until=0
        self._thread=self._timer=None
        self._generation=0
        self.pending=self.failed=None
        self._fetcher=None
        self._load()

    def _load(self):
        try:
            if not self.path.exists():return
            with self.path.open("rb") as stream:data=decode_json(stream.read(MAX_BYTES+1))
            now=int(self.parent._clock())
            if (data.get("schema")!=1 or data.get("mapping")!=ID_SHA256
                    or data.get("source_revision")!=SOURCE_REVISION):return
            entries=data["entries"]
            if not isinstance(entries,dict) or len(entries)>MAX_ENTRIES:raise ValueError("entries")
            restored={}
            for key,entry in entries.items():
                pid=int(key)
                if str(pid)!=key or pid not in approved_ids():raise ValueError("identity")
                fetched=entry["fetched_at"]
                if type(fetched) is not int or not MIN_TIME<=fetched<=now+300:raise ValueError("date")
                out={"fetched_at":fetched}
                for metric in ("price","quantity","listings"):
                    rows=entry.get(metric, []) if metric=="listings" else entry[metric]
                    if not isinstance(rows,list) or len(rows)>MAX_POINTS:raise ValueError("series")
                    out[metric]=normalize_history([{"x":x,"y":y} for x,y in rows],now)
                restored[pid]=out
            for key in ("next_allowed","backoff_until"):
                value=data[key]
                if type(value) is not int or not 0<=value<=now+30*86400+300:raise ValueError("cooldown")
            self.entries=restored
            self.next_allowed=data["next_allowed"]
            self.backoff_until=data["backoff_until"]
        except (OSError,ValueError,TypeError,KeyError,AttributeError,MarketError):
            return

    def _persist(self):
        name=None
        try:
            def encode():
                return json.dumps({"schema":1,"mapping":ID_SHA256,"source_revision":SOURCE_REVISION,
                    "entries":self.entries,"next_allowed":self.next_allowed,"backoff_until":self.backoff_until},
                    separators=(",",":"),allow_nan=False).encode()
            payload=encode()
            while len(payload)>MAX_BYTES and self.entries:
                del self.entries[min(self.entries,key=lambda p:self.entries[p]["fetched_at"])]
                payload=encode()
            self.path.parent.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(prefix=".hub-history-",dir=self.path.parent)
            with os.fdopen(fd,"wb") as stream:
                stream.write(payload);stream.flush();os.fsync(stream.fileno())
            os.replace(name,self.path)
        except (OSError,ValueError):
            pass
        finally:
            if name:
                try:os.unlink(name)
                except OSError:pass

    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def cancel(self):
        self._generation+=1
        self.pending=None
        if self._timer is not None:self._timer.cancel();self._timer=None

    def clear(self):
        self.cancel()
        self.entries={}
        self.failed=None
        self._persist()

    def _publish(self):
        if not self.parent._closed:
            self.parent.bus.publish("market.hub.history",{"changed":True})
            self.parent._publish_locked()

    def _read(self,pid):
        p=self.parent
        now=int(p._clock())
        if not p._enabled or p._closed:return {"state":"disabled","can_load":False}
        if pid is None:return {"state":"unmapped","can_load":False}
        if p._rows.get(pid,{}).get("tradable") is False:return {"state":"not_tradable","can_load":False}
        entry=self.entries.get(pid)
        fresh=entry is not None and now-entry["fetched_at"]<TTL
        blocked=max(self.next_allowed,self.backoff_until,p._next_allowed if p._error else 0)
        state="loading" if self.pending==pid else "cached" if entry and not fresh else "ready" if entry else "unavailable" if self.failed==pid else "idle"
        return {"state":state,"can_load":not fresh and not self.busy() and not p._pending
                and not (p._thread and p._thread.is_alive()) and now>=blocked,
                "retry_at":max(blocked,entry["fetched_at"]+TTL if fresh else 0),
                "now":now,"fetched_at":entry["fetched_at"] if entry else None,
                "listings":entry.get("listings",[]) if entry else [],
                "price":entry["price"] if entry else [],"quantity":entry["quantity"] if entry else []}

    def read(self,catalog,local_id):
        pid=self.parent.mapping.resolve(catalog).get(local_id)
        with self.parent._lock:return self._read(pid)

    def request(self,catalog,local_id,visible=()):
        p=self.parent
        mapping=p.mapping.resolve(catalog)
        pid=mapping.get(local_id)
        with p._lock:
            status=self._read(pid)
            if not status["can_load"]:return status
            batch=[pid]
            for local in visible:
                other=mapping.get(local)
                if other not in batch and len(batch)<4 and self._read(other)["can_load"]:
                    batch.append(other)
            self._generation+=1
            gen=self._generation
            self.pending=pid
            self.next_allowed=int(p._clock())+COOLDOWN
            self._persist()
            self._thread=threading.Thread(target=self._work,args=(pid,gen,batch),name="hub-history",daemon=True)
            self._timer=threading.Timer(2*(REQUEST_DEADLINE+1),self._timeout,args=(pid,gen))
            self._timer.daemon=True
            self._thread.start();self._timer.start()
            self._publish()
            return self._read(pid)

    def _failure(self,pid,error):
        self.failed=pid
        self.backoff_until=max(self.backoff_until,int(self.parent._clock())+max(COOLDOWN,error.retry_after))
        self._persist()

    def _timeout(self,pid,gen):
        with self.parent._lock:
            if gen!=self._generation or self.pending!=pid:return
            self.cancel()
            self._failure(pid,MarketError("timeout"))
            self._publish()

    def _work(self,pid,gen,batch):
        from .market import _fetch_json
        from .market_v2_transport import fetch_history_v2
        p=self.parent
        try:
            if self._fetcher is None:
                series=fetch_history_v2(_fetch_json,batch,"all",approved_ids(),p._clock())
                if pid not in series:
                    raise MarketError("invalid_history")
            else:
                # Legacy injected per-metric fixture transport.
                price=normalize_history(self._fetcher(pid,"min"),p._clock())
                with p._lock:
                    if gen!=self._generation or not p._enabled or p._closed:
                        self._thread=None;self._publish();return
                quantity=normalize_history(self._fetcher(pid,"quantity"),p._clock())
                series={pid:{"price":price,"quantity":quantity}}
            error=None
        except MarketError as exc:
            error=exc
        except Exception:
            error=MarketError("unavailable")
        with p._lock:
            self._thread=None
            if gen!=self._generation or not p._enabled or p._closed:
                self._publish();return
            self.cancel()
            if error:self._failure(pid,error)
            else:
                self.failed=None
                # Insert selection last so ties evict neighbouring rows first.
                for key in sorted(series, key=lambda k:k==pid):
                    self.entries.pop(key,None)
                    self.entries[key]={"fetched_at":int(p._clock()), **series[key]}
                while len(self.entries)>MAX_ENTRIES:
                    del self.entries[min(self.entries,key=lambda key:self.entries[key]["fetched_at"])]
                self._persist()
            self._publish()

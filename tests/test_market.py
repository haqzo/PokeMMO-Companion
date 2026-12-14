"""Provider-free regression of Hub market identity, cache and transport."""
import copy
import threading
import time
import json
import urllib.request
from pathlib import Path

import pytest
from companion import __version__
from companion.events import EventBus
from companion.services.dex import load_bundled_items
from companion.services import market as m
from companion.services.market_mapping import HubIdentityMap,approved_ids

NOW=1797012000
def row(i=5154,**changes):
    return {"item_id":i,"tradable":True,"price":1250,"listings":12,"quantity":50,"last_updated":NOW-300,**changes}

def wait(s):
    end=time.monotonic()+3
    while s.status()["checking"] or s._thread is not None:
        assert time.monotonic()<end,s.status()
        time.sleep(.01)

def test_mapping_exact_reference_and_collisions():
    catalog=load_bundled_items();mapping=HubIdentityMap()
    resolved=mapping.resolve(catalog)
    assert len(approved_ids())==1789 and len(resolved)==1789 and mapping.error is None
    assert resolved[1138]==5154 and resolved[5004]==5004 and resolved[5229]==5229
    assert resolved[5294]==5294
    for local in (1132,5001,1588,1589,2319,4720):assert local not in resolved
    assert resolved[1020]==1020 and resolved[1122]==1122
    new=copy.deepcopy(catalog)
    group=next(g for g in new["groups"] if g["id"]==1138)
    group["id"]=6154
    assert mapping.resolve(new)[6154]==5154
    assert 1138 not in mapping.resolve(new)
    changed=copy.deepcopy(new);g=next(g for g in changed["groups"] if g["id"]==6154)
    g["name"]="Different Berry"
    assert 6154 not in mapping.resolve(changed)
    changed=copy.deepcopy(new);g=next(g for g in changed["groups"] if g["id"]==6154)
    g["records"].append({"id":999999})
    assert 6154 not in mapping.resolve(changed)

@pytest.mark.parametrize("data",[[],{},[{"item_id":True}],[-1],[{"item_id":-1}], [row(),row(price=2)]])
def test_reject_invalid_snapshots(data):
    with pytest.raises(m.MarketError):m.normalize_snapshot(data,NOW)

def test_normalization_unknown_is_not_zero():
    rows=m.normalize_snapshot([row(price=True,quantity=0,last_updated=[2026,345]),row(1,price=-1,tradable=False,listings="1"),row(2,last_updated=NOW+99999)],NOW)
    assert rows[5154]["price"] is None and rows[5154]["quantity"]==0 and rows[5154]["last_updated"] is None
    assert rows[1]["price"] is None and rows[1]["listings"] is None
    assert rows[2]["last_updated"] is None
    assert len(m.normalize_snapshot([row(),row()],NOW))==1
    with pytest.raises(m.MarketError):m.decode_json(b'{"price":NaN}')
    with pytest.raises(m.MarketError):m.decode_json(b'{"price":1,"price":2}')

def test_shared_cache_cooldown_failure_restart(tmp_path):
    now=[NOW];calls=[];fail=[False]
    def fetch():
        calls.append(1)
        if fail[0]:raise m.MarketError("rate_limited",7200)
        return [row(),row(5004,price=0),row(5229,tradable=False)]
    s=m.HubMarket(tmp_path,EventBus(),fetcher=fetch,clock=lambda:now[0])
    assert not s.refresh(True)["enabled"] and not calls
    s.configure(True)
    s.refresh()
    s.refresh(True)
    wait(s)
    assert len(calls)==1
    catalog=load_bundled_items()
    snap=s.snapshot(catalog)
    assert snap["items"]["1138"]["price"]==1250
    assert snap["items"]["5004"]["state"]=="no_price"
    assert snap["items"]["5229"]["state"]=="not_tradable"
    assert "1132" not in snap["items"]
    assert s.status()["success_at"]==NOW and snap["items"]["1138"]["observed_at"]==NOW-300
    s.stop()
    s=m.HubMarket(tmp_path,EventBus(),enabled=True,fetcher=fetch,clock=lambda:now[0])
    assert s.snapshot(catalog)["items"]["1138"]["price"]==1250
    now[0]+=301;s.refresh();assert len(calls)==1
    now[0]+=3600;fail[0]=True
    s.refresh();wait(s)
    assert len(calls)==2 and s.status()["state"]=="cached"
    assert s.status()["error"]=="rate_limited"
    assert s.snapshot(catalog)["items"]["1138"]["observed_at"]==NOW-300
    s.refresh(True);assert len(calls)==2
    s.clear_cache()
    assert s.status()["provider_rows"]==0 and not s.status()["can_refresh"]
    s.stop()

def test_disable_during_fetch_and_watchdog(tmp_path):
    started=threading.Event();release=threading.Event();calls=[]
    def fetch():
        calls.append(1);started.set();release.wait(2);return [row()]
    bus=EventBus()
    s=m.HubMarket(tmp_path,bus,True,fetcher=fetch,clock=lambda:NOW,watchdog_seconds=.05)
    s.refresh();assert started.wait(1)
    s.refresh(True)
    end=time.monotonic()+1
    while s.status()["checking"]:
        assert time.monotonic()<end;time.sleep(.01)
    assert s.status()["error"]=="timeout" and not s.status()["can_refresh"]
    s.configure(False);release.set();wait(s)
    assert s.snapshot(load_bundled_items())["items"]=={} and len(calls)==1
    s.stop()

def test_corrupt_cache_is_safe(tmp_path):
    (tmp_path/"hub-market-cache.json").write_text('{"schema":1,"rows":[{}]}')
    s=m.HubMarket(tmp_path,EventBus(),True,fetcher=lambda: [row()],clock=lambda:NOW)
    assert s.status()["disk_error"] and s.status()["provider_rows"]==0
    s.refresh();wait(s)
    assert not s.status()["disk_error"]
    s.stop()

def test_transport_uses_fixed_https_origin_and_version(monkeypatch):
    seen={}
    class Response:
        status=200
        headers={"Content-Type":"application/json"}
        def geturl(self):return m.BASE_URL
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read1(self,n):
            if seen.get("read"):return b""
            seen["read"]=True;return json.dumps([{"itemId":5154,"tradable":True}]).encode()
    class Opener:
        def open(self,req,timeout):
            seen["request"]=req;seen["timeout"]=timeout;return Response()
    def build(*handlers):
        assert any(isinstance(h,m.NoRedirect) for h in handlers)
        assert any(isinstance(h,urllib.request.HTTPSHandler) for h in handlers)
        return Opener()
    monkeypatch.setattr(m.urllib.request,"build_opener",build)
    monkeypatch.setattr(m,"live_https_context",lambda:None)
    assert m.fetch_snapshot()[0]["item_id"]==5154
    req=seen["request"]
    assert req.full_url==m.BASE_URL and req.get_method()=="GET"
    assert req.get_header("User-agent")==f"PokeMMO-Companion/{__version__} (read-only market data)"
    assert not req.has_header("Authorization") and not req.has_header("Cookie")
    assert m.NoRedirect().redirect_request(None,None,None,None,None) is None


def test_provider_calendar_dates_preserved_without_invented_timezone(tmp_path):
    # Actual live response was [year,month,day,hour,minute] or seven
    # integers (including nanoseconds); timezone is not in the contract.
    old=[2022,10,16,0,0]
    recent=[2026,12,11,12,0,25,693659000]
    rows=m.normalize_snapshot([row(last_updated=old),row(5229,last_updated=recent)],NOW)
    assert rows[5154]["last_updated"]==old
    assert rows[5229]["last_updated"]==recent
    assert m.observation_fields(old,NOW)=={"observed_at":None,"source_time":"2022-10-16 00:00","observation_state":"stale"}
    for bad in ([2026,2,30,0,0],[2026,12,11,25,0],[2026,12,11,0,0,0,10**9],[True,1,1,0,0],[2099,1,1,0,0]):
        assert m.source_calendar(bad,NOW) is None
    s=m.HubMarket(tmp_path,EventBus(),True,fetcher=lambda: [row(last_updated=old),row(5229,last_updated=recent)],clock=lambda:NOW)
    s.refresh();wait(s)
    snap=s.snapshot(load_bundled_items())
    assert snap["items"]["1138"]["source_time"]=="2022-10-16 00:00"
    assert snap["materials"]["Everstone"]["price"]==1250
    assert snap["materials"]["Everstone"]["observed_at"] is None
    assert "Power Bracer" in snap["materials"] and snap["materials"]["Power Bracer"]["state"]=="not_observed"
    s.stop()
    restarted=m.HubMarket(tmp_path,EventBus(),True,clock=lambda:NOW)
    assert restarted.snapshot(load_bundled_items())["items"]["1138"]["observation_state"]=="stale"
    assert restarted.snapshot(load_bundled_items())["materials"]["Everstone"]["source_time"]=="2026-12-11 12:00:25"
    restarted.stop()


def test_gameplay_reference_keys_follow_reviewed_active_identities(tmp_path):
    catalog=load_bundled_items()
    mapping=HubIdentityMap()
    resolved=mapping.resolve(catalog)
    reverse={pid:local for local,pid in resolved.items()}
    names={g["id"]:g["name"] for g in catalog["groups"]}
    expected={"poke":"Poké Ball","great":"Great Ball","ultra":"Ultra Ball","net":"Net Ball",
              "nest":"Nest Ball","dusk":"Dusk Ball","quick":"Quick Ball","timer":"Timer Ball",
              "repeat":"Repeat Ball","dive":"Dive Ball","dream":"Dream Ball",
              "premier":"Premier Ball","luxury":"Luxury Ball","heal":"Heal Ball"}
    assert set(m.CAPTURE_REFERENCES)==set(expected)
    assert all(names[reverse[pid]].casefold()==expected[key].casefold() for key,pid in m.CAPTURE_REFERENCES.items())
    assert names[reverse[m.TRAINING_REFERENCES["macho_brace"]]].casefold()=="macho brace"
    calls=[]
    def fetch():
        calls.append(1)
        return [row(5004,price=200),row(5002,price=1200),row(5215,price=3000)]
    service=m.HubMarket(tmp_path,EventBus(),enabled=True,fetcher=fetch,clock=lambda:NOW)
    try:
        assert not calls
        initial=service.snapshot(catalog)
        assert initial["capture"]["poke"]["state"]=="not_observed"
        assert "master" not in initial["capture"]
        service.refresh();wait(service)
        snap=service.snapshot(catalog)
        assert snap["capture"]["poke"]["price"]==200
        assert snap["capture"]["great"]["state"]=="not_observed"
        assert snap["capture"]["ultra"]["price"]==1200
        assert snap["training"]["macho_brace"]["price"]==3000
        assert len(calls)==1
        changed=copy.deepcopy(catalog)
        g=next(g for g in changed["groups"] if g["id"]==reverse[5004])
        g["id"]=999999
        assert service.snapshot(changed)["capture"]["poke"]["local_id"]==999999
        changed=copy.deepcopy(changed)
        next(g for g in changed["groups"] if g["id"]==999999)["name"]="Unreviewed replacement"
        assert "poke" not in service.snapshot(changed)["capture"]
        service.configure(False)
        assert not service.snapshot(catalog).get("capture") and not service.snapshot(catalog).get("training")
        assert len(calls)==1
    finally:
        service.stop()


def test_held_item_links_require_unique_raw_and_local_relationship():
    from companion.services.items import ItemService
    service=object.__new__(ItemService)
    service._lock=threading.Lock()
    first={"id":10,"name":"Example Berry","category":"berries","records":[{"id":10},{"id":11}],"held_by":[25]}
    second={"id":20,"name":"Example Berry","category":"berries","records":[{"id":20}],"held_by":[25]}
    service.catalog={"groups":[first,second]}
    assert service.held_item_references(25,[11],["Example Berry"])==[{"id":10,"name":"Example Berry"}]
    assert service.held_item_references(25,[11,20],["Example Berry"])==[]
    assert service.held_item_references(26,[11],["Example Berry"])==[]
    assert service.held_item_references(25,[11],["Different Berry"])==[]
    second["records"].append({"id":11})
    assert service.held_item_references(25,[11],["Example Berry"])==[]
    second["records"].pop()
    first["category"]="placeholder"
    assert service.held_item_references(25,[11],["Example Berry"])==[]


def test_history_preserves_conflicts_and_rejects_bad_rows():
    from companion.services.market_history import normalize_history
    rows=[{"x":NOW-2,"y":5},{"x":NOW-3,"y":0},{"x":NOW-2,"y":4},{"x":NOW-2,"y":5}]
    assert normalize_history(rows,NOW)==[[NOW-3,0],[NOW-2,4],[NOW-2,5]]
    assert normalize_history([],NOW)==[]
    for bad in ({}, [{"x":NOW*1000,"y":1}], [{"x":NOW,"y":True}], [{"x":NOW,"y":-1}], [{"x":NOW,"y":"3"}]):
        with pytest.raises(m.MarketError):normalize_history(bad,NOW)


def test_history_explicit_shared_bounded_persistent_cache(tmp_path):
    now=[NOW];calls=[]
    catalog=load_bundled_items()
    def fetch(pid,metric):
        calls.append((pid,metric))
        return [{"x":NOW-86400,"y":100},{"x":NOW-60,"y":200},{"x":NOW-60,"y":250}]
    service=m.HubMarket(tmp_path,EventBus(),False,clock=lambda:now[0])
    h=service.history
    h._fetcher=fetch
    assert h.request(catalog,1138)["state"]=="disabled"
    service.configure(True)
    assert h.read(catalog,1138)["state"]=="idle" and not calls
    assert h.request(catalog,1132)["state"]=="unmapped"
    h.request(catalog,1138);h.request(catalog,1138)
    end=time.monotonic()+3
    while h.busy():
        assert time.monotonic()<end;time.sleep(.01)
    assert calls==[(5154,"min"),(5154,"quantity")]
    result=h.read(catalog,1138)
    assert result["state"]=="ready" and result["price"][-2:]==[[NOW-60,200],[NOW-60,250]]
    assert not h.request(catalog,1138)["can_load"]
    assert not h.request(catalog,5004)["can_load"]
    service.stop()
    service=m.HubMarket(tmp_path,EventBus(),True,clock=lambda:now[0])
    h=service.history
    assert h.read(catalog,1138)["price"]==result["price"]
    now[0]+=86401
    assert h.read(catalog,1138)["state"]=="cached"
    def fail(*args):raise m.MarketError("rate_limited",7200)
    h._fetcher=fail;h.request(catalog,1138)
    end=time.monotonic()+3
    while h.busy():
        assert time.monotonic()<end;time.sleep(.01)
    assert h.read(catalog,1138)["price"]==result["price"]
    assert not service.status()["can_refresh"]
    service.configure(False)
    assert h.read(catalog,1138)=={"state":"disabled","can_load":False}
    service.clear_cache()
    service.configure(True)
    assert not h.read(catalog,1138)["price"] and not h.read(catalog,1138)["can_load"]
    service.stop()


def test_history_disable_suppresses_second_request(tmp_path):
    entered=threading.Event();release=threading.Event();calls=[]
    service=m.HubMarket(tmp_path,EventBus(),True,clock=lambda:NOW)
    def fetch(pid,metric):
        calls.append(metric);entered.set();release.wait(2)
        return [{"x":NOW-60,"y":1}]
    h=service.history;h._fetcher=fetch
    catalog=load_bundled_items()
    h.request(catalog,1138)
    assert entered.wait(1)
    service.configure(False);release.set()
    end=time.monotonic()+3
    while h.busy():
        assert time.monotonic()<end;time.sleep(.01)
    service.configure(True)
    assert calls==["min"] and not h.read(catalog,1138)["price"]
    service.stop()


def test_evolution_item_links_require_unique_raw_name_and_exact_edge():
    from companion.services.items import ItemService
    service = object.__new__(ItemService)
    service._lock = threading.Lock()
    first = {"id": 10, "name": "Example Stone", "category": "evolution",
             "records": [{"id": 10}, {"id": 11}],
             "evolution_uses": [{"from": 25, "to": 26, "method": "ITEM"}]}
    second = {"id": 20, "name": "Other Stone", "category": "evolution",
              "records": [{"id": 20}], "evolution_uses": []}
    service.catalog = {"groups": [first, second]}
    chain = [{"id": 25, "depth": 0, "via": None},
             {"id": 26, "depth": 1, "via": {"method": "ITEM", "value": 11, "item": "Example Stone"}},
             {"id": 27, "depth": 1, "via": {"method": "ITEM", "value": 11, "item": "Example Stone"}}]
    assert service.evolution_item_references(chain) == {1: 10}
    via = chain[1]["via"]
    for field, invalid in (("method", "LEVEL"), ("value", True), ("value", 999), ("item", "Other Stone")):
        old = via[field]
        via[field] = invalid
        assert service.evolution_item_references(chain) == {}
        via[field] = old
    second["records"].append({"id": 11})
    assert service.evolution_item_references(chain) == {}
    second["records"].pop()
    second["records"].append({"id": 10})
    assert service.evolution_item_references(chain) == {}
    second["records"].pop()
    first["category"] = "placeholder"
    assert service.evolution_item_references(chain) == {}
    assert service.evolution_item_references([{"depth": 2}]) == {}


def test_v2_visible_batch_uses_one_request_and_keeps_listings(tmp_path, monkeypatch):
    catalog=load_bundled_items()
    calls=[]
    def fetch(url):
        calls.append(url)
        return [{"itemId":4683,"points":[{"at":"2023-11-03T00:00:00Z","minPrice":70000,
                 "avgPrice":162106,"maxPrice":700000,"listings":85,"quantity":85}]},
                {"itemId":4723}]
    monkeypatch.setattr(m,"_fetch_json",fetch)
    market=m.HubMarket(tmp_path,EventBus(),True,clock=lambda:NOW)
    history=market.history
    history.request(catalog,4683,[4683,4723,4723,1138])
    end=time.monotonic()+3
    while history.busy():
        assert time.monotonic()<end
        time.sleep(.01)
    assert len(calls)==1 and "itemIds=4683%2C4723%2C5154&range=all" in calls[0]
    assert history.read(catalog,4723)["price"]==[]
    assert history.read(catalog,1138)["state"]=="idle"
    market.stop()
    market=m.HubMarket(tmp_path,EventBus(),True,clock=lambda:NOW)
    assert market.history.read(catalog,4683)["listings"]==[[1698969600,85]]
    assert not market.history.request(catalog,4723)["can_load"] and len(calls)==1
    market.stop()


def test_v2_http_problem_and_retry_after(monkeypatch):
    from urllib.error import HTTPError
    from io import BytesIO
    def fail(*args, **kwargs):
        raise HTTPError(m.BASE_URL,429,"Busy",{"Retry-After":"900","Content-Type":"application/problem+json"},
                        BytesIO(b'{"detail":"sensitive diagnostic"}'))
    monkeypatch.setattr(m.urllib.request,"build_opener",lambda *a: type("Opener",(),{"open":fail})())
    monkeypatch.setattr(m,"live_https_context",lambda:None)
    with pytest.raises(m.MarketError) as exc:
        m.fetch_snapshot()
    assert exc.value.code=="rate_limited" and exc.value.retry_after==900
    assert "sensitive" not in str(exc.value)

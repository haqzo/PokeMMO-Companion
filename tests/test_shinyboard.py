import json
import pytest
from companion.services import shinyboard as sb

def provider(key,suffix):
    assert key=="test-key-not-real"
    if suffix=="":
        return {"data":{"id":8,"name":"QA Trainer","shinies":2,"ignored_secret":key}}
    if suffix.startswith("/shinies?"):
        page=1 if "page=1&" in suffix else 2
        return {"data":[{"id":page,"pokemon":"Pikachu","pokemon_id":25,"status":"owned","variant":None,"character_id":5,"date_caught":"2026-11-18","location":"Power Plant","encounter_method":"single","encounter_count":1200+page,"secret_shiny":page==2}],"pagination":{"page":page,"last_page":2,"total":2}}
    if suffix=="/hunts":
        return {"data":[{"id":3,"pokemon":"Eevee","encounters":42,"status":"active"}]}
    if suffix=="/goals":
        return {"data":[{"id":4,"name":"QA goal","completed":1,"total":2,"percent":50,"is_complete":False,"targets":[]}]}
    if suffix=="/shiny-options":
        return {"data":{"characters":[{"id":5,"name":"QA Trainer","is_alt":False}]}}
    raise AssertionError(suffix)

def test_read_cache_disconnect(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    service=sb.ShinyBoard(tmp_path)
    assert not service.snapshot()["authorized"]
    data=service.connect("test-key-not-real")
    assert data["authorized"]
    assert len(data["sections"]["shinies"]["data"])==2
    assert "test-key-not-real" not in service.path.read_text()
    assert "test-key-not-real" not in json.dumps(data)
    reopened=sb.ShinyBoard(tmp_path)
    assert reopened.snapshot()["identity"]["name"]=="QA Trainer"
    assert not reopened.snapshot()["authorized"]
    with pytest.raises(sb.BoardError,match="key_required"):
        reopened.refresh()
    assert not reopened.disconnect().get("identity")
    assert not service.path.exists()

def test_partial_permissions_offline(tmp_path,monkeypatch):
    service=sb.ShinyBoard(tmp_path)
    monkeypatch.setattr(sb,"request_json",provider)
    service.connect("test-key-not-real")
    def partial(key,suffix):
        if suffix=="/hunts":raise sb.BoardError("permission")
        if suffix=="/goals":raise sb.BoardError("offline")
        return provider(key,suffix)
    monkeypatch.setattr(sb,"request_json",partial)
    data=service.refresh()
    assert data["sections"]["hunts"]["data"] is None
    assert data["sections"]["goals"]["data"][0]["completed"]==1
    assert data["sections"]["goals"]["error"]=="offline"
    assert sb.ShinyBoard(tmp_path).snapshot()["sections"]["hunts"]["data"] is None

def test_loopback_token_and_settings(client,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    assert client.call("GET","/api/shinyboard",token=False)[0] in (401,403)
    code,state=client.call("POST","/api/shinyboard/connect",{"key":"test-key-not-real"})
    assert code==200 and state["identity"]["id"]==8
    assert "test-key-not-real" not in json.dumps(client.call("GET","/api/settings"))
    assert client.call("POST","/api/shinyboard/disconnect")[0]==200


def test_context_excludes_sold_and_forms(tmp_path,monkeypatch):
    def fixture(key,suffix):
        data=provider(key,suffix)
        if suffix.startswith("/shinies?") and "page=2&" in suffix:
            data["data"][0]["status"]="sold"
        if suffix=="/hunts":
            data["data"].append({"id":33,"pokemon":"Eevee","status":"active","variant":"unknown-form"})
        return data
    monkeypatch.setattr(sb,"request_json",fixture)
    service=sb.ShinyBoard(tmp_path)
    service.connect("test-key-not-real")
    assert service.context()["species"]=={"pikachu":{"owned":1,"hunts":0},"eevee":{"owned":0,"hunts":1}}

def test_explicit_character_link_and_account_switch(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    service=sb.ShinyBoard(tmp_path)
    service.connect("test-key-not-real")
    with pytest.raises(sb.BoardError,match="invalid_character_link"):
        service.link_character(9,5,"run1",{"run1"})
    with pytest.raises(sb.BoardError,match="invalid_character_link"):
        service.link_character(8,5,"other",{"run1"})
    assert service.link_character(8,5,"run1",{"run1"})["links"]=={"5":"run1"}
    assert sb.ShinyBoard(tmp_path).snapshot()["links"]=={"5":"run1"}
    assert service.refresh()["links"]=={"5":"run1"}
    assert service.link_character(8,5,None,{"run1"})["links"]=={}
    service.link_character(8,5,"run1",{"run1"})
    def other(key,suffix):
        data=provider(key,suffix)
        if suffix=="":data["data"]["id"]=99
        return data
    monkeypatch.setattr(sb,"request_json",other)
    assert service.refresh()["links"]=={}

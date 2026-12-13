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
        if suffix.startswith("/shinies?"):
            data["data"][0]["variant"]="male"
            if "page=2&" in suffix:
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


class MemoryVault:
    """Test double; not an OS store and never used by the application."""
    def __init__(self):
        self.value=None
        self.fail=None
        self.calls=[]
    def read(self):
        self.calls.append("read")
        if self.fail=="read":raise sb.CredentialError("credential_unavailable")
        return self.value
    def write(self,account,key):
        self.calls.append("write")
        if self.fail=="write":raise sb.CredentialError("credential_save_failed")
        self.value=(account,key)
    def delete(self):
        self.calls.append("delete")
        if self.fail=="delete":raise sb.CredentialError("credential_remove_failed")
        self.value=None

def test_remember_restore_and_disconnect(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    assert not service.restore()["remembered"] and not vault.calls
    data=service.connect("test-key-not-real",True)
    assert data["remembered"] and data["authorized"]
    assert vault.value==(8,"test-key-not-real")
    assert "test-key-not-real" not in service.path.read_text()
    assert "test-key-not-real" not in json.dumps(data)
    reopened=sb.ShinyBoard(tmp_path,vault=vault)
    assert reopened.snapshot()["remembered"] and not reopened.snapshot()["authorized"]
    assert reopened.restore()["authorized"]
    assert reopened.disconnect()["remembered"] is False
    assert vault.value is None and not service.path.exists()
    assert not sb.ShinyBoard(tmp_path,vault=vault).restore()["authorized"]

def test_vault_failure_and_session_choice(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    vault.fail="write"
    with pytest.raises(sb.BoardError,match="credential_save_failed"):
        service.connect("test-key-not-real",True)
    assert not service.snapshot()["authorized"] and not service.path.exists()
    data=service.connect("test-key-not-real",False)
    assert data["authorized"] and not data["remembered"]
    assert vault.value is None
    vault.fail=None
    service.connect("test-key-not-real",True)
    vault.fail="delete"
    with pytest.raises(sb.BoardError,match="credential_remove_failed"):
        service.disconnect()
    assert service.snapshot()["remembered"] and service.path.exists()
    assert vault.value is not None
    vault.fail=None
    assert service.connect("test-key-not-real",False)["remembered"] is False
    assert vault.value is None

def test_saved_offline_locked_and_account_mismatch(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    sb.ShinyBoard(tmp_path,vault=vault).connect("test-key-not-real",True)
    service=sb.ShinyBoard(tmp_path,vault=vault)
    def offline(*args):raise sb.BoardError("offline")
    monkeypatch.setattr(sb,"request_json",offline)
    with pytest.raises(sb.BoardError,match="offline"):
        service.restore()
    assert service.snapshot()["identity"]["name"]=="QA Trainer"
    assert service.snapshot()["remembered"] and not service.snapshot()["authorized"]
    vault.fail="read"
    with pytest.raises(sb.BoardError,match="credential_unavailable"):
        service.refresh()
    assert service.snapshot()["credential_error"]=="credential_unavailable"
    vault.fail=None
    vault.value=(99,"test-key-not-real")
    with pytest.raises(sb.BoardError,match="credential_mismatch"):
        service.refresh()
    assert not service.snapshot()["authorized"]
    assert service.snapshot()["identity"]["id"]==8
    vault.value=(8,"test-key-not-real")
    monkeypatch.setattr(sb,"request_json",provider)
    assert service.refresh()["authorized"]

def test_vault_namespace_isolates_profiles(tmp_path):
    a=sb.CredentialStore(tmp_path/"one")
    b=sb.CredentialStore(tmp_path/"two")
    assert a.service!=b.service
    assert a.service==sb.CredentialStore(tmp_path/"one"/".."/"one").service
    assert str(tmp_path) not in a.service


def test_revoked_during_collection_is_not_connected(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    service.connect("test-key-not-real",True)
    def revoked(key,suffix):
        if suffix.startswith("/shinies?"):
            raise sb.BoardError("invalid_key")
        return provider(key,suffix)
    monkeypatch.setattr(sb,"request_json",revoked)
    with pytest.raises(sb.BoardError,match="invalid_key"):
        service.refresh()
    assert not service.snapshot()["authorized"]
    assert service.snapshot()["error"]=="invalid_key"
    assert service.snapshot()["remembered"]
    assert service.context()["error"]=="invalid_key"
    service.disconnect()
    assert vault.value is None

def test_missing_cache_can_clear_wallet_without_restoring(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    service.connect("test-key-not-real",True)
    assert service.vault_marker.is_file()
    service.path.unlink()
    reopened=sb.ShinyBoard(tmp_path,vault=vault)
    before=list(vault.calls)
    assert reopened.restore()["wallet_cleanup"]
    assert not reopened.snapshot()["authorized"]
    assert vault.calls==before
    reopened.disconnect()
    assert vault.value is None and not reopened.vault_marker.exists()

def test_failed_wallet_write_has_explicit_cleanup(tmp_path,monkeypatch):
    monkeypatch.setattr(sb,"request_json",provider)
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    vault.fail="write"
    with pytest.raises(sb.BoardError,match="credential_save_failed"):
        service.connect("test-key-not-real",True)
    assert service.snapshot()["wallet_cleanup"]
    assert not service.snapshot()["authorized"]
    vault.fail=None
    service.disconnect()
    assert not service.vault_marker.exists()

def test_corrupt_cache_is_safe_and_can_disconnect(tmp_path,monkeypatch):
    vault=MemoryVault()
    service=sb.ShinyBoard(tmp_path,vault=vault)
    service.path.write_text("[]")
    reopened=sb.ShinyBoard(tmp_path,vault=vault)
    assert reopened.snapshot()["error"]=="cache_invalid"
    assert not reopened.restore()["authorized"]
    assert not vault.calls
    reopened.disconnect()
    assert not reopened.path.exists()

def test_normal_backup_has_no_wallet_key_or_connected_records(tmp_path,monkeypatch):
    from companion.app import AppContext
    from companion.services.backup import export_all
    monkeypatch.setattr(sb,"request_json",provider)
    ctx=AppContext(str(tmp_path/"data"))
    try:
        ctx.shinyboard.vault=MemoryVault()
        ctx.shinyboard.connect("test-key-not-real",True)
        payload=json.dumps(export_all(ctx.storage))
        assert "test-key-not-real" not in payload
        assert "QA Trainer" not in payload
        assert "shinyboard-vault" not in payload
    finally:
        ctx.shutdown()


def test_goal_context_only_counts_explicit_remaining_base_targets(tmp_path, monkeypatch):
    def fixture(key, suffix):
        if suffix == "/goals":
            return {"data": [
                {"id": 4, "name": "Incomplete", "is_complete": False, "targets": [
                    {"pokemon": "Eevee", "completed": False},
                    {"pokemon": "Eevee", "completed": False},
                    {"pokemon": "Pikachu", "completed": False, "manually_completed": True},
                    {"pokemon": "Unown", "completed": False, "variant": "A"},
                    {"pokemon": "Charmander", "completed": None},
                    {"pokemon": "Squirtle", "completed": True}]},
                {"id": 5, "name": "Complete", "is_complete": True, "targets": [{"pokemon": "Bulbasaur", "completed": False}]},
                {"id": 6, "name": "Unknown", "targets": [{"pokemon": "Caterpie", "completed": False}]}]}
        return provider(key, suffix)
    monkeypatch.setattr(sb, "request_json", fixture)
    service = sb.ShinyBoard(tmp_path)
    service.connect("test-key-not-real")
    context = service.context()
    assert context["species"] == {"pikachu": {"owned": 2, "hunts": 0}, "eevee": {"owned": 0, "hunts": 1, "goals": 1}}
    assert context["sections"]["goals"]["updated_at"]
    def offline(key, suffix):
        if suffix == "/goals":
            raise sb.BoardError("offline")
        return fixture(key, suffix)
    monkeypatch.setattr(sb, "request_json", offline)
    service.refresh()
    assert service.context()["species"]["eevee"]["goals"] == 1
    assert service.context()["sections"]["goals"]["error"] == "offline"

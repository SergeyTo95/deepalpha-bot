import asyncio
from unittest.mock import MagicMock
from aiohttp import web, ClientSession
from aiohttp.test_utils import TestServer
import pytest
from services import velia_owner_console as owner, velia_owner_model_policy as policy, velia_flash_tiers as tiers

TOKEN = "va_fixture_owner"
def headers(token=TOKEN):
    return {"Authorization":"Bearer "+token}


def test_owner_console_identity_authorizes_only_owner_and_mutations(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(owner,"authenticate_access_token",lambda token:{"user_id":7 if token==TOKEN else 8} if token in {TOKEN,"va_other"} else None)
    monkeypatch.setattr(owner,"overview",lambda:"owner-private-overview")
    monkeypatch.setattr(owner.charts,"render",lambda days:"owner-private-chart")
    change=MagicMock()
    monkeypatch.setattr(owner,"update_policy",change)
    async def scenario():
        app=web.Application()
        owner.setup_owner_console(app)
        async with TestServer(app) as server, ClientSession() as client:
            url=server.make_url("/admin/owner")
            for h in ({}, headers("va_other"), headers("va_invalid"), {"X-Owner":"7"}):
                async with client.get(url,headers=h) as r:
                    assert r.status==404
                    assert "owner-private-overview" not in await r.text()
            async with client.get(url,headers=headers()) as r:
                assert r.status==200 and "owner-private-overview" in await r.text()
                assert r.headers["Cache-Control"]=="private, no-store"
            async with client.get(server.make_url("/admin/owner/charts?days=7"),headers=headers("va_other")) as r:
                assert r.status==404 and "owner-private-chart" not in await r.text()
            async with client.get(server.make_url("/admin/owner/charts?days=7"),headers=headers()) as r:
                assert r.status==200 and "owner-private-chart" in await r.text()
            endpoint=server.make_url("/admin/owner/models/luna")
            form={"_csrf":owner.csrf(TOKEN),"confirmed":"yes","enabled":"0"}
            for h,f in ((headers("va_other"),form),(headers(),{**form,"_csrf":"guess"}),(headers(),{**form,"confirmed":"no"})):
                async with client.post(endpoint,headers=h,data=f,allow_redirects=False) as r:
                    assert r.status in (403,404)
            change.assert_not_called()
            async with client.post(endpoint,headers=headers(),data=form,allow_redirects=False) as r:
                assert r.status==303
                assert r.headers["Location"]=="/admin/owner/models"
            change.assert_called_once()
            assert change.call_args.args==(7,"luna",False)
            async with client.post(server.make_url("/admin/owner/users/7/ban"),headers=headers(),data=form,allow_redirects=False) as r:
                assert r.status==403
    asyncio.run(scenario())

def test_model_controls_cannot_override_public_gate_or_expose_keys(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY","do-not-render")
    monkeypatch.setattr(owner,"read_policy",lambda:{"qwen":False,"luna":True})
    monkeypatch.setattr(owner.control,"ai_snapshot",lambda:{})
    monkeypatch.delenv("VELIA_FLASH_TIER_ROUTING_ENABLED",raising=False)
    monkeypatch.setenv("VELIA_FLASH_TIER_PUBLIC_ENABLED","1")
    result=owner.models("csrf")
    assert "do-not-render" not in result
    assert "Отключено" in result
    assert "Восстановить основную" in result
    assert not tiers.enabled_for("any")


def test_paused_cloud_provider_cannot_start_request(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY","fixture")
    monkeypatch.setattr(tiers,"policy_allows",lambda route:False)
    monkeypatch.setattr(tiers.requests,"Session",lambda:pytest.fail("cloud request must not start"))
    assert tiers.complete("plus",[{"role":"user","content":"hello"}],output_limit=100) is None


def test_policy_unavailable_fails_closed_and_rejects_nonowner(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(policy,"_cache",(0,None))
    def unavailable():
        raise OSError()
    monkeypatch.setattr(policy,"read_policy",unavailable)
    assert not policy.policy_allows("luna")
    assert not policy.policy_allows("unexpected")
    with pytest.raises(ValueError):
        policy.update_policy(8,"luna",True,request_id="x")


def test_balance_compare_and_set_does_not_overwrite_concurrent_change(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    conn=MagicMock()
    cursor=conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value=(101,)
    monkeypatch.setattr(owner,"get_connection",lambda:conn)
    monkeypatch.setattr(owner,"ensure_velia_admin_tables",lambda:None)
    audit=MagicMock()
    monkeypatch.setattr(owner,"insert_admin_audit",audit)
    assert owner.set_balance(7,8,100,120,"r") is False
    audit.assert_not_called()
    assert not any("UPDATE users" in str(c) for c in cursor.execute.call_args_list)
    assert owner.set_balance(7,8,101,120,"r") is True
    audit.assert_called_once()
    conn.commit.assert_called_once()

def test_policy_write_is_atomic_with_audit(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    conn=MagicMock()
    cursor=conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value=(True,)
    monkeypatch.setattr(policy,"get_connection",lambda:conn)
    monkeypatch.setattr(policy,"ensure_velia_admin_tables",lambda:None)
    audit=MagicMock()
    monkeypatch.setattr(policy,"insert_admin_audit",audit)
    policy.update_policy(7,"qwen",False,request_id="r")
    audit.assert_called_once()
    assert audit.call_args.kwargs["before"]=={"enabled":True}
    assert audit.call_args.kwargs["after"]=={"enabled":False}
    conn.commit.assert_called_once()
    assert policy._cache==(0,None)

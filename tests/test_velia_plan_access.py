import asyncio
import pytest
from aiohttp import web,ClientSession
from aiohttp.test_utils import TestServer
from services import velia_plan_policy as policy


def test_paid_tiers_and_owner_are_distinct(monkeypatch):
    monkeypatch.setenv("VELIA_PLAN_ACCESS_ENABLED","true")
    free,plus,pro,maxplan=[policy.access_for_plan(p) for p in ("free","plus","pro","max")]
    assert not any(free["actions"].values())
    assert plus["actions"]["premium_models"] and plus["actions"]["scheduled_tasks"]
    assert plus["actions"]["research_synthesis"] and plus["actions"]["it_reviews"]
    assert not plus["actions"]["research_autonomy"] and not plus["actions"]["it_autopilot"]
    assert all(pro["actions"].values()) and all(maxplan["actions"].values())
    assert all(policy.access_for_plan("free",owner=True)["actions"].values())
    assert not any(policy.access_for_plan("max",authoritative=False)["actions"].values())
    assert policy.catalog()[0]["enforced"] and policy.catalog()[0]["billing_activation_pending"]
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(policy,"verified_plan",lambda user:("free",True))
    assert policy.denied(7,"premium_models") is None
    assert policy.denied(8,"premium_models")=="plan_upgrade_required"


def test_route_policy_preserves_read_cancel_basic_and_company():
    allowed=[
        ("GET","/mobile-api/v1/developer/autopilot/missions"),
        ("POST","/mobile-api/v1/developer/autopilot/missions/abc/pause"),
        ("POST","/mobile-api/v1/research/runs/id/cancel"),
        ("POST","/mobile-api/v1/research/missions/id/literature"),
        ("POST","/mobile-api/v1/research/missions"),
        ("POST","/mobile-api/v1/agent/schedules/id/disable"),
        ("POST","/mobile-api/v1/background-tasks/id/cancel"),
        ("POST","/mobile-api/v1/autoloop/rules/id/disable"),
        ("POST","/mobile-api/v1/medical/cases"),
        ("POST","/mobile-api/v1/nutrition/conversations"),
        ("POST","/mobile-api/v1/companies/id/jobs"),
        ("POST","/mobile-api/v1/developer/projects"),
    ]
    assert all(policy.protected_action(m,p) is None for m,p in allowed)
    assert policy.protected_action("POST","/mobile-api/v1/agent/schedules/abc/enable")=="scheduled_tasks"
    assert policy.protected_action("POST","/mobile-api/v1/research/missions/id/runs")=="research_autonomy"
    assert policy.protected_action("POST","/mobile-api/v1/research/missions/id/synthesize")=="research_synthesis"


def test_server_checks_authenticated_plan_not_request_claim(monkeypatch):
    monkeypatch.setenv("VELIA_PLAN_ACCESS_ENABLED","true")
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(policy,"verified_plan",lambda user:({8:"free",9:"plus",10:"pro"}[user],True))
    def auth(request):
        t=request.headers.get("Authorization")
        return {"user_id":int(t)} if t in {"7","8","9","10"} else None
    hits=[]
    async def handle(request):
        hits.append(request.path);return web.json_response({"ok":True})
    async def scenario():
        app=web.Application();policy.install_middleware(app,auth)
        app.router.add_route("*","/mobile-api/v1/{tail:.*}",handle)
        async with TestServer(app) as server,ClientSession() as client:
            async def check(user,path,expected,method="POST",data=None):
                async with client.request(method,server.make_url("/mobile-api/v1/"+path),
                  headers={"Authorization":str(user),"X-Plan":"max"},json=data) as r:
                    assert r.status==expected
            await check(8,"conversations/c/messages",403,data={"chat_mode":"pro","plan":"max"})
            await check(8,"conversations/c/messages",200,data={"chat_mode":"flash"})
            await check(8,"conversations/c/messages/stream",403,data={"chat_mode":"quantum"})
            async with client.post(server.make_url("/mobile-api/v1/conversations/c/messages"),headers={"Authorization":"8","Content-Type":"text/plain"},data='{"chat_mode":"pro"}') as r:
                assert r.status==403
            await check(8,"agent/schedules",403)
            await check(8,"agent/schedules/s/disable",200)
            await check(8,"research/missions/m/literature",200)
            await check(8,"research/missions/m/runs",403)
            await check(9,"research/missions/m/synthesize",200)
            await check(9,"research/missions/m/runs",403)
            await check(10,"research/missions/m/runs",200)
            await check(7,"agent/schedules",200)
            await check(7,"conversations/c/messages",200,data={"chat_mode":"pro"})
            await check(0,"agent/schedules",401)
    asyncio.run(scenario())


def test_verified_plan_outage_never_grants_paid(monkeypatch):
    monkeypatch.setenv("VELIA_PLAN_ACCESS_ENABLED","true")
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(policy,"verified_plan",lambda user:("free",False))
    assert policy.denied(8,"premium_models")=="plan_access_unavailable"
    assert policy.denied(7,"premium_models") is None

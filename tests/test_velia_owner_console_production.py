import asyncio
from unittest.mock import MagicMock
from aiohttp import web, ClientSession
from aiohttp.test_utils import TestServer
from services import velia_owner_console as owner

def test_only_configured_owner_can_access_dashboard_and_mutate(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(owner,"authenticate_access_token",lambda t:{"user_id":7 if t=="owner" else 8} if t in {"owner","other"} else None)
    monkeypatch.setattr(owner,"overview",lambda:"private dashboard")
    monkeypatch.setattr(owner,"treasury",lambda:"private treasury")
    monkeypatch.setattr(owner,"treasury_income_panel",lambda *a:"private income")
    monkeypatch.setattr(owner.charts,"render",lambda days:"private charts")
    balance=MagicMock(return_value=True);monkeypatch.setattr(owner,"set_balance",balance)
    async def scenario():
        app=web.Application();owner.setup_owner_console(app)
        async with TestServer(app) as server, ClientSession() as client:
            headers={"Authorization":"Bearer owner"}
            for h in ({},{"Authorization":"Bearer other"},{"X-Owner":"7"}):
                async with client.get(server.make_url("/admin/owner"),headers=h) as r:
                    assert r.status==404 and "private dashboard" not in await r.text()
            async with client.get(server.make_url("/admin/owner"),headers=headers) as r:
                assert r.status==200 and "private dashboard" in await r.text()
                assert r.headers["Cache-Control"]=="private, no-store"
            async with client.get(server.make_url("/admin/owner/charts"),headers=headers) as r:
                assert r.status==200 and "private charts" in await r.text()
            async with client.get(server.make_url("/admin/owner/charts"),headers={"Authorization":"Bearer other"}) as r:
                assert r.status==404
            for h in ({},{"Authorization":"Bearer other"}):
                async with client.get(server.make_url("/admin/owner/treasury"),headers=h) as r:
                    assert r.status==404 and "private treasury" not in await r.text()
            async with client.get(server.make_url("/admin/owner/treasury"),headers=headers) as r:
                assert r.status==200 and "private treasury" in await r.text()
            form={"_csrf":owner.csrf("owner"),"confirmed":"yes","amount":"120","expected":"100"}
            for h,f in (({"Authorization":"Bearer other"},form),(headers,{**form,"_csrf":"guess"}),(headers,{**form,"confirmed":"no"})):
                async with client.post(server.make_url("/admin/owner/users/8/balance"),headers=h,data=f,allow_redirects=False) as r:
                    assert r.status in (403,404)
            balance.assert_not_called()
            async with client.post(server.make_url("/admin/owner/users/8/balance"),headers=headers,data=form,allow_redirects=False) as r:
                assert r.status==303
            balance.assert_called_once()
            async with client.post(server.make_url("/admin/owner/models/luna"),headers=headers,data={"_csrf":owner.csrf("owner"),"confirmed":"yes","enabled":"0"},allow_redirects=False) as r:
                assert r.status==409
    asyncio.run(scenario())

def test_balance_cas_and_audit(monkeypatch):
    monkeypatch.setenv("ADMIN_ID","7")
    conn=MagicMock();cur=conn.cursor.return_value.__enter__.return_value;cur.fetchone.return_value=(101,)
    monkeypatch.setattr(owner,"get_connection",lambda:conn)
    monkeypatch.setattr(owner,"ensure_velia_admin_tables",lambda:None)
    audit=MagicMock();monkeypatch.setattr(owner,"insert_admin_audit",audit)
    assert owner.set_balance(7,8,100,120,"r") is False
    audit.assert_not_called()
    assert owner.set_balance(7,8,101,120,"r") is True
    audit.assert_called_once()

def test_model_page_does_not_offer_ineffective_controls(monkeypatch):
    monkeypatch.setattr(owner.control,"ai_snapshot",lambda:{})
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY","do-not-render")
    result=owner.models("csrf")
    assert "do-not-render" not in result and "не подключены" in result
    assert "/admin/owner/models/luna" not in result

def test_real_mobile_me_advertises_owner_only(monkeypatch):
    import velia_mobile_routes as routes
    monkeypatch.setenv("VELIA_MOBILE_API_ENABLED","true")
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(routes,"authenticate_access_token",lambda t:{"user_id":7 if t=="owner" else 8,"session_id":"test"} if t in {"owner","other"} else None)
    monkeypatch.setattr(routes,"get_user",lambda uid:{"first_name":"Fixture"})
    monkeypatch.setattr(routes,"is_subscribed",lambda uid:False)
    monkeypatch.setattr(routes,"get_subscription_until",lambda uid:None)
    monkeypatch.setattr(routes,"is_velia_chat_enabled_for_user",lambda uid:True)
    monkeypatch.setattr(routes,"is_debug_usage_enabled_for_user",lambda uid:False)
    async def scenario():
        app=web.Application();routes.setup_velia_mobile_routes(app,lambda request:None)
        async with TestServer(app) as server, ClientSession() as client:
            url=server.make_url("/mobile-api/v1/me")
            async with client.get(url) as r:
                assert r.status==401
            for token,expected in [("owner",True),("other",False)]:
                async with client.get(url,headers={"Authorization":"Bearer "+token}) as r:
                    assert r.status==200
                    data=await r.json()
                    assert (data["features"].get("owner_console") is True)==expected
    asyncio.run(scenario())



def test_owner_navigation_and_mobile_user_cards_preserve_access_and_actions(monkeypatch):
    monkeypatch.setattr(owner.control,"list_users",lambda **kwargs:{
        "total":111,"items":[{"user_id":7,"username":"Owner","token_balance":150},
        {"user_id":9007199254740989,"username":"fixture_<script>","token_balance":100,
         "is_banned":True}]})
    markup=owner.users("",0,"synthetic-csrf",7)
    assert "111" in markup and "аккаунтов всего" in markup
    assert "class='table users-table'" in markup and "data-label='Токены'" in markup
    assert "fixture_&lt;script&gt;" in markup and "fixture_<script>" not in markup
    assert "ID 9007199254740989" in markup
    assert "/admin/owner/users/9007199254740989/ban" in markup
    assert "/admin/owner/users/7/ban" not in markup
    assert "synthetic-csrf" in markup and "name='confirmed' value='yes' required" in markup
    assert "status-pill blocked" in markup and "Далее →" in markup
    assert "class='disabled'>← Назад" in markup
    page=owner.page("users",markup)
    assert "VELIA Control" in page.text and "class='mobile-nav'" in page.text
    assert "aria-current='page'" in page.text
    assert ".users-table tr{display:grid;" in page.text
    for sec in owner.SECTIONS:
        assert f"href='/admin/owner/{sec}'" in page.text
    assert page.headers["Cache-Control"]=="private, no-store"
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    assert "<script" not in page.text


def test_owner_empty_search_and_pagination(monkeypatch):
    monkeypatch.setattr(owner.control,"list_users",lambda **kwargs:{"total":0,"items":[]})
    result=owner.users("test",0,"csrf",7)
    assert "аккаунтов найдено" in result and "Нет записей" in result
    assert "pagination" not in result
    monkeypatch.setattr(owner.control,"list_users",lambda **kwargs:{"total":26,"items":[{"user_id":8,"token_balance":0}]})
    last=owner.users("",25,"csrf",7)
    assert "26–26 из 26" in last and "class='disabled'>Далее" in last


def test_treasury_reconciliation_owner_csrf_and_exact_amounts(monkeypatch):
    from datetime import datetime,timezone
    from services import velia_treasury_income as income
    monkeypatch.setenv("ADMIN_ID","7")
    monkeypatch.setattr(owner,"authenticate_access_token",lambda t:{"user_id":7 if t=="owner" else 8} if t in {"owner","other"} else None)
    record=MagicMock(return_value=True);monkeypatch.setattr(income,"record_day",record)
    now=datetime.now(timezone.utc).date().isoformat()
    async def scenario():
        app=web.Application();owner.setup_owner_console(app)
        async with TestServer(app) as server,ClientSession() as client:
            url=server.make_url("/admin/owner/treasury/reconcile")
            form={**{field:"0.00" for field in income.FIELDS},"card":"10.39","day":now,"expected":"0",
                  "confirmed":"yes","_csrf":owner.csrf("owner"),"period":"today"}
            for headers,body,status in (
                ({},form,404),({"Authorization":"Bearer other"},form,404),
                ({"Authorization":"Bearer owner"},{**form,"_csrf":"bad"},403),
                ({"Authorization":"Bearer owner"},{**form,"confirmed":"no"},403),
                ({"Authorization":"Bearer owner"},{**form,"ai":"-1"},400)):
                async with client.post(url,headers=headers,data=body,allow_redirects=False) as r: assert r.status==status
            record.assert_not_called()
            async with client.post(url,headers={"Authorization":"Bearer owner"},data=form,allow_redirects=False) as r:
                assert r.status==303 and "period=today" in r.headers["Location"]
            assert record.call_args.args[0]==7 and record.call_args.args[3][0]==1039
    asyncio.run(scenario())

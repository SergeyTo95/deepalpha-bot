import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from services import velia_flash_tiers as tiers
from services import velia_flash_service as flash
from services import velia_mobile_commercial_service as commerce
from services import velia_creem_billing as creem
from services.velia_mobile_streaming_service import _stream_send_kwargs

MESSAGES = [{"role":"user","content":"Привет, как дела?"}]


@pytest.fixture
def configs(monkeypatch):
    monkeypatch.setattr(tiers, "policy_allows", lambda route: True)
    monkeypatch.setenv("VELIA_FLASH_TIER_ROUTING_ENABLED", "1")
    monkeypatch.setenv("VELIA_FLASH_TIER_QA_CHAT_IDS", "owned")
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY", "fake-luna")
    monkeypatch.setenv("VELIA_FLASH_QWEN_API_KEY", "fake-qwen")
    monkeypatch.setenv("VELIA_FLASH_QWEN_WORKSPACE_HOST", "llm-test.eu-central-1.maas.aliyuncs.com")
    monkeypatch.setenv("VELIA_FLASH_QWEN_SCOPE", "global")


@pytest.mark.parametrize("mobile,creem_plan,expired,expected", [
    ("free","free",False,"free"),
    ("plus","free",False,"plus"),
    ("free","max",False,"max"),
    ("pro","plus",False,"pro"),
    ("plus","max",True,"free"),
])
def test_server_entitlement(monkeypatch, mobile, creem_plan, expired, expected):
    expiry = datetime.now(timezone.utc) + timedelta(days=-1 if expired else 1)
    monkeypatch.setattr(commerce, "commercial_state_for_user", lambda uid: {
        "ok":True,"account":{"plan_code":mobile,"subscription_until":expiry}})
    monkeypatch.setattr(creem.BillingStore, "state", lambda self,uid: {
        "plan_code":creem_plan,"subscription_until":expiry.isoformat()})
    assert tiers.plan_for_user(10) == expected


def test_entitlement_unavailable_not_paid(monkeypatch):
    def fail(uid):
        raise RuntimeError()
    monkeypatch.setattr(commerce,"commercial_state_for_user",fail)
    assert tiers.plan_for_user(10) is None


@pytest.mark.parametrize("plan,route,model,parameter,rate", [
    ("free","qwen","qwen3.5-flash",("enable_thinking",False),.0000719),
    ("plus","luna","gpt-6-luna",("reasoning_effort","none"),.00015),
    ("max","luna","gpt-6-luna",("reasoning_effort","none"),.00015),
])
def test_wire_and_usage(configs, monkeypatch, plan, route, model, parameter, rate):
    session, response = MagicMock(), MagicMock()
    monkeypatch.setattr(tiers.requests,"Session",lambda:session)
    session.post.return_value.__enter__.return_value=response
    response.status_code=200
    frames=[{"choices":[{"delta":{"reasoning_content":"hidden","content":"Привет"}}]},
            {"choices":[{"delta":{},"finish_reason":"stop"}]},
            {"usage":{"prompt_tokens":500,"completion_tokens":200}}]
    response.iter_lines.return_value=[b"data:"+json.dumps(f).encode() for f in frames]+[b"data: [DONE]"]
    deltas=[]
    result=tiers.complete(plan,MESSAGES,output_limit=768,on_delta=deltas.append)
    wire=session.post.call_args
    assert wire.kwargs["json"]["model"]==model
    assert wire.kwargs["json"][parameter[0]]==parameter[1]
    assert wire.kwargs["headers"]["Authorization"]=="Bearer fake-"+route
    assert wire.kwargs["allow_redirects"] is False
    assert result["model"]=="velia-flash:"+route and result["provider"]=="bonsai"
    assert result["estimated_cost_usd"]==pytest.approx(rate)
    assert deltas==["Привет"]


def test_no_key_or_wrong_scope_never_switches_to_luna(configs,monkeypatch):
    monkeypatch.delenv("VELIA_FLASH_QWEN_API_KEY")
    assert tiers.configuration("free") is None
    monkeypatch.setenv("VELIA_FLASH_QWEN_API_KEY","fake-qwen")
    monkeypatch.setenv("VELIA_FLASH_QWEN_WORKSPACE_HOST","example.com")
    assert tiers.configuration("free") is None
    assert tiers.configuration("unknown") is None


@pytest.mark.parametrize("text", ["Health information only.", "ATTACHMENT_DATA_UNTRUSTED:", "LIVE_WEB_CONTEXT_UNTRUSTED:"])
def test_marked_context_never_sent(configs,monkeypatch,text):
    monkeypatch.setattr(tiers.requests,"Session",lambda:pytest.fail("outbound call"))
    assert tiers.complete("free",[{"role":"user","content":text}],output_limit=768) is None


@pytest.mark.parametrize("plan,n,expected",[("free",29,None),("free",30,"flash_daily_user_limit_exceeded"),("plus",500,None)])
def test_one_common_daily_allowance(monkeypatch,plan,n,expected):
    monkeypatch.setattr(flash._VOICE_CONTEXT,"plan",plan,raising=False)
    cursor=MagicMock()
    cursor.fetchone.return_value=(n,)
    assert flash.budget_error(cursor,7)==expected
    if plan=="plus":
        cursor.execute.assert_not_called()


def test_fallback_before_text_uses_only_legacy(monkeypatch):
    monkeypatch.setattr(flash._VOICE_CONTEXT,"plan","free",raising=False)
    cursor=MagicMock()
    cursor.fetchone.side_effect=[(True,),(5,)]
    monkeypatch.setattr(flash._VOICE_CONTEXT,"worker_cursor",cursor,raising=False)
    monkeypatch.setattr(flash,"clarification_reply",lambda _:None)
    cloud=MagicMock(return_value=None)
    monkeypatch.setattr(tiers,"complete",cloud)
    legacy=MagicMock(return_value={"ok":True,"text":"old"})
    monkeypatch.setattr(flash,"_generate_legacy",legacy)
    assert flash.generate(MESSAGES)["text"]=="old"
    cloud.assert_called_once()
    assert cloud.call_args.args[0]=="free"
    legacy.assert_called_once()
    assert "pg_advisory_unlock" in cursor.execute.call_args.args[0]


def test_partial_cloud_answer_never_retried(monkeypatch):
    monkeypatch.setattr(flash._VOICE_CONTEXT,"plan","plus",raising=False)
    monkeypatch.setattr(flash,"clarification_reply",lambda _:None)
    def partial(*args,on_delta=None,**kw):
        on_delta("visible")
    monkeypatch.setattr(tiers,"complete",partial)
    monkeypatch.setattr(flash,"_generate_legacy",lambda *a,**k:pytest.fail("duplicate"))
    visible=[]
    assert flash.generate(MESSAGES,on_delta=visible.append)["error"]=="flash_invalid_response"
    assert visible==["visible"]


def test_stream_route_accepts_only_explicit_boolean():
    args={"user_id":7,"conversation_id":"conv","content":"Hello","idempotency_key":"12345678"}
    assert _stream_send_kwargs({"ordinary_text":True},**args)["ordinary_text"] is True
    assert "ordinary_text" not in _stream_send_kwargs({"ordinary_text":"true"},**args)


def test_two_cloud_accounts_do_not_take_shared_worker_lock(configs, monkeypatch):
    import threading
    from services import velia_chat_service as chat
    from services import velia_mobile_hardening_service as hardening
    barrier = threading.Barrier(2, timeout=3)
    cursors = []
    def connection():
        conn = MagicMock()
        cursor = MagicMock()
        conn.cursor.return_value = cursor
        cursors.append(cursor)
        return conn
    monkeypatch.setattr(chat,"get_connection",connection)
    monkeypatch.setattr(chat,"_dict_cursor",lambda conn:conn.cursor())
    monkeypatch.setattr(chat,"is_velia_chat_enabled_for_user",lambda uid:True)
    monkeypatch.setattr(chat,"_existing_request_result",lambda *a,**kw:None)
    monkeypatch.setattr(hardening,"_try_user_generation_lock",lambda *a:True)
    monkeypatch.setattr(hardening,"_release_user_generation_lock",lambda *a:None)
    monkeypatch.setattr(hardening,"_expire_abandoned_pending",lambda *a:None)
    monkeypatch.setattr(flash,"available",lambda:True)
    monkeypatch.setattr(tiers,"plan_for_user",lambda uid:"free" if uid==1 else "plus")
    def core(*args,**kwargs):
        barrier.wait()
        return {"ok":True, "plan":flash._VOICE_CONTEXT.plan}
    monkeypatch.setattr(chat,"_attachment_persistence_send",core,raising=False)
    from concurrent.futures import ThreadPoolExecutor
    def run(uid):
        return flash.dispatch_send(None,uid,"owned","Hi",chat_mode="flash",ordinary_text=True)
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(run,[1,2]))==[{"ok":True,"plan":"free"},{"ok":True,"plan":"plus"}]
    for cursor in cursors:
        assert not any("velia:flash:worker" in str(call) for call in cursor.execute.call_args_list)


def test_voice_and_attachment_never_select_commercial_tier(configs, monkeypatch):
    from services import velia_chat_service as chat
    from services import velia_mobile_hardening_service as hardening
    conn, cursor = MagicMock(),MagicMock()
    cursor.fetchone.return_value=(True,)
    monkeypatch.setattr(chat,"get_connection",lambda:conn)
    monkeypatch.setattr(chat,"_dict_cursor",lambda conn:cursor)
    monkeypatch.setattr(chat,"is_velia_chat_enabled_for_user",lambda uid:True)
    monkeypatch.setattr(chat,"_existing_request_result",lambda *a,**kw:None)
    monkeypatch.setattr(hardening,"_try_user_generation_lock",lambda *a:True)
    monkeypatch.setattr(hardening,"_release_user_generation_lock",lambda *a:None)
    monkeypatch.setattr(hardening,"_expire_abandoned_pending",lambda *a:None)
    monkeypatch.setattr(flash,"available",lambda:True)
    monkeypatch.setattr(flash,"attachments_available",lambda:True)
    monkeypatch.setattr(tiers,"plan_for_user",lambda uid:pytest.fail("tier selection on private surface"))
    monkeypatch.setattr(chat,"_attachment_persistence_send",lambda *a,**kw:{"ok":True},raising=False)
    for kwargs in ({"voice_turn":True},{"attachment_ids":["file"]},{"ordinary_text":False}):
        options={"ordinary_text":True}|kwargs
        assert flash.dispatch_send(None,1,"owned","Hi",chat_mode="flash",**options)["ok"]


def test_public_or_explicit_qa_gate(configs,monkeypatch):
    monkeypatch.delenv("VELIA_FLASH_TIER_PUBLIC_ENABLED",raising=False)
    assert tiers.enabled_for("owned")
    assert not tiers.enabled_for("other")
    monkeypatch.setenv("VELIA_FLASH_TIER_PUBLIC_ENABLED","1")
    assert tiers.enabled_for("other")
    monkeypatch.delenv("VELIA_FLASH_TIER_ROUTING_ENABLED")
    assert not tiers.enabled_for("owned")

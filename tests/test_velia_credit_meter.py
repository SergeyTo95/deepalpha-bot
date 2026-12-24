from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import os
import sqlite3
import threading
import uuid

import psycopg2
from psycopg2 import sql
import pytest
from services import velia_credit_meter as meter


def test_formula():
    for usd, expected in [("0",0),("0.0003234",14),("0.000735",31),
                          ("0.001764",74),("0.004116",172),("0.005",209),
                          ("0.000024",1),("0.000024000001",2)]:
        assert meter.units_for_cost(usd)==expected
    assert meter.credits(14)=="0.14"
    assert meter.credits(500)=="5.00"
    for bad in [float("nan"),float("inf"),-1,True,None,"bad","1001"]:
        with pytest.raises(meter.MeterError):
            meter.units_for_cost(bad)
    # Rounding happens once, after adding all costs.
    assert meter.units_for_cost(Decimal("0.000005")+Decimal("0.000005"))==1


def test_unpriced_is_not_free():
    assert meter.observed_generation_cost({"estimated_cost_usd":0}) is None
    assert meter.observed_generation_cost({}) is None
    assert meter.observed_generation_cost({"estimated_cost_usd":0.000313})==Decimal("0.000313")
    assert meter.action_for_chat("flash",voice=True)=="voice"
    assert meter.action_for_chat("pro",nutrition=True)=="nutrition"
    assert meter.action_for_chat("flash",attachments=True)=="document"


class SqliteCursor:
    """Local transaction regression fallback. PostgreSQL CI runs native SQL and locks."""
    def __init__(self,cur): self.cur=cur
    def __enter__(self): return self
    def __exit__(self,*_): self.cur.close()
    @property
    def rowcount(self): return self.cur.rowcount
    @property
    def description(self): return self.cur.description
    def fetchone(self): return self.cur.fetchone()
    def fetchall(self): return self.cur.fetchall()
    def execute(self,statement,args=None):
        if statement.startswith("SELECT pg_advisory_xact_lock"):
            return self.cur.execute("SELECT 1")
        statement=statement.replace("%s","?").replace(" FOR UPDATE SKIP LOCKED","").replace(" FOR UPDATE","").replace("NOW()-INTERVAL '30 minutes'","datetime('now','-30 minutes')").replace("NOW()","CURRENT_TIMESTAMP")
        return self.cur.execute(statement,tuple(str(v) if isinstance(v,Decimal) else v for v in (args or ())))


class SqliteConn:
    def __init__(self,path): self.conn=sqlite3.connect(path,isolation_level=None,timeout=10)
    def cursor(self): return SqliteCursor(self.conn.cursor())
    def __enter__(self): self.conn.execute("BEGIN IMMEDIATE");return self
    def __exit__(self,typ,*_): self.conn.rollback() if typ else self.conn.commit()
    def close(self): self.conn.close()
    def commit(self): self.conn.commit()
    def rollback(self): self.conn.rollback()


@pytest.fixture
def database(tmp_path):
    dsn=os.getenv("VELIA_METER_TEST_DATABASE_URL")
    if not dsn:
        path=str(tmp_path/"synthetic.db")
        setup=SqliteConn(path)
        with setup:
            with setup.cursor() as cur:
                cur.execute("CREATE TABLE users(user_id BIGINT PRIMARY KEY,token_balance INTEGER NOT NULL)")
                cur.execute("INSERT INTO users VALUES (101,3),(102,5)")
                meter.ensure_tables(cur)
        setup.close()
        yield lambda: SqliteConn(path)
        return
    cfg=psycopg2.extensions.parse_dsn(dsn)
    assert cfg.get("host","").startswith("/") or cfg.get("host") in ("127.0.0.1","localhost")
    schema="meter_"+uuid.uuid4().hex
    setup=psycopg2.connect(dsn)
    with setup.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        cur.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        cur.execute("CREATE TABLE users(user_id BIGINT PRIMARY KEY,token_balance INTEGER NOT NULL)")
        cur.execute("INSERT INTO users VALUES (101,3),(102,5)")
        meter.ensure_tables(cur)
    setup.commit()
    def connect():
        c=psycopg2.connect(dsn)
        with c.cursor() as cur:
            cur.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        return c
    try:
        yield connect
    finally:
        with setup.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        setup.commit()
        setup.close()


def test_daily_budget_and_day_rollover(database):
    day=datetime(2026,12,24,23,58,tzinfo=timezone.utc)
    d1=meter.utc_day(day);d2=meter.utc_day(day+timedelta(minutes=3))
    conn=database()
    with conn:
        with conn.cursor() as cur:
            r=meter.reserve_daily(cur,101,"request-first-0001","flash",400,now=day)
            assert r["new"]
            assert meter.daily_balance(cur,101,day=d1)["remaining_units"]==100
            assert not meter.reserve_daily(cur,101,"request-first-0001","flash",400,now=day)["new"]
    with conn:
        with conn.cursor() as cur:
            with pytest.raises(meter.MeterError,match="daily_budget_exhausted"):
                meter.reserve_daily(cur,101,"request-second-0002","flash",101,now=day)
            assert meter.daily_balance(cur,101,day=d2)["remaining_units"]==500
            assert meter.daily_balance(cur,102,day=d1)["remaining_units"]==500
            s=meter.settle_daily(cur,101,"request-first-0001","flash",success=True,cost_usd="0.0003234")
            assert s["charged_units"]==14 and not s["over_quote"]
            assert meter.daily_balance(cur,101,day=d1)["remaining_units"]==486
            assert meter.daily_balance(cur,101,day=d2)["remaining_units"]==500
            assert not meter.settle_daily(cur,101,"request-first-0001","flash",success=True,cost_usd="0.01")["new"]
    conn.close()


def test_concurrent_daily_admission(database):
    barrier=threading.Barrier(2)
    day=datetime(2026,12,24,tzinfo=timezone.utc)
    def race(ref):
        conn=database()
        try:
            barrier.wait(timeout=5)
            with conn:
                with conn.cursor() as cur:
                    return meter.reserve_daily(cur,101,ref,"flash",300,now=day)["new"]
        except meter.MeterError as exc:
            assert str(exc)=="daily_budget_exhausted"
            return False
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race,["request-race-0001","request-race-0002"]))==[False,True]


def test_failure_unknown_and_overquote(database):
    conn=database()
    with conn:
        with conn.cursor() as cur:
            for i,success,cost,state,charged in [
                (1,False,"0.01","released",0),(2,True,None,"unpriced",0),
                (3,True,"0.01","settled",50)]:
                ref=f"request-errors-{i:04}"
                meter.reserve_daily(cur,101,ref,"flash",50)
                result=meter.settle_daily(cur,101,ref,"flash",success=success,cost_usd=cost)
                assert result["state"]==state and result["charged_units"]==charged
                assert result["over_quote"]==(i==3)
            assert meter.daily_balance(cur,101)["remaining_units"]==450
            assert meter.daily_balance(cur,101)["unpriced_operations"]==1
    conn.close()


def paid_units(cur,owner):
    cur.execute("SELECT u.token_balance,COALESCE(w.remainder_units,0) FROM users u LEFT JOIN velia_credit_fractional_wallet w ON w.owner_id=u.user_id WHERE u.user_id=%s",(owner,))
    whole,rem=cur.fetchone()
    return whole*100+rem


def test_paid_escrow_coexists_with_legacy_integer_and_refund(database):
    conn=database()
    with conn:
        with conn.cursor() as cur:
            assert paid_units(cur,101)==300
            meter.reserve_paid(cur,101,"request-paid-0001","flash",120)
            assert paid_units(cur,101)==180
            assert not meter.reserve_paid(cur,101,"request-paid-0001","flash",120)["new"]
            # Simulate an old whole-credit tool spending one available Credit.
            cur.execute("UPDATE users SET token_balance=token_balance-1 WHERE user_id=101 AND token_balance>=1")
            assert cur.rowcount==1 and paid_units(cur,101)==80
            done=meter.settle_paid(cur,101,"request-paid-0001","flash",success=True,cost_usd="0.0003234")
            assert done["charged_units"]==14 and paid_units(cur,101)==186
            assert not meter.settle_paid(cur,101,"request-paid-0001","flash",success=True,cost_usd="0.0003234")["new"]
            assert paid_units(cur,101)==186
            meter.reserve_paid(cur,101,"request-paid-0002","agent",100)
            meter.settle_paid(cur,101,"request-paid-0002","agent",success=False,cost_usd="0.01")
            assert paid_units(cur,101)==186
            assert paid_units(cur,102)==500
            with pytest.raises(meter.MeterError,match="insufficient_credits"):
                meter.reserve_paid(cur,101,"request-paid-0003","agent",187)
    conn.close()


def test_shadow_never_debits_and_replay_is_immutable(database,monkeypatch):
    conn=database();monkeypatch.setenv("VELIA_CREDIT_METER_SHADOW_ENABLED","1")
    with conn:
        with conn.cursor() as cur:
            meter.observe_in_transaction(cur,101,"request-shadow-001","flash",{"estimated_cost_usd":0.000313},success=True)
            assert meter.record_shadow(cur,101,"request-shadow-002","voice",success=True,cost_usd=None)
            assert not meter.record_shadow(cur,101,"request-shadow-001","flash",success=True,cost_usd="0.1")
            assert meter.daily_balance(cur,101,wallet="shadow")["remaining_units"]==486
            assert meter.daily_balance(cur,101,wallet="shadow")["unpriced_operations"]==1
            assert paid_units(cur,101)==300
            assert meter.daily_balance(cur,101)["remaining_units"]==500
    conn.close()


def test_treasurer_uses_native_postgres_read_only(database):
    if not os.getenv("VELIA_METER_TEST_DATABASE_URL"):
        pytest.skip("Native PostgreSQL aggregate test runs in Railway CI")
    from services import velia_treasurer
    conn=database()
    with conn:
        with conn.cursor() as cur:
            meter.record_shadow(cur,101,"synthetic-usage-001","flash",success=True,cost_usd="0.0003234")
            meter.record_shadow(cur,102,"synthetic-usage-002","flash",success=True,cost_usd=None)
    conn.close()
    def connect():
        c=database()
        c.commit()  # preserve session-local search_path across read-only rollbacks
        return c
    report=velia_treasurer.snapshot(connect)
    rows=report["sources"]["usage"]
    assert len(rows)==1 and rows[0][:4]==("flash","shadow",2,1)
    assert rows[0][4]==Decimal("0.0003234") and rows[0][5]==14 and rows[0][8]==1
    assert report["sources"]["wallet"]==[(2,8,0)]
    assert report["sources"]["invoices"] is None
    assert "unpriced" in {code for code,_ in report["alerts"]}


def test_treasury_income_native_postgres_matches_only_finalized_sales(database):
    if not os.getenv("VELIA_METER_TEST_DATABASE_URL"):
        pytest.skip("Native PostgreSQL aggregate test runs in Railway CI")
    from services import velia_treasury_income as income
    from datetime import datetime,timezone
    conn=database()
    with conn:
        with conn.cursor() as cur:
            cur.execute("""CREATE TABLE velia_payment_intents(id integer PRIMARY KEY, asset text, channel text,
                status text,network text,deposit_address text,expected_amount_atomic numeric,asset_decimals int)""")
            cur.execute("""CREATE TABLE velia_payment_transactions(intent_id int,network text,asset text,
                finality text,confirmed_at timestamp,confirmations int,recipient_address text,amount_atomic numeric,detected_at timestamp)""")
            cur.execute("INSERT INTO velia_payment_intents VALUES(1,'USDT','crypto','fulfilled','tron','fixture',10390000,6)")
            cur.execute("""INSERT INTO velia_payment_transactions VALUES
                (1,'tron','USDT','finalized',NOW(),1,'fixture',10390000,NOW()),
                (1,'tron','USDT','detected',NOW(),1,'fixture',10390000,NOW()),
                (1,'tron','USDT','finalized',NOW(),1,'wrong',10390000,NOW()),
                (NULL,'tron','USDT','finalized',NULL,1,'fixture',1200000,NOW())""")
            cur.execute("""CREATE TABLE velia_creem_treasury_receipts(paid_cents bigint,refunded_cents bigint,
                amount_conflict boolean,first_seen bigint)""")
            cur.execute("INSERT INTO velia_creem_treasury_receipts VALUES(1499,100,false,EXTRACT(EPOCH FROM NOW())::bigint)")
            meter.record_shadow(cur,101,"synthetic-cost-fixture","flash",success=True,cost_usd="0.0003234")
    conn.close()
    def connect():
        c=database();c.commit();return c
    r=income.report("today",connect)
    assert r["usdt_count"]==1 and r["usdt"]==Decimal("10.39")
    assert r["unmatched"]==1 and r["nominal_gross_usd"]==Decimal("25.38")
    assert r["refund_usd"]==Decimal("1") and r["model_cost_usd"]==Decimal("0.0003234")
    day=datetime.now(timezone.utc).date()
    assert income.record_day(7,day,0,(1499,1039,0,100,50,20,40,10),connect=connect)
    assert not income.record_day(7,day,0,(1499,1039,0,100,50,20,40,10),connect=connect)
    assert income.report("today",connect)["reconciled_net_cents"]==2318
    assert income.record_day(7,day,1,(1499,1039,0,100,50,20,40,20),connect=connect)
    updated=income.report("today",connect)
    assert updated["verified_days"]==1 and updated["reconciled_net_cents"]==2308


def test_plan_access_uses_verified_native_postgres_entitlements(database,monkeypatch):
    if not os.getenv("VELIA_METER_TEST_DATABASE_URL"):
        pytest.skip("Native PostgreSQL entitlement test runs in Railway CI")
    from services import velia_plan_policy as policy
    from db import database as database_module
    conn=database()
    with conn:
        with conn.cursor() as cur:
            cur.execute("""CREATE TABLE velia_user_commercial_state(user_id bigint,plan_code text,subscription_until timestamptz)""")
            cur.execute("""CREATE TABLE velia_creem_subscriptions(id text,user_id bigint,plan text,status text,period_end bigint)""")
            cur.execute("""CREATE TABLE velia_creem_charges(subscription_id text,period_end bigint,revoked bigint,credits bigint)""")
            cur.execute("INSERT INTO velia_user_commercial_state VALUES (101,'plus',NOW()+INTERVAL '1 day'),(102,'max',NOW()-INTERVAL '1 day')")
            cur.execute("INSERT INTO velia_creem_subscriptions VALUES ('fixture',101,'pro','active',EXTRACT(EPOCH FROM NOW()+INTERVAL '2 days')::bigint),('refunded',102,'max','active',EXTRACT(EPOCH FROM NOW()+INTERVAL '2 days')::bigint)")
            cur.execute("INSERT INTO velia_creem_charges VALUES ('fixture',EXTRACT(EPOCH FROM NOW()+INTERVAL '2 days')::bigint,0,3000),('refunded',EXTRACT(EPOCH FROM NOW()+INTERVAL '2 days')::bigint,6500,6500)")
    conn.close()
    def connect():
        c=database();c.commit();return c
    monkeypatch.setattr(database_module,"get_connection",connect)
    assert policy.verified_plan(101)==("pro",True)
    assert policy.verified_plan(102)==("free",True)


def test_chat_meter_multiple_calls_settle_once(database):
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            day=meter.utc_day()
            chat.reserve(cur,101,"chat-two-calls-0001","daily",100,day=day)
            chat.reserve(cur,101,"chat-two-calls-0001","daily",160,day=day)
            assert meter.daily_balance(cur,101)["remaining_units"]==340
            result=chat.settle(cur,101,"chat-two-calls-0001","daily",success=True,cost=Decimal("0.000735"))
            assert result["charged_units"]==31
            assert meter.daily_balance(cur,101)["remaining_units"]==469
            assert not chat.settle(cur,101,"chat-two-calls-0001","daily",success=True,cost=Decimal("0.001"))["new"]
    c.close()


def test_chat_paid_admission_does_not_resurrect_refunded_funds(database):
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            chat.reserve(cur,101,"chat-paid-refund-001","paid",120,day=meter.utc_day())
            assert paid_units(cur,101)==300  # admission only, not escrow
            cur.execute("UPDATE users SET token_balance=0 WHERE user_id=%s",(101,))
            result=chat.settle(cur,101,"chat-paid-refund-001","paid",success=True,cost=Decimal("0.000735"))
            assert result["state"]=="unpriced" and result["charged_units"]==0
            assert paid_units(cur,101)==0
            assert not chat.settle(cur,101,"chat-paid-refund-001","paid",success=True,cost=Decimal("0.01"))["new"]
    c.close()


def test_chat_paid_fraction_and_unknown_cost(database):
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            chat.reserve(cur,102,"chat-paid-fraction01","paid",120,day=meter.utc_day())
            assert chat.settle(cur,102,"chat-paid-fraction01","paid",success=True,cost=Decimal("0.0003234"))["charged_units"]==14
            assert paid_units(cur,102)==486
            chat.reserve(cur,102,"chat-paid-unknown001","paid",110,day=meter.utc_day())
            r=chat.settle(cur,102,"chat-paid-unknown001","paid",success=True,cost=None)
            assert r["state"]=="unpriced" and paid_units(cur,102)==486
            chat.reserve(cur,102,"chat-paid-failure001","paid",100,day=meter.utc_day())
            chat.settle(cur,102,"chat-paid-failure001","paid",success=False,cost=Decimal("0.001"))
            assert paid_units(cur,102)==486
    c.close()


def test_chat_paid_parallel_holds_and_legacy_escrow_are_separate(database):
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            chat.reserve(cur,101,"chat-paid-hold00001","paid",200,day=meter.utc_day())
            with pytest.raises(meter.MeterError,match="insufficient_credits"):
                chat.reserve(cur,101,"chat-paid-hold00002","paid",101,day=meter.utc_day())
            with pytest.raises(meter.MeterError,match="operation_conflict"):
                meter.settle_paid(cur,101,"chat-paid-hold00001","flash",success=False)
            chat.settle(cur,101,"chat-paid-hold00001","paid",success=False,cost=None)
            assert paid_units(cur,101)==300
    c.close()


def test_chat_quote_uses_full_utf8_and_provider_usage(monkeypatch):
    from types import SimpleNamespace
    from services import velia_credit_chat as chat
    cfg=SimpleNamespace(provider="flash_deepinfra",max_tokens=2048)
    body={"messages":[{"role":"user","content":"Привет"*100}],"max_tokens":2048}
    assert chat.quoted_cost(cfg,body)>chat.provider_cost(cfg,{"prompt_tokens":600,"completion_tokens":100})
    assert chat.provider_cost(cfg,{"prompt_tokens":3000,"completion_tokens":100})==Decimal("0.0003234")
    assert chat.provider_cost(cfg,{"prompt_tokens":3000}) is None
    assert chat.provider_cost(cfg,{"prompt_tokens":True,"completion_tokens":1}) is None
    # Context is explicit; non-metered callers need no new wallet/database.
    chat.before_call(cfg,body)
    assert not chat.enabled()
    monkeypatch.setenv("VELIA_CREDIT_METER_FLASH_ENABLED","1")
    assert chat.eligible(mode="flash",voice=False,nutrition=False,attachments=[])
    assert not chat.eligible(mode="flash",voice=True,nutrition=False,attachments=[])
    assert not chat.paid_enabled()


def test_cloud_provider_guard_blocks_before_network_and_charges_success(database,monkeypatch):
    from services import velia_credit_chat as chat
    from services import velia_quantum_service as quantum
    from test_velia_quantum_chat import Client,Response
    import json
    for k,v in {"VELIA_FREE_API_TIERS_ENABLED":"true","VELIA_FLASH_TIER_ROUTING_ENABLED":"1",
        "VELIA_FLASH_TEXT_PROVIDER":"deepinfra","VELIA_FLASH_DEEPINFRA_API_KEY":"fixture-deepinfra",
        "VELIA_ZAI_API_KEY":"fixture-zai"}.items():
        monkeypatch.setenv(k,v)
    def connect():
        c=database()
        if isinstance(c,SqliteConn):
            c.conn.execute("BEGIN IMMEDIATE")
        return c
    wire=b"".join(("data: "+json.dumps(e)+"\n\n").encode() for e in [
        {"choices":[{"delta":{"content":"Hello!"},"finish_reason":"stop"}]},
        {"choices":[],"usage":{"prompt_tokens":3000,"completion_tokens":100,"total_tokens":3100}}])+b"data: [DONE]\n\n"
    client=Client(Response(body=wire))
    monkeypatch.setattr(quantum.requests,"Session",lambda:client)
    action=chat.Action(101,"provider-meter-00001","daily",connect=connect)
    with chat.scope(action):
        result=quantum.generate("Hello",chat_mode="flash",ordinary_flash=True)
    assert result["ok"] and len(client.calls)==1 and action.total==Decimal("0.0003234")
    c=database()
    with c:
        with c.cursor() as cur:
            assert action.finish(cur,success=True)["charged_units"]==14
            assert meter.daily_balance(cur,101)["remaining_units"]==486
            meter.reserve_daily(cur,102,"provider-fill-000001","flash",500)
    c.close()
    denied=chat.Action(102,"provider-denied-0001","daily",connect=connect)
    with chat.scope(denied):
        result=quantum.generate("Hello",chat_mode="flash",ordinary_flash=True)
    assert not result["ok"] and result["reason"]=="daily_budget_exhausted"
    assert len(client.calls)==1  # no provider call after failed admission


def test_verified_fractional_clawback_never_leaves_revoked_remainder(database):
    if not os.getenv("VELIA_METER_TEST_DATABASE_URL"):
        pytest.skip("Native PostgreSQL table-existence check")
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            chat.reserve(cur,101,"chat-fraction-revoke","paid",100,day=meter.utc_day())
            chat.settle(cur,101,"chat-fraction-revoke","paid",success=True,cost=Decimal("0.0003234"))
            assert paid_units(cur,101)==286
            cur.execute("UPDATE users SET token_balance=0 WHERE user_id=%s",(101,))
            assert meter.clear_paid_remainder(cur,101)==86
            assert meter.clear_paid_remainder(cur,101)==0
            assert paid_units(cur,101)==0
    c.close()


# Native real persistence + mocked provider test. It runs only in the
# dedicated isolated Railway CI database, never against production.
from test_velia_flash import postgres_chat

def test_persisted_flash_credit_wallet_and_idempotency(postgres_chat,monkeypatch):
    import json
    from db import database as db
    from services import velia_credit_chat as cm, velia_chat_service as chat
    from services import velia_quantum_service as quantum, velia_attachment_service as att
    from test_velia_quantum_chat import Client,Response
    proxy,connect=postgres_chat
    for k,v in {"VELIA_CHAT_ENABLED":"true","VELIA_FREE_API_TIERS_ENABLED":"true",
        "VELIA_FLASH_TIER_ROUTING_ENABLED":"1","VELIA_FLASH_TEXT_PROVIDER":"deepinfra",
        "VELIA_FLASH_DEEPINFRA_API_KEY":"fixture-deepinfra","VELIA_ZAI_API_KEY":"fixture-zai",
        "VELIA_CREDIT_METER_FLASH_ENABLED":"1","VELIA_FLASH_USER_DAILY_LIMIT":"30"}.items():
        monkeypatch.setenv(k,v)
    monkeypatch.delenv("VELIA_CHAT_BETA_USER_IDS",raising=False)
    monkeypatch.setattr(db,"get_connection",connect)
    monkeypatch.setattr(att,"get_connection",connect)
    monkeypatch.setattr(cm,"wallet_for_user",lambda user:"daily")
    att.ensure_velia_attachment_tables()
    with connect() as c, c.cursor() as cur:
        meter.ensure_tables(cur)
    wire=b"".join(("data: "+json.dumps(e)+"\n\n").encode() for e in [
        {"choices":[{"delta":{"content":"A synthetic answer."},"finish_reason":"stop"}]},
        {"choices":[],"usage":{"prompt_tokens":3000,"completion_tokens":100,"total_tokens":3100}}])+b"data: [DONE]\n\n"
    client=Client(Response(body=wire))
    monkeypatch.setattr(quantum.requests,"Session",lambda:client)
    cid=chat.create_conversation(77)["id"]
    first=proxy._attachment_persistence_send(77,cid,"Explain the difference between a list and a tuple.",
         idempotency_key="meter-real-turn-001",chat_mode="flash")
    assert first["ok"],first
    replay=proxy._attachment_persistence_send(77,cid,"Explain the difference between a list and a tuple.",
         idempotency_key="meter-real-turn-001",chat_mode="flash")
    assert replay["ok"] and replay["duplicate"] and len(client.calls)==1
    with connect() as c,c.cursor() as cur:
        assert meter.daily_balance(cur,77)["remaining_units"]==486
        cur.execute("SELECT COUNT(*) FROM velia_credit_meter_events WHERE wallet='daily'")
        assert cur.fetchone()[0]==1
        meter.reserve_daily(cur,77,"meter-exhaust-0001","flash",486)
    failed=proxy._attachment_persistence_send(77,cid,"Another distinct question",
         idempotency_key="meter-real-turn-002",chat_mode="flash")
    assert not failed["ok"] and failed["error"]=="daily_budget_exhausted"
    assert len(client.calls)==1


def test_agent_source_key_is_not_user_bearer(monkeypatch):
    from services import velia_agent_credit as agent
    monkeypatch.setenv("VELIA_METER_GATEWAY_KEY","A"*48)
    monkeypatch.setenv("VELIA_METER_BROWSER_KEY","B"*48)
    assert agent.authenticate({"X-Velia-Meter-Source":"gateway","Authorization":"Bearer "+"A"*48})=="gateway"
    assert agent.authenticate({"X-Velia-Meter-Source":"browser","Authorization":"Bearer "+"A"*48}) is None
    assert agent.authenticate({"X-Velia-Meter-Source":"gateway","Authorization":"Bearer user-token"}) is None
    assert agent.authenticate({"Authorization":"Bearer "+"A"*48}) is None


def test_agent_multi_call_round_once_and_share_daily_wallet(database):
    from services import velia_agent_credit as agent
    c=database();ref=str(uuid.uuid4());base={"owner":101,"ref":ref}
    with c:
        with c.cursor() as cur:
            agent.ensure_tables(cur)
            wallet=lambda _: "daily"
            req={**base,"sequence":1,"route":"flash_deepinfra","input_bytes":1500,"output_cap":2048}
            assert agent.apply(cur,"gateway","reserve",req,wallet_resolver=wallet)["reserved"]
            with pytest.raises(meter.MeterError,match="operation_conflict"):
                agent.apply(cur,"gateway","reserve",req,wallet_resolver=wallet)
            with pytest.raises(meter.MeterError,match="operation_conflict"):
                agent.apply(cur,"browser","observe",{**base,"sequence":1,"usage":{"input":3000,"output":100}},wallet_resolver=wallet)
            agent.apply(cur,"gateway","observe",{**base,"sequence":1,"usage":{"input":3000,"output":100}},wallet_resolver=wallet)
            agent.apply(cur,"gateway","reserve",{**req,"sequence":2},wallet_resolver=wallet)
            agent.apply(cur,"gateway","observe",{**base,"sequence":2,"usage":{"input":3000,"output":100}},wallet_resolver=wallet)
            agent.apply(cur,"gateway","finish",{**base,"success":True},wallet_resolver=wallet)
            assert meter.daily_balance(cur,101)["remaining_units"]==473  # .0006468, once => 27
            assert agent.apply(cur,"gateway","finish",{**base,"success":True},wallet_resolver=wallet)["duplicate"]
            meter.reserve_daily(cur,101,"ordinary-shared-001","flash",30)
            assert meter.daily_balance(cur,101)["remaining_units"]==443
    c.close()


def test_agent_paid_and_failed_release(database):
    from services import velia_agent_credit as agent
    c=database()
    with c:
        with c.cursor() as cur:
            agent.ensure_tables(cur)
            base={"owner":102,"ref":str(uuid.uuid4())};msg={**base,"sequence":1,"route":"flash_luna","input_bytes":1500,"output_cap":1024}
            agent.apply(cur,"browser","reserve",msg,wallet_resolver=lambda _:"paid")
            agent.apply(cur,"browser","observe",{**base,"sequence":1,"usage":{"input":3000,"output":100}},wallet_resolver=lambda _:"paid")
            agent.apply(cur,"browser","finish",{**base,"success":True},wallet_resolver=lambda _:"paid")
            assert paid_units(cur,102)==485
            base={"owner":102,"ref":str(uuid.uuid4())}
            agent.apply(cur,"browser","reserve",{**msg,**base},wallet_resolver=lambda _:"paid")
            agent.apply(cur,"browser","finish",{**base,"success":False},wallet_resolver=lambda _:"paid")
            assert paid_units(cur,102)==485
            # Owner exemption never creates a hold and pays nothing.
            assert agent.apply(cur,"browser","reserve",{**msg,"ref":str(uuid.uuid4())},wallet_resolver=lambda _:None)["exempt"]
    c.close()


@pytest.mark.parametrize("fee",[10,20])
def test_voice_fixed_tariff_separates_cost_from_charge(database,monkeypatch,fee):
    from services import velia_credit_chat as chat
    monkeypatch.setenv("VELIA_CREDIT_METER_FLASH_ENABLED","true")
    monkeypatch.setenv("VELIA_CREDIT_METER_VOICE_UNITS",str(fee))
    c=database()
    with c:
        with c.cursor() as cur:
            chat.reserve_voice(cur,101,"voice-shared-0001","daily",day=meter.utc_day())
            assert meter.daily_balance(cur,101)["remaining_units"]==500-fee
            assert chat.settle_voice(cur,101,"voice-shared-0001","daily",success=True,actual_cost=None)["charged_units"]==fee
            assert not chat.settle_voice(cur,101,"voice-shared-0001","daily",success=True,actual_cost=None)["new"]
            cur.execute("SELECT estimated_cost_usd FROM velia_credit_meter_events WHERE operation_ref=%s",("voice-shared-0001",))
            assert cur.fetchone()[0] is None
            chat.reserve_voice(cur,102,"voice-paid-fail-0001","paid",day=meter.utc_day())
            chat.settle_voice(cur,102,"voice-paid-fail-0001","paid",success=False,actual_cost=None)
            assert paid_units(cur,102)==500
    c.close()


def test_persisted_voice_charges_one_reply_not_replay(postgres_chat,monkeypatch):
    from services import velia_credit_chat as cm, velia_chat_service as chat
    from services import velia_quantum_service as quantum, velia_attachment_service as att
    proxy,connect=postgres_chat
    for k,v in {"VELIA_CHAT_ENABLED":"true","VELIA_FREE_API_TIERS_ENABLED":"true",
        "VELIA_ZAI_API_KEY":"fixture-zai","VELIA_CREDIT_METER_FLASH_ENABLED":"1",
        "VELIA_CREDIT_METER_VOICE_UNITS":"20","VELIA_FLASH_USER_DAILY_LIMIT":"30"}.items():
        monkeypatch.setenv(k,v)
    monkeypatch.delenv("VELIA_CHAT_BETA_USER_IDS",raising=False)
    monkeypatch.setattr(att,"get_connection",connect)
    monkeypatch.setattr(cm,"wallet_for_user",lambda user:"daily")
    att.ensure_velia_attachment_tables()
    with connect() as c, c.cursor() as cur:
        meter.ensure_tables(cur)
    calls=[]
    def fake(*args,**kw):
        calls.append(kw["voice_turn"])
        return {"ok":True,"text":"Test spoken response preparation.","provider":"velia-flash",
            "model":"velia-flash","estimated_cost_usd":0.0,"usage":{}}
    monkeypatch.setattr(quantum,"generate",fake)
    from services import velia_superagent_chat_service as superagent
    monkeypatch.setattr(superagent,"route_free",lambda *a,**k:None)
    cid=chat.create_conversation(77)["id"]
    for _ in range(2):
        first=proxy._attachment_persistence_send(77,cid,"Prepare a spoken response.",
             idempotency_key="voice-meter-real-001",chat_mode="flash",voice_turn=True)
        assert first["ok"],first
    assert first["duplicate"] and calls==[True]
    with connect() as c,c.cursor() as cur:
        assert meter.daily_balance(cur,77)["remaining_units"]==480


def test_byok_tariff_preview_and_active(monkeypatch):
    from services import velia_byok_credit as byok
    for key in ("VELIA_CREDIT_METER_FLASH_ENABLED","VELIA_CREDIT_METER_FLASH_PAID_ENABLED"):
        monkeypatch.setenv(key,"1")
    monkeypatch.delenv("VELIA_CREDIT_METER_BYOK_ENABLED",raising=False)
    assert byok.tariff()["status"]=="preview"
    monkeypatch.setenv("VELIA_CREDIT_METER_BYOK_ENABLED","1")
    assert byok.tariff()=={"status":"active","enforced":True,
        "reply_credits":{"free":"0.05","plus":"0.03","pro":"0.02","max":"0.02"},
        "discounts":{"free":0,"plus":30,"pro":50,"max":50}}


@pytest.mark.parametrize("plan,units,wallet",[("free",5,"daily"),("plus",3,"paid"),("pro",2,"paid"),("max",2,"paid")])
def test_byok_service_fee_is_shared_fixed_and_not_provider_cost(database,plan,units,wallet):
    from services import velia_byok_credit as byok
    from services import velia_credit_chat as chat
    c=database()
    with c:
        with c.cursor() as cur:
            ref=str(uuid.uuid4());data={"owner":101,"ref":ref}
            plan_for=lambda _:plan
            reserve=byok.apply(cur,"reserve",data,plan_resolver=plan_for)
            assert reserve["reply_credits"]==meter.credits(units)
            with pytest.raises(meter.MeterError,match="operation_conflict"):
                byok.apply(cur,"reserve",data,plan_resolver=plan_for)
            if wallet=="daily":
                assert meter.daily_balance(cur,101)["remaining_units"]==500-units
                with pytest.raises(meter.MeterError,match="daily_budget_exhausted"):
                    chat.reserve(cur,101,"byok-shared-hold-001",wallet,496,day=meter.utc_day())
            else:
                assert chat._pending_held(cur,101,"")==units and paid_units(cur,101)==300
            done=byok.apply(cur,"finish",{**data,"success":True},plan_resolver=lambda _: "free")
            assert done["charged_credits"]==meter.credits(units) and done["state"]=="settled"
            assert byok.apply(cur,"finish",{**data,"success":True})["duplicate"]
            assert meter.daily_balance(cur,101)["remaining_units"]==500-(units if wallet=="daily" else 0)
            assert paid_units(cur,101)==300-(units if wallet=="paid" else 0)
            cur.execute("SELECT action,estimated_cost_usd,observed_units FROM velia_credit_meter_events WHERE operation_ref=%s",(ref,))
            assert cur.fetchone()==("byok_text",None,None)
    c.close()


def test_byok_failed_expired_owner_and_spoofed_requests(database):
    from services import velia_byok_credit as byok
    c=database()
    with c:
        with c.cursor() as cur:
            data={"owner":102,"ref":str(uuid.uuid4())}
            assert byok.apply(cur,"reserve",data,plan_resolver=lambda _:None)["exempt"]
            assert paid_units(cur,102)==500
            with pytest.raises(meter.MeterError,match="invalid_meter_request"):
                byok.apply(cur,"reserve",{**data,"plan":"max"},plan_resolver=lambda _:"free")
            byok.apply(cur,"reserve",data,plan_resolver=lambda _:"plus")
            with pytest.raises(meter.MeterError,match="operation_not_found"):
                byok.apply(cur,"finish",{**data,"owner":101,"success":True})
            assert byok.apply(cur,"finish",{**data,"success":False})["state"]=="released"
            assert paid_units(cur,102)==500
            data["ref"]=str(uuid.uuid4())
            byok.apply(cur,"reserve",data,plan_resolver=lambda _:"free")
            cur.execute("UPDATE velia_credit_meter_events SET updated_at=%s WHERE operation_ref=%s",("2000-01-01",data["ref"]))
            byok.expire(cur,102)
            assert meter.daily_balance(cur,102)["remaining_units"]==500
            assert byok.apply(cur,"finish",{**data,"success":True})["state"]=="released"
    c.close()


def test_byok_http_accepts_only_gateway_and_explicit_preview(monkeypatch):
    import asyncio
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from services import velia_byok_credit as byok
    monkeypatch.setenv("VELIA_METER_GATEWAY_KEY","A"*48)
    monkeypatch.setenv("VELIA_METER_BROWSER_KEY","B"*48)
    monkeypatch.delenv("VELIA_CREDIT_METER_BYOK_ENABLED",raising=False)
    async def exercise():
        app=web.Application();byok.setup_routes(app)
        async with TestClient(TestServer(app)) as c:
            url="/internal/velia-credit/byok/reserve";data={"owner":101,"ref":str(uuid.uuid4())}
            gateway={"X-Velia-Meter-Source":"gateway","Authorization":"Bearer "+"A"*48}
            browser={"X-Velia-Meter-Source":"browser","Authorization":"Bearer "+"B"*48}
            assert (await c.post(url,json=data,headers=browser)).status==401
            assert (await c.post(url,json=data)).status==401
            assert (await c.post(url,json={**data,"price":0},headers=gateway)).status==400
            response=await c.post(url,json=data,headers=gateway)
            assert await response.json()=={"ok":True,"preview":True}
    asyncio.run(exercise())

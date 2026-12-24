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
    def fetchone(self): return self.cur.fetchone()
    def execute(self,statement,args=None):
        if statement.startswith("SELECT pg_advisory_xact_lock"):
            return self.cur.execute("SELECT 1")
        statement=statement.replace("%s","?").replace(" FOR UPDATE","").replace("NOW()","CURRENT_TIMESTAMP")
        return self.cur.execute(statement,tuple(str(v) if isinstance(v,Decimal) else v for v in (args or ())))


class SqliteConn:
    def __init__(self,path): self.conn=sqlite3.connect(path,isolation_level=None,timeout=10)
    def cursor(self): return SqliteCursor(self.conn.cursor())
    def __enter__(self): self.conn.execute("BEGIN IMMEDIATE");return self
    def __exit__(self,typ,*_): self.conn.rollback() if typ else self.conn.commit()
    def close(self): self.conn.close()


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

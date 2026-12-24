"""Central, authenticated Agent cost admission; no prompts or external identities.

Gateway and Browser Core each use a dedicated server credential. Only their
verified calls can quote usage, record a completed provider call, or settle an
operation. User-supplied prices/plan flags are never accepted.
"""
from datetime import datetime,timezone
from decimal import Decimal
import asyncio
import hmac
import json
import os
import re
from aiohttp import web
from services import velia_credit_meter as ledger, velia_credit_chat as chat

SOURCES={"gateway":"VELIA_METER_GATEWAY_KEY","browser":"VELIA_METER_BROWSER_KEY"}
UUID=re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}\Z")
KEY=re.compile(r"[A-Za-z0-9_-]{40,128}\Z")
MAX_CALLS=16

def enabled():
    return os.getenv("VELIA_CREDIT_METER_AGENT_ENABLED","").lower() in {"1","true","yes","on"}

def ensure_tables(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS velia_agent_credit_operations (
        owner_id BIGINT NOT NULL, operation_ref TEXT NOT NULL, source TEXT NOT NULL,
        wallet TEXT NOT NULL CHECK(wallet IN ('daily','paid','exempt')),
        day_utc TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','finished')),
        sequence INTEGER NOT NULL DEFAULT 0, pending_route TEXT,
        observed_cost NUMERIC(24,12) NOT NULL DEFAULT 0, unknown BOOLEAN NOT NULL DEFAULT FALSE,
        touched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY(owner_id,operation_ref))""")

def authenticate(headers):
    source=headers.get("X-Velia-Meter-Source")
    env=SOURCES.get(source)
    value=os.getenv(env,"") if env else ""
    auth=headers.get("Authorization","")
    if not KEY.fullmatch(value) or not isinstance(auth,str):
        return None
    return source if hmac.compare_digest(auth,"Bearer "+value) else None

def strict_int(value,low,high):
    if type(value) is not int or not low<=value<=high:
        raise ledger.MeterError("invalid_meter_request")
    return value

def _quote(route,inp,out):
    pair=chat.RATES.get(route)
    if pair is None:
        raise ledger.MeterError("credit_meter_unpriced_provider")
    return (Decimal(strict_int(inp,1,250000)+512)*pair[0]+Decimal(strict_int(out,1,8192))*pair[1])/1_000_000

def _actual(route,usage):
    if usage is None:
        return None
    if not isinstance(usage,dict) or set(usage)!={"input","output"}:
        raise ledger.MeterError("invalid_meter_request")
    pair=chat.RATES.get(route)
    if pair is None:
        raise ledger.MeterError("credit_meter_unpriced_provider")
    return (Decimal(strict_int(usage["input"],1,10_000_000))*pair[0]+Decimal(strict_int(usage["output"],0,1_000_000))*pair[1])/1_000_000

def row(cur):
    value=cur.fetchone()
    return dict(zip([col[0] for col in cur.description],value)) if value is not None else None

def _load(cur,owner,ref):
    cur.execute("""SELECT owner_id,operation_ref,source,wallet,day_utc,state,sequence,pending_route,observed_cost,unknown
      FROM velia_agent_credit_operations WHERE owner_id=%s AND operation_ref=%s FOR UPDATE""",(owner,ref))
    return row(cur)

def finish(cur,op,*,success):
    if op["state"]=="finished":
        return {"ok":True,"duplicate":True}
    if op["wallet"]!="exempt":
        result=chat.settle(cur,op["owner_id"],op["operation_ref"],op["wallet"],action="agent",
                          success=success,cost=None if op["unknown"] or op["pending_route"] else op["observed_cost"])
        if result and result.get("over_quote"):
            import logging
            logging.getLogger(__name__).warning("VELIA_AGENT_METER_OVER_QUOTE")
    cur.execute("""UPDATE velia_agent_credit_operations SET state='finished',pending_route=NULL,touched_at=NOW()
        WHERE owner_id=%s AND operation_ref=%s""",(op["owner_id"],op["operation_ref"]))
    return {"ok":True}

def expire(cur,owner):
    cur.execute("""SELECT owner_id,operation_ref,source,wallet,day_utc,state,sequence,pending_route,observed_cost,unknown
      FROM velia_agent_credit_operations WHERE owner_id=%s AND state='pending'
      AND touched_at<NOW()-INTERVAL '30 minutes' FOR UPDATE SKIP LOCKED""",(owner,))
    names=[col[0] for col in cur.description]
    for val in cur.fetchall():
        finish(cur,dict(zip(names,val)),success=False)

def apply(cur,source,operation,data,*,wallet_resolver=chat.wallet_for_user):
    if not isinstance(data,dict):
        raise ledger.MeterError("invalid_meter_request")
    fields={"owner","ref"}|({"route","input_bytes","output_cap","sequence"} if operation=="reserve" else
                          {"usage","sequence"} if operation=="observe" else {"success"})
    if set(data)!=fields:
        raise ledger.MeterError("invalid_meter_request")
    owner=strict_int(data["owner"],1,2**63-1)
    ref=data["ref"]
    if not isinstance(ref,str) or not UUID.fullmatch(ref):
        raise ledger.MeterError("invalid_meter_request")
    # Lock only metadata for this operation. The underlying wallet functions
    # lock the common daily budget or legacy paid user balance.
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(f"agent-meter:{owner}:{ref}",))
    op=_load(cur,owner,ref)
    if op and op["source"]!=source:
        raise ledger.MeterError("operation_conflict")
    if operation=="reserve":
        route=data["route"];seq=strict_int(data["sequence"],1,MAX_CALLS)
        if not isinstance(route,str):
            raise ledger.MeterError("invalid_meter_request")
        quote=_quote(route,data["input_bytes"],data["output_cap"])
        if op is None:
            expire(cur,owner)
            wallet=wallet_resolver(owner)
            if wallet is None: return {"ok":True,"exempt":True}
            if seq!=1:raise ledger.MeterError("operation_conflict")
            day=ledger.utc_day()
            cur.execute("""INSERT INTO velia_agent_credit_operations(owner_id,operation_ref,source,wallet,day_utc,state)
                VALUES(%s,%s,%s,%s,%s,'pending')""",(owner,ref,source,wallet,day))
            op=_load(cur,owner,ref)
        if op["state"]!="pending" or op["pending_route"] or op["sequence"]+1!=seq or op["unknown"]:
            raise ledger.MeterError("operation_conflict")
        # Never authorize Luna for a Free user, even if a stale gateway
        # session believes they have a paid subscription.
        if route=="flash_luna" and op["wallet"]!="paid":
            raise ledger.MeterError("plan_upgrade_required")
        units=ledger.units_for_cost(Decimal(op["observed_cost"])+quote)
        chat.reserve(cur,owner,ref,op["wallet"],units,day=op["day_utc"],action="agent")
        cur.execute("""UPDATE velia_agent_credit_operations SET sequence=%s,pending_route=%s,touched_at=NOW()
            WHERE owner_id=%s AND operation_ref=%s""",(seq,route,owner,ref))
        return {"ok":True,"reserved":True}
    if op is None:
        raise ledger.MeterError("operation_not_found")
    if operation=="finish":
        if type(data["success"]) is not bool:
            raise ledger.MeterError("invalid_meter_request")
        return finish(cur,op,success=data["success"])
    seq=strict_int(data["sequence"],1,MAX_CALLS)
    if op["state"]!="pending" or seq!=op["sequence"] or not op["pending_route"]:
        raise ledger.MeterError("operation_conflict")
    cost=_actual(op["pending_route"],data["usage"])
    cur.execute("""UPDATE velia_agent_credit_operations SET observed_cost=observed_cost+%s,
         unknown=unknown OR %s,pending_route=NULL,touched_at=NOW()
         WHERE owner_id=%s AND operation_ref=%s""",(cost or Decimal(0),cost is None,owner,ref))
    return {"ok":True}

def process(source,operation,data):
    from db.database import get_connection
    conn=get_connection()
    try:
        with conn.cursor() as cur:
            result=apply(cur,source,operation,data)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:conn.close()

def setup_routes(app):
    async def api(request):
        source=authenticate(request.headers)
        if not enabled() or not source:
            return web.json_response({"ok":False,"error":"unauthorized"},status=401)
        op=request.match_info["operation"]
        if op not in {"reserve","observe","finish"}:
            return web.json_response({"ok":False,"error":"invalid_meter_request"},status=400)
        if request.content_length is not None and request.content_length>2048:
            return web.json_response({"ok":False,"error":"invalid_meter_request"},status=413)
        try:
            raw=await request.content.readexactly(request.content_length) if request.content_length is not None else await request.content.read(2049)
            if len(raw)>2048:raise ValueError()
            data=json.loads(raw)
            return web.json_response(await asyncio.to_thread(process,source,op,data))
        except ledger.MeterError as e:
            code=str(e);status=402 if code in {"daily_budget_exhausted","insufficient_credits"} else 403 if code=="plan_upgrade_required" else 409 if code in {"operation_conflict","operation_not_found"} else 400
            return web.json_response({"ok":False,"error":code},status=status)
        except (ValueError,asyncio.IncompleteReadError):
            return web.json_response({"ok":False,"error":"invalid_meter_request"},status=400)
        except Exception:
            return web.json_response({"ok":False,"error":"credit_meter_unavailable"},status=503)
    app.router.add_post("/internal/velia-credit/agent/{operation}",api)

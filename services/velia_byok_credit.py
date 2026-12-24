"""User-funded OpenRouter text: the authority charges only VELIA service credits.

The gateway has authenticated the web session and account-scoped external
credential. No prompt, model name, provider key, plan or price comes to this
route. The user, Browser Core, and provider cannot call it directly.
"""
import asyncio
import json
import os
from aiohttp import web
from services import velia_agent_credit as agent, velia_credit_chat as chat, velia_credit_meter as ledger

# The wallet's real resolution is one hundredth; round downward for the user.
# Plus/Pro/Max therefore receive at least the advertised 30%/50% discount.
UNITS={"free":5,"plus":3,"pro":2,"max":2}
DISCOUNTS={"free":0,"plus":30,"pro":50,"max":50}
ACTION="byok_text"


def enabled():
    return chat.paid_enabled() and os.getenv("VELIA_CREDIT_METER_BYOK_ENABLED","").strip().lower() in {"1","true","on","yes"}


def tariff():
    active=enabled()
    return {"status":"active" if active else "preview","enforced":active,
            "reply_credits":{key:ledger.credits(value) for key,value in UNITS.items()},
            "discounts":dict(DISCOUNTS)}


def plan_for(owner):
    from services.velia_admin_security_service import is_admin_user
    from services.velia_plan_policy import verified_plan
    if is_admin_user(owner):
        return None
    plan,known=verified_plan(owner)
    if not known or plan not in UNITS:
        raise ledger.MeterError("credit_meter_unavailable")
    return plan


def _lock(cur, owner):
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(f"byok-meter:{owner}",))


def _settle(cur,owner,ref,wallet,success):
    # External model usage is paid by the user's provider account, never a
    # VELIA cloud-cost estimate or a purported cash receipt.
    return chat.settle_fixed(cur,owner,ref,wallet,action=ACTION,success=success,actual_cost=None)


def _expire_locked(cur,owner):
    # All BYOK operations for an owner are serialized prior to common wallet
    # locking. Completed provider requests have a 75-second gateway deadline;
    # this separate 30-minute lease releases a crashed gateway's reservation.
    cur.execute("""SELECT operation_ref,wallet FROM velia_credit_meter_events
       WHERE owner_id=%s AND action='byok_text' AND admission_only=TRUE AND state='pending'
       AND updated_at<NOW()-INTERVAL '30 minutes'""",(owner,))
    for row in cur.fetchall():
        ref,wallet=(row["operation_ref"],row["wallet"]) if isinstance(row,dict) else row
        _settle(cur,owner,ref,wallet,False)


def expire(cur,owner):
    _lock(cur,owner)
    _expire_locked(cur,owner)


def apply(cur,operation,data,*,plan_resolver=plan_for):
    if not isinstance(data,dict) or operation not in {"reserve","finish"} or set(data)!=({"owner","ref"} if operation=="reserve" else {"owner","ref","success"}):
        raise ledger.MeterError("invalid_meter_request")
    owner=agent.strict_int(data["owner"],1,2**63-1)
    ref=data["ref"]
    if not isinstance(ref,str) or not agent.UUID.fullmatch(ref):
        raise ledger.MeterError("invalid_meter_request")
    _lock(cur,owner)
    cur.execute("""SELECT wallet,action FROM velia_credit_meter_events
       WHERE owner_id=%s AND operation_ref=%s""",(owner,ref))
    existing=cur.fetchall()
    if operation=="reserve":
        if existing:
            raise ledger.MeterError("operation_conflict")
        _expire_locked(cur,owner)
        plan=plan_resolver(owner)
        if plan is None:
            return {"ok":True,"exempt":True}
        if plan not in UNITS:
            raise ledger.MeterError("credit_meter_unavailable")
        wallet="daily" if plan=="free" else "paid"
        chat.reserve(cur,owner,ref,wallet,UNITS[plan],day=ledger.utc_day(),action=ACTION)
        return {"ok":True,"reserved":True,"reply_credits":ledger.credits(UNITS[plan])}
    if type(data["success"]) is not bool:
        raise ledger.MeterError("invalid_meter_request")
    if len(existing)!=1:
        raise ledger.MeterError("operation_not_found" if not existing else "operation_conflict")
    row=existing[0]
    wallet,action=(row["wallet"],row["action"]) if isinstance(row,dict) else row
    if action!=ACTION or wallet not in {"daily","paid"}:
        raise ledger.MeterError("operation_conflict")
    result=_settle(cur,owner,ref,wallet,data["success"])
    if result is None:
        raise ledger.MeterError("operation_not_found")
    return {"ok":True,"duplicate":not result["new"],
            "charged_credits":ledger.credits(result["charged_units"]),"state":result["state"]}


def process(operation,data):
    from db.database import get_connection
    conn=get_connection()
    try:
        with conn.cursor() as cur:
            result=apply(cur,operation,data)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def setup_routes(app):
    async def api(request):
        if agent.authenticate(request.headers)!="gateway":
            return web.json_response({"ok":False,"error":"unauthorized"},status=401)
        op=request.match_info["operation"]
        try:
            raw=bytearray()
            async for chunk in request.content.iter_chunked(1024):
                raw.extend(chunk)
                if len(raw)>2048:
                    raise ValueError("invalid_meter_request")
            data=json.loads(raw)
            # Explicit authenticated preview supports staged rollout. Finish
            # remains available for existing holds even after a flag disable.
            if op=="reserve" and not enabled():
                if (not isinstance(data,dict) or set(data)!={"owner","ref"}
                    or type(data["owner"]) is not int or not 0<data["owner"]<2**63
                    or not isinstance(data["ref"],str) or not agent.UUID.fullmatch(data["ref"])):
                    raise ValueError("invalid_meter_request")
                return web.json_response({"ok":True,"preview":True})
            return web.json_response(await asyncio.to_thread(process,op,data))
        except ledger.MeterError as exc:
            code=str(exc)
            status=402 if code in {"daily_budget_exhausted","insufficient_credits"} else 409 if code in {"operation_conflict","operation_not_found"} else 503 if code=="credit_meter_unavailable" else 400
            return web.json_response({"ok":False,"error":code},status=status)
        except (ValueError,TypeError,RecursionError):
            return web.json_response({"ok":False,"error":"invalid_meter_request"},status=400)
        except Exception:
            return web.json_response({"ok":False,"error":"credit_meter_unavailable"},status=503)
    app.router.add_post(r"/internal/velia-credit/byok/{operation:reserve|finish}",api)

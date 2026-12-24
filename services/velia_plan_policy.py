"""Single account-authority catalogue for the approved tariff design.

Describes the target feature matrix separately from active billing.
No plan or client-supplied flag can activate a charge.
"""
from services.velia_creem_billing import PLANS, RANK
from services.velia_credit_meter import DAILY_UNITS, credits

FEATURES = {
    "chat": ("standard",)*4,
    "voice": ("standard",)*4,
    "vision_documents": ("standard",)*4,
    "agent": ("basic","full","advanced","advanced"),
    "medical_nutrition_finance": ("standard",)*4,
    "travel": ("standard",)*4,
    "integrations": ("basic","full","full","full"),
    "research_it": ("basic","full","deep","deep"),
    "deepalpha": ("basic","full","advanced","advanced"),
    "subchats_mini_agents": ("standard",)*4,
    "scheduled_tasks": ("unavailable","standard","advanced","priority"),
    "quantum_pro": ("unavailable","credits","credits","credits"),
}

def design(plan):
    code = plan if isinstance(plan,str) and plan in RANK else "free"
    rank=RANK[code]
    from services import velia_credit_chat as chat_meter
    return {
        "version":"2026-12-24.1",
        "status":"active" if enabled() else "preview",
        "enforced":enabled(),
        "active_restrictions":access_for_plan(code)["actions"] if enabled() else {},
        "plan_code":code,
        "features":{key: levels[rank] for key,levels in FEATURES.items()},
        "daily_free_credits":credits(DAILY_UNITS) if rank==0 else None,
        "monthly_paid_credits":PLANS[code]["credits"] if rank else None,
        "paid_balance_rolls_over":True,
        "daily_free_rolls_over":False,
        "company_wallet_separate":True,
        "billing_activation_pending":True,
        "flash_text_daily_active":chat_meter.enabled(),
        "flash_text_paid_active":chat_meter.paid_enabled(),
        "voice_reply_credits":credits(chat_meter.voice_units()) if chat_meter.voice_enabled() else None,
        "agent_credit_api_active":__import__("services.velia_agent_credit",fromlist=["enabled"]).enabled(),
    }

def catalog():
    return [design(code) for code in ("free","plus","pro","max")]

# Server-side admission policy; never rely on an untrusted client's plan.
import os
import re
import time
import threading
from services.velia_admin_security_service import is_admin_user

MIN_RANK={
    "premium_models":1, "scheduled_tasks":1, "research_synthesis":1, "integrations_write":1,
    "research_autonomy":2, "it_reviews":1, "it_autopilot":2,
    "deepalpha_news":2,
}

def enabled():
    return os.getenv("VELIA_PLAN_ACCESS_ENABLED","").strip().lower() in {"1","true","yes","on"}

def access_for_plan(plan, *, owner=False, authoritative=True, enforced=None):
    rank=RANK.get(plan,0) if isinstance(plan,str) else 0
    active=enabled() if enforced is None else bool(enforced)
    from services import velia_credit_chat as chat_meter
    from services import velia_byok_credit as byok
    bill_byok=bool(byok.enabled() and authoritative and not owner)
    return {"enforced":active,"plan_code":plan if isinstance(plan,str) and plan in RANK else "free",
            "owner":owner is True,"authoritative":authoritative is True,
            "byok_tariff_active":byok.enabled(),"byok_meter":bill_byok,"byok_reply_credits":credits(byok.UNITS.get(plan if isinstance(plan,str) else "",5)) if bill_byok else None,
            "flash_text_meter":bool(chat_meter.enabled() and active and authoritative and not owner and (rank==0 or chat_meter.paid_enabled())),
            "voice_reply_credits":credits(chat_meter.voice_units()) if chat_meter.voice_enabled() and not owner else None,
            "agent_meter":__import__("services.velia_agent_credit",fromlist=["enabled"]).enabled() and not owner,
            "actions":{feature:(not active or owner is True or authoritative is True and rank>=minimum)
                       for feature,minimum in MIN_RANK.items()}}

def verified_plan(user):
    """Read the two existing commerce authorities, without provider requests.
    No raw balance or client claim grants a subscription. An unavailable source
    does not elevate an account, but one independently verified paid plan suffices.
    """
    from db.database import get_connection
    from services.velia_creem_billing import BillingStore
    conn=get_connection(); plans=[]; available=0
    try:
        with conn.cursor() as cur:
            try:
                cur.execute("SET LOCAL statement_timeout='1000ms'")
                cur.execute("SELECT plan_code FROM velia_user_commercial_state WHERE user_id=%s AND subscription_until>NOW()",(user,))
                row=cur.fetchone()
                if row and row[0] in RANK: plans.append(row[0])
                available+=1
            except Exception:
                conn.rollback()
            try:
                cur.execute("SET LOCAL statement_timeout='1000ms'")
                row=BillingStore().effective(cur,user)
                if row and row["plan"] in RANK: plans.append(row["plan"])
                available+=1
            except Exception:
                conn.rollback()
        plan=max(plans,key=RANK.get,default="free")
        return plan,bool(available==2 or RANK[plan]>0)
    finally:conn.close()

# Only short-lived negative display results are cached, never permission to
# start paid work. A newly paid account may need one refresh after three seconds.
_negative_display={}
_cache_lock=threading.Lock()
def for_user(user, *, display_only=False):
    if not enabled(): return access_for_plan("free",enforced=False)
    if is_admin_user(user): return access_for_plan("max",owner=True)
    if display_only:
        with _cache_lock:
            if _negative_display.get(user,0)>time.monotonic():
                return access_for_plan("free")
    try: plan,known=verified_plan(user)
    except Exception: plan,known="free",False
    if display_only and known and plan=="free":
        with _cache_lock:
            if len(_negative_display)>=4096: _negative_display.clear()
            _negative_display[user]=time.monotonic()+3
    return access_for_plan(plan,authoritative=known)

def denied(user, feature):
    if feature not in MIN_RANK: raise ValueError("unknown_plan_action")
    access=for_user(user)
    if access["actions"][feature]: return None
    return "plan_upgrade_required" if access["authoritative"] else "plan_access_unavailable"

# Canonical mobile routes. Read, delete, cancel, pause, disable and data export
# stay available after downgrade. Only starting new advanced work is blocked.
PATTERNS=(
    ("scheduled_tasks",r"/mobile-api/v1/(?:agent/schedules(?:/[^/]+/enable)?|autoloop/rules(?:/[^/]+/(?:enable|events))?|conversations/[^/]+/tasks|background-tasks(?:/[^/]+/(?:revise|answer))?)"),
    ("research_synthesis",r"/mobile-api/v1/research/missions/[^/]+/(?:synthesize|reports)"),
    ("research_autonomy",r"/mobile-api/v1/research/(?:missions/[^/]+/(?:runs|systematic-reviews)|claims/[^/]+/(?:meta-analysis|meta-studies)|systematic-reviews/[^/]+/(?:search|evidence-graph|living-scan|living-watch)|living-scans/[^/]+/reassessment)"),
    ("it_reviews",r"/mobile-api/v1/developer/projects/[^/]+/(?:pr-reviews(?:/[^/]+/publish)?|test-runs)"),
    ("it_autopilot",r"/mobile-api/v1/developer/autopilot/missions(?:/[^/]+/(?:activate|tasks))?"),
    ("it_autopilot",r"/mobile-api/v1/developer/factory/(?:runs(?:/[^/]+/(?:advance|clarifications))?|workspaces/[^/]+/executions(?:/[^/]+/(?:tick|resume|validate-integration))?)"),
)

def protected_action(method,path):
    if method not in {"POST","PUT","PATCH"}: return None
    for feature,pattern in PATTERNS:
        if re.fullmatch(pattern,path): return feature
    return None

def install_middleware(app, authenticate):
    import asyncio
    from aiohttp import web
    @web.middleware
    async def gate(request,handler):
        if not enabled(): return await handler(request)
        feature=protected_action(request.method,request.path)
        # Selected model on the mobile write route is checked even for alternate
        # chat wrappers. The parsed body is cached in aiohttp for the handler.
        if request.method=="POST" and re.fullmatch(r"/mobile-api/v1/conversations/[^/]+/messages(?:/stream)?",request.path):
            if request.content_length is not None and request.content_length>2*1024*1024:
                return web.json_response({"ok":False,"error":"request_too_large"},status=413)
            try: data=await request.json()
            except web.HTTPRequestEntityTooLarge: raise
            except Exception: data=None
            if isinstance(data,dict) and data.get("chat_mode","pro") in {"pro","quantum"}:
                feature="premium_models"
        if feature:
            account=await asyncio.to_thread(authenticate,request)
            if not account:return web.json_response({"ok":False,"error":"unauthorized"},status=401)
            reason=await asyncio.to_thread(denied,int(account["user_id"]),feature)
            if reason:return web.json_response({"ok":False,"error":reason,"feature":feature},status=403 if reason=="plan_upgrade_required" else 503)
        return await handler(request)
    app.middlewares.append(gate)

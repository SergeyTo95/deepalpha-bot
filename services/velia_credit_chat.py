"""Metered ordinary Flash admissions in the authoritative API database.

Only server-priced text Flash calls are covered. Opaque providers and other
services keep their existing billing and limits. Paid admission holds do NOT
move the legacy integral balance into escrow: a concurrent refund or legacy
spend must never later be resurrected by returning reserved money.
"""
from contextvars import ContextVar
from contextlib import contextmanager
from decimal import Decimal
from datetime import datetime, timezone
import json
import logging
import os

from services import velia_credit_meter as ledger

LOG = logging.getLogger(__name__)
_ACTIVE = ContextVar("velia_metered_flash_action", default=None)

def enabled():
    return os.getenv("VELIA_CREDIT_METER_FLASH_ENABLED","").strip().lower() in {"1","true","yes","on"}

def paid_enabled():
    return enabled() and os.getenv("VELIA_CREDIT_METER_FLASH_PAID_ENABLED","").strip().lower() in {"1","true","yes","on"}

def eligible(*, mode, voice, nutrition, attachments):
    return enabled() and mode == "flash" and not (voice or nutrition or attachments)

def wallet_for_user(user):
    from services.velia_admin_security_service import is_admin_user
    from services.velia_plan_policy import verified_plan
    if is_admin_user(user):
        return None
    plan, authoritative = verified_plan(user)
    if not authoritative:
        raise ledger.MeterError("credit_meter_unavailable")
    return ("paid" if paid_enabled() else None) if plan != "free" else "daily"

# Same integral rates as the existing verified cloud configuration. Quote
# uncached input, with overhead and the configured output limit; settle using
# provider counters, once per successful user operation. No client price.
RATES = {
    "flash_deepinfra": (Decimal("0.098"), Decimal("0.294")),
    "flash_luna": (Decimal("0.10"), Decimal("0.50")),
}

def rates(config):
    if config.provider == "flash_qwen":
        return ((Decimal("0.029"), Decimal("0.287"))
                if os.getenv("VELIA_FLASH_QWEN_SCOPE","").strip().lower()=="global"
                else (Decimal("0.10"), Decimal("0.40")))
    return RATES.get(config.provider)

def provider_cost(config, usage):
    pair = rates(config)
    if pair is None or not isinstance(usage,dict):
        return None
    values = [usage.get("prompt_tokens"),usage.get("completion_tokens")]
    if any(type(v) is not int or v < 0 for v in values) or values[0] <= 0:
        return None
    return sum(Decimal(v)*r for v,r in zip(values,pair))/1_000_000

def quoted_cost(config, body):
    # Text-only UTF-8 upper estimate rather than assuming English chars/token.
    # The exact serialized context/tool definitions are bounded by the quote.
    # Provider counters can still exceed an estimate (e.g. provider overhead);
    # never charge a user above the admitted amount.
    pair = rates(config)
    if pair is None:
        raise ledger.MeterError("credit_meter_unpriced_provider")
    output = body.get("max_completion_tokens",body.get("max_tokens"))
    if type(output) is not int or not 0 < output <= config.max_tokens:
        raise ledger.MeterError("credit_meter_unpriced_provider")
    inp = len(json.dumps({"messages":body.get("messages",[]),"tools":body.get("tools",[])},
                         ensure_ascii=False,separators=(",",":")).encode("utf-8")) + 512
    return (Decimal(inp)*pair[0]+Decimal(output)*pair[1])/1_000_000

def _pending_held(cur, owner, ref):
    cur.execute("""SELECT COALESCE(SUM(reserved_units),0) FROM velia_credit_meter_events
        WHERE owner_id=%s AND wallet='paid' AND state='pending' AND admission_only=TRUE AND operation_ref<>%s""",(owner,ref))
    row=cur.fetchone()
    return int(next(iter(row.values())) if isinstance(row,dict) else row[0])

def reserve(cur, owner, ref, wallet, units, *, day, action="flash"):
    """Add/increase the one admission for this operation before each provider call."""
    ledger._validate(owner,ref,action,wallet)
    if wallet not in {"daily","paid"} or type(units) is not int or not 0 < units <= 100000:
        raise ledger.MeterError("invalid_quote")
    if wallet=="daily":
        ledger._lock_day(cur,owner,day)
    else:
        whole,rem=ledger._take_paid_lock(cur,owner)
    old=ledger._event(cur,owner,ref,wallet,lock=True)
    if old and (old["state"]!="pending" or old["action"]!=action or old["day_utc"]!=day):
        raise ledger.MeterError("operation_conflict")
    if old:
        cur.execute("""SELECT admission_only FROM velia_credit_meter_events
            WHERE owner_id=%s AND operation_ref=%s AND wallet=%s""",(owner,ref,wallet))
        row=cur.fetchone()
        if not (next(iter(row.values())) if isinstance(row,dict) else row[0]):
            raise ledger.MeterError("operation_conflict")
    held=old["reserved_units"] if old else 0
    units=max(units,held)
    if wallet=="daily":
        if units>ledger.daily_balance(cur,owner,day=day)["remaining_units"]+held:
            raise ledger.MeterError("daily_budget_exhausted")
    else:
        if units>whole*100+rem-_pending_held(cur,owner,ref):
            raise ledger.MeterError("insufficient_credits")
    if old:
        cur.execute("""UPDATE velia_credit_meter_events SET reserved_units=%s,updated_at=NOW()
            WHERE owner_id=%s AND operation_ref=%s AND wallet=%s AND state='pending'""",(units,owner,ref,wallet))
    else:
        cur.execute("""INSERT INTO velia_credit_meter_events
            (owner_id,operation_ref,wallet,day_utc,action,state,reserved_units,admission_only)
            VALUES(%s,%s,%s,%s,%s,'pending',%s,TRUE)""",(owner,ref,wallet,day,action,units))
    if cur.rowcount!=1:
        raise ledger.MeterError("operation_conflict")
    return units

def settle(cur,owner,ref,wallet,*,success,cost,action="flash"):
    """Settle in the same transaction as the completed assistant message."""
    old=ledger._event(cur,owner,ref,wallet)
    if old is None:
        return None
    if old["action"]!=action:
        raise ledger.MeterError("operation_conflict")
    if wallet=="daily":
        return ledger.settle_daily(cur,owner,ref,action,success=success,cost_usd=cost)
    whole,rem=ledger._take_paid_lock(cur,owner)
    old=ledger._event(cur,owner,ref,wallet,lock=True)
    if old["state"]!="pending":
        return {"new":False,**old}
    cur.execute("""SELECT admission_only FROM velia_credit_meter_events
        WHERE owner_id=%s AND operation_ref=%s AND wallet='paid'""",(owner,ref))
    row=cur.fetchone()
    if not (next(iter(row.values())) if isinstance(row,dict) else row[0]):
        raise ledger.MeterError("operation_conflict")
    observed=None if cost is None else ledger.units_for_cost(cost)
    charged=min(observed,old["reserved_units"]) if success and observed is not None else 0
    state="released" if not success else "unpriced" if observed is None else "settled"
    # Legacy debits and verified refunds are authoritative. Never recreate
    # revoked funds; if they have overtaken an admission, waive this charge.
    if charged>whole*100+rem-_pending_held(cur,owner,ref):
        state,charged="unpriced",0
        LOG.warning("VELIA_FLASH_METER_BALANCE_CHANGED")
    if charged:
        ledger._write_paid_balance(cur,owner,whole*100+rem-charged)
    cur.execute("""UPDATE velia_credit_meter_events SET state=%s,charged_units=%s,
        observed_units=%s,estimated_cost_usd=%s,updated_at=NOW()
        WHERE owner_id=%s AND operation_ref=%s AND wallet='paid' AND state='pending'""",
        (state,charged,observed,cost,owner,ref))
    return {"new":True,"state":state,"charged_units":charged,"observed_units":observed,
            "over_quote":observed is not None and observed>old["reserved_units"]}

class Action:
    def __init__(self, owner, ref, wallet, *, connect=None, now=None):
        self.owner,self.ref,self.wallet=owner,ref,wallet
        self.day=ledger.utc_day(now)
        self.total=Decimal(0)
        self.unknown=False
        self.hold=0
        self.connect=connect
    def before_call(self,config,body):
        if rates(config) is None:
            return
        # No paid provider may be called if admission cannot be verified.
        if self.unknown:
            raise ledger.MeterError("credit_meter_unavailable")
        quote=ledger.units_for_cost(self.total+quoted_cost(config,body))
        if not self.connect:
            from db.database import get_connection
            self.connect=get_connection
        conn=self.connect()
        try:
            with conn.cursor() as cur:
                self.hold=reserve(cur,self.owner,self.ref,self.wallet,quote,day=self.day)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    def after_call(self,config,usage):
        if rates(config) is None:
            # A reserve provider is neither a verified zero cost nor a priced call.
            self.unknown=True
            return
        value=provider_cost(config,usage)
        if value is None:
            self.unknown=True
        else:
            self.total+=value
    def finish(self,cur,*,success):
        if not self.hold:
            return None
        result=settle(cur,self.owner,self.ref,self.wallet,success=success,
                      cost=None if self.unknown else self.total)
        if result and result.get("over_quote"):
            LOG.warning("VELIA_FLASH_METER_OVER_QUOTE")
        return result

@contextmanager
def scope(action):
    token=_ACTIVE.set(action)
    try:
        yield
    finally:
        _ACTIVE.reset(token)

def before_call(config,body):
    current=_ACTIVE.get()
    if current:
        current.before_call(config,body)

def after_call(config,usage):
    current=_ACTIVE.get()
    if current:
        current.after_call(config,usage)

def status(owner, plan, *, is_owner=False):
    from db.database import get_connection
    from services import velia_byok_credit as byok
    conn=get_connection()
    try:
        if byok.enabled() and not is_owner:
            # A standalone transaction releases crashed gateway holds before reading balances.
            with conn.cursor() as cur:
                byok.expire(cur,owner)
            conn.commit()
        with conn.cursor() as cur:
            if plan=="free" and not is_owner:
                daily=ledger.daily_balance(cur,owner)
            else:
                daily=None
            cur.execute("""SELECT u.token_balance,COALESCE(w.remainder_units,0)
                FROM users u LEFT JOIN velia_credit_fractional_wallet w ON w.owner_id=u.user_id
                WHERE u.user_id=%s""",(owner,))
            row=cur.fetchone()
            if row is None:
                raise ledger.MeterError("invalid_owner")
            whole,frac=row
            available=max(0,int(whole or 0)*100+int(frac or 0)-_pending_held(cur,owner,""))
        return {"mode":"flash_text_only","enforced":not is_owner and (plan=="free" or paid_enabled()),
                "owner_exempt":is_owner,"paid_enforced":paid_enabled() and not is_owner,
                "paid_available_credits":ledger.credits(available),
                "daily_limit_credits":ledger.credits(daily["limit_units"]) if daily else None,
                "daily_remaining_credits":ledger.credits(daily["remaining_units"]) if daily else None,
                "day_utc":daily["day_utc"] if daily else None,
                "voice_reply_credits":ledger.credits(voice_units()) if voice_enabled() and not is_owner else None,
                "agent_meter":__import__("services.velia_agent_credit",fromlist=["enabled"]).enabled() and not is_owner}
    finally:
        conn.close()


def release_abandoned(cur,owner):
    # The calling dispatch holds the per-user generation lock. No in-flight
    # provider on this API path can still be producing a result. All past
    # terminal/abandoned messages release admission-only holds; never touch
    # legacy escrow or another owner's ledger.
    cur.execute("""SELECT e.operation_ref,e.wallet,e.action FROM velia_credit_meter_events e
        JOIN velia_messages m ON m.request_id=e.operation_ref AND m.user_id=e.owner_id
          AND m.role='assistant'
        WHERE e.owner_id=%s AND e.admission_only=TRUE AND e.state='pending' AND e.action IN ('flash','voice')
          AND m.status='error' AND m.error_code='generation_abandoned'""",(owner,))
    rows=cur.fetchall()
    for row in rows:
        ref,wallet,action=(row["operation_ref"],row["wallet"],row["action"]) if isinstance(row,dict) else row
        if action=="voice":settle_voice(cur,owner,ref,wallet,success=False,actual_cost=None)
        else:settle(cur,owner,ref,wallet,success=False,cost=None)


def voice_units():
    # The owner selects the explicit per-answer voice tariff. Unconfigured
    # service remains on legacy limits rather than inventing a price.
    value=os.getenv("VELIA_CREDIT_METER_VOICE_UNITS","").strip()
    return int(value) if enabled() and value in {"10","20"} else None

def voice_enabled():
    return voice_units() is not None

def reserve_voice(cur,owner,ref,wallet,*,day):
    units=voice_units()
    if units is None:
        raise ledger.MeterError("credit_meter_unavailable")
    return reserve(cur,owner,ref,wallet,units,day=day,action="voice")

def settle_voice(cur,owner,ref,wallet,*,success,actual_cost):
    """Explicit flat voice tariff; never charged per audio fragment."""
    return settle_fixed(cur,owner,ref,wallet,success=success,actual_cost=actual_cost,action="voice")

def settle_fixed(cur,owner,ref,wallet,*,success,actual_cost,action):
    """A pre-admitted service fee, not a provider-usage estimate."""
    if action not in {"voice","byok_text"}:raise ledger.MeterError("invalid_operation")
    old=ledger._event(cur,owner,ref,wallet)
    if old is None:return None
    if old["action"]!=action:raise ledger.MeterError("operation_conflict")
    if wallet=="daily":
        ledger._lock_day(cur,owner,old["day_utc"])
    else:
        whole,rem=ledger._take_paid_lock(cur,owner)
    old=ledger._event(cur,owner,ref,wallet,lock=True)
    if old["state"]!="pending":return {"new":False,**old}
    charged=old["reserved_units"] if success else 0
    state="settled" if success else "released"
    if wallet=="paid" and charged:
        if charged>whole*100+rem-_pending_held(cur,owner,ref):
            state,charged="unpriced",0
            LOG.warning("VELIA_VOICE_METER_BALANCE_CHANGED" if action=="voice" else "VELIA_BYOK_METER_BALANCE_CHANGED")
        else:ledger._write_paid_balance(cur,owner,whole*100+rem-charged)
    observed=ledger.units_for_cost(actual_cost) if actual_cost is not None else None
    cur.execute("""UPDATE velia_credit_meter_events SET state=%s,charged_units=%s,
        observed_units=%s,estimated_cost_usd=%s,updated_at=NOW()
        WHERE owner_id=%s AND operation_ref=%s AND wallet=%s AND state='pending'""",
        (state,charged,observed,actual_cost,owner,ref,wallet))
    return {"new":True,"state":state,"charged_units":charged,"observed_units":observed}

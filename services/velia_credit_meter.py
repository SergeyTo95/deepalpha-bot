"""Server-only cost ledger. Monetary accounting uses integer hundredths of Credits.

The shadow path records estimates without touching purchased balances. The daily
wallet primitive is separate from the legacy balance and never rolls over.
No caller-supplied price is accepted over HTTP. A reservation and settlement
must share an authenticated owner and a server-created operation reference.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import os
import re

UNIT_BUDGET_USD = Decimal("0.000024")  # 0.01 Credit at $0.0024 / Credit
DAILY_UNITS = 500
MAX_COST_USD = Decimal("1000")
ACTIONS = frozenset({
    "flash", "quantum", "pro", "agent", "research", "medical", "nutrition",
    "finance", "deepalpha", "travel", "document", "developer", "company",
    "voice", "byok_text", "vision", "image", "video", "ocr", "plugin", "other",
})
REF = re.compile(r"[a-zA-Z0-9_-]{16,128}\Z")


class MeterError(ValueError):
    pass


def shadow_enabled():
    return os.getenv("VELIA_CREDIT_METER_SHADOW_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def cost_decimal(value):
    if isinstance(value, bool) or value is None:
        raise MeterError("unpriced")
    try:
        cost = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MeterError("invalid_cost") from exc
    if not cost.is_finite() or not 0 <= cost <= MAX_COST_USD:
        raise MeterError("invalid_cost")
    return cost


def units_for_cost(value):
    """Round once for a complete action, never on each internal model call."""
    return int((cost_decimal(value) / UNIT_BUDGET_USD).to_integral_value(rounding=ROUND_CEILING))


def credits(units):
    return f"{int(units)//100}.{int(units)%100:02d}"


def utc_day(now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise MeterError("invalid_time")
    return now.astimezone(timezone.utc).date().isoformat()


def action_for_chat(mode, *, voice=False, nutrition=False, attachments=False, image=False):
    if voice:
        return "voice"
    if nutrition:
        return "nutrition"
    if image:
        return "vision"
    if attachments:
        return "document"
    return mode if mode in {"flash", "quantum", "pro"} else "other"


def observed_generation_cost(generation):
    """Estimates from trusted server result; unknown zero is not a free price."""
    try:
        value = cost_decimal(generation.get("estimated_cost_usd"))
    except MeterError:
        return None
    return value if value > 0 else None


def _validate(owner, ref, action, wallet):
    if isinstance(owner, bool) or type(owner) is not int or owner <= 0:
        raise MeterError("invalid_owner")
    if not isinstance(ref, str) or not REF.fullmatch(ref) or action not in ACTIONS:
        raise MeterError("invalid_operation")
    if wallet not in {"shadow", "daily", "paid"}:
        raise MeterError("invalid_wallet")


def _value(row, key, index):
    return row.get(key) if isinstance(row, dict) else row[index]


def ensure_tables(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS velia_credit_meter_events (
            owner_id BIGINT NOT NULL,
            operation_ref TEXT NOT NULL,
            wallet TEXT NOT NULL CHECK (wallet IN ('shadow','daily','paid')),
            day_utc TEXT NOT NULL,
            action TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('pending','settled','released','unpriced')),
            reserved_units INTEGER NOT NULL DEFAULT 0 CHECK (reserved_units >= 0),
            charged_units INTEGER NOT NULL DEFAULT 0 CHECK (charged_units >= 0),
            observed_units INTEGER,
            estimated_cost_usd NUMERIC(24,12),
            admission_only BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (owner_id,operation_ref,wallet),
            CHECK (wallet='shadow' OR charged_units<=reserved_units),
            CHECK (wallet!='daily' OR reserved_units<=500)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS velia_credit_fractional_wallet (
            owner_id BIGINT PRIMARY KEY, remainder_units INTEGER NOT NULL DEFAULT 0
            CHECK (remainder_units>=0 AND remainder_units<100)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_velia_credit_meter_day
        ON velia_credit_meter_events(owner_id,wallet,day_utc)
    """)


def migrate_chat_admissions(cursor):
    cursor.execute("ALTER TABLE velia_credit_meter_events ADD COLUMN IF NOT EXISTS admission_only BOOLEAN NOT NULL DEFAULT FALSE")


def _lock_day(cursor, owner, day):
    # Transaction-scoped lock serializes admissions across tabs, replicas and devices.
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                   (f"velia:credits:daily:{owner}:{day}",))


def _event(cursor, owner, ref, wallet, lock=False):
    cursor.execute("""SELECT day_utc,action,state,reserved_units,charged_units,observed_units
        FROM velia_credit_meter_events WHERE owner_id=%s AND operation_ref=%s AND wallet=%s"""
        + (" FOR UPDATE" if lock else ""), (owner, ref, wallet))
    row = cursor.fetchone()
    if row is None:
        return None
    return {key: _value(row, key, i) for i,key in enumerate(
        ("day_utc", "action", "state", "reserved_units", "charged_units", "observed_units"))}


def daily_balance(cursor, owner, *, day=None, wallet="daily"):
    if type(owner) is not int or owner<=0 or wallet not in {"daily","shadow"}:
        raise MeterError("invalid_owner")
    day = day or utc_day()
    cursor.execute("""SELECT
          COALESCE(SUM(CASE WHEN state='pending' THEN reserved_units ELSE charged_units END),0) AS spent,
          COUNT(*) FILTER (WHERE state='unpriced') AS unpriced
      FROM velia_credit_meter_events WHERE owner_id=%s AND wallet=%s AND day_utc=%s""",
        (owner,wallet,day))
    row = cursor.fetchone()
    used = max(0,int(_value(row,"spent",0)))
    return {"day_utc":day,"limit_units":DAILY_UNITS,"used_units":used,
            "remaining_units":max(0,DAILY_UNITS-used),"unpriced_operations":int(_value(row,"unpriced",1))}


def reserve_daily(cursor, owner, ref, action, quote_units, *, now=None):
    """Reserve a server-side upper quote before starting a paid operation.
    Caller owns commit/rollback. Replays return existing status, not permission
    to start another provider call; pending funds cannot be spent elsewhere.
    """
    _validate(owner,ref,action,"daily")
    if type(quote_units) is not int or not 0 < quote_units <= DAILY_UNITS:
        raise MeterError("invalid_quote")
    day = utc_day(now)
    _lock_day(cursor,owner,day)
    previous = _event(cursor,owner,ref,"daily",lock=True)
    if previous is not None:
        if previous["action"] != action or previous["reserved_units"] != quote_units:
            raise MeterError("operation_conflict")
        return {"new":False, **previous}
    if daily_balance(cursor,owner,day=day)["remaining_units"] < quote_units:
        raise MeterError("daily_budget_exhausted")
    cursor.execute("""INSERT INTO velia_credit_meter_events
        (owner_id,operation_ref,wallet,day_utc,action,state,reserved_units)
        VALUES(%s,%s,'daily',%s,%s,'pending',%s)
        ON CONFLICT(owner_id,operation_ref,wallet) DO NOTHING""",
        (owner,ref,day,action,quote_units))
    if cursor.rowcount != 1:
        raise MeterError("operation_conflict")
    return {"new":True,"state":"pending","reserved_units":quote_units,"day_utc":day}


def settle_daily(cursor, owner, ref, action, *, success, cost_usd=None):
    """Settle once. Failure/unknown price releases the hold; user never pays
    beyond the agreed quote. Late completion belongs to its original UTC day.
    """
    _validate(owner,ref,action,"daily")
    previous = _event(cursor,owner,ref,"daily")
    if previous is None or previous["action"] != action:
        raise MeterError("operation_not_found")
    _lock_day(cursor,owner,previous["day_utc"])
    previous = _event(cursor,owner,ref,"daily",lock=True)
    if previous["state"]!="pending":
        return {"new":False,**previous}
    observed = None if cost_usd is None else units_for_cost(cost_usd)
    state = "released" if not success else "unpriced" if observed is None else "settled"
    charged = min(observed,previous["reserved_units"]) if state=="settled" else 0
    cursor.execute("""UPDATE velia_credit_meter_events SET state=%s,charged_units=%s,
                   observed_units=%s,estimated_cost_usd=%s,updated_at=NOW()
                   WHERE owner_id=%s AND operation_ref=%s AND wallet='daily' AND state='pending'""",
                   (state,charged,observed,cost_decimal(cost_usd) if cost_usd is not None else None,owner,ref))
    return {"new":True,"state":state,"charged_units":charged,"observed_units":observed,
            "over_quote":bool(state=="settled" and observed>charged),"day_utc":previous["day_utc"]}


def record_shadow(cursor, owner, ref, action, *, success, cost_usd=None, now=None):
    """Append metadata only; no debit. Existing operation references are immutable."""
    _validate(owner,ref,action,"shadow")
    day=utc_day(now)
    observed=None if cost_usd is None else units_for_cost(cost_usd)
    state="released" if not success else "unpriced" if observed is None else "settled"
    charged=observed if state=="settled" else 0  # simulated debit, not money
    cursor.execute("""INSERT INTO velia_credit_meter_events
        (owner_id,operation_ref,wallet,day_utc,action,state,charged_units,observed_units,estimated_cost_usd)
        VALUES(%s,%s,'shadow',%s,%s,%s,%s,%s,%s)
        ON CONFLICT(owner_id,operation_ref,wallet) DO NOTHING""",
        (owner,ref,day,action,state,charged,observed,cost_decimal(cost_usd) if cost_usd is not None else None))
    return cursor.rowcount==1


def shadow_result(user_id, generation_ref, action, generation, *, success):
    """Independent, optional telemetry; a ledger outage must not break chat."""
    if not shadow_enabled():
        return
    import logging
    from db.database import get_connection
    conn=None
    try:
        conn=get_connection()
        with conn.cursor() as cur:
            record_shadow(cur,int(user_id),generation_ref,action,success=success,
                          cost_usd=observed_generation_cost(generation))
        conn.commit()
    except Exception:
        if conn is not None:
            conn.rollback()
        logging.getLogger(__name__).warning("VELIA_CREDIT_METER_SHADOW_UNAVAILABLE")
    finally:
        if conn is not None:
            conn.close()


def shadow_status(owner):
    from db.database import get_connection
    conn=get_connection()
    try:
        with conn.cursor() as cur:
            data=daily_balance(cur,int(owner),wallet="shadow")
        return {"mode":"shadow","enforced":False,"day_utc":data["day_utc"],
                "proposed_daily_credits":credits(data["limit_units"]),
                "estimated_spent_credits":credits(data["used_units"]),
                "estimated_remaining_credits":credits(data["remaining_units"]),
                "unpriced_operations":data["unpriced_operations"]}
    finally:
        conn.close()


def _take_paid_lock(cursor, owner):
    # Lock the same user row that the existing payment and legacy token debit
    # code uses. Taking whole Credits into escrow avoids fractional double-spend
    # even when old integer-only tools are concurrently active.
    cursor.execute("SELECT token_balance FROM users WHERE user_id=%s FOR UPDATE",(owner,))
    row=cursor.fetchone()
    if row is None:
        raise MeterError("invalid_owner")
    whole=int(_value(row,"token_balance",0) or 0)
    if whole<0:
        raise MeterError("negative_balance")
    cursor.execute("""INSERT INTO velia_credit_fractional_wallet(owner_id,remainder_units)
        VALUES(%s,0) ON CONFLICT(owner_id) DO NOTHING""",(owner,))
    cursor.execute("SELECT remainder_units FROM velia_credit_fractional_wallet WHERE owner_id=%s FOR UPDATE",(owner,))
    rem=int(_value(cursor.fetchone(),"remainder_units",0))
    return whole,rem


def _write_paid_balance(cursor, owner, new_units):
    whole,rem=divmod(new_units,100)
    cursor.execute("UPDATE users SET token_balance=%s WHERE user_id=%s",(whole,owner))
    cursor.execute("UPDATE velia_credit_fractional_wallet SET remainder_units=%s WHERE owner_id=%s",(rem,owner))


def reserve_paid(cursor, owner, ref, action, quote_units, *, now=None):
    """Only for an explicitly authorized, measured service. Not called by the
    shadow rollout or any legacy debit path. Must be committed before compute.
    """
    _validate(owner,ref,action,"paid")
    if type(quote_units) is not int or not 0<quote_units<=100000:
        raise MeterError("invalid_quote")
    whole,rem=_take_paid_lock(cursor,owner)
    previous=_event(cursor,owner,ref,"paid",lock=True)
    if previous is not None:
        if previous["action"]!=action or previous["reserved_units"]!=quote_units:
            raise MeterError("operation_conflict")
        return {"new":False,**previous}
    total=whole*100+rem
    if total<quote_units:
        raise MeterError("insufficient_credits")
    _write_paid_balance(cursor,owner,total-quote_units)
    day=utc_day(now)
    cursor.execute("""INSERT INTO velia_credit_meter_events
        (owner_id,operation_ref,wallet,day_utc,action,state,reserved_units)
        VALUES(%s,%s,'paid',%s,%s,'pending',%s)""",(owner,ref,day,action,quote_units))
    return {"new":True,"state":"pending","reserved_units":quote_units,"day_utc":day}


def settle_paid(cursor, owner, ref, action, *, success, cost_usd=None):
    """Return the unused escrow using the current balance, not a stale snapshot.
    Refunding or retrying the same terminal operation cannot debit/credit twice.
    """
    _validate(owner,ref,action,"paid")
    whole,rem=_take_paid_lock(cursor,owner)
    previous=_event(cursor,owner,ref,"paid",lock=True)
    if previous is None or previous["action"]!=action:
        raise MeterError("operation_not_found")
    if previous["state"]!="pending":
        return {"new":False,**previous}
    cursor.execute("SELECT admission_only FROM velia_credit_meter_events WHERE owner_id=%s AND operation_ref=%s AND wallet='paid'",(owner,ref))
    if _value(cursor.fetchone(),"admission_only",0):
        raise MeterError("operation_conflict")
    observed=None if cost_usd is None else units_for_cost(cost_usd)
    state="released" if not success else "unpriced" if observed is None else "settled"
    charged=min(observed,previous["reserved_units"]) if state=="settled" else 0
    _write_paid_balance(cursor,owner,whole*100+rem+previous["reserved_units"]-charged)
    cursor.execute("""UPDATE velia_credit_meter_events SET state=%s,charged_units=%s,
                 observed_units=%s,estimated_cost_usd=%s,updated_at=NOW()
                 WHERE owner_id=%s AND operation_ref=%s AND wallet='paid' AND state='pending'""",
                 (state,charged,observed,cost_decimal(cost_usd) if cost_usd is not None else None,owner,ref))
    return {"new":True,"state":state,"charged_units":charged,"observed_units":observed,
            "over_quote":bool(state=="settled" and observed>charged),"day_utc":previous["day_utc"]}


def observe_in_transaction(cursor, owner, ref, action, generation, *, success, now=None):
    """Optional shadow measurement within the chat transaction. The savepoint
    isolates a ledger outage from the already-produced assistant answer."""
    if not shadow_enabled():
        return
    import logging
    cursor.execute("SAVEPOINT velia_meter_shadow")
    try:
        record_shadow(cursor,owner,ref,action,success=success,
                      cost_usd=observed_generation_cost(generation),now=now)
    except Exception:
        cursor.execute("ROLLBACK TO SAVEPOINT velia_meter_shadow")
        logging.getLogger(__name__).warning("VELIA_CREDIT_METER_SHADOW_UNAVAILABLE")
    finally:
        cursor.execute("RELEASE SAVEPOINT velia_meter_shadow")


def clear_paid_remainder(cursor,owner):
    """Existing owner-row lock precedes this call. Explicit absolute resets
    and verified clawbacks that consume the full integral balance also
    revoke the remainder. No wallet table is created by this operation."""
    cursor.execute("SELECT to_regclass(%s)",("velia_credit_fractional_wallet",))
    row=cursor.fetchone()
    if row is None or not (next(iter(row.values())) if isinstance(row,dict) else row[0]):
        return 0
    cursor.execute("SELECT remainder_units FROM velia_credit_fractional_wallet WHERE owner_id=%s FOR UPDATE",(owner,))
    row=cursor.fetchone()
    value=int(_value(row,"remainder_units",0)) if row is not None else 0
    if value:
        cursor.execute("UPDATE velia_credit_fractional_wallet SET remainder_units=0 WHERE owner_id=%s",(owner,))
    return value

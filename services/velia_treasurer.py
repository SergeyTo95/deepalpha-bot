"""Owner-only deterministic treasury agent. Read-only aggregate snapshots.

No LLM, payment initiation, ledger mutation or customer content. Separate
authorities stay separate: recorded invoices are not bank settlements, shadow
units are not charged credits, and shared account balances are not revenue.
"""
import asyncio
from datetime import datetime, timezone
import logging
import threading
import time

from db.database import get_connection

# All SQL is static, date bounded for event streams, and projects only aggregates.
REPORTS = {
    "usage": (("velia_credit_meter_events",), """SELECT action,wallet,COUNT(*),
        COUNT(estimated_cost_usd),SUM(estimated_cost_usd),
        COALESCE(SUM(charged_units),0),COALESCE(SUM(observed_units),0),
        COUNT(*) FILTER(WHERE state='pending'),
        COUNT(*) FILTER(WHERE state='unpriced' OR (state='settled' AND action<>'byok_text' AND estimated_cost_usd IS NULL)),
        COUNT(*) FILTER(WHERE state='settled' AND observed_units>charged_units AND wallet<>'shadow')
        FROM velia_credit_meter_events WHERE day_utc >= ((NOW() AT TIME ZONE 'UTC')::date - 29)::text
        GROUP BY action,wallet ORDER BY wallet,action"""),
    "subscriptions": (("velia_creem_subscriptions","velia_creem_charges"), """SELECT s.plan,
        COUNT(DISTINCT s.user_id) FILTER(WHERE s.status NOT IN ('canceled','paused','trialing')
        AND s.period_end>EXTRACT(EPOCH FROM NOW()) AND EXISTS
        (SELECT 1 FROM velia_creem_charges c WHERE c.subscription_id=s.id
        AND c.revoked<c.credits AND c.period_end>EXTRACT(EPOCH FROM NOW()))),
        COUNT(*) FILTER(WHERE s.status IN ('past_due','unpaid')),
        COUNT(*) FILTER(WHERE s.status='canceled')
        FROM velia_creem_subscriptions s GROUP BY s.plan ORDER BY s.plan"""),
    "orders": (("velia_creem_orders",), """SELECT plan,COUNT(*),
        COUNT(*) FILTER(WHERE state='paid'),
        COUNT(*) FILTER(WHERE state IN ('open','creating','uncertain'))
        FROM velia_creem_orders WHERE created_at >= EXTRACT(EPOCH FROM NOW()-INTERVAL '30 days')
        GROUP BY plan ORDER BY plan"""),
    "invoices": (("velia_creem_treasury_receipts",), """SELECT plan,kind,COUNT(*),
        SUM(paid_cents) FILTER(WHERE NOT amount_conflict),
        SUM(refunded_cents) FILTER(WHERE NOT amount_conflict),
        COUNT(*) FILTER(WHERE amount_conflict)
        FROM velia_creem_treasury_receipts WHERE first_seen >= EXTRACT(EPOCH FROM NOW()-INTERVAL '30 days')
        GROUP BY plan,kind ORDER BY plan,kind"""),
    "refund_gap": (("velia_creem_charges","velia_creem_upgrades"), """SELECT
        (SELECT COALESCE(SUM(unrecovered-fractional_recovered_units/100.0),0) FROM velia_creem_charges),
        (SELECT COALESCE(SUM(unrecovered-fractional_recovered_units/100.0),0) FROM velia_creem_upgrades)"""),
    "subscription_credits": (("velia_creem_charges",), """SELECT COUNT(*),
        COALESCE(SUM(credits),0),COALESCE(SUM(revoked),0)
        FROM velia_creem_charges WHERE period_start >= EXTRACT(EPOCH FROM NOW()-INTERVAL '30 days')"""),
    "crypto": (("velia_payment_intents","velia_payment_fulfillments"), """SELECT i.channel,
        COUNT(*),COUNT(*) FILTER(WHERE i.status IN ('confirmed','fulfilled')),
        SUM(i.expected_amount_usd) FILTER(WHERE i.status IN ('confirmed','fulfilled')),
        COALESCE(SUM(f.token_delta) FILTER(WHERE f.status='fulfilled'),0),
        COUNT(*) FILTER(WHERE i.status='awaiting_payment' AND i.expires_at<NOW())
        FROM velia_payment_intents i LEFT JOIN velia_payment_fulfillments f ON f.intent_id=i.id
        WHERE i.created_at >= NOW()-INTERVAL '30 days' GROUP BY i.channel ORDER BY i.channel"""),
    "mobile": (("velia_commercial_fulfillment_events",), """SELECT channel,product_kind,
        COUNT(*),COALESCE(SUM(credits_granted),0)
        FROM velia_commercial_fulfillment_events WHERE created_at>=NOW()-INTERVAL '30 days'
        GROUP BY channel,product_kind ORDER BY channel,product_kind"""),
    "mobile_plans": (("velia_user_commercial_state",), """SELECT plan_code,source,COUNT(*)
        FROM velia_user_commercial_state WHERE subscription_until>NOW()
        AND plan_code IN ('plus','pro','max') GROUP BY plan_code,source ORDER BY plan_code,source"""),
    "wallet": (("users",), """SELECT COUNT(*),COALESCE(SUM(GREATEST(COALESCE(token_balance,0),0)),0),
        COUNT(*) FILTER(WHERE token_balance<0) FROM users"""),
    "fractional": (("velia_credit_fractional_wallet",), """SELECT COUNT(*),COALESCE(SUM(remainder_units),0)
        FROM velia_credit_fractional_wallet"""),
}

def snapshot(connect=None):
    conn=(connect or get_connection)()
    data={}
    try:
        for name,(tables,sql) in REPORTS.items():
            try:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute("SET LOCAL statement_timeout = '1500ms'")
                    for table in tables:
                        cur.execute("SELECT to_regclass(%s)",(table,))
                        if not cur.fetchone()[0]:
                            break
                    else:
                        cur.execute(sql)
                        data[name]=cur.fetchall()
                        continue
                data[name]=None
            except Exception:
                data[name]=None
            finally:
                conn.rollback()
    finally:
        conn.close()
    return {"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sources":data,"alerts":alerts(data)}

def alerts(data):
    result=[]
    missing=[name for name,value in data.items() if value is None]
    if missing: result.append(("coverage","Не все источники доступны: "+", ".join(missing)))
    usage=data.get("usage") or []
    if any(r[8] for r in usage): result.append(("unpriced","Есть операции без рассчитанной стоимости."))
    if any(r[9] for r in usage): result.append(("over_quote","Фактические затраты превысили резерв отдельных операций."))
    if any(r[7] for r in usage): result.append(("pending","Есть незавершённые резервы; проверяйте их состояние."))
    if any(r[5] for r in (data.get("invoices") or [])): result.append(("invoice_conflict","Есть расхождения в проверенных суммах счетов."))
    if any(r[2] for r in (data.get("subscriptions") or [])): result.append(("arrears","Есть неоплаченные или просроченные подписки."))
    if any(r[5] for r in (data.get("crypto") or [])): result.append(("expired_payment","Есть просроченные заявки на оплату."))
    if any(any(r) for r in (data.get("refund_gap") or [])): result.append(("refund_gap","Часть возвращённых токенов не удалось восстановить."))
    if any(r[2] for r in (data.get("wallet") or [])): result.append(("negative_balance","Обнаружены отрицательные балансы."))
    return result

_lock=threading.Lock()
_last=None
_last_monotonic=0.0

def refresh():
    global _last,_last_monotonic
    with _lock:
        if _last is not None and time.monotonic()-_last_monotonic<60:
            return _last
        _last=snapshot()
        _last_monotonic=time.monotonic()
        return _last

async def monitor(app):
    """Background read-only reconciliation every ten minutes; cached dashboard."""
    async def loop():
        previous=None
        while True:
            try:
                report=await asyncio.to_thread(refresh)
                codes=tuple(x[0] for x in report["alerts"])
                if codes!=previous:
                    logging.getLogger(__name__).info("VELIA_TREASURER alerts=%s",",".join(codes) or "none")
                    previous=codes
            except Exception:
                logging.getLogger(__name__).warning("VELIA_TREASURER_UNAVAILABLE")
            await asyncio.sleep(600)
    task=asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)

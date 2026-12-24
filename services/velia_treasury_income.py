"""Owner financial report. Verified source totals and separately reconciled days.

Amounts are integer USD cents for reconciliations, NUMERIC for USDT. This module
never signs a transfer, changes credits or treats an estimated cost as an invoice.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from db.database import get_connection

PERIODS={"today":1,"7":7,"30":30,"all":None}
FIELDS=("card","usdt_usd","other_income","refunds","fees","ai","infrastructure","tax_other")
LABELS={"card":"Оплаты с карт (USD)","usdt_usd":"USDT в пересчёте на USD",
        "other_income":"Остальные поступления (USD)","refunds":"Возвраты (USD)",
        "fees":"Платёжные и банковские комиссии (USD)","ai":"Фактические счета за ИИ (USD)",
        "infrastructure":"Хостинг и инфраструктура (USD)","tax_other":"Налоги и другие расходы (USD)"}
MAX_CENTS=100_000_000_000

class IncomeError(ValueError): pass

def period_bounds(period, now=None):
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None: raise IncomeError("invalid_time")
    today=now.astimezone(timezone.utc).date()
    period=period if period in PERIODS else "30"
    days=PERIODS[period]
    start=today-timedelta(days=days-1) if days else None
    end=today+timedelta(days=1)
    return period,start,end

def epoch(day):
    return int(datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc).timestamp()) if day is not None else 0

def cents(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?",value):
        raise IncomeError("invalid_amount")
    try: amount=Decimal(value)*100
    except InvalidOperation as exc: raise IncomeError("invalid_amount") from exc
    if not 0<=amount<=MAX_CENTS: raise IncomeError("invalid_amount")
    return int(amount)

def parse_day(value, now=None):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise IncomeError("invalid_day")
    try: day=date.fromisoformat(value)
    except ValueError as exc: raise IncomeError("invalid_day") from exc
    today=(now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    if not date(2020,1,1)<=day<=today: raise IncomeError("invalid_day")
    return day

def daily_totals(values):
    if len(values)!=len(FIELDS) or any(type(v) is not int or v<0 for v in values):
        raise IncomeError("invalid_amount")
    gross=sum(values[:3]); costs=sum(values[3:])
    return gross,costs,gross-costs

REPORTS={
 "card":(("velia_creem_treasury_receipts",),"""SELECT COUNT(*),
     COALESCE(SUM(paid_cents) FILTER(WHERE NOT amount_conflict),0),
     COALESCE(SUM(refunded_cents) FILTER(WHERE NOT amount_conflict),0),
     COUNT(*) FILTER(WHERE amount_conflict)
     FROM velia_creem_treasury_receipts WHERE first_seen>=%s AND first_seen<%s"""),
 "usdt":(("velia_payment_transactions","velia_payment_intents"),"""SELECT COUNT(*),
     COALESCE(SUM(t.amount_atomic / POWER(10::numeric,i.asset_decimals)),0)
     FROM velia_payment_transactions t JOIN velia_payment_intents i ON i.id=t.intent_id
     WHERE t.finality='finalized' AND t.confirmed_at IS NOT NULL AND t.confirmations>0
       AND t.asset='USDT' AND i.asset='USDT' AND i.channel='crypto'
       AND i.status IN ('confirmed','fulfilled') AND i.network=t.network
       AND i.deposit_address=t.recipient_address AND i.expected_amount_atomic=t.amount_atomic
       AND t.amount_atomic>0 AND i.asset_decimals BETWEEN 0 AND 18
       AND t.confirmed_at>=to_timestamp(%s)::timestamp AND t.confirmed_at<to_timestamp(%s)::timestamp"""),
 "unmatched":(("velia_payment_transactions",),"""SELECT COUNT(*)
     FROM velia_payment_transactions WHERE asset='USDT' AND finality='finalized' AND intent_id IS NULL
     AND detected_at>=to_timestamp(%s)::timestamp AND detected_at<to_timestamp(%s)::timestamp"""),
 "model":(("velia_credit_meter_events",),"""SELECT COUNT(*),COUNT(estimated_cost_usd),
     SUM(estimated_cost_usd) FROM velia_credit_meter_events
     WHERE wallet='shadow' AND created_at>=to_timestamp(%s) AND created_at<to_timestamp(%s)"""),
 "closed":(("velia_treasury_daily_close",),"""SELECT day,revision,card,usdt_usd,other_income,refunds,fees,ai,infrastructure,tax_other
     FROM (SELECT DISTINCT ON (day) day,revision,card,usdt_usd,other_income,refunds,fees,ai,infrastructure,tax_other
       FROM velia_treasury_daily_close WHERE day>=to_timestamp(%s)::date AND day<to_timestamp(%s)::date
       ORDER BY day,revision DESC) latest ORDER BY day DESC"""),
}

def report(period="30", connect=None, now=None):
    period,start,end=period_bounds(period,now)
    sources={}; conn=(connect or get_connection)()
    try:
        for name,(tables,sql) in REPORTS.items():
            try:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute("SET LOCAL statement_timeout='1500ms'")
                    cur.execute("SET LOCAL TIME ZONE 'UTC'")
                    for table in tables:
                        cur.execute("SELECT to_regclass(%s)",(table,))
                        if not cur.fetchone()[0]: break
                    else:
                        cur.execute(sql,(epoch(start),epoch(end)))
                        sources[name]=cur.fetchall()
                        continue
                sources[name]=None
            except Exception:
                sources[name]=None
            finally:
                conn.rollback()
    finally: conn.close()
    return summarize(period,start,end,sources)

def summarize(period,start,end,sources):
    def first(name):
        rows=sources.get(name)
        return rows[0] if rows else None
    card,usdt,model=first("card"),first("usdt"),first("model")
    gross_card=Decimal(card[1])/100 if card is not None else None
    refund=Decimal(card[2])/100 if card is not None else None
    received=Decimal(usdt[1]) if usdt is not None else None
    # USDT is shown in its own unit; the combined value is explicitly a nominal
    # estimate at 1 USDT = 1 USD (not a realized FX rate or a settlement).
    nominal=(gross_card+received) if gross_card is not None and received is not None else None
    known_net=(nominal-refund-model[2]) if nominal is not None and refund is not None and model is not None and model[2] is not None else None
    closed=sources.get("closed")
    valid=closed is not None
    daily=[]
    for row in closed or []:
        values=tuple(int(x) for x in row[2:])
        gross,costs,net=daily_totals(values)
        daily.append({"day":str(row[0]),"revision":int(row[1]),"values":values,"gross_cents":gross,"cost_cents":costs,"net_cents":net})
    # Never label a partial range (or all-time without a verified start) as
    # a complete profit figure. Today remains provisional even if reconciled.
    day_count=(end-start).days if start is not None else None
    complete=valid and day_count is not None and len(daily)==day_count
    return {"period":period,"start":str(start) if start else None,"end_exclusive":str(end),
        "card_usd":gross_card,"card_count":card[0] if card is not None else None,
        "card_conflicts":card[3] if card is not None else None,"refund_usd":refund,
        "usdt":received,"usdt_count":usdt[0] if usdt is not None else None,
        "unmatched":first("unmatched")[0] if first("unmatched") is not None else None,
        "nominal_gross_usd":nominal,"model_cost_usd":model[2] if model is not None else None,
        "model_operations":model[0] if model is not None else None,"model_priced":model[1] if model is not None else None,
        "known_result_usd":known_net,"daily":daily,"daily_available":valid,
        "verified_days":len(daily),"expected_days":day_count,"complete":complete,
        "reconciled_gross_cents":sum(d["gross_cents"] for d in daily) if daily else None,
        "reconciled_cost_cents":sum(d["cost_cents"] for d in daily) if daily else None,
        "reconciled_net_cents":sum(d["net_cents"] for d in daily) if daily else None}

def ensure_table(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS velia_treasury_daily_close (
       day DATE NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), actor BIGINT NOT NULL,
       card BIGINT NOT NULL CHECK(card>=0), usdt_usd BIGINT NOT NULL CHECK(usdt_usd>=0),
       other_income BIGINT NOT NULL CHECK(other_income>=0), refunds BIGINT NOT NULL CHECK(refunds>=0),
       fees BIGINT NOT NULL CHECK(fees>=0), ai BIGINT NOT NULL CHECK(ai>=0),
       infrastructure BIGINT NOT NULL CHECK(infrastructure>=0), tax_other BIGINT NOT NULL CHECK(tax_other>=0),
       created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY(day,revision))""")

def record_day(actor, day, expected, values, *, connect=None):
    if type(actor) is not int or actor<=0 or type(expected) is not int or not 0<=expected<2_147_483_647:
        raise IncomeError("invalid_revision")
    if not isinstance(day,date) or isinstance(day,datetime): raise IncomeError("invalid_day")
    parse_day(day.isoformat())
    daily_totals(values)
    if any(x>MAX_CENTS for x in values): raise IncomeError("invalid_amount")
    conn=(connect or get_connection)()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(1450731748)")
            ensure_table(cur)
            cur.execute("SELECT revision FROM velia_treasury_daily_close WHERE day=%s ORDER BY revision DESC LIMIT 1",(day,))
            row=cur.fetchone()
            revision=int(row[0]) if row is not None else 0
            if revision!=expected: return False
            cur.execute("""INSERT INTO velia_treasury_daily_close(day,revision,actor,card,usdt_usd,other_income,refunds,fees,ai,infrastructure,tax_other)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(day,revision+1,actor,*values))
        conn.commit();return True
    except Exception:
        conn.rollback();raise
    finally: conn.close()

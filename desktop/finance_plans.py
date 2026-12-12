"""Owner-scoped financial plans; no payment execution, no ledger mutations."""
from calendar import monthrange
from datetime import date
from decimal import Decimal, localcontext
from copy import deepcopy
from desktop.finance import fields, text, currency, amount, day, today, fail, validate_snapshot, number

KINDS = ("budget", "goal", "recurring", "invoice")
MAX_RECORDS = 200
D = Decimal


def month(value):
    if not isinstance(value,str) or len(value)!=7:
        fail("finance_invalid_period")
    first=day(value+"-01")
    return first,date(first.year,first.month,monthrange(first.year,first.month)[1])


def validate_record(raw):
    fields(raw, ("id","kind","name","currency","data"))
    key, kind = text(raw["id"],80), raw["kind"]
    if not isinstance(kind,str) or kind not in KINDS:
        fail("finance_invalid_plan")
    item={"id":key,"kind":kind,"name":text(raw["name"],120),"currency":currency(raw["currency"])}
    a=raw["data"]
    def positive(key):
        value=amount(a[key])
        if value<=0: fail("finance_invalid_amount")
        return format(value,"f")
    if kind=="budget":
        fields(a,("month","project","category","limit"))
        month(a["month"])
        data={"month":a["month"],"project":text(a["project"]),"category":text(a["category"]),"limit":positive("limit")}
    elif kind=="goal":
        fields(a,("target","saved","due"))
        day(a["due"])
        data={"target":positive("target"),"saved":format(amount(a["saved"]),"f"),"due":a["due"]}
    elif kind=="recurring":
        fields(a,("amount","start","end","day_of_month","direction"))
        first=day(a["start"])
        if a["end"] is not None and day(a["end"])<first:
            fail("finance_invalid_period")
        if type(a["day_of_month"]) is not int or not 1<=a["day_of_month"]<=31 or a["direction"] not in ("expense","income"):
            fail("finance_invalid_plan")
        data={"amount":positive("amount"),"start":a["start"],"end":a["end"],"day_of_month":a["day_of_month"],"direction":a["direction"]}
    else:
        fields(a,("counterparty","issued","due","total","paid","direction","reference"))
        if day(a["issued"])>day(a["due"]) or a["direction"] not in ("receivable","payable"):
            fail("finance_invalid_plan")
        total=positive("total")
        paid=amount(a["paid"])
        if paid>amount(total):
            fail("finance_invalid_amount")
        data={"counterparty":text(a["counterparty"],160),"issued":a["issued"],"due":a["due"],"total":total,
              "paid":format(paid,"f"),"direction":a["direction"],"reference":text(a["reference"],100)}
    item["data"]=data
    return item


def validate_plans(raw):
    fields(raw,("records",))
    rows=raw["records"]
    if not isinstance(rows,list) or len(rows)>MAX_RECORDS:
        fail("finance_plan_limit")
    records=[validate_record(r) for r in rows]
    ids=set(); envelopes=set()
    for r in records:
        if r["id"] in ids: fail("finance_duplicate_plan")
        ids.add(r["id"])
        if r["kind"]=="budget":
            a=r["data"]
            key=(a["month"],a["project"],a["category"],r["currency"])
            if key in envelopes: fail("finance_duplicate_budget")
            envelopes.add(key)
    return {"records":records}


def edit_plans(raw, edit):
    current=validate_plans(raw)
    fields(edit,("action",),("record","id"))
    if edit["action"]=="upsert":
        fields(edit,("action","record"))
        item=validate_record(edit["record"])
        old=next((r for r in current["records"] if r["id"]==item["id"]),None)
        if old and old["kind"]!=item["kind"]: fail("finance_invalid_plan")
        current["records"]=[r for r in current["records"] if r["id"]!=item["id"]]+[item]
        change={"before":old,"after":item}
    elif edit["action"]=="delete":
        fields(edit,("action","id"))
        ident=text(edit["id"],80)
        old=next((r for r in current["records"] if r["id"]==ident),None)
        if old is None: fail("finance_plan_not_found")
        current["records"]=[r for r in current["records"] if r["id"]!=ident]
        change={"before":old,"after":None}
    else: fail("finance_invalid_plan")
    return validate_plans(current),change


def report(raw, snapshot, selected_month, as_of=None):
    plans=validate_plans(raw)
    first,last=month(selected_month)
    current=as_of or today()
    cutoff=min(last,current)
    snapshot=validate_snapshot(snapshot) if snapshot is not None else None
    accounts={a["id"]:a for a in snapshot["accounts"]} if snapshot else {}
    result={"month":selected_month,"as_of":current.isoformat(),"budgets":[],"goals":[],"recurring":[],"invoices":[],
            "invoice_totals":{},"ledger_reconciled":False,
            "assumptions":["Recorded transactions only; absence of entries is not proof of zero spending.",
                           "Goals and planned payments are not balances. Invoice payments are manually declared.",
                           "Recurring schedule is monthly, clamped to the last day of short months. No automatic charges."]}
    with localcontext() as ctx:
        ctx.prec=200
        for item in plans["records"]:
            a=item["data"]; code=item["currency"]; row=deepcopy(item)
            if item["kind"]=="budget":
                if a["month"]!=selected_month: continue
                matching={k for k,v in accounts.items() if v["project"]==a["project"] and v["currency"]==code}
                tx=[t for t in snapshot["transactions"] if t["account_id"] in matching and t["kind"]=="expense"
                    and t.get("category")==a["category"] and first<=day(t["date"])<=cutoff] if snapshot else []
                covered=bool(snapshot and matching and first<=cutoff and day(snapshot["period_start"])<=first and day(snapshot["period_end"])>=cutoff)
                spent=sum((amount(t["amount"]) for t in tx),D(0))
                row.update(recorded_spend=number(spent) if tx or covered else None,
                           remaining_against_recorded=number(amount(a["limit"])-spent) if covered else None,
                           date_range_covered=covered,verified_complete=False,transaction_count=len(tx))
                result["budgets"].append(row)
            elif item["kind"]=="goal":
                target,saved=amount(a["target"]),amount(a["saved"])
                gap=max(D(0),target-saved)
                days=(day(a["due"])-current).days
                row.update(remaining=number(gap),progress_percent=number(saved/target*100),
                           daily_saving_needed=number(gap/days) if days>0 else None,
                           status="reached" if gap==0 else "overdue" if days<0 else "open")
                result["goals"].append(row)
            elif item["kind"]=="recurring":
                due=date(first.year,first.month,min(a["day_of_month"],last.day))
                if due<day(a["start"]) or (a["end"] is not None and due>day(a["end"])): continue
                row.update(planned_date=due.isoformat(),status="past_planned_date" if due<current else "planned",paid_verified=False)
                result["recurring"].append(row)
            else:
                if day(a["issued"])>current: continue
                outstanding=amount(a["total"])-amount(a["paid"])
                row.update(outstanding=number(outstanding),status="settled_as_entered" if not outstanding else "overdue" if day(a["due"])<current else "open")
                result["invoices"].append(row)
                totals=result["invoice_totals"].setdefault(code,{"receivable":D(0),"payable":D(0)})
                totals[a["direction"]]+=outstanding
        result["invoice_totals"]={c:{k:number(v) for k,v in totals.items()} for c,totals in result["invoice_totals"].items()}
    result["recurring"].sort(key=lambda r:r["planned_date"])
    return result

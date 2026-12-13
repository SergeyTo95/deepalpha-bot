"""Manual paper ledger, deterministic replay; no broker or market requests."""
from decimal import Decimal, localcontext
import re
from desktop.finance import fields, text, currency, amount, day, today, fail, number
D=Decimal
FEE=D("0.001")
SLIP=D("0.001")
MAX_EVENTS=200
MAX_EXPOSURE=D("0.20")
STOP=D("0.10")

def bounded(value,low,high):
    n=amount(value)
    if not low<=n<=high or n.as_tuple().exponent < -12:
        fail("finance_paper_amount")
    return n

def event(raw):
    fields(raw,("id","date","kind","price","source"),("quantity",))
    ident=text(raw["id"],80)
    if not re.fullmatch(r"[a-f0-9-]{36}",ident):fail("finance_paper_event")
    day(raw["date"])
    kind=raw["kind"]
    if kind not in ("buy","sell","mark"):fail("finance_paper_event")
    if ("quantity" in raw)!=(kind!="mark"):fail("finance_paper_event")
    result={"id":ident,"date":raw["date"],"kind":kind,"price":format(bounded(raw["price"],D("0.000000000001"),D("1e12")),"f"),
            "source":text(raw["source"],120)}
    if kind!="mark":result["quantity"]=format(bounded(raw["quantity"],D("0.000000000001"),D("1e12")),"f")
    return result

def replay(raw,*,as_of=None):
    if raw is None:return None,None
    fields(raw,("asset","currency","initial","start","events"))
    initial=bounded(raw["initial"],D(100),D("1e9"))
    start=day(raw["start"]); cutoff=as_of or today()
    if start>cutoff:fail("finance_invalid_period")
    asset=text(raw["asset"],50); code=currency(raw["currency"])
    events=raw["events"]
    if not isinstance(events,list) or len(events)>MAX_EVENTS:fail("finance_paper_limit")
    rows=[];journal=[];seen=set();previous=start
    with localcontext() as ctx:
        ctx.prec=100
        cash=initial;qty=D(0);peak=initial;worst=D(0);fees=D(0);halted=False;price=None
        def equity():
            return cash+(qty*price*(1-SLIP)*(1-FEE) if price is not None else D(0))
        def observe():
            nonlocal peak,worst,halted
            value=equity();peak=max(peak,value);worst=max(worst,(peak-value)/peak)
            if worst>=STOP:halted=True
        for raw_event in events:
            e=event(raw_event);when=day(e["date"])
            if e["id"] in seen or not previous<=when<=cutoff:fail("finance_paper_event_order")
            seen.add(e["id"]);previous=when;price=amount(e["price"]);observe()
            charge=D(0);fill=None
            if e["kind"]=="buy":
                if halted:fail("finance_paper_risk_stop")
                units=amount(e["quantity"]);fill=price*(1+SLIP);gross=units*fill;charge=gross*FEE
                if gross+charge>cash:fail("finance_paper_cash")
                cash-=gross+charge;qty+=units
                if qty*price>equity()*MAX_EXPOSURE:fail("finance_paper_exposure")
            elif e["kind"]=="sell":
                units=amount(e["quantity"])
                if units>qty:fail("finance_paper_quantity")
                fill=price*(1-SLIP);gross=units*fill;charge=gross*FEE
                qty-=units;cash+=gross-charge
            fees+=charge;observe();rows.append(e)
            journal.append({**e,"fill":number(fill) if fill is not None else None,"fee":number(charge),
                            "cash":number(cash),"quantity_after":number(qty),"equity":number(equity()),"halted":halted})
        value=equity()
        doc={"asset":asset,"currency":code,"initial":format(initial,"f"),"start":raw["start"],"events":rows}
        report={"asset":asset,"currency":code,"initial":number(initial),"cash":number(cash),"quantity":number(qty),
                "last_price":number(price) if price is not None else None,"last_date":previous.isoformat() if rows else None,
                "equity":number(value),"return_percent":number((value/initial-1)*100),"drawdown_percent":number(worst*100),
                "fees":number(fees),"halted":halted,"journal":journal,"max_events":MAX_EVENTS,"virtual":True,
                "price_verified":False}
        return doc,report

def edit_paper(current,edit,*,as_of=None):
    fields(edit,("action",),("fund","event"))
    if edit["action"]=="create":
        fields(edit,("action","fund"))
        if current is not None:fail("finance_paper_exists")
        fields(edit["fund"],("asset","currency","initial","start"))
        return replay({**edit["fund"],"events":[]},as_of=as_of)
    if edit["action"]=="append":
        fields(edit,("action","event"))
        if current is None:fail("finance_paper_missing")
        return replay({**current,"events":[*current["events"],edit["event"]]},as_of=as_of)
    fail("finance_paper_event")

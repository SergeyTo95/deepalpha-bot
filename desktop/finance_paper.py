"""Manual paper ledger, deterministic replay; no broker or market requests."""
from decimal import Decimal, localcontext
import re
from desktop.finance import fields, text, currency, amount, day, today, fail, number
D=Decimal
FEE=D("0.001")
SLIP=D("0.001")
MAX_EVENTS=200
MAX_EXPOSURE=D("0.20")
MAX_TOTAL_EXPOSURE=D("0.60")
MAX_ASSETS=10
STOP=D("0.10")

def bounded(value,low,high):
    n=amount(value)
    if not low<=n<=high or n.as_tuple().exponent < -12:
        fail("finance_paper_amount")
    return n

def event(raw):
    fields(raw,("id","date","kind","price","source"),("quantity","asset"))
    ident=text(raw["id"],80)
    if not re.fullmatch(r"[a-f0-9-]{36}",ident):fail("finance_paper_event")
    day(raw["date"])
    kind=raw["kind"]
    if kind not in ("buy","sell","mark"):fail("finance_paper_event")
    if ("quantity" in raw)!=(kind!="mark"):fail("finance_paper_event")
    result={"id":ident,"date":raw["date"],"kind":kind,"price":format(bounded(raw["price"],D("0.000000000001"),D("1e12")),"f"),
            "source":text(raw["source"],120)}
    if "asset" in raw:result["asset"]=text(raw["asset"],50)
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
        cash=initial;peak=initial;worst=D(0);fees=D(0);halted=False
        positions={asset:{"quantity":D(0),"price":None,"date":None,"source":None}}
        identities={asset.casefold():asset}
        def gross_value():
            return sum((p["quantity"]*p["price"] for p in positions.values() if p["price"] is not None),D(0))
        def equity():
            return cash+gross_value()*(1-SLIP)*(1-FEE)
        def observe():
            nonlocal peak,worst,halted
            value=equity();peak=max(peak,value);worst=max(worst,(peak-value)/peak)
            if worst>=STOP:halted=True
        for raw_event in events:
            e=event(raw_event);when=day(e["date"])
            if e["id"] in seen or not previous<=when<=cutoff:fail("finance_paper_event_order")
            seen.add(e["id"]);previous=when
            selected=e.get("asset",asset)
            key=selected.casefold()
            if key not in identities:
                if len(positions)>=MAX_ASSETS:fail("finance_paper_asset_limit")
                identities[key]=selected
                positions[selected]={"quantity":D(0),"price":None,"date":None,"source":None}
            selected=identities[key]
            pos=positions[selected]
            price=amount(e["price"])
            pos.update(price=price,date=e["date"],source=e["source"])
            observe()
            charge=D(0);fill=None
            if e["kind"]=="buy":
                if halted:fail("finance_paper_risk_stop")
                units=amount(e["quantity"]);fill=price*(1+SLIP);gross=units*fill;charge=gross*FEE
                if gross+charge>cash:fail("finance_paper_cash")
                # New purchases require same-date marks for every other open position.
                # Legacy single-asset events never encounter this condition.
                if any(p["quantity"] and p["date"]!=e["date"] for k,p in positions.items() if k!=selected):
                    fail("finance_paper_stale_prices")
                cash-=gross+charge;pos["quantity"]+=units
                if pos["quantity"]*price>equity()*MAX_EXPOSURE:fail("finance_paper_exposure")
                if gross_value()>equity()*MAX_TOTAL_EXPOSURE:fail("finance_paper_total_exposure")
            elif e["kind"]=="sell":
                units=amount(e["quantity"])
                if units>pos["quantity"]:fail("finance_paper_quantity")
                fill=price*(1-SLIP);gross=units*fill;charge=gross*FEE
                pos["quantity"]-=units;cash+=gross-charge
            fees+=charge;observe();rows.append(e)
            journal.append({**e,"asset":selected,"fill":number(fill) if fill is not None else None,"fee":number(charge),
                            "cash":number(cash),"quantity_after":number(pos["quantity"]),"equity":number(equity()),"halted":halted})
        value=equity()
        primary=positions[asset]
        holdings=[]
        for label,p in positions.items():
            gross=p["quantity"]*p["price"] if p["price"] is not None else D(0)
            holdings.append({"asset":label,"quantity":number(p["quantity"]),
                             "price":number(p["price"]) if p["price"] is not None else None,
                             "as_of":p["date"],"source":p["source"],"market_value":number(gross),
                             "weight_percent":number(gross/value*100) if value>0 else None,
                             "stale":bool(p["quantity"] and p["date"]!=previous.isoformat())})
        doc={"asset":asset,"currency":code,"initial":format(initial,"f"),"start":raw["start"],"events":rows}
        report={"asset":asset,"currency":code,"initial":number(initial),"cash":number(cash),"quantity":number(primary["quantity"]),
                "last_price":number(primary["price"]) if primary["price"] is not None else None,"last_date":previous.isoformat() if rows else None,
                "equity":number(value),"return_percent":number((value/initial-1)*100),"drawdown_percent":number(worst*100),
                "fees":number(fees),"halted":halted,"journal":journal,"max_events":MAX_EVENTS,"virtual":True,
                "price_verified":False,"positions":holdings,"max_assets":MAX_ASSETS,
                "gross_exposure_percent":number(gross_value()/value*100) if value>0 else None,
                "stale_positions":sum(p["stale"] for p in holdings),
                "valuation_mode":"last_manual_observations"}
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

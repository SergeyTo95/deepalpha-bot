"""Explicit input-only finance analysis. No transactions or account writes."""
from decimal import Decimal, localcontext
from datetime import timedelta
from desktop.finance import fields, amount, day, currency, text, fail, today
from desktop.finance_center import output, signed

D = Decimal


def series(raw):
    # External flows are assumed to occur at each observation's end.
    fields(raw, ("currency", "observations"))
    code = currency(raw["currency"])
    observations = raw["observations"]
    if not isinstance(observations, list) or not 2 <= len(observations) <= 365:
        fail("finance_invalid_series")
    prev_date = None
    prev_value = None
    peak = index = D(1)
    max_dd = D(0)
    returns = []
    consecutive = True
    points = []
    with localcontext() as ctx:
        ctx.prec = 60
        for row in observations:
            fields(row, ("date", "value", "external_flow"))
            date = day(row["date"])
            value = amount(row["value"])
            flow = signed(row["external_flow"])
            if date > today() or (prev_date is not None and date <= prev_date):
                fail("finance_invalid_series")
            if prev_date is None:
                if flow != 0 or value <= 0:
                    fail("finance_invalid_series")
            else:
                if prev_value <= 0 or value-flow < 0:
                    fail("finance_invalid_series")
                consecutive = consecutive and date-prev_date == timedelta(days=1)
                r = (value-flow)/prev_value - 1
                returns.append(r)
                index *= 1+r
                peak = max(peak, index)
                max_dd = max(max_dd, 1-index/peak)
            points.append({"date": date.isoformat(), "growth_index": output(index)})
            prev_date, prev_value = date, value
        volatility = None
        if consecutive and len(returns) >= 2:
            mean = sum(returns, D(0))/len(returns)
            variance = sum(((x-mean)**2 for x in returns), D(0))/(len(returns)-1)
            volatility = variance.sqrt()
        return {"currency":code,"periods":len(returns),"twr_percent":output((index-1)*100),
                "observed_max_drawdown_percent":output(max_dd*100),
                "daily_volatility_percent":output(volatility*100) if volatility is not None else None,
                "series":points,"saved":False,
                "assumptions":["External flows occur at observation end; positive means contribution.",
                               "Drawdown uses supplied observation dates, not intraperiod prices.",
                               "Volatility is daily sample standard deviation only for consecutive calendar days."]}


def fifo(raw):
    fields(raw, ("currency","instrument","trades"))
    code, instrument = currency(raw["currency"]), text(raw["instrument"])
    trades = raw["trades"]
    if not isinstance(trades,list) or not 1 <= len(trades) <= 300:
        fail("finance_invalid_trades")
    lots, realized, prev, ids = [], D(0), None, set()
    with localcontext() as ctx:
        ctx.prec = 70
        for t in trades:
            fields(t, ("id","date","side","quantity","price","fee"))
            ident, date = text(t["id"]), day(t["date"])
            if ident in ids or date > today() or (prev is not None and date < prev):
                fail("finance_invalid_trades")
            ids.add(ident)
            prev = date
            qty, price, fee = amount(t["quantity"]), amount(t["price"]), amount(t["fee"])
            if qty <= 0 or price <= 0 or t["side"] not in ("buy","sell"):
                fail("finance_invalid_trades")
            if t["side"] == "buy":
                lots.append([qty, (qty*price+fee)/qty])
            else:
                if qty > sum((l[0] for l in lots),D(0)):
                    fail("finance_insufficient_lots")
                proceeds, remaining, cost = qty*price-fee, qty, D(0)
                while remaining > 0:
                    used = min(remaining, lots[0][0])
                    cost += used*lots[0][1]
                    remaining -= used
                    lots[0][0] -= used
                    if not lots[0][0]:
                        lots.pop(0)
                realized += proceeds-cost
        return {"currency":code,"instrument":instrument,"realized_gain":output(realized),
                "remaining_quantity":output(sum((l[0] for l in lots),D(0))),
                "remaining_basis":output(sum((l[0]*l[1] for l in lots),D(0))),
                "saved":False,"assumptions":["FIFO; same-day order follows input order; all prices and fees in one currency.",
                "No corporate actions, short positions, transfer basis, or tax-law determination."]}


def trial_balance(raw):
    fields(raw, ("currency","entries"))
    code = currency(raw["currency"])
    entries = raw["entries"]
    if not isinstance(entries,list) or not 1 <= len(entries) <= 200:
        fail("finance_invalid_journal")
    balances, ids = {}, set()
    with localcontext() as ctx:
        ctx.prec = 100
        for entry in entries:
            fields(entry, ("id","date","lines"))
            ident = text(entry["id"])
            if ident in ids or day(entry["date"]) > today():
                fail("finance_invalid_journal")
            ids.add(ident)
            lines = entry["lines"]
            if not isinstance(lines,list) or not 2 <= len(lines) <= 20:
                fail("finance_invalid_journal")
            debit = credit = D(0)
            for line in lines:
                fields(line, ("account","debit","credit"))
                account = text(line["account"])
                dr, cr = amount(line["debit"]), amount(line["credit"])
                if (dr > 0) == (cr > 0):
                    fail("finance_invalid_journal")
                debit += dr
                credit += cr
                item = balances.setdefault(account,[D(0),D(0)])
                item[0] += dr
                item[1] += cr
            if debit != credit:
                fail("finance_unbalanced_entry")
        return {"currency":code,"balanced":True,"entries":len(entries),"saved":False,
                "accounts":[{"account":k,"debit":output(v[0]),"credit":output(v[1]),"net_debit":output(v[0]-v[1])} for k,v in sorted(balances.items())],
                "assumptions":["Trial balance of supplied entries only; no audit opinion or certified statements."]}


def aging(raw):
    fields(raw, ("currency","as_of","invoices"))
    code, as_of = currency(raw["currency"]), day(raw["as_of"])
    invoices = raw["invoices"]
    if as_of > today() or not isinstance(invoices,list) or len(invoices)>300:
        fail("finance_invalid_invoices")
    buckets = {k:D(0) for k in ("not_due","1_30","31_60","61_90","91_plus")}
    payable = dict(buckets)
    ids = set()
    with localcontext() as ctx:
        ctx.prec = 100
        for inv in invoices:
            fields(inv,("id","kind","due_date","outstanding"))
            ident = text(inv["id"])
            if ident in ids or inv["kind"] not in ("receivable","payable"):
                fail("finance_invalid_invoices")
            ids.add(ident)
            days = (as_of-day(inv["due_date"])).days
            key = "not_due" if days<=0 else "1_30" if days<=30 else "31_60" if days<=60 else "61_90" if days<=90 else "91_plus"
            (buckets if inv["kind"]=="receivable" else payable)[key] += amount(inv["outstanding"])
        return {"currency":code,"as_of":as_of.isoformat(),"receivables":{k:output(v) for k,v in buckets.items()},
                "payables":{k:output(v) for k,v in payable.items()},
                "total_receivable":output(sum(buckets.values(),D(0))),"total_payable":output(sum(payable.values(),D(0))),
                "saved":False,"assumptions":["Outstanding amounts as of supplied date; no automatic collection or payments."]}


def advanced(tool, raw):
    from desktop.finance_risk import concentration
    handlers = {"returns":series,"fifo":fifo,"trial_balance":trial_balance,"aging":aging,"concentration":concentration}
    if not isinstance(tool,str) or tool not in handlers:
        fail("finance_unknown_calculator")
    return handlers[tool](raw)

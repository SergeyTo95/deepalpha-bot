"""Read-only financial attention report. No scheduling, money movement or model calls."""
from datetime import date,timedelta
from decimal import Decimal,localcontext
from statistics import median
from collections import defaultdict
from desktop.finance import amount,day,number,validate_snapshot
from desktop.finance_plans import month,report,validate_plans

D=Decimal


def build_attention(plans,snapshot,current):
    plans=validate_plans(plans)
    snapshot=validate_snapshot(snapshot) if snapshot is not None else None
    key=current.strftime("%Y-%m")
    first,last=month(key)
    overview=report(plans,snapshot,key,current)
    horizon=current+timedelta(days=14)
    alerts=[]
    def alert(code,item,due=None,**extra):
        alerts.append({"code":code,"id":item["id"],"name":item["name"],
                       "currency":item["currency"],"due":due.isoformat() if due else None,**extra})
    forecasts=[]
    with localcontext() as ctx:
        ctx.prec=200
        for b in overview["budgets"]:
            spent=b["recorded_spend"]
            if spent is None: continue
            used,limit=D(spent),amount(b["data"]["limit"])
            elapsed=(current-first).days+1
            projected=None
            if b["date_range_covered"] and elapsed>=7 and b["transaction_count"]>=3:
                projected=used*last.day/elapsed
            forecasts.append({"id":b["id"],"name":b["name"],"currency":b["currency"],
                              "recorded":spent,"limit":b["data"]["limit"],
                              "projected_month_end":number(projected) if projected is not None else None,
                              "verified_complete":False})
            if used>limit:
                alert("budget_exceeded",b,recorded=spent,limit=b["data"]["limit"])
            elif projected is not None and projected>limit:
                alert("budget_projected_excess",b,projected=number(projected),limit=b["data"]["limit"])
        for g in overview["goals"]:
            due=day(g["data"]["due"])
            if g["status"]!="reached" and due<=horizon:
                alert("goal_overdue" if due<current else "goal_due",g,due,remaining=g["remaining"])
        for i in overview["invoices"]:
            due=day(i["data"]["due"])
            if i["status"]!="settled_as_entered" and due<=horizon:
                alert("invoice_overdue" if due<current else "invoice_due",i,due,
                      outstanding=i["outstanding"],direction=i["data"]["direction"])
        # A recurring date is a plan, never proof of a missed payment.
        next_month=(last+timedelta(days=1)).strftime("%Y-%m")
        occurrences=overview["recurring"]+report(plans,None,next_month,current)["recurring"]
        for p in occurrences:
            due=day(p["planned_date"])
            if current<=due<=horizon:
                alert("recurring_due",p,due,amount=p["data"]["amount"],direction=p["data"]["direction"],paid_verified=False)
        anomalies=[]
        if snapshot:
            accounts={a["id"]:a for a in snapshot["accounts"]}
            # Only prior recorded expenses in the exact project/currency/category group.
            rows=[]
            grouped=defaultdict(list)
            for t in snapshot["transactions"]:
                if t["kind"]!="expense" or not t.get("category"): continue
                a=accounts[t["account_id"]]
                when=day(t["date"])
                if when>current or when<current-timedelta(days=67): continue
                group=(a["project"],a["currency"],t["category"])
                value=amount(t["amount"])
                rows.append((when,group,value,t["id"]))
                if value>0: grouped[group].append((when,value))
            baselines={}
            for when,group,value,ident in rows:
                if when<current-timedelta(days=6): continue
                start=when-timedelta(days=60)
                if day(snapshot["period_start"])>start or day(snapshot["period_end"])<when: continue
                cache_key=(group,when)
                if cache_key not in baselines:
                    history=[v for d,v in grouped[group] if start<=d<when]
                    if len(history)<8:
                        baselines[cache_key]=None
                    else:
                        baseline=median(history)
                        mad=median([abs(v-baseline) for v in history])
                        baselines[cache_key]=(baseline,mad,len(history))
                cached=baselines[cache_key]
                if cached is None: continue
                baseline,mad,count=cached
                if value>max(baseline*3,baseline+6*mad):
                    anomalies.append({"transaction_id":ident,"date":when.isoformat(),"project":group[0],
                                      "currency":group[1],"category":group[2],"amount":number(value),
                                      "historical_median":number(baseline),"history_count":count,
                                      "status":"review_only"})
        anomalies.sort(key=lambda r:(r["date"],r["transaction_id"]),reverse=True)
    alerts.sort(key=lambda a:(a["due"] is None,a["due"] or "",a["code"],a["id"]))
    return {"as_of":current.isoformat(),"month":key,"horizon_days":14,"alerts":alerts[:100],
            "alert_count":len(alerts),"budget_forecasts":forecasts,"unusual_expenses":anomalies[:20],
            "unusual_expense_count":len(anomalies),"ledger_available":snapshot is not None,
            "automated_delivery":False,"automatic_payments":False,
            "assumptions":["Budget projection extrapolates recorded month-to-date expenses linearly; minimum 7 days and 3 transactions, not verified complete.",
                           "Unusual expenses: last 7 days compared with at least 8 positive prior observations in 60 days, same project/currency/category; above both 3x median and median+6 MAD.",
                           "Anomalies are not fraud findings. Recurring dates are plans, invoice payments are user-entered. No currency conversion."]}

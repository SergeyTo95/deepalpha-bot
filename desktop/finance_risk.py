"""Read-only concentration and scenario analytics on explicit single-currency inputs."""
from decimal import Decimal, localcontext
from desktop.finance import fields, currency, amount, text, fail
from desktop.finance_center import signed, output

D = Decimal


def concentration(raw):
    fields(raw, ("currency", "positions"))
    code = currency(raw["currency"])
    positions = raw["positions"]
    if not isinstance(positions, list) or not 1 <= len(positions) <= 200:
        fail("finance_invalid_positions")
    seen, values = set(), []
    with localcontext() as ctx:
        ctx.prec = 100
        for p in positions:
            fields(p, ("id", "value", "shock_percent"))
            key = text(p["id"])
            value, shock = amount(p["value"]), signed(p["shock_percent"])
            if key in seen or value <= 0 or not -100 <= shock <= 1000:
                fail("finance_invalid_positions")
            seen.add(key)
            values.append((key, value, shock))
        total = sum((v for _,v,_ in values), D(0))
        ranked = sorted(values, key=lambda p: (-p[1], p[0]))
        weights = [v/total for _,v,_ in ranked]
        hhi = sum((w*w for w in weights), D(0))
        delta = sum((v*s/100 for _,v,s in ranked), D(0))
        return {"currency":code, "total_value":output(total),
                "top_one_percent":output(weights[0]*100),
                "top_three_percent":output(sum(weights[:3],D(0))*100),
                "hhi":output(hhi),"effective_positions":output(1/hhi),
                "scenario_value":output(total+delta),
                "scenario_change_percent":output(delta/total*100),
                "positions":[{"id":key,"weight_percent":output(v/total*100),
                              "scenario_change":output(v*s/100)} for key,v,s in ranked],
                "saved":False,"assumptions":["Complete positive long-only values in one currency at one date, supplied by user.",
                "HHI uses position values, not issuer or factor exposure. Scenario shocks are simultaneous assumptions, not probabilities."]}

"""Offline qualification only. No provider access or execution of trades."""
import math
from datetime import timedelta
from desktop.finance import day, fields, fail, text, today
from desktop.finance_center import signed


def return_matrix(raw):
    fields(raw, ("assets", "rows"))
    assets, rows = raw["assets"], raw["rows"]
    if not isinstance(assets,list) or not 2<=len(assets)<=20 or not isinstance(rows,list) or not 60<=len(rows)<=1000:
        fail("finance_quant_invalid_dataset")
    names=[text(a,40) for a in assets]
    if len(set(names))!=len(names):
        fail("finance_quant_invalid_dataset")
    dates, values = [], []
    for row in rows:
        fields(row,("date","returns"))
        stamp=day(row["date"])
        if stamp>today() or (dates and stamp-dates[-1]!=timedelta(days=1)):
            fail("finance_quant_invalid_dataset")
        fields(row["returns"],tuple(names))
        vals=[signed(row["returns"][a]) for a in names]
        if any(not -1<v<=10 for v in vals):
            fail("finance_quant_invalid_return")
        dates.append(stamp)
        values.append([float(v) for v in vals])
    return names,dates,values


def qualify(raw):
    names,dates,values=return_matrix(raw)
    # Imports deliberately isolated from the web application.
    import numpy as np
    import pandas as pd
    import quantstats as qs
    from pypfopt import EfficientFrontier

    frame=pd.DataFrame(values,index=pd.DatetimeIndex(dates),columns=names)
    # Estimate only on chronological training interval, evaluate frozen weights
    # separately on held-out observations. Daily calendar returns, not prices.
    split=int(len(frame)*.7)
    train,holdout=frame.iloc[:split],frame.iloc[split:]
    cov=train.cov()*365
    if not np.isfinite(cov.to_numpy()).all() or (np.linalg.eigvalsh(cov.to_numpy()) < -1e-9).any():
        fail("finance_quant_invalid_covariance")
    ef=EfficientFrontier(None,cov,weight_bounds=(0,1))
    ef.min_volatility()
    w=np.asarray(ef.weights,dtype=float)
    if not np.isfinite(w).all() or abs(w.sum()-1)>1e-6 or (w < -1e-7).any() or (w>1+1e-7).any():
        fail("finance_quant_invalid_weights")
    # Scenario assumes daily rebalancing to these fixed weights, without costs.
    w=np.maximum(w,0);w/=w.sum()
    scenarios={"minimum_variance":holdout.dot(w),"equal_weight":holdout.mean(axis=1)}
    metrics={}
    for name,returns in scenarios.items():
        index=(1+returns).cumprod()
        # Include initial unit capital to avoid losing an initial drawdown.
        prices=pd.concat([pd.Series([1.0],index=[returns.index[0]-pd.Timedelta(days=1)]),index])
        result={"cumulative_return":float(index.iloc[-1]-1),
                "max_drawdown":float(qs.stats.max_drawdown(prices)),
                "annualized_volatility":float(qs.stats.volatility(returns,periods=365,prepare_returns=False))}
        if not all(math.isfinite(x) for x in result.values()):
            fail("finance_quant_invalid_result")
        metrics[name]=result
    return {"mode":"offline_historical_scenario","training_rows":split,"holdout_rows":len(holdout),
            "weights":dict(zip(names,map(float,w))),"holdout":metrics,"production_qualified":False,
            "automatic_execution":False,"assumptions":["Calendar-day total returns in one currency, externally validated.",
            "Long-only, fully invested, daily rebalanced, no transaction costs or taxes; not a recommended allocation."]}

"""Read-only public candle qualification and deterministic technical indicators."""
import os
from datetime import datetime,timezone
from decimal import Decimal,localcontext
from desktop.finance import amount,fields,fail,number
from desktop.finance_market import enabled
from desktop.finance_research import read_json

D=Decimal
PAIRS={"BTC/USD":("XBTUSD","XXBTZUSD"),"ETH/USD":("ETHUSD","XETHZUSD"),
       "SOL/USD":("SOLUSD","SOLUSD"),"BTC/EUR":("XBTEUR","XXBTZEUR"),
       "ETH/EUR":("ETHEUR","XETHZEUR")}
INTERVALS=(15,60,240,1440)


def validate_candles(rows,interval,now):
    if type(interval) is not int or interval not in INTERVALS:
        fail("finance_terminal_interval")
    if not isinstance(rows,list) or not 1<=len(rows)<=720:
        fail("finance_terminal_candles")
    out=[]; previous=None; step=interval*60
    for r in rows:
        fields(r,("time","open","high","low","close","volume"))
        stamp=r["time"]
        if type(stamp) is not int or stamp<0 or stamp%step or stamp+step>now or (previous is not None and stamp<=previous):
            fail("finance_terminal_candles")
        previous=stamp
        o,h,l,c,v=(amount(r[k]) for k in ("open","high","low","close","volume"))
        if min(o,h,l,c)<=0 or l>min(o,c) or h<max(o,c) or h<l:
            fail("finance_terminal_candles")
        out.append({"time":stamp,"open":o,"high":h,"low":l,"close":c,"volume":v})
    return out


def ema(values,period):
    out=[None]*len(values)
    if len(values)<period:return out
    value=sum(values[:period],D(0))/period
    out[period-1]=value
    alpha=D(2)/(period+1)
    for i in range(period,len(values)):
        value=values[i]*alpha+value*(1-alpha)
        out[i]=value
    return out


def indicators(rows,interval,now):
    candles=validate_candles(rows,interval,now)
    # Do not bridge missing intervals or manufacture zero-volume candles.
    start=0
    for i in range(1,len(candles)):
        if candles[i]["time"]-candles[i-1]["time"]!=interval*60:start=i
    x=[r["close"] for r in candles[start:]]
    with localcontext() as ctx:
        ctx.prec=90
        e12,e26=ema(x,12),ema(x,26)
        macd=[a-b for a,b in zip(e12,e26) if a is not None and b is not None]
        signal=ema(macd,9)[-1] if macd else None
        sma=sum(x[-20:],D(0))/20 if len(x)>=20 else None
        std=(sum(((v-sma)**2 for v in x[-20:]),D(0))/20).sqrt() if sma is not None else None
        rsi=None
        if len(x)>=15:
            changes=[b-a for a,b in zip(x,x[1:])]
            gain=sum((max(v,D(0)) for v in changes[:14]),D(0))/14
            loss=sum((max(-v,D(0)) for v in changes[:14]),D(0))/14
            for v in changes[14:]:
                gain=(gain*13+max(v,D(0)))/14
                loss=(loss*13+max(-v,D(0)))/14
            rsi=D(50) if not gain and not loss else D(100) if not loss else 100-100/(1+gain/loss)
        metrics={"sma20":sma,"ema12":e12[-1],"ema26":e26[-1],"rsi14":rsi,
                 "macd":macd[-1] if macd else None,"macd_signal":signal,
                 "macd_histogram":macd[-1]-signal if macd and signal is not None else None,
                 "bollinger_upper":sma+2*std if sma is not None else None,
                 "bollinger_middle":sma,"bollinger_lower":sma-2*std if sma is not None else None}
        return {"interval_minutes":interval,"last_closed_at":candles[-1]["time"]+interval*60,
                "contiguous_bars":len(x),"gap_detected":start>0,
                "candles":[{k:number(v) if isinstance(v,D) else v for k,v in r.items()} for r in candles[-120:]],
                "indicators":{k:number(v) if v is not None else None for k,v in metrics.items()},
                "limitations":["Indicators use only the most recent contiguous run of closed candles.",
                               "EMA seeded with SMA; RSI Wilder smoothing; Bollinger population standard deviation.",
                               "Historical statistics, not trading signals."]}


def public_candles(pair,interval,*,opener=None,now=None):
    if not isinstance(pair,str) or pair not in PAIRS or type(interval) is not int or interval not in INTERVALS:
        fail("finance_terminal_pair_or_interval")
    if not enabled() or os.getenv("VELIA_FINANCE_KRAKEN_ENABLED","false").lower()!="true":
        fail("finance_market_disabled")
    requested,key=PAIRS[pair]
    current=now or datetime.now(timezone.utc)
    doc=read_json("https://api.kraken.com/0/public/OHLC?pair="+requested+"&interval="+str(interval),
                  "VELIA-Finance/1.0",1024*1024,opener)
    if not isinstance(doc,dict) or doc.get("error")!=[] or not isinstance(doc.get("result"),dict):
        fail("finance_market_invalid_data")
    result=doc["result"]
    if set(result)!={key,"last"} or not isinstance(result[key],list) or not 2<=len(result[key])<=720:
        fail("finance_market_invalid_data")
    rows=[]
    # Kraken's last row is the uncommitted candle, always excluded.
    for row in result[key][:-1]:
        if not isinstance(row,list) or len(row)!=8:fail("finance_market_invalid_data")
        rows.append(dict(zip(("time","open","high","low","close","volume"),
                             (row[0],row[1],row[2],row[3],row[4],row[6]))))
    report=indicators(rows,interval,int(current.timestamp()))
    report.update(source="Kraken public OHLC",pair=pair,retrieved_at=current.isoformat(),
                  tradable_quote=False,production_qualified=False)
    return report

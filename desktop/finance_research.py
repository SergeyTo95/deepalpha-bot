"""Public annual issuer research and explicit-input peer comparisons.

No model calls, trading, personal records or invented missing facts.
"""
import json
import os
import re
import time
import threading
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
from datetime import datetime, timezone
from urllib.request import Request, build_opener
from desktop.finance import day, today, fields, text, amount, fail, number
from desktop.finance_center import signed
from desktop.finance_market import enabled, NoRedirect

D=Decimal
TAGS={
    "revenue":(("RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"),True),
    "gross_profit":(("GrossProfit",),True),
    "operating_income":(("OperatingIncomeLoss",),True),
    "net_income":(("NetIncomeLoss",),True),
    "operating_cash_flow":(("NetCashProvidedByUsedInOperatingActivities",),True),
    "capex":(("PaymentsToAcquirePropertyPlantAndEquipment",),True),
    "assets":(("Assets",),False),
    "liabilities":(("Liabilities",),False),
    "equity":(("StockholdersEquity",),False),
    "cash":(("CashAndCashEquivalentsAtCarryingValue",),False),
}
INDICATORS={
    "gdp_growth":"NY.GDP.MKTP.KD.ZG",
    "inflation":"FP.CPI.TOTL.ZG",
    "unemployment":"SL.UEM.TOTL.ZS",
    "public_debt":"GC.DOD.TOTL.GD.ZS",
    "gdp_per_capita_growth":"NY.GDP.PCAP.KD.ZG",
    "current_account":"BN.CAB.XOKA.GD.ZS",
    "investment":"NE.GDI.TOTL.ZS",
    "exports":"NE.EXP.GNFS.ZS",
    "imports":"NE.IMP.GNFS.ZS",
    "real_interest_rate":"FR.INR.RINR",
}



def read_json(url,agent,limit,opener=None):
    req=Request(url,headers={"Accept":"application/json","User-Agent":agent})
    with (opener or build_opener(NoRedirect())).open(req,timeout=10) as response:
        raw=response.read(limit+1)
    if len(raw)>limit:
        fail("finance_market_response_limit")
    return json.loads(raw,parse_float=D)


def numeric(value):
    if isinstance(value,bool) or not isinstance(value,(int,D)):
        fail("finance_market_invalid_data")
    v=D(value)
    if not v.is_finite() or abs(v)>D("1e30"):
        fail("finance_market_invalid_data")
    return v


def annual_facts(doc,cik,accession,start,end,as_of):
    """Exact accession + exact duration or balance date; conflict means unavailable."""
    first,last,cutoff=day(start),day(end),day(as_of)
    if not 330<=(last-first).days+1<=400 or last>cutoff or cutoff>today():
        fail("finance_research_invalid_period")
    if not isinstance(cik,str) or not re.fullmatch(r"[0-9]{1,10}",cik) or not int(cik):
        fail("finance_market_invalid_cik")
    if not isinstance(accession,str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",accession):
        fail("finance_research_invalid_accession")
    if str(doc.get("cik","")).lstrip("0")!=cik.lstrip("0"):
        fail("finance_market_invalid_data")
    name=text(doc.get("entityName"),300)
    concepts=doc.get("facts",{}).get("us-gaap",{})
    metrics={}
    for key,(tags,duration) in TAGS.items():
        candidates=[]
        for tag in tags:
            units=concepts.get(tag,{}).get("units",{}).get("USD",[])
            if not isinstance(units,list):
                fail("finance_market_invalid_data")
            for fact in units:
                if fact.get("accn")!=accession or fact.get("form") not in ("10-K","10-K/A"):
                    continue
                if fact.get("end")!=end or (fact.get("start")!=start if duration else "start" in fact):
                    continue
                filed=day(fact["filed"])
                if not last<=filed<=cutoff:
                    continue
                candidates.append((numeric(fact["val"]),tag,fact["filed"]))
        values={v for v,_,_ in candidates}
        if len(values)!=1:
            metrics[key]={"value":None,"status":"conflict" if values else "missing"}
        else:
            v,tag,filed=candidates[0]
            metrics[key]={"value":number(v),"status":"reported","tag":tag,"filed":filed,
                          "unit":"USD","start":start if duration else None,"end":end,"accession":accession}
    if not any(m["status"]=="reported" for m in metrics.values()):
        fail("finance_research_no_matching_facts")
    # Accession prefix may differ from issuer CIK (filing agent); archive path uses issuer.
    url="https://www.sec.gov/Archives/edgar/data/"+str(int(cik))+"/"+accession.replace("-","")+"/"+accession+"-index.html"
    return {"cik":cik.zfill(10),"name":name,"period_start":start,"period_end":end,"as_of":as_of,
            "accession":accession,"currency":"USD","source":"SEC EDGAR Company Facts",
            "source_url":url,"metrics":metrics,"saved":False,
            "limitations":["US GAAP and USD only; standard tags, exact annual filing and period.",
                           "Missing and conflicting facts are not imputed. No restatement selection or market quote."]}


def sec_annual(cik,accession,start,end,as_of,*,opener=None):
    if not isinstance(cik,str) or not re.fullmatch(r"[0-9]{1,10}",cik) or not int(cik):
        fail("finance_market_invalid_cik")
    if not enabled():fail("finance_market_disabled")
    contact=os.getenv("VELIA_FINANCE_SEC_USER_AGENT","")
    if not re.fullmatch(r"[ -~]{10,160}",contact) or "@" not in contact:
        fail("finance_market_sec_contact_required")
    url="https://data.sec.gov/api/xbrl/companyfacts/CIK"+cik.zfill(10)+".json"
    return annual_facts(read_json(url,contact,16*1024*1024,opener),cik,accession,start,end,as_of)


def peer_comparison(raw):
    """User supplies comparable annual fundamentals and dated market values."""
    fields(raw,("companies",))
    companies=raw["companies"]
    if not isinstance(companies,list) or not 2<=len(companies)<=8:
        fail("finance_research_invalid_peers")
    result=[]; ids=set(); comparison_date=None; period=None
    with localcontext() as ctx:
        ctx.prec=100
        for row in companies:
            fields(row,("name","currency","period_start","period_end","market_date","source","market_source",
                        "revenue","net_income","operating_income","equity","market_cap","debt","cash","ebitda"))
            name=text(row["name"],120)
            if name in ids or row["currency"]!="USD":fail("finance_research_invalid_peers")
            ids.add(name)
            first,last,market=day(row["period_start"]),day(row["period_end"]),day(row["market_date"])
            if not 330<=(last-first).days+1<=400 or not last<=market<=today():
                fail("finance_research_invalid_period")
            if comparison_date is not None and market!=comparison_date:fail("finance_research_mismatched_market_dates")
            comparison_date=market
            if period is not None and (first,last)!=period:fail("finance_research_mismatched_periods")
            period=(first,last)
            source=text(row["source"],300); market_source=text(row["market_source"],300)
            values={k:(None if row[k] is None else signed(row[k])) for k in
                    ("revenue","net_income","operating_income","equity","market_cap","debt","cash","ebitda")}
            if any(values[k] is not None and values[k]<0 for k in ("revenue","market_cap","debt","cash")):
                fail("finance_research_invalid_peers")
            def ratio(a,b,scale=1):
                return number(a/b*scale) if a is not None and b is not None and b>0 else None
            m=values["market_cap"]; debt=values["debt"]; cash=values["cash"]
            ev=m+debt-cash if None not in (m,debt,cash) else None
            result.append({"name":name,"source":source,"market_source":market_source,
                           "enterprise_value_simplified":number(ev) if ev is not None else None,
                           "pe":ratio(m,values["net_income"]),"ps":ratio(m,values["revenue"]),
                           "pb":ratio(m,values["equity"]),
                           "ev_ebitda":ratio(ev,values["ebitda"]) if ev is not None and ev>=0 else None,
                           "operating_margin_percent":ratio(values["operating_income"],values["revenue"],100),
                           "net_margin_percent":ratio(values["net_income"],values["revenue"],100)})
    return {"currency":"USD","market_date":comparison_date.isoformat(),"period_start":period[0].isoformat(),
            "period_end":period[1].isoformat(),"companies":result,"verified":False,"saved":False,
            "limitations":["User-provided comparable annual inputs, not verified prices or filings.",
                           "EV simplified to market capitalization + debt - cash; no preferred stock or minority interest.",
                           "EBITDA provided explicitly, not inferred. No ranking, trade instruction or valuation target."]}


_catalog_lock=threading.Lock()
_catalog_cache=None
_catalog_expires=0.0


def country_catalog(*,opener=None):
    """All economies in provider catalog; exclude aggregate groups, not territories."""
    global _catalog_cache,_catalog_expires
    if not enabled():fail("finance_market_disabled")
    with _catalog_lock:
        now=time.monotonic()
        if opener is None and _catalog_cache is not None and now<_catalog_expires:
            return deepcopy(_catalog_cache)
        rows=[]; seen=set(); expected_pages=None; expected_total=None
        for page in range(1,11):
            url="https://api.worldbank.org/v2/country?format=json&per_page=100&page="+str(page)
            doc=read_json(url,"VELIA-Finance/1.0",512*1024,opener)
            if not isinstance(doc,list) or len(doc)!=2 or not isinstance(doc[0],dict) or not isinstance(doc[1],list) or len(doc[1])>100:
                fail("finance_market_invalid_data")
            meta=doc[0]
            pages=int(meta["pages"]); total=int(meta["total"])
            if not 1<=pages<=10 or not 1<=total<=1000 or int(meta["page"])!=page:
                fail("finance_market_invalid_data")
            if expected_pages is None: expected_pages,expected_total=pages,total
            if (pages,total)!=(expected_pages,expected_total):fail("finance_market_invalid_data")
            for row in doc[1]:
                code=row.get("id")
                if not isinstance(code,str) or not re.fullmatch("[A-Z]{3}",code) or code in seen:
                    fail("finance_market_invalid_data")
                seen.add(code)
                region=row.get("region",{})
                if region.get("value")=="Aggregates" or region.get("id")=="NA":
                    continue
                rows.append({"code":code,"name":text(row.get("name"),200),
                             "region":text(region.get("value"),120)})
            if page==pages:break
        if len(seen)!=expected_total or not rows:fail("finance_market_invalid_data")
        rows.sort(key=lambda r:(r["name"].casefold(),r["code"]))
        result={"countries":rows,"count":len(rows),"source":"World Bank country catalog",
                "includes_territories":True,"aggregates_excluded":True,
                "retrieved_at":datetime.now(timezone.utc).isoformat()}
        if opener is None:
            _catalog_cache=deepcopy(result);_catalog_expires=time.monotonic()+86400
        return result


def macro_history(country,indicator,*,opener=None,catalog=None):
    if not isinstance(country,str) or not re.fullmatch("[A-Z]{3}",country) or not isinstance(indicator,str) or indicator not in INDICATORS:
        fail("finance_research_invalid_indicator")
    if not enabled():fail("finance_market_disabled")
    catalog=country_catalog(opener=opener) if catalog is None else catalog
    if country not in {row["code"] for row in catalog["countries"]}:
        fail("finance_research_invalid_country")
    code=INDICATORS[indicator]; year=today().year
    url="https://api.worldbank.org/v2/country/"+country+"/indicator/"+code+"?format=json&source=2&date="+str(year-9)+":"+str(year)+"&per_page=20"
    doc=read_json(url,"VELIA-Finance/1.0",256*1024,opener)
    if not isinstance(doc,list) or len(doc)!=2 or not isinstance(doc[0],dict):
        fail("finance_market_invalid_data")
    if doc[1] is None and str(doc[0].get("total"))=="0":
        records=[]
    elif isinstance(doc[1],list) and len(doc[1])<=20 and str(doc[0].get("pages"))=="1":
        records=doc[1]
    else:fail("finance_market_invalid_data")
    points=[]; years=set()
    for r in records:
        if r.get("countryiso3code")!=country or r.get("indicator",{}).get("id")!=code:
            fail("finance_market_invalid_data")
        stamp=r.get("date")
        if not isinstance(stamp,str) or not re.fullmatch(r"[0-9]{4}",stamp) or not year-9<=int(stamp)<=year or stamp in years:
            fail("finance_market_invalid_data")
        years.add(stamp)
        points.append({"year":stamp,"value":None if r.get("value") is None else number(numeric(r["value"]))})
    observed={p["year"]:p["value"] for p in points}
    points=[{"year":str(y),"value":observed.get(str(y))} for y in range(year-9,year+1)]
    return {"country":country,"indicator":indicator,"indicator_code":code,"source":"World Bank WDI",
            "source_url":"https://data.worldbank.org/indicator/"+code,"frequency":"annual","unit":"percent",
            "retrieved_at":datetime.now(timezone.utc).isoformat(),"observations":points,"saved":False,
            "limitations":["Historical annual data may lag and be revised; missing years are not zero. Not a live economic calendar."]}

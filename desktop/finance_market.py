"""Read-only public ECB reference-rate adapter. Explicit opt-in, no private inputs."""
import csv
import io
import os
import re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from desktop.finance import day, amount, fail, today

ECB = "https://data-api.ecb.europa.eu/service/data/EXR/"
MAX_BYTES = 256 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def enabled():
    return os.getenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED", "false").lower() in {"1", "true", "yes"}


def ecb_rate(code, *, opener=None):
    if not isinstance(code, str) or not re.fullmatch("[A-Z]{3}", code) or code == "EUR":
        fail("finance_market_currency_unsupported")
    if not enabled():
        fail("finance_market_disabled")
    url = ECB + "D." + code + ".EUR.SP00.A?lastNObservations=1&format=csvdata"
    req = Request(url, headers={"Accept": "text/csv", "User-Agent": "VELIA-Finance/1.0"})
    with (opener or build_opener(NoRedirect())).open(req, timeout=8) as res:
        raw = res.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        fail("finance_market_response_limit")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    if len(rows) != 1:
        fail("finance_market_unavailable")
    row = rows[0]
    if (row.get("CURRENCY") != code or row.get("CURRENCY_DENOM") != "EUR"
            or day(row["TIME_PERIOD"]) > today() or amount(row["OBS_VALUE"]) <= 0):
        fail("finance_market_invalid_data")
    return {"base": "EUR", "quote": code, "rate": row["OBS_VALUE"], "date": row["TIME_PERIOD"],
            "source": "ECB reference rate", "source_url": "https://data.ecb.europa.eu/",
            "indicative": True, "tradable_quote": False, "saved": False}


# SEC submissions endpoint supplies source-backed filing metadata, not valuations.
# Only public CIK leaves the application; explicit operator contact is mandatory.
def sec_filings(cik, *, opener=None):
    import json
    if not isinstance(cik,str) or not re.fullmatch(r"[0-9]{1,10}",cik) or int(cik)==0:
        fail("finance_market_invalid_cik")
    if not enabled():
        fail("finance_market_disabled")
    contact = os.getenv("VELIA_FINANCE_SEC_USER_AGENT","")
    if not re.fullmatch(r"[ -~]{10,160}",contact) or "@" not in contact:
        fail("finance_market_sec_contact_required")
    padded = cik.zfill(10)
    req = Request("https://data.sec.gov/submissions/CIK"+padded+".json",
                  headers={"Accept":"application/json","User-Agent":contact})
    with (opener or build_opener(NoRedirect())).open(req,timeout=10) as res:
        raw = res.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:
        fail("finance_market_response_limit")
    doc = json.loads(raw)
    if str(doc.get("cik","")).lstrip("0") != padded.lstrip("0"):
        fail("finance_market_invalid_data")
    name = doc.get("name")
    if not isinstance(name,str) or not name or len(name)>300:
        fail("finance_market_invalid_data")
    recent = doc["filings"]["recent"]
    keys = ("form","filingDate","accessionNumber","primaryDocument")
    if any(not isinstance(recent.get(k),list) for k in keys) or len({len(recent[k]) for k in keys})!=1:
        fail("finance_market_invalid_data")
    results=[]
    for form,date,accession,document in zip(*(recent[k] for k in keys)):
        if form not in ("10-K","10-Q","8-K","20-F","6-K","10-K/A","10-Q/A"):
            continue
        if not isinstance(accession,str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}",accession):
            continue
        if not isinstance(document,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,150}",document) or document in (".",".."):
            continue
        if day(date)>today():
            continue
        results.append({"form":form,"filing_date":date,"accession":accession,
            "url":"https://www.sec.gov/Archives/edgar/data/"+str(int(cik))+"/"+accession.replace("-","")+"/"+document})
        if len(results)>=25:
            break
    return {"cik":padded,"name":name,"filings":results,"source":"SEC EDGAR",
            "saved":False,"financial_metrics_extracted":False}

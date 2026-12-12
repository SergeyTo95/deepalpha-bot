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

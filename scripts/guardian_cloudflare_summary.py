"""Manual read-only Cloudflare WAF aggregate report. No raw request fields.
Run only in an authorized operator environment; not a public endpoint.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import Request, build_opener, HTTPRedirectHandler

URL = "https://api.cloudflare.com/client/v4/graphql"
MAX_BYTES = 65536
ACTIONS = frozenset({"block", "challenge", "jschallenge", "managed_challenge",
                     "log", "allow", "skip", "bypass", "connectionclose",
                     "challenge_solved", "managed_challenge_solved"})
QUERY = """query Guardian($zone: string, $filter: FirewallEventsAdaptiveFilter_InputObject) {
  viewer { zones(filter: {zoneTag: $zone}) {
    firewallEventsAdaptiveGroups(limit: 100, filter: $filter, orderBy: [count_DESC]) {
      count dimensions { action }
    }
  } }
}"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def summarize(data):
    if not isinstance(data, dict) or data.get("errors"):
        raise ValueError("analytics_unavailable")
    zones = data["data"]["viewer"]["zones"]
    if not isinstance(zones, list) or len(zones) != 1:
        raise ValueError("zone_unavailable")
    groups = zones[0]["firewallEventsAdaptiveGroups"]
    if not isinstance(groups, list) or len(groups) >= 100:
        raise ValueError("analytics_incomplete")
    totals = {}
    for group in groups:
        action = group["dimensions"]["action"]
        if not isinstance(action, str):
            raise ValueError("invalid_action")
        action = action.lower()
        action = action if action in ACTIONS else "other"
        count = group["count"]
        if type(count) is not int or not 0 <= count <= 10**12:
            raise ValueError("invalid_count")
        totals[action] = totals.get(action, 0) + count
    return {"status": "ok", "window_minutes": 15, "action_counts": totals,
            "source": "cloudflare_waf_adaptive", "estimated_or_sampled": True,
            "automatic_remediation": False}


def fetch_summary(zone, token, *, now=None, opener=None):
    if not re.fullmatch(r"[a-fA-F0-9]{32}", zone or "") or not token or len(token) > 512:
        raise ValueError("credentials_not_configured")
    now = now or datetime.now(timezone.utc)
    stamp = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {"query": QUERY, "variables": {"zone": zone, "filter": {
        "datetime_geq": stamp(now - timedelta(minutes=15)), "datetime_lt": stamp(now)}}}
    request = Request(URL, data=json.dumps(payload).encode("utf-8"),
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                      method="POST")
    opener = opener or build_opener(NoRedirect())
    with opener.open(request, timeout=10) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("response_limit")
    return summarize(json.loads(raw))


def main():
    try:
        result = fetch_summary(os.environ.get("VELIA_GUARDIAN_CF_ZONE_ID", ""),
                               os.environ.get("VELIA_GUARDIAN_CF_ANALYTICS_TOKEN", ""))
    except Exception:
        # Never print API errors, tokens, zone ids, URLs or raw response bodies.
        print(json.dumps({"status": "unavailable", "source": "cloudflare_waf_adaptive"}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

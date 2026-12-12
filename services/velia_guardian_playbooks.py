"""Local, advisory-only SOC triage, response and recovery plans."""
from collections import defaultdict

# Fixed trusted codes only; no raw telemetry, model calls or side effects.
PLAYBOOKS = {
    "edge": (
        frozenset({"probe_blocked", "auth_rate_limited"}),
        "Review edge and authentication traffic",
        ("Check WAF aggregate counters and authentication availability.",
         "Compare against normal traffic and verify trusted proxy configuration.",
         "Ask the owner to approve any narrowly scoped temporary edge rule."),
        ("Verify legitimate login and API requests.",
         "Remove temporary rules only after owner review.",
         "Compare new incident counts against the baseline."),
    ),
    "identity": (
        frozenset({"refresh_replay", "device_mismatch", "session_revoked"}),
        "Investigate session integrity",
        ("Review the existing owner-scoped authentication audit.",
         "Confirm affected sessions through trusted identity records.",
         "Request owner approval for targeted session revocation if warranted."),
        ("Verify legitimate sign-in and refresh flows.",
         "Confirm revoked sessions no longer authenticate.",
         "Monitor for recurring replay events."),
    ),
    "agent": (
        frozenset({"agent_access_warning", "tool_policy_denied"}),
        "Investigate agent permissions",
        ("Review the current tool registry and approval policy.",
         "Confirm the scope of the affected connector using its audit records.",
         "Request owner approval before restricting a connector grant."),
        ("Test an approved read-only operation.",
         "Verify writes still require the correct approval.",
         "Restore any restricted grant only after owner review."),
    ),
    "credentials": (
        frozenset({"secret_scan_alert"}),
        "Investigate possible credential exposure",
        ("Review scanner findings privately in an authorized checkout.",
         "Confirm the credential owner and affected service.",
         "Request owner approval for rotation and dependent-service updates."),
        ("Verify replacement credentials and service health.",
         "Confirm the retired credential is rejected.",
         "Repeat the secret scan without exposing findings."),
    ),
}


def assess(snapshot):
    """Group recent alert types, never infer shared attacker or compromise."""
    result = {"engine": "local_rules", "scope": "current_process",
              "assessment_window_seconds": 900, "state": "disabled",
              "groups": [], "automatic_execution": False,
              "requires_owner_approval_for_changes": True}
    if snapshot.get("enabled") is not True:
        return result
    result["state"] = "no_recent_alerts"
    known = frozenset().union(*(item[0] for item in PLAYBOOKS.values()))
    seen = defaultdict(set)
    for row in snapshot.get("incidents", [])[:128]:
        if not isinstance(row, dict):
            continue
        code, age = row.get("event"), row.get("age_seconds")
        if not isinstance(code, str) or code not in known or type(age) is not int or not 0 <= age < 900:
            continue
        for domain, (codes, _, _, _) in PLAYBOOKS.items():
            if code in codes:
                seen[domain].add(code)
    for domain, (_, title, response, recovery) in PLAYBOOKS.items():
        codes = seen.get(domain)
        if not codes:
            continue
        priority = "high" if codes & {"refresh_replay", "secret_scan_alert"} else "review"
        result["groups"].append({"domain": domain, "priority": priority,
                                 "title": title, "signals": sorted(codes),
                                 "response": list(response), "recovery": list(recovery),
                                 "status": "unverified", "execution": "manual_only"})
    result["groups"].sort(key=lambda group: (group["priority"] != "high", group["domain"]))
    if result["groups"]:
        result["state"] = "review_required"
    return result

import unittest
from services.velia_guardian_playbooks import assess


def event(code, age=0, **extra):
    return {"event": code, "age_seconds": age, **extra}


class PlaybookTests(unittest.TestCase):
    def test_disabled(self):
        self.assertEqual(assess({"enabled": False, "incidents": [event("refresh_replay")]})["groups"], [])

    def test_no_recent_alerts_is_not_clean_verdict(self):
        report = assess({"enabled": True, "incidents": [event("refresh_replay", 900)]})
        self.assertEqual(report["state"], "no_recent_alerts")
        self.assertFalse(report["automatic_execution"])

    def test_groups_deduplicate_and_prioritize(self):
        report = assess({"enabled": True, "incidents": [event("probe_blocked"), event("refresh_replay"), event("device_mismatch"), event("refresh_replay")]})
        self.assertEqual([g["domain"] for g in report["groups"]], ["identity", "edge"])
        self.assertEqual(report["groups"][0]["signals"], ["device_mismatch", "refresh_replay"])
        self.assertEqual(report["groups"][0]["status"], "unverified")

    def test_ignores_untrusted_fields(self):
        report = assess({"enabled": True, "incidents": [event("tool_policy_denied", extra_secret="private"), event("private"), event("refresh_replay", -1), event("refresh_replay", True), {}]})
        self.assertNotIn("private", str(report))
        self.assertEqual([g["domain"] for g in report["groups"]], ["agent"])

    def test_all_domains_have_manual_response_and_recovery(self):
        report = assess({"enabled": True, "incidents": [event(c) for c in ("probe_blocked", "refresh_replay", "agent_access_warning", "secret_scan_alert")]})
        self.assertEqual(len(report["groups"]), 4)
        for group in report["groups"]:
            self.assertTrue(group["response"] and group["recovery"])
            self.assertEqual(group["execution"], "manual_only")
        self.assertTrue(report["requires_owner_approval_for_changes"])

    def test_bound_on_input(self):
        report = assess({"enabled": True, "incidents": [event("unknown")]*128 + [event("refresh_replay")]})
        self.assertEqual(report["groups"], [])

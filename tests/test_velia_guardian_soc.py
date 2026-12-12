import unittest
from unittest.mock import patch

from services import velia_guardian_soc as soc


class GuardianSOC(unittest.TestCase):
    def setUp(self):
        with soc._LOCK:
            soc._bucket = None
            soc._counts.clear()
            soc._alerted.clear()
            soc._incidents.clear()

    def test_disabled(self):
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "false"}):
            self.assertIsNone(soc.observe("refresh_replay"))
            self.assertEqual(soc._counts, {})

    def test_fixed_codes_and_no_untrusted_details(self):
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "true"}):
            self.assertIsNone(soc.observe("untrusted text"))
            self.assertIsNone(soc.observe({"event": "refresh_replay"}))
            with self.assertLogs(soc.logger, level="WARNING"):
                result = soc.observe("refresh_replay", timestamp=61)
            self.assertEqual(result["severity"], "high")
            self.assertEqual(result["recommendation"], "review_session_revocation")
            self.assertIsNone(soc.observe("refresh_replay", timestamp=62))
            self.assertEqual(set(result), {"event", "count", "window_seconds", "severity", "recommendation"})

    def test_threshold_and_window(self):
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "true"}):
            for _ in range(4):
                self.assertIsNone(soc.observe("auth_rate_limited", timestamp=1))
            with self.assertLogs(soc.logger, level="WARNING"):
                result = soc.observe("auth_rate_limited", timestamp=1)
            self.assertEqual(result["count"], 5)
            self.assertIsNone(soc.observe("auth_rate_limited", timestamp=61))
            self.assertEqual(soc._counts["auth_rate_limited"], 1)

    def test_safety(self):
        with patch.object(soc, "observe", side_effect=RuntimeError):
            self.assertIsNone(soc.observe_safely("probe_blocked"))

    def test_snapshot_is_bounded_and_expires(self):
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "true"}):
            with patch.object(soc.logger, "warning"):
                for i in range(140):
                    soc.observe("refresh_replay", timestamp=i * 60)
            data = soc.snapshot(timestamp=140 * 60)
            self.assertEqual(len(data["incidents"]), 128)
            self.assertEqual(data["scope"], "current_process")
            self.assertFalse(data["automatic_remediation"])
            data["incidents"][0]["event"] = "changed"
            self.assertEqual(soc.snapshot(timestamp=140*60)["incidents"][0]["event"], "refresh_replay")
            self.assertEqual(soc.snapshot(timestamp=140*60 + 86400)["incidents"], [])

    def test_disabled_snapshot_does_not_reveal_history(self):
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "true"}):
            with patch.object(soc.logger, "warning"):
                soc.observe("refresh_replay", timestamp=0)
        with patch.dict("os.environ", {"VELIA_GUARDIAN_SOC_ENABLED": "false"}):
            self.assertEqual(soc.snapshot(timestamp=1)["incidents"], [])


if __name__ == "__main__":
    unittest.main()

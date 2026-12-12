import unittest
from services.velia_guardian_anomaly import FEATURES, vector, qualify
from scripts.guardian_kitnet_qualify import synthetic


class AnomalyTests(unittest.TestCase):
    def test_strict_metadata(self):
        valid = dict.fromkeys(FEATURES, 1)
        self.assertEqual(len(vector(valid)), 8)
        for invalid in (dict(valid, prompt="private"), dict(valid, probe_blocked=True),
                        dict(valid, auth_rate_limited=-1), dict(valid, refresh_replay=1000001), {}):
            with self.assertRaises(ValueError):
                vector(invalid)

    def test_small_baseline_not_qualified(self):
        with self.assertRaises(ValueError):
            qualify([], [], [])

    def test_real_kitnet_synthetic_smoke(self):
        report = qualify(*synthetic())
        self.assertEqual(report["evaluation_rows"], 150)
        self.assertGreater(report["threshold"], 0)
        self.assertEqual(len(report["flags"]), 150)
        self.assertFalse(report["production_qualified"])
        self.assertFalse(report["automatic_remediation"])
        self.assertGreater(sum(report["flags"][120:]), 0)

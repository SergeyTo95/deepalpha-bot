import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("guardian_cloudflare_summary", Path(__file__).resolve().parents[1] / "scripts" / "guardian_cloudflare_summary.py")
cf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cf)


def payload(groups):
    return {"data": {"viewer": {"zones": [{"firewallEventsAdaptiveGroups": groups}]}}}


class CloudflareTests(unittest.TestCase):
    def test_fixed_fields_only(self):
        report = cf.summarize(payload([
            {"count": 7, "dimensions": {"action": "block", "clientIP": "private"}},
            {"count": 2, "dimensions": {"action": "unknown private detail"}}]))
        self.assertEqual(report["action_counts"], {"block": 7, "other": 2})
        self.assertNotIn("private", json.dumps(report))

    def test_bad_results_are_not_clean(self):
        for data in ({"errors": [{"message": "private"}]}, payload([{"count": -1, "dimensions": {"action": "block"}}]), payload([{}]*100)):
            with self.assertRaises(ValueError):
                cf.summarize(data)

    def test_read_only_aggregate_request(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(json.dumps(payload([])).encode())
        result = cf.fetch_summary("a"*32, "test-token", opener=opener)
        self.assertEqual(result["action_counts"], {})
        req = opener.open.call_args.args[0]
        self.assertEqual(req.full_url, cf.URL)
        self.assertEqual(req.get_method(), "POST")
        self.assertNotIn("clientIP", req.data.decode())
        self.assertFalse(result["automatic_remediation"])

    def test_response_limit(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(b"x"*(cf.MAX_BYTES+1))
        with self.assertRaises(ValueError):
            cf.fetch_summary("a"*32, "test-token", opener=opener)

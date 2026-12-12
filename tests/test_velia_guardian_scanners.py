import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("guardian_static_scan", Path(__file__).resolve().parents[1] / "scripts" / "guardian_static_scan.py")
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)


class ScannerTests(unittest.TestCase):
    def test_missing_tool_fails_closed(self):
        with patch.object(scan.shutil, "which", return_value=None):
            self.assertEqual(scan.scan("gitleaks", Path(".")), 2)

    def test_scan_history_and_worktree(self):
        with patch.object(scan.shutil, "which", return_value="/usr/bin/gitleaks"), patch.object(scan.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(scan.scan("gitleaks", Path(".")), 0)
            self.assertEqual([x.args[0][1] for x in run.call_args_list], ["git", "dir"])
            self.assertIn("--log-opts=--all", run.call_args_list[0].args[0])
            for call in run.call_args_list:
                self.assertIn("--redact=100", call.args[0])
                self.assertEqual(call.kwargs["stdout"], subprocess.DEVNULL)

    def test_detected_secret_blocks(self):
        with patch.object(scan.shutil, "which", return_value="/usr/bin/gitleaks"), patch.object(scan.subprocess, "run", return_value=subprocess.CompletedProcess([], 23)):
            self.assertEqual(scan.scan("gitleaks", Path(".")), 1)

    def test_timeout_not_clean(self):
        with patch.object(scan.shutil, "which", return_value="/usr/bin/gitleaks"), patch.object(scan.subprocess, "run", side_effect=subprocess.TimeoutExpired("gitleaks", 180)):
            self.assertEqual(scan.scan("gitleaks", Path(".")), 2)

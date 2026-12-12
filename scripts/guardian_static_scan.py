"""Run preinstalled, operator-audited scanners locally in a disposable CI checkout.
Do not invoke on production or user data. No report contents printed or uploaded.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def scan(scanner, root):
    exe = shutil.which(scanner)
    if not exe:
        print(f"{scanner}: unavailable")
        return 2
    if scanner == "gitleaks":
        commands = [
            [exe, "git", "--redact=100", "--no-banner", "--exit-code", "23", "--log-opts=--all", str(root)],
            [exe, "dir", "--redact=100", "--no-banner", "--exit-code", "23", str(root)],
        ]
    elif scanner == "atr":
        # Scan source-controlled agent definitions only, never conversations or logs.
        candidates = [root / "agent_core", root / "skills"]
        commands = [[exe, "scan", str(p)] for p in candidates
                    if p.is_dir() and not p.is_symlink()]
        if not commands:
            print("atr: no agent definition directory")
            return 2
    else:
        raise ValueError("unsupported scanner")
    env = {k: v for k, v in os.environ.items() if k in
           {"PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR"}}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    status = 0
    for command in commands:
        try:
            result = subprocess.run(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired):
            print(f"{scanner}: execution failed")
            return 2
        if result.returncode:
            status = 1 if scanner == "gitleaks" and result.returncode == 23 else 2
            break
    if scanner == "atr" and status == 0:
        # The ATR CLI exit contract varies by version; this is not a clean verdict.
        print("atr: completed; review findings in an isolated operator run")
        return 2
    print(f"{scanner}: " + {0: "no findings", 1: "findings require review", 2: "not verified"}[status])
    return status


def main():
    p = argparse.ArgumentParser()
    p.add_argument("scanner", choices=("gitleaks", "atr"))
    p.add_argument("--root", type=Path, default=Path.cwd())
    args = p.parse_args()
    root = args.root.resolve()
    if not (root / ".git").exists():
        p.error("expected a local repository checkout")
    return scan(args.scanner, root)


if __name__ == "__main__":
    sys.exit(main())

"""Run VELIA web tests locally and export a JUnit report tied to HEAD."""
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
MAX = 1024 * 1024

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

def clean_head():
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Use a clean checkout so the report can be tied to HEAD.")
    return git("rev-parse", "--verify", "HEAD")

def run(out):
    if out.is_relative_to(ROOT):
        raise ValueError("Choose a new output file outside this Git checkout.")
    if out.exists():
        raise ValueError("Output file already exists.")
    head = clean_head()
    tests = sorted((ROOT / "desktop" / "web" / "tests").glob("*.test.mjs"))
    if not tests:
        raise ValueError("No VELIA web tests found.")
    result = subprocess.run(["node", "--test", "--test-reporter=junit", *map(str, tests)],
                            stdout=subprocess.PIPE, cwd=ROOT, check=False)
    if clean_head() != head or len(result.stdout) > MAX:
        raise ValueError("Checkout changed or the report exceeded 1 MB.")
    original = ET.fromstring(result.stdout)
    cases = original.findall(".//testcase")
    if original.tag not in {"testsuites", "testsuite"} or not cases:
        raise ValueError("Node did not produce a usable JUnit report.")
    report = ET.Element("testsuite", name="VELIA local web tests", commit_sha=head)
    report.extend(cases)
    payload = ET.tostring(report, encoding="utf-8", xml_declaration=True)
    if len(payload) > MAX:
        raise ValueError("The report exceeded 1 MB.")
    with out.open("xb") as f:
        f.write(payload)
    print(f"Report: {out}\nCommit: {head}")
    return 0 if result.returncode == 0 else 1

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 desktop/scripts/local-studio-junit.py /tmp/velia-junit.xml")
    try:
        sys.exit(run(Path(sys.argv[1]).resolve()))
    except (OSError, subprocess.CalledProcessError, ET.ParseError, ValueError) as exc:
        sys.exit(f"Local VELIA tests: {exc}")

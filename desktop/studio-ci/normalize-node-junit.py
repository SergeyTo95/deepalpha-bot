"""Adapt Node's flat testsuites output to the common JUnit suite structure."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

def normalize(source: Path, target: Path) -> None:
    if source.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("JUnit report exceeds the size limit")
    original = ET.parse(source).getroot()
    if original.tag not in ("testsuite", "testsuites"):
        raise ValueError("Unrecognized JUnit root")
    cases = original.findall(".//testcase")
    if not cases:
        raise ValueError("JUnit report has no test cases")
    suite = ET.Element("testsuite", name="VELIA web", tests=str(len(cases)),
                       failures=str(sum(case.find("failure") is not None for case in cases)),
                       errors=str(sum(case.find("error") is not None for case in cases)),
                       skipped=str(sum(case.find("skipped") is not None for case in cases)))
    suite.extend(cases)
    target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(target, encoding="utf-8", xml_declaration=True)

if __name__ == "__main__":
    normalize(Path(sys.argv[1]), Path(sys.argv[2]))

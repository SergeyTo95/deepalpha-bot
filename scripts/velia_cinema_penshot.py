"""Run the actual PenShot SDK in an isolated CPU environment.

Input: local script file. Output: documented PenShot result envelope.
No GPU or VELIA credentials are required; PenShot LLM/embedding settings
must be explicitly configured by the operator. Keep per-project workdirs private.
"""
import argparse
import json
import os
from pathlib import Path
import uuid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("script", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    script = args.script.read_text(encoding="utf-8")
    if not script.strip() or len(script) > 24000:
        raise SystemExit("Script must be 1..24000 characters")
    if not os.getenv("PENSHOT_LLM__DEFAULT__API_KEY"):
        raise SystemExit("Configure the authorized LLM in the isolated environment")
    from penshot.api import PenshotFunction
    agent = PenshotFunction(max_concurrent=1)
    try:
        result = agent.breakdown_script(script, script_id=uuid.uuid4().hex, wait_timeout=600.0)
        if not result or not result.success:
            raise SystemExit("PenShot did not complete successfully")
        payload = json.dumps({"success": True, "data": result.data}, ensure_ascii=False)
        if len(payload.encode()) > 1000000:
            raise SystemExit("Plan exceeds import limit")
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(payload)
        args.output.chmod(0o600)
    finally:
        agent.shutdown()


if __name__ == "__main__":
    main()

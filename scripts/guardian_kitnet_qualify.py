"""Run only in a dedicated operator test environment, never in production."""
import argparse
import json
from pathlib import Path
import random
import sys

from services.velia_guardian_anomaly import FEATURES, qualify


def synthetic():
    rng = random.Random(27)
    def sample():
        return dict(zip(FEATURES, (rng.randrange(1, 10), rng.randrange(1, 5),
                    rng.randrange(0, 2), rng.randrange(0, 3), rng.randrange(0, 3),
                    rng.randrange(0, 2), rng.randrange(0, 3), rng.randrange(0, 2))))
    train = [sample() for _ in range(240)]
    calibration = [sample() for _ in range(120)]
    normal = [sample() for _ in range(120)]
    anomalies = [dict(sample(), probe_blocked=100, auth_rate_limited=60)
                 for _ in range(30)]
    return train, calibration, normal + anomalies


def main():
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--synthetic", action="store_true")
    group.add_argument("--reviewed-data", type=Path)
    args = p.parse_args()
    try:
        if args.synthetic:
            report = qualify(*synthetic())
            flags = report.pop("flags")
            report.update(dataset="synthetic", normal_flagged=sum(flags[:120]),
                          synthetic_anomalies_flagged=sum(flags[120:]))
        else:
            with args.reviewed_data.open("rb") as f:
                raw = f.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("input_limit")
            data = json.loads(raw)
            if set(data) != {"training", "calibration", "evaluation"}:
                raise ValueError("input_schema")
            report = qualify(data["training"], data["calibration"], data["evaluation"])
            report.pop("flags")
            report["dataset"] = "operator_reviewed"
    except Exception:
        print(json.dumps({"status": "not_qualified"}))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Manual offline evaluation; no scheduler, saving weights or production activation."""
import argparse
import json
from pathlib import Path

from services.velia_guardian_anomaly import qualify
from services.velia_guardian_training_contract import prepare_dataset, metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.dataset.open("rb") as f:
            raw = f.read(64 * 1024 * 1024 + 1)
        if len(raw) > 64 * 1024 * 1024:
            raise ValueError("dataset_limit")
        prepared, labels = prepare_dataset(json.loads(raw))
        report = qualify(prepared["training"], prepared["calibration"], prepared["evaluation"])
        report["metrics"] = metrics(report.pop("flags"), labels)
        report["dataset"] = "reviewed_guardian_minute_v1"
        print(json.dumps(report, allow_nan=False, sort_keys=True))
        return 0
    except Exception:
        print(json.dumps({"status": "not_qualified"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

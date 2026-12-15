"""Local JSON CLI for DeepAlpha research; no data download or trading."""
import argparse
import json
import sys
from pathlib import Path

from services.velia_deepalpha_portfolio import evaluate_portfolio
from services.velia_deepalpha_qlib_lab import evaluate_qlib_lab

MAX_INPUT = 1024 * 1024


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="lab", required=True)
    portfolio = sub.add_parser("portfolio")
    portfolio.add_argument("--covariance", choices=["diagonal_shrinkage", "ledoit_wolf"],
                           default="diagonal_shrinkage")
    qlib = sub.add_parser("qlib")
    qlib.add_argument("--evaluator", choices=["reference", "qlib"], default="reference")
    for child in (portfolio, qlib):
        child.add_argument("input", type=Path, help="Local JSON with closed UTC series")
    args = parser.parse_args(argv)
    try:
        with args.input.open("rb") as f:
            raw = f.read(MAX_INPUT+1)
        if len(raw) > MAX_INPUT:
            raise ValueError("offline_lab_input_too_large")
        payload = json.loads(raw)
        result = (evaluate_portfolio(payload, covariance=args.covariance) if args.lab == "portfolio"
                  else evaluate_qlib_lab(payload, evaluator=args.evaluator))
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"DeepAlpha offline: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

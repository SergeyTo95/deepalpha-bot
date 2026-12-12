"""Manual operator CLI; does not activate live web routes or store credentials."""
import argparse
import json
from desktop.finance_optional_market import crypto_quote, equity_history


def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="provider",required=True)
    crypto=sub.add_parser("ccxt")
    crypto.add_argument("--symbol",required=True)
    stock=sub.add_parser("openbb")
    stock.add_argument("--symbol",required=True)
    stock.add_argument("--start",required=True)
    stock.add_argument("--end",required=True)
    args=p.parse_args()
    try:
        report=crypto_quote(args.symbol) if args.provider=="ccxt" else equity_history(args.symbol,args.start,args.end)
        print(json.dumps(report,allow_nan=False,sort_keys=True))
        return 0
    except Exception:
        print(json.dumps({"status":"not_qualified","provider":args.provider}))
        return 2


if __name__=="__main__":
    raise SystemExit(main())

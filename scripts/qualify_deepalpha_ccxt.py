"""Opt-in, public and read-only CCXT adapter qualification. Never called by web."""
import argparse
import json
from datetime import datetime, timezone

from services.velia_deepalpha_quality import ASSETS, DAY_MS, SECONDARY_URL, bybit_secondary


def fetch_asset(exchange, asset, dates):
    def read(url, *, params, timeout):
        if url != SECONDARY_URL or params["category"] != "spot" or timeout != 4:
            raise ValueError("unexpected secondary call")
        if exchange.apiKey or exchange.secret:
            raise ValueError("qualification never accepts credentials")
        # Explicit public v5 kline, no load_markets, order or authenticated API.
        return json.dumps(exchange.public_get_v5_market_kline(params))
    return bybit_secondary(asset, dates, read)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("asset", choices=sorted(ASSETS))
    parser.add_argument("--check-public-market", action="store_true", required=True,
                        help="Allow the read-only request to Bybit for the last three closed UTC days")
    args=parser.parse_args()
    import ccxt
    boundary = int(datetime.now(timezone.utc).timestamp())//86400*DAY_MS
    dates = [boundary-i*DAY_MS for i in (3,2,1)]
    values = fetch_asset(ccxt.bybit({"timeout":4000, "enableRateLimit":True}), args.asset, dates)
    print(json.dumps({"asset":args.asset,"venue":"Bybit Spot","closed_days_checked":len(values)}))


if __name__ == "__main__":
    main()

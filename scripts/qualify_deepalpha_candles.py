"""Optional offline Pandera qualification. Run with a local Binance OHLC fixture.

Install Pandera[pandas] in a separate lab environment, not the web authority.
Usage: python -m scripts.qualify_deepalpha_candles PATH DAYS UTC_BOUNDARY_MS
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from services.velia_deepalpha_quality import normalize_binance, DAY_MS


def qualify_document(raw, days, boundary):
    import pandas as pd
    import pandera.pandas as pa

    rows = normalize_binance(raw, days, boundary)
    frame = pd.DataFrame([asdict(candle) for candle in rows])
    schema = pa.DataFrameSchema({
        "open_ms": pa.Column(int, [pa.Check.gt(0), pa.Check(lambda col: col % DAY_MS == 0)], unique=True),
        **{name: pa.Column(float, pa.Check.gt(0)) for name in ("open", "high", "low", "close")},
        "volume": pa.Column(float, pa.Check.ge(0)),
    }, checks=[
        pa.Check(lambda df: df["high"] >= df[["open", "low", "close"]].max(axis=1)),
        pa.Check(lambda df: df["low"] <= df[["open", "high", "close"]].min(axis=1)),
        pa.Check(lambda df: (df["open_ms"].diff().dropna() == DAY_MS).all()),
    ], strict=True)
    schema.validate(frame, lazy=True)
    return {"fixture_rows": len(frame), "first_open_ms": rows[0].open_ms, "last_open_ms": rows[-1].open_ms,
            "qualification": "passed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("days", type=int)
    parser.add_argument("boundary", type=int)
    args = parser.parse_args()
    with args.fixture.open("rb") as file:
        blob = file.read(524_289)
    if len(blob) > 524_288:
        parser.error("fixture exceeds 512 KiB")
    print(json.dumps(qualify_document(json.loads(blob), args.days, args.boundary)))


if __name__ == "__main__":
    main()

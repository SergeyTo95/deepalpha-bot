"""Prepare one DeepAlpha pilot quote from exported public API JSON, offline."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import re

from desktop.deepalpha_eval_strict import _read, _time

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,199}\Z")
_CONDITION = re.compile(r"0x[0-9a-fA-F]{64}\Z")
_TOKEN = re.compile(r"[1-9][0-9]{0,77}\Z")
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,38})(?:\.[0-9]{1,18})?\Z")


def _array(value):
    if isinstance(value, str) and len(value) <= 4096:
        value = json.loads(value)
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Expected exactly two outcomes and two identifiers")
    return value


def identify(market, *, slug, condition_id):
    """Bind the literal Yes label to the token at the same outcome index."""
    if not _SLUG.fullmatch(slug) or not _CONDITION.fullmatch(condition_id):
        raise ValueError("Invalid registered market slug or condition")
    if not isinstance(market, dict) or market.get("slug") != slug:
        raise ValueError("Market slug mismatch")
    market_id = market.get("conditionId")
    if not isinstance(market_id, str) or market_id.lower() != condition_id.lower():
        raise ValueError("Market condition mismatch")
    if market.get("active") is not True or market.get("closed") is not False:
        raise ValueError("Market not active and open")
    labels = _array(market.get("outcomes"))
    if any(not isinstance(label, str) for label in labels):
        raise ValueError("Invalid outcome label")
    labels = [label.strip().casefold() for label in labels]
    if sorted(labels) != ["no", "yes"]:
        raise ValueError("Expected a literal Yes/No market; do not guess")
    version = market.get("version")
    # V1 may omit version. V2 must use its documented position IDs.
    if version == "v2":
        key = "positionIds"
    elif version is None or version == "v1":
        key = "clobTokenIds"
    else:
        raise ValueError("Unknown market protocol version")
    ids = _array(market.get(key))
    if any(not isinstance(x, str) or not _TOKEN.fullmatch(x) or int(x) >= 2**256 for x in ids):
        raise ValueError("Invalid outcome identifiers")
    if ids[0] == ids[1]:
        raise ValueError("Duplicate outcome identifiers")
    return ids[labels.index("yes")]


def _price(value):
    if not isinstance(value, str) or not _AMOUNT.fullmatch(value):
        raise ValueError("Invalid price or size")
    return Decimal(value)


def _prices(levels):
    if not isinstance(levels, list) or len(levels) > 10000:
        raise ValueError("Invalid order book side")
    out = []
    for level in levels:
        if not isinstance(level, dict):
            raise ValueError("Invalid order level")
        price, size = _price(level.get("price")), _price(level.get("size"))
        if not 0 < price < 1 or size <= 0:
            raise ValueError("Invalid price or empty level")
        out.append(price)
    return out


def snapshot(market, orderbook, *, slug, condition_id, registered_yes_id, captured_at, freeze_at):
    """Return an eligible quote or explicit abstention; never use last trade."""
    token = identify(market, slug=slug, condition_id=condition_id)
    if token != registered_yes_id:
        raise ValueError("Yes outcome differs from the pre-registered identifier")
    match = orderbook.get("market") if isinstance(orderbook, dict) else None
    if not isinstance(match, str) or match.lower() != condition_id.lower() or orderbook.get("asset_id") != token:
        raise ValueError("Order book is for a different market or outcome")
    stamp = orderbook.get("timestamp")
    if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{13}", stamp):
        raise ValueError("Expected exchange timestamp in epoch milliseconds")
    captured, freeze = _time(captured_at), _time(freeze_at)
    observed = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=int(stamp))
    if not freeze - timedelta(minutes=10) <= observed <= captured <= freeze:
        return {"market": None, "reason": "outside_capture_window"}
    bids, asks = _prices(orderbook.get("bids")), _prices(orderbook.get("asks"))
    if not bids or not asks:
        return {"market": None, "reason": "missing_side"}
    bid, ask = max(bids), min(asks)
    if bid >= ask:
        return {"market": None, "reason": "locked_or_crossed_book"}
    if ask - bid > Decimal(".10"):
        return {"market": None, "reason": "wide_spread"}
    return {"market": {"contract_id": token, "probability": float((bid+ask)/2),
                       "observed_at": observed.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                       "recorded_at": captured_at},
            "diagnostic": {"bid": str(bid), "ask": str(ask), "spread": str(ask-bid)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market_file")
    parser.add_argument("orderbook_file")
    for field in ("slug", "condition-id", "registered-yes-id", "captured-at", "freeze-at"):
        parser.add_argument("--"+field, required=True)
    args = vars(parser.parse_args())
    try:
        market = json.loads(_read(args.pop("market_file")))
        orderbook = json.loads(_read(args.pop("orderbook_file")))
        result = snapshot(market, orderbook, **args)
    except (ValueError, OSError) as e:
        parser.error(str(e))
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()

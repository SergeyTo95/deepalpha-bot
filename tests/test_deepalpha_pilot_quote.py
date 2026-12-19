from datetime import datetime
import pytest
from desktop.deepalpha_pilot_quote import identify, snapshot

COND = "0x"+"a"*64
FREEZE = "2026-12-19T20:10:00Z"
CAPTURE = "2026-12-19T20:09:55Z"
STAMP = str(int(datetime.fromisoformat(CAPTURE[:-1]+"+00:00").timestamp()*1000))
MARKET = {"slug":"pilot-market", "conditionId":COND, "active":True,
          "closed":False, "outcomes":'["No","Yes"]', "clobTokenIds":'["123","456"]'}
BOOK = {"market":COND, "asset_id":"456", "timestamp":STAMP,
        "bids":[{"price":"0.41","size":"5"},{"price":"0.52","size":"5"}],
        "asks":[{"price":"0.65","size":"3"},{"price":"0.60","size":"3"}]}
PARAMS = dict(slug="pilot-market", condition_id=COND, registered_yes_id="456",
              captured_at=CAPTURE, freeze_at=FREEZE)

def test_midpoint_uses_yes_and_best_prices_not_list_position():
    r = snapshot(MARKET, BOOK, **PARAMS)
    assert r["market"]["contract_id"] == "456"
    assert r["market"]["probability"] == .56
    assert r["diagnostic"]["spread"] == "0.08"

def test_v2_uses_position_not_old_token_id():
    data = {**MARKET, "version":"v2", "positionIds":["700","800"]}
    assert identify(data, slug="pilot-market", condition_id=COND) == "800"
    with pytest.raises(ValueError):
        snapshot(data, BOOK, **PARAMS)

@pytest.mark.parametrize("book,why", [
    ({"bids":[]}, "missing_side"),
    ({"asks":[{"price":"0.50","size":"3"}]}, "locked_or_crossed_book"),
    ({"asks":[{"price":"0.70","size":"3"}]}, "wide_spread"),
    ({"timestamp":"1000000000000"}, "outside_capture_window"),
    ({"timestamp":str(int(STAMP)+1000)}, "outside_capture_window"),
])
def test_quote_abstains_instead_of_inventing_baseline(book, why):
    assert snapshot(MARKET, {**BOOK, **book}, **PARAMS) == {"market":None,"reason":why}

@pytest.mark.parametrize("data,book", [
    ({"outcomes":["Home","Away"]},{}),
    ({"closed":True},{}),
    ({},{"asset_id":"123"}),
    ({},{"market":"0x"+"b"*64}),
    ({},{"bids":[{"price":"NaN","size":"2"}]}),
    ({"version":9},{}),
])
def test_shape_identity_and_price_fail_closed(data, book):
    with pytest.raises(ValueError):
        snapshot({**MARKET,**data}, {**BOOK,**book}, **PARAMS)

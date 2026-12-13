import unittest
from dataclasses import replace

from agentix.economy_draft import (
    ALPHABET, DepositInvoice, EconomyError, TRANSFER_TOPIC, USDT_MAINNET,
    address_payload, allocate_usage, verify_solidified_receipt,
)
import hashlib


def make_address(byte):
    raw = b"\x41" + bytes([byte])*20
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, rem = divmod(n, 58)
        out = ALPHABET[rem] + out
    return out


class EconomyDraftTests(unittest.TestCase):
    def setUp(self):
        self.invoice = DepositInvoice("inv1", "user1", make_address(7), 10_000_000, 100, 1000, 2000)
        self.txid = "a"*64

    def receipt(self):
        return {
            "id": self.txid, "receipt": {"result": "SUCCESS"},
            "blockTimeStamp": 1500, "blockNumber": 100,
            "log": [{"address": address_payload(USDT_MAINNET),
                     "topics": [TRANSFER_TOPIC, "0"*24+"08"*20, "0"*24+"07"*20],
                     "data": format(self.invoice.amount_sun, "064x")}],
        }

    def test_valid(self):
        result = verify_solidified_receipt(self.invoice, self.txid, self.receipt())
        self.assertEqual((result.account_id, result.credits, result.log_index), ("user1", 100, 0))

    def test_contract(self):
        self.assertEqual(address_payload(USDT_MAINNET), "a614f803b6fd780986a42c78ec9c7f77e6ded13c")

    def test_reject_variants(self):
        for kind in ("fake", "failed", "pending", "wrong_id", "expired", "early", "under", "over", "wrong_receiver", "duplicate", "bad_padding", "mint", "self_transfer"):
            with self.subTest(kind=kind):
                r = self.receipt()
                log = r["log"][0]
                if kind == "fake": log["address"] = "09"*20
                elif kind == "failed": r["receipt"]["result"] = "REVERT"
                elif kind == "pending": r = {}
                elif kind == "wrong_id": r["id"] = "b"*64
                elif kind == "expired": r["blockTimeStamp"] = 2001
                elif kind == "early": r["blockTimeStamp"] = 999
                elif kind == "under": log["data"] = format(9_999_999, "064x")
                elif kind == "over": log["data"] = format(10_000_001, "064x")
                elif kind == "wrong_receiver": log["topics"][2] = "0"*24+"09"*20
                elif kind == "duplicate": r["log"].append(dict(log))
                elif kind == "bad_padding": log["topics"][2] = "1"*24+"07"*20
                elif kind == "mint": log["topics"][1] = "0"*64
                elif kind == "self_transfer": log["topics"][1] = log["topics"][2]
                with self.assertRaises(EconomyError):
                    verify_solidified_receipt(self.invoice, self.txid, r)

    def test_invoice_invalid(self):
        for changes in ({"amount_sun": 0}, {"credits": -1}, {"credits": True},
                        {"recipient": "bad"}, {"expires_ms": 999}):
            with self.subTest(changes=changes), self.assertRaises(EconomyError):
                replace(self.invoice, **changes)

    def test_split_conserves_credits(self):
        for amount in (1, 2, 99, 100, 10**9):
            for bps in (0, 1, 1234, 5000, 9999, 10000):
                result = allocate_usage(amount, bps)
                self.assertEqual(result.platform+result.developer, amount)
                self.assertGreaterEqual(result.developer, 0)

    def test_bad_split(self):
        for amount, rate in ((0, 100), (1, -1), (1, 10001), (1, True), (True, 100)):
            with self.subTest(amount=amount, rate=rate), self.assertRaises(EconomyError):
                allocate_usage(amount, rate)


if __name__ == "__main__":
    unittest.main()

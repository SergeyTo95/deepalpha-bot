import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from agentix.economy_draft import ALPHABET
from agentix.tron_topup import TopupStore
from agentix.marketplace_ledger import MarketplaceLedger
from agentix.developer_center import DeveloperCenter, CenterError


class DeveloperCenterTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=str(Path(tmp.name)/"center.db")
        with self.connect() as conn:
            conn.execute("CREATE TABLE users(user_id INTEGER PRIMARY KEY, token_balance INTEGER, updated_at TEXT)")
            conn.executemany("INSERT INTO users VALUES (?,?,?)",[(1,1000,""),(2,0,""),(3,1000,"")])
        self.store=TopupStore(self.connect,sqlite=True)
        self.ledger=MarketplaceLedger(self.store,enabled=True)
        self.ledger.initialize()
        self.center=DeveloperCenter(self.store,enabled=True,payout_requests=True)
        self.center.initialize()
        self.center.register_agent("agent_001",2,"Example")
        self.ledger.reserve(1,"run_00001","agent_001",2,100,2000)
        self.ledger.settle(1,"run_00001",100)
        # Fixture only; never send funds to this address.
        raw=b"\x41"+b"\x08"*20
        raw+=hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
        n=int.from_bytes(raw,"big")
        self.address=""
        while n:
            n,digit=divmod(n,58)
            self.address=ALPHABET[digit]+self.address

    def connect(self):
        return sqlite3.connect(self.path,timeout=10)

    def test_dashboard_scope(self):
        result=self.center.dashboard(2)
        self.assertEqual(result["gross_credits"],"80")
        self.assertEqual(result["agents"][0]["paid_runs"],1)
        self.assertFalse(result["withdrawals_enabled"])
        self.assertEqual(self.center.dashboard(3)["agents"],[])
        self.assertEqual(self.center.earnings(3),[])

    def test_owner_conflict(self):
        with self.assertRaises(CenterError):
            self.center.register_agent("agent_001",3,"Other")
        with self.assertRaises(CenterError):
            self.center.propose_price(3,"agent_001",50,0)

    def test_price_review_not_effective(self):
        result=self.center.propose_price(2,"agent_001",50,0)
        self.assertFalse(result["effective"])
        with self.assertRaises(CenterError):
            self.center.propose_price(2,"agent_001",60,0)
        self.center.review_price("operator","agent_001",1,"reviewed")
        self.assertEqual(self.center.dashboard(2)["agents"][0]["review_state"],"reviewed")

    def test_rating_paid_run_only(self):
        with self.assertRaises(CenterError):
            self.center.rate(3,"run_00001",5)
        self.center.rate(1,"run_00001",4)
        with self.assertRaises(CenterError):
            self.center.rate(1,"run_00001",5)
        self.assertEqual(self.center.dashboard(2)["agents"][0]["rating"],4.0)

    def test_payout_default_disabled(self):
        with self.assertRaises(CenterError):
            DeveloperCenter(self.store,enabled=True).request_payout_review(2,"attempt_01",20,self.address)

    def test_intent_cap_and_idempotency(self):
        with self.assertRaises(CenterError):
            self.center.request_payout_review(2,"attempt_01",81,self.address)
        one=self.center.request_payout_review(2,"attempt_01",20,self.address)
        self.assertFalse(one["transfer"])
        self.assertEqual(one,self.center.request_payout_review(2,"attempt_01",20,self.address))
        with self.assertRaises(CenterError):
            self.center.request_payout_review(2,"attempt_02",10,self.address)
        self.assertEqual(self.center.payout_history(3),[])
        self.assertEqual(len(self.center.operator_review_queue()["payout_intents"]),1)

    def test_review_no_balance_change(self):
        one=self.center.request_payout_review(2,"attempt_01",20,self.address)
        self.center.review_request("operator",one["id"],"reviewed")
        self.assertEqual(self.center.payout_history(2)[0]["state"],"reviewed")
        self.assertEqual(self.center.dashboard(2)["gross_credits"],"80")
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT token_balance FROM users WHERE user_id=2").fetchone()[0],0)

    def test_cancel_scope(self):
        one=self.center.request_payout_review(2,"attempt_01",20,self.address)
        with self.assertRaises(CenterError):
            self.center.cancel_request(3,one["id"])
        self.center.cancel_request(2,one["id"])
        self.assertEqual(self.center.payout_history(2)[0]["state"],"cancelled")


if __name__=="__main__":
    unittest.main()

import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentix.economy_draft import ALPHABET
from agentix.tron_topup import TopupStore, Pack, TopupError
from agentix.tron_treasury import Treasury, DAY
from agentix.marketplace_ledger import MarketplaceLedger, UsageError


def addr(byte):
    raw=b"\x41"+bytes([byte])*20
    raw+=hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    number=int.from_bytes(raw,"big")
    output=""
    while number:
        number,digit=divmod(number,58)
        output=ALPHABET[digit]+output
    return output


class FakeService:
    enabled=True
    result={"state":"pending"}
    error=None

    def discover(self, account, invoice_id):
        if self.error:
            raise self.error
        return self.result


class TreasuryLedgerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=str(Path(temp.name)/"treasury.db")
        self.time=1000.0
        with self.connect() as conn:
            conn.execute("CREATE TABLE users(user_id INTEGER PRIMARY KEY, token_balance INTEGER, updated_at TEXT)")
            conn.executemany("INSERT INTO users VALUES (?,?,?)",[(1,1000,""),(2,0,""),(3,1000,"")])
        self.store=TopupStore(self.connect,sqlite=True,clock=lambda:self.time)
        self.store.initialize()
        self.service=FakeService()
        self.treasury=Treasury(self.store,self.service,enabled=True,clock=lambda:self.time)
        self.treasury.initialize()
        self.ledger=MarketplaceLedger(self.store,enabled=True,clock=lambda:self.time)
        self.ledger.initialize()

    def connect(self):
        return sqlite3.connect(self.path,timeout=10)

    def balance(self, account=1):
        with self.connect() as conn:
            return conn.execute("SELECT token_balance FROM users WHERE user_id=?",(account,)).fetchone()[0]

    def invoice(self):
        self.treasury.import_addresses("operator",[addr(8)])
        return self.store.create(1,"attempt_01","pack_test",Pack(1000000,10))

    def test_address_import_audit_and_no_reuse(self):
        self.assertEqual(self.treasury.import_addresses("operator",[addr(8),addr(8)]),1)
        self.invoice()
        stats=self.treasury.overview()
        self.assertEqual((stats["addresses_total"],stats["addresses_available"]),(1,0))
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM velia_tron_operator_audit").fetchone()[0],2)

    def test_disabled_tick(self):
        self.invoice()
        self.assertEqual(Treasury(self.store,self.service).tick(),0)
        self.assertEqual(self.treasury.overview()["reconciliation"],{})

    def test_claim_restart_and_stale_lease(self):
        self.invoice()
        self.treasury.seed()
        old=self.treasury.claim()
        self.assertIsNone(self.treasury.claim())
        self.time+=121
        new=self.treasury.claim()
        self.assertNotEqual(old.lease,new.lease)
        self.assertFalse(self.treasury.finish(old,"review"))
        self.assertTrue(self.treasury.finish(new,"pending",delay_ms=30000))

    def test_retry_and_review(self):
        self.invoice()
        self.service.error=TopupError("rpc_unavailable")
        self.assertEqual(self.treasury.tick(),1)
        self.assertEqual(self.treasury.tick(),0)
        self.time+=61
        self.service.error=TopupError("payment_requires_review")
        self.assertEqual(self.treasury.tick(),1)
        self.assertEqual(self.treasury.review_queue()[0]["reason"],"payment_requires_review")

    def test_expired_invoice_review(self):
        invoice=self.invoice()
        self.time=(invoice.expires_ms+DAY+1)/1000
        self.treasury.tick()
        self.assertEqual(self.treasury.review_queue()[0]["reason"],"reconciliation_window_ended")

    def test_reservation_and_settlement(self):
        self.ledger.reserve(1,"run_0001","agent_01",2,100,2000)
        self.assertEqual(self.balance(),900)
        result=self.ledger.settle(1,"run_0001",75)
        self.assertEqual((result["platform"],result["developer"],result["refunded"]),(15,60,25))
        self.assertEqual(self.balance(),925)
        self.assertEqual(self.ledger.developer_summary(2)["gross_accrued_credits"],"60")
        self.assertEqual(self.balance(2),0)
        self.assertTrue(self.ledger.settle(1,"run_0001",75)["duplicate"])
        self.assertEqual(self.balance(),925)

    def test_cancel_and_cross_account(self):
        self.ledger.reserve(1,"run_0001","agent_01",2,100,2000)
        with self.assertRaises(UsageError):
            self.ledger.settle(3,"run_0001",0)
        with self.assertRaises(UsageError):
            self.ledger.settle(1,"run_0001",101)
        self.ledger.settle(1,"run_0001",0)
        self.assertEqual(self.balance(),1000)
        self.assertEqual(self.ledger.developer_summary(2)["gross_accrued_credits"],"0")

    def test_duplicate_reservation_concurrently(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.ledger.reserve(1,"run_0001","agent_01",2,100,2000),range(8)))
        self.assertEqual(sum(not row["duplicate"] for row in rows),1)
        self.assertEqual(self.balance(),900)

    def test_insufficient_disabled_and_conflict(self):
        with self.assertRaises(UsageError):
            MarketplaceLedger(self.store).reserve(1,"run_0001","agent_01",2,10,2000)
        with self.assertRaises(UsageError):
            self.ledger.reserve(1,"run_0001","agent_01",2,1001,2000)
        self.ledger.reserve(1,"run_0001","agent_01",2,100,2000)
        with self.assertRaises(UsageError):
            self.ledger.reserve(3,"run_0001","agent_01",2,100,2000)
        self.assertEqual(self.balance(3),1000)


if __name__=="__main__":
    unittest.main()

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentix.economy_draft import EconomyError, TRANSFER_TOPIC, USDT_MAINNET, address_payload
from agentix.tron_topup import Pack, TopupStore, TopupService, TopupError, TronGrid, MAINNET_RECEIPT_URL
import hashlib
from agentix.economy_draft import ALPHABET


def make_address(byte):
    raw = b"\x41" + bytes([byte])*20
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, rem = divmod(n, 58)
        out = ALPHABET[rem] + out
    return out


class RPC:
    def __init__(self):
        self.value = {}
        self.calls = 0

    def receipt(self, txid):
        self.calls += 1
        return self.value


class TopupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "test.db")
        with sqlite3.connect(self.path) as conn:
            conn.execute("CREATE TABLE users(user_id INTEGER PRIMARY KEY, token_balance INTEGER, updated_at TEXT)")
            conn.executemany("INSERT INTO users VALUES (?,?,?)", [(1, 5, ""), (2, 0, "")])
        self.store = TopupStore(lambda: sqlite3.connect(self.path, timeout=10), sqlite=True, clock=lambda: 100)
        self.store.initialize()
        self.store.add_addresses([make_address(i) for i in (7, 8, 9)])
        self.rpc = RPC()
        self.service = TopupService(self.store, self.rpc, {"pack_test": Pack(10_000_000,100)}, enabled=True)
        self.invoice = self.service.create(1, "attempt_01", "pack_test")
        self.txid = "a"*64

    def receipt(self, invoice=None):
        invoice = invoice or self.invoice
        return {"id": self.txid, "receipt": {"result":"SUCCESS"}, "blockNumber":100,
                "blockTimeStamp": invoice.created_ms+1000,
                "log":[{"address":address_payload(USDT_MAINNET),
                        "topics":[TRANSFER_TOPIC,"0"*24+"ee"*20,"0"*24+address_payload(invoice.recipient)],
                        "data":format(invoice.amount_sun,"064x")}]}

    def balance(self, account=1):
        with sqlite3.connect(self.path) as conn:
            return conn.execute("SELECT token_balance FROM users WHERE user_id=?",(account,)).fetchone()[0]

    def test_disabled(self):
        with self.assertRaises(TopupError):
            TopupService(self.store,self.rpc,{"pack_test":Pack(1,1)}).create(1,"attempt_99","pack_test")

    def test_idempotent_quote_and_unique_address(self):
        self.assertEqual(self.invoice,self.service.create(1,"attempt_01","pack_test"))
        other = self.service.create(2,"attempt_01","pack_test")
        self.assertNotEqual(self.invoice.recipient,other.recipient)

    def test_pending_and_cross_account(self):
        self.assertEqual(self.service.confirm(1,self.invoice.invoice_id,self.txid)["state"],"awaiting_confirmation")
        with self.assertRaises(TopupError):
            self.service.confirm(2,self.invoice.invoice_id,self.txid)
        self.assertEqual(self.rpc.calls,1)
        self.assertEqual(self.balance(),5)

    def test_credit_once_and_reject_different_transaction(self):
        self.rpc.value = self.receipt()
        self.assertEqual(self.service.confirm(1,self.invoice.invoice_id,self.txid)["credits_granted"],100)
        self.assertEqual(self.service.confirm(1,self.invoice.invoice_id,self.txid)["credits_granted"],0)
        with self.assertRaises(TopupError):
            self.service.confirm(1,self.invoice.invoice_id,"b"*64)
        self.assertEqual(self.balance(),105)

    def test_concurrent_retry(self):
        self.rpc.value = self.receipt()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _: self.service.confirm(1,self.invoice.invoice_id,self.txid),range(16)))
        self.assertEqual(sum(r["credits_granted"] for r in results),100)
        self.assertEqual(self.balance(),105)

    def test_replay_across_invoices(self):
        self.rpc.value=self.receipt()
        self.service.confirm(1,self.invoice.invoice_id,self.txid)
        other=self.service.create(2,"attempt_02","pack_test")
        # Even a conflicting receipt from an inconsistent RPC cannot reuse an event.
        self.rpc.value=self.receipt(other)
        with self.assertRaises(TopupError):
            self.service.confirm(2,other.invoice_id,self.txid)
        self.assertEqual(self.balance(2),0)

    def test_rollback_on_balance_update_failure(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute("CREATE TRIGGER reject_credit BEFORE UPDATE OF token_balance ON users BEGIN SELECT RAISE(ABORT,'test'); END")
        self.rpc.value=self.receipt()
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.confirm(1,self.invoice.invoice_id,self.txid)
        self.assertEqual(self.balance(),5)
        self.assertEqual(self.service.status(1,self.invoice.invoice_id)["state"],"pending")
        with sqlite3.connect(self.path) as conn:
            conn.execute("DROP TRIGGER reject_credit")
        self.assertEqual(self.service.confirm(1,self.invoice.invoice_id,self.txid)["credits_granted"],100)

    def test_wrong_amount_no_credit(self):
        self.rpc.value=self.receipt()
        self.rpc.value["log"][0]["data"]=format(1,"064x")
        with self.assertRaises(EconomyError):
            self.service.confirm(1,self.invoice.invoice_id,self.txid)
        self.assertEqual(self.balance(),5)

    def test_pool_exhaustion(self):
        self.service.create(1,"attempt_02","pack_test")
        self.service.create(1,"attempt_03","pack_test")
        with self.assertRaises(TopupError):
            self.service.create(1,"attempt_04","pack_test")

    def test_history_is_account_scoped(self):
        self.service.create(2,"attempt_02","pack_test")
        self.rpc.value=self.receipt()
        self.service.confirm(1,self.invoice.invoice_id,self.txid)
        rows=self.service.history(1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["state"],"paid")
        self.assertEqual(rows[0]["txid"],self.txid)
        self.assertEqual(self.service.history(2)[0]["state"],"pending")

    def test_discover_rechecks_receipt(self):
        self.rpc.candidate_txids=lambda invoice:[self.txid]
        self.assertEqual(self.service.discover(1,self.invoice.invoice_id)["state"],"awaiting_confirmation")
        self.rpc.value=self.receipt()
        self.assertEqual(self.service.discover(1,self.invoice.invoice_id)["credits_granted"],100)
        self.assertEqual(self.service.discover(1,self.invoice.invoice_id)["credits_granted"],0)
        self.assertEqual(self.balance(),105)

    def test_discover_ambiguous_or_wrong_amount(self):
        self.rpc.candidate_txids=lambda invoice:[self.txid,"b"*64]
        with self.assertRaises(TopupError):
            self.service.discover(1,self.invoice.invoice_id)
        self.rpc.candidate_txids=lambda invoice:[self.txid]
        self.rpc.value=self.receipt()
        self.rpc.value["log"][0]["data"]=format(1,"064x")
        with self.assertRaises(EconomyError):
            self.service.discover(1,self.invoice.invoice_id)
        self.assertEqual(self.balance(),5)

    def test_history_rpc_filters_and_deduplication(self):
        row={"type":"Transfer","to":self.invoice.recipient,"value":str(self.invoice.amount_sun),
             "token_info":{"address":USDT_MAINNET},"block_timestamp":self.invoice.created_ms+1000,
             "transaction_id":self.txid}
        class Response:
            status_code=200
            def json(self):
                return {"success":True,"data":[row,row,{**row,"type":"Approval"}]}
        def get(url,**kwargs):
            self.assertEqual(url,"https://api.trongrid.io/v1/accounts/"+self.invoice.recipient+"/transactions/trc20")
            self.assertEqual(kwargs["params"]["only_confirmed"],"true")
            self.assertEqual(kwargs["params"]["contract_address"],USDT_MAINNET)
            self.assertFalse(kwargs["allow_redirects"])
            return Response()
        rpc=TronGrid("test-key",post=lambda *args,**kwargs:None,get=get)
        self.assertEqual(rpc.candidate_txids(self.invoice),[self.txid])

    def test_fixed_rpc(self):
        class Response:
            status_code=200
            def json(self): return {}
        def post(url,**kwargs):
            self.assertEqual(url,MAINNET_RECEIPT_URL)
            self.assertEqual(kwargs["json"],{"value":self.txid})
            self.assertFalse(kwargs["allow_redirects"])
            return Response()
        self.assertEqual(TronGrid("test-key",post=post).receipt(self.txid),{})


if __name__ == "__main__":
    unittest.main()

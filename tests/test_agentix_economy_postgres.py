"""Disposable PostgreSQL integration tests. Never use DATABASE_URL."""
import hashlib
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from agentix.economy_draft import ALPHABET, TRANSFER_TOPIC, USDT_MAINNET, address_payload
from agentix.tron_topup import TopupStore, Pack, TopupError
from agentix.marketplace_ledger import MarketplaceLedger
from agentix.financial_control import FinancialControl


def address(byte):
    raw=b"\x41"+bytes([byte])*20
    raw+=hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n=int.from_bytes(raw,"big"); out=""
    while n:
        n,digit=divmod(n,58); out=ALPHABET[digit]+out
    return out


class PostgresQualification(unittest.TestCase):
    def setUp(self):
        dsn=os.environ.get("AGENTIX_TEST_POSTGRES_DSN","")
        if not dsn:
            self.skipTest("explicit disposable PostgreSQL DSN required")
        target=urlsplit(dsn)
        if target.scheme not in ("postgresql","postgres") or target.hostname not in ("localhost","127.0.0.1") or target.path!="/agentix_qualification":
            self.fail("refusing non-local or non-qualification database")
        import psycopg2
        from psycopg2 import sql
        self.schema="agentix_qa_"+uuid.uuid4().hex
        self.connect=lambda:psycopg2.connect(dsn,options="-c search_path="+self.schema)
        with psycopg2.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        def drop():
            conn=psycopg2.connect(dsn)
            try:
                with conn,conn.cursor() as cur:
                    cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))
            finally:
                conn.close()
        self.addCleanup(drop)
        self.store=TopupStore(self.connect,clock=lambda:1000)
        with self.store.transaction() as cur:
            cur.execute("CREATE TABLE users(user_id BIGINT PRIMARY KEY,token_balance INTEGER,updated_at TEXT)")
            cur.execute("INSERT INTO users VALUES (1,1000,''),(2,0,''),(3,0,'')")
        self.store.initialize()
        self.store.add_addresses([address(7),address(8),address(9)])
        self.ledger=MarketplaceLedger(self.store,enabled=True,clock=lambda:1000)
        self.ledger.initialize()

    def balance(self,account=1):
        with self.store.transaction() as cur:
            cur.execute("SELECT token_balance FROM users WHERE user_id=%s",(account,))
            return cur.fetchone()[0]

    def receipt(self,invoice,txid):
        return {"id":txid,"receipt":{"result":"SUCCESS"},"blockNumber":100,
                "blockTimeStamp":invoice.created_ms+1000,"log":[{"address":address_payload(USDT_MAINNET),
                "topics":[TRANSFER_TOPIC,"0"*24+"ee"*20,"0"*24+address_payload(invoice.recipient)],
                "data":format(invoice.amount_sun,"064x")}]}

    def test_concurrent_settlement_and_cross_account_replay(self):
        invoice=self.store.create(1,"attempt_01","pack_test",Pack(1000000,100))
        txid="a"*64
        receipt=self.receipt(invoice,txid)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.store.settle(1,invoice.invoice_id,txid,receipt),range(12)))
        self.assertEqual(sum(r["credits_granted"] for r in results),100)
        self.assertEqual(self.balance(),1100)
        other=self.store.create(3,"attempt_02","pack_test",Pack(1000000,100))
        with self.assertRaises(TopupError):
            self.store.settle(3,other.invoice_id,txid,self.receipt(other,txid))
        self.assertEqual(self.balance(3),0)

    def test_reservation_settlement_and_finance_report(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.ledger.reserve(1,"run_00001","agent_001",2,100,2000),range(8)))
        self.assertEqual(sum(not r["duplicate"] for r in rows),1)
        self.assertEqual(self.balance(),900)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.ledger.settle(1,"run_00001",75),range(8)))
        self.assertEqual(sum(not r["duplicate"] for r in rows),1)
        self.assertEqual(self.balance(),925)
        control=FinancialControl(self.store,enabled=True,clock=lambda:1000)
        control.initialize()
        self.assertIsNone(control.report()["totals"]["contribution_usd_micros"])
        control.record_cost("run_00001","cost_00001",200000)
        control.record_funding("run_00001","fund_00001",paid=75,bonus=0,unknown=0,
            revenue_usd_micros=1000000,developer_usd_micros=600000)
        self.assertEqual(control.report()["totals"]["contribution_usd_micros"],"200000")


if __name__=="__main__":
    unittest.main()

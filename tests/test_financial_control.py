import sqlite3
import tempfile
import unittest
from contextlib import contextmanager, closing
from pathlib import Path
from agentix.financial_control import FinancialControl, FinanceError


class Store:
    sqlite=True
    def __init__(self,path): self.path=path
    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            with closing(conn.cursor()) as cur:
                yield cur
    def execute(self,cur,sql,args=()): cur.execute(sql,args)


class FinanceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.store=Store(str(Path(tmp.name)/'finance.db'))
        with self.store.transaction() as cur:
            cur.executescript('''CREATE TABLE agentix_usage_reservations(run_id TEXT PRIMARY KEY,agent_id TEXT,reserved INT);
            CREATE TABLE agentix_usage_settlements(run_id TEXT PRIMARY KEY,charged INT,platform INT,developer INT);
            CREATE TABLE velia_tron_settlements(amount_sun INT,credits INT);
            INSERT INTO agentix_usage_reservations VALUES ('run_00001','agent_001',100),('run_00002','agent_002',25);
            INSERT INTO agentix_usage_settlements VALUES ('run_00001',100,20,80);
            INSERT INTO velia_tron_settlements VALUES (10000000,100);''')
        self.control=FinancialControl(self.store,enabled=True,clock=lambda:10000)
        self.control.initialize()

    def test_unknown_blocks_profit(self):
        report=self.control.report(); t=report['totals']
        self.assertEqual(t['unknown_credits'],'100'); self.assertIsNone(t['contribution_usd_micros'])
        self.assertEqual(report['deposits_usdt_atomic'],'10000000'); self.assertEqual(report['reserved_credits'],'25')
        self.assertIsNone(report['payout_coverage']); self.assertFalse(report['payouts_enabled'])

    def test_complete_contribution(self):
        self.control.record_cost('run_00001','cost_00001',200000)
        args=dict(paid=75,bonus=25,unknown=0,revenue_usd_micros=1000000,developer_usd_micros=600000)
        self.control.record_funding('run_00001','fund_00001',**args)
        self.control.record_funding('run_00001','fund_00001',**args)
        report=self.control.report(); t=report['totals']
        self.assertEqual(t['contribution_usd_micros'],'200000'); self.assertEqual(t['bonus_credits'],'25')
        self.assertEqual(report['agents'][0]['contribution_usd_micros'],'200000')

    def test_bonus_only_loss(self):
        self.control.record_cost('run_00001','cost_00001',200)
        self.control.record_funding('run_00001','fund_00001',paid=0,bonus=100,unknown=0,revenue_usd_micros=0,developer_usd_micros=0)
        self.assertEqual(self.control.report()['totals']['contribution_usd_micros'],'-200')

    def test_reject_unverified_and_mismatched_amounts(self):
        for args in [dict(paid=0,bonus=100,unknown=0,revenue_usd_micros=1,developer_usd_micros=0),
                     dict(paid=50,bonus=0,unknown=50,revenue_usd_micros=1,developer_usd_micros=0),
                     dict(paid=50,bonus=0,unknown=0,revenue_usd_micros=0,developer_usd_micros=0)]:
            with self.assertRaises(FinanceError): self.control.record_funding('run_00001','fund_00001',**args)
        self.assertIsNone(self.control.report()['totals']['contribution_usd_micros'])

    def test_cost_conflict_and_reused_evidence(self):
        self.control.record_cost('run_00001','cost_00001',20)
        self.control.record_cost('run_00001','cost_00001',20)
        with self.assertRaises(FinanceError): self.control.record_cost('run_00001','cost_00001',21)
        with self.store.transaction() as cur: cur.execute("INSERT INTO agentix_usage_settlements VALUES ('run_00002',25,5,20)")
        with self.assertRaises(FinanceError): self.control.record_cost('run_00002','cost_00001',20)

    def test_reserve_staleness_and_no_coverage(self):
        self.control.record_reserve_snapshot('snapshot_001',123000000,1000)
        report=self.control.report(); self.assertTrue(report['reserve_snapshot']['stale'])
        self.assertIsNone(report['payout_coverage'])
        with self.assertRaises(FinanceError): self.control.record_reserve_snapshot('snapshot_001',1,1000)

    def test_canonical_source_excludes_other_networks_and_unfulfilled(self):
        with self.store.transaction() as cur:
            cur.executescript("""CREATE TABLE velia_payment_intents(id INT PRIMARY KEY,channel TEXT,network TEXT,asset TEXT,status TEXT,expected_amount_atomic INT);
            CREATE TABLE velia_payment_fulfillments(intent_id INT PRIMARY KEY,status TEXT,token_delta INT);
            INSERT INTO velia_payment_intents VALUES (1,'crypto','tron','USDT','fulfilled',1000000),(2,'crypto','tron','USDT','confirmed',2000000),(3,'crypto','ton','USDT','fulfilled',3000000);
            INSERT INTO velia_payment_fulfillments VALUES (1,'fulfilled',100),(2,'pending',200),(3,'fulfilled',300);""")
        control=FinancialControl(self.store,enabled=True,payment_source="canonical")
        r=control.report()
        self.assertEqual(r['payment_source'],'canonical')
        self.assertEqual(r['deposits_count'],1)
        self.assertEqual(r['deposits_usdt_atomic'],'1000000')
        self.assertEqual(r['issued_tron_credits'],'100')

    def test_disabled(self):
        with self.assertRaises(FinanceError): FinancialControl(self.store).report()

if __name__=='__main__': unittest.main()

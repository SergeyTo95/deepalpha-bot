"""Opt-in operator accounting; no payment authorization or money movement.

Funding and cost attestations must come from trusted reconciled accounting
adapters, not browser inputs. Existing balance has no provenance: never infer
cash backing from a user's balance or from gross developer credit accrual.
"""
import re
import time

MAX_VALUE = 2**63 - 1
REF = re.compile(r'[A-Za-z0-9_.:-]{8,128}')


class FinanceError(ValueError):
    pass


def reference(value):
    if not isinstance(value, str) or not REF.fullmatch(value):
        raise FinanceError('invalid_reference')
    return value


def nonnegative(value):
    if type(value) is not int or not 0 <= value <= MAX_VALUE:
        raise FinanceError('invalid_integer_amount')
    return value


class FinancialControl:
    def __init__(self, store, *, enabled=False, clock=time.time, payment_source="draft"):
        if payment_source not in ("draft", "canonical"):
            raise FinanceError("invalid_payment_source")
        self.store, self.clock = store, clock
        self.enabled = enabled is True
        self.payment_source = payment_source

    def require_enabled(self):
        if not self.enabled:
            raise FinanceError('financial_control_disabled')

    def now(self):
        return int(self.clock()*1000)

    def initialize(self):
        with self.store.transaction() as cur:
            if not self.store.sqlite:
                cur.execute('SELECT pg_advisory_xact_lock(1450731746)')
            cur.execute('''CREATE TABLE IF NOT EXISTS agentix_finance_costs (
                run_id TEXT PRIMARY KEY REFERENCES agentix_usage_settlements(run_id),
                evidence TEXT NOT NULL UNIQUE, usd_micros BIGINT NOT NULL CHECK(usd_micros>=0),
                recorded_ms BIGINT NOT NULL)''')
            cur.execute('''CREATE TABLE IF NOT EXISTS agentix_finance_funding (
                run_id TEXT PRIMARY KEY REFERENCES agentix_usage_settlements(run_id),
                evidence TEXT NOT NULL UNIQUE, paid BIGINT NOT NULL CHECK(paid>=0),
                bonus BIGINT NOT NULL CHECK(bonus>=0), unknown BIGINT NOT NULL CHECK(unknown>=0),
                revenue_usd BIGINT NOT NULL CHECK(revenue_usd>=0),
                developer_usd BIGINT NOT NULL CHECK(developer_usd>=0 AND developer_usd<=revenue_usd),
                recorded_ms BIGINT NOT NULL)''')
            cur.execute('''CREATE TABLE IF NOT EXISTS agentix_finance_reserve_snapshots (
                evidence TEXT PRIMARY KEY, usdt_atomic BIGINT NOT NULL CHECK(usdt_atomic>=0),
                observed_ms BIGINT NOT NULL, recorded_ms BIGINT NOT NULL)''')

    def _run(self, cur, run_id):
        self.store.execute(cur,'SELECT charged,developer FROM agentix_usage_settlements WHERE run_id=?',(reference(run_id),))
        row=cur.fetchone()
        if row is None:
            raise FinanceError('settlement_not_found')
        return row

    def record_cost(self, run_id, evidence, usd_micros):
        """Trusted finalized cost total, including failed runs; zero needs evidence."""
        self.require_enabled()
        values=(reference(evidence),nonnegative(usd_micros))
        with self.store.transaction() as cur:
            self._run(cur,run_id)
            self.store.execute(cur,'''INSERT INTO agentix_finance_costs VALUES (?,?,?,?)
                ON CONFLICT DO NOTHING''',(run_id,*values,self.now()))
            self.store.execute(cur,'SELECT evidence,usd_micros FROM agentix_finance_costs WHERE run_id=?',(run_id,))
            if cur.fetchone()!=values:
                raise FinanceError('cost_evidence_conflict')

    def record_funding(self, run_id, evidence, *, paid, bonus, unknown,
                       revenue_usd_micros, developer_usd_micros):
        """Attest a reconciled debit allocation. Not a debit or proof by itself.

        Do not call with inferred or self-reported paid allocations. Cash
        attribution requires a globally reconciled funding/debit adapter.
        """
        self.require_enabled()
        amounts=tuple(map(nonnegative,(paid,bonus,unknown,revenue_usd_micros,developer_usd_micros)))
        paid,bonus,unknown,revenue,developer=amounts
        if developer>revenue or (not paid and (revenue or developer)) or (unknown and (revenue or developer)):
            raise FinanceError('unverified_cash_attribution')
        values=(reference(evidence),*amounts)
        with self.store.transaction() as cur:
            charged,developer_credits=self._run(cur,run_id)
            if paid+bonus+unknown!=charged or (not developer_credits and developer):
                raise FinanceError('funding_allocation_mismatch')
            self.store.execute(cur,'''INSERT INTO agentix_finance_funding VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT DO NOTHING''',(run_id,*values,self.now()))
            self.store.execute(cur,'''SELECT evidence,paid,bonus,unknown,revenue_usd,developer_usd
                FROM agentix_finance_funding WHERE run_id=?''',(run_id,))
            if cur.fetchone()!=values:
                raise FinanceError('funding_evidence_conflict')

    def record_reserve_snapshot(self, evidence, usdt_atomic, observed_ms):
        """Trusted custody reconciliation snapshot; not a spendable reserve."""
        self.require_enabled()
        evidence=reference(evidence)
        values=(nonnegative(usdt_atomic),nonnegative(observed_ms))
        if not 0<observed_ms<=self.now():
            raise FinanceError('invalid_observation_time')
        with self.store.transaction() as cur:
            self.store.execute(cur,'''INSERT INTO agentix_finance_reserve_snapshots VALUES (?,?,?,?)
                ON CONFLICT DO NOTHING''',(evidence,*values,self.now()))
            self.store.execute(cur,'SELECT usdt_atomic,observed_ms FROM agentix_finance_reserve_snapshots WHERE evidence=?',(evidence,))
            if cur.fetchone()!=values:
                raise FinanceError('reserve_evidence_conflict')

    def report(self):
        """Recorded totals, not GAAP profit, solvency or payout eligibility."""
        self.require_enabled()
        with self.store.transaction() as cur:
            if not self.store.sqlite:
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            if self.payment_source == "canonical":
                cur.execute('''SELECT COUNT(*),COALESCE(SUM(i.expected_amount_atomic),0),COALESCE(SUM(f.token_delta),0)
                    FROM velia_payment_intents i JOIN velia_payment_fulfillments f ON f.intent_id=i.id
                    WHERE i.channel='crypto' AND i.network='tron' AND i.asset='USDT'
                    AND i.status='fulfilled' AND f.status='fulfilled' ''')
            else:
                cur.execute('''SELECT COUNT(*),COALESCE(SUM(amount_sun),0),COALESCE(SUM(credits),0)
                    FROM velia_tron_settlements''')
            deposits,usdt,issued=cur.fetchone()
            cur.execute('''SELECT COUNT(*),COALESCE(SUM(s.charged),0),COALESCE(SUM(s.platform),0),
                COALESCE(SUM(s.developer),0),COALESCE(SUM(f.paid),0),COALESCE(SUM(f.bonus),0),
                COALESCE(SUM(COALESCE(f.unknown,s.charged)),0),
                COALESCE(SUM(CASE WHEN c.run_id IS NULL THEN 1 ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN f.run_id IS NULL OR f.unknown>0 THEN 1 ELSE 0 END),0),
                COALESCE(SUM(c.usd_micros),0),COALESCE(SUM(f.revenue_usd),0),COALESCE(SUM(f.developer_usd),0)
                FROM agentix_usage_settlements s LEFT JOIN agentix_finance_costs c ON c.run_id=s.run_id
                LEFT JOIN agentix_finance_funding f ON f.run_id=s.run_id''')
            totals=self._metrics(cur.fetchone())
            cur.execute('''SELECT r.agent_id,COUNT(*),COALESCE(SUM(s.charged),0),COALESCE(SUM(s.platform),0),
                COALESCE(SUM(s.developer),0),COALESCE(SUM(f.paid),0),COALESCE(SUM(f.bonus),0),
                COALESCE(SUM(COALESCE(f.unknown,s.charged)),0),
                COALESCE(SUM(CASE WHEN c.run_id IS NULL THEN 1 ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN f.run_id IS NULL OR f.unknown>0 THEN 1 ELSE 0 END),0),
                COALESCE(SUM(c.usd_micros),0),COALESCE(SUM(f.revenue_usd),0),COALESCE(SUM(f.developer_usd),0)
                FROM agentix_usage_reservations r JOIN agentix_usage_settlements s ON s.run_id=r.run_id
                LEFT JOIN agentix_finance_costs c ON c.run_id=s.run_id
                LEFT JOIN agentix_finance_funding f ON f.run_id=s.run_id
                GROUP BY r.agent_id ORDER BY r.agent_id LIMIT 100''')
            agents=[{'agent_id':row[0],**self._metrics(row[1:])} for row in cur.fetchall()]
            cur.execute('''SELECT COALESCE(SUM(r.reserved),0),COUNT(*) FROM agentix_usage_reservations r
                LEFT JOIN agentix_usage_settlements s ON s.run_id=r.run_id WHERE s.run_id IS NULL''')
            held,open_runs=cur.fetchone()
            cur.execute('''SELECT usdt_atomic,observed_ms FROM agentix_finance_reserve_snapshots
                ORDER BY observed_ms DESC,evidence DESC LIMIT 1''')
            snapshot=cur.fetchone()
            reserve=None if snapshot is None else {'usdt_atomic':str(snapshot[0]),'observed_ms':snapshot[1],
                'stale':self.now()-snapshot[1]>3600000}
            return {'totals':totals,'agents':agents,'deposits_count':deposits,
                    'deposits_usdt_atomic':str(usdt),'issued_tron_credits':str(issued),
                    'open_runs':open_runs,'reserved_credits':str(held),'reserve_snapshot':reserve,
                    'payouts_enabled':False,'payout_coverage':None,'payment_source':self.payment_source,'report_scope':'recorded_agentix_and_tron_only'}

    @staticmethod
    def _metrics(row):
        count,charged,platform,developer,paid,bonus,unknown,missing_cost,missing_funding,cost,revenue,dev_usd=map(int,row)
        complete=not (missing_cost or missing_funding or unknown)
        return {'runs':count,'charged_credits':str(charged),'platform_credits':str(platform),
                'gross_developer_credits':str(developer),'paid_credits':str(paid),'bonus_credits':str(bonus),
                'unknown_credits':str(unknown),'missing_cost_runs':missing_cost,'missing_funding_runs':missing_funding,
                'recorded_cost_usd_micros':str(cost),'attested_revenue_usd_micros':str(revenue),
                'attested_developer_usd_micros':str(dev_usd),'evidence_complete':complete,
                'contribution_usd_micros':str(revenue-dev_usd-cost) if complete else None}

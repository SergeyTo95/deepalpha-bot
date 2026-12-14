"""Opt-in marketplace credit reservation and developer accrual ledger.

Trusted runtime only: identities, price cap, fee and completion evidence must
be resolved by the approved marketplace runtime, never by a browser payload.
Accrual is accounting only; no cash valuation, transfers or withdrawals.
"""
from datetime import datetime, timezone
import time

from agentix.economy_draft import EconomyError, allocate_usage, units
from agentix.tron_topup import MAX_BALANCE, user_id, KEY


class UsageError(EconomyError):
    pass


class MarketplaceLedger:
    def __init__(self, store, *, enabled=False, clock=time.time):
        self.store, self.clock = store, clock
        self.enabled = enabled is True

    def require_enabled(self):
        if not self.enabled:
            raise UsageError("marketplace_billing_disabled")

    def initialize(self):
        with self.store.transaction() as cur:
            if not self.store.sqlite:
                cur.execute("SELECT pg_advisory_xact_lock(1450731744)")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_usage_reservations (
                run_id TEXT PRIMARY KEY, user_id BIGINT NOT NULL,
                developer_id BIGINT NOT NULL, agent_id TEXT NOT NULL,
                reserved BIGINT NOT NULL CHECK(reserved>0),
                platform_bps INTEGER NOT NULL CHECK(platform_bps BETWEEN 0 AND 10000),
                created_ms BIGINT NOT NULL
            )""")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_usage_settlements (
                run_id TEXT PRIMARY KEY REFERENCES agentix_usage_reservations(run_id),
                charged BIGINT NOT NULL CHECK(charged>=0),
                platform BIGINT NOT NULL CHECK(platform>=0),
                developer BIGINT NOT NULL CHECK(developer>=0),
                refunded BIGINT NOT NULL CHECK(refunded>=0),
                settled_ms BIGINT NOT NULL, CHECK(charged=platform+developer)
            )""")
            cur.execute("""CREATE INDEX IF NOT EXISTS agentix_usage_developer
                ON agentix_usage_reservations(developer_id)""")

    def now(self):
        return int(self.clock()*1000)

    def stamp(self, now):
        return datetime.fromtimestamp(now/1000, timezone.utc).isoformat()

    def reserve(self, account, run_id, agent_id, developer_id, reserved, platform_bps):
        self.require_enabled()
        user_id(account)
        user_id(developer_id)
        if account==developer_id:
            raise UsageError("self_paid_usage_disabled")
        if not all(isinstance(v,str) and KEY.fullmatch(v) for v in (run_id,agent_id)):
            raise UsageError("invalid_run_or_agent")
        units(reserved)
        allocate_usage(reserved,platform_bps)
        if reserved>MAX_BALANCE:
            raise UsageError("reservation_too_large")
        with self.store.transaction() as cur:
            balance=self.store._lock_user(cur,account)
            self.store.execute(cur,"""SELECT user_id,agent_id,developer_id,reserved,platform_bps
                FROM agentix_usage_reservations WHERE run_id=?""",(run_id,))
            row=cur.fetchone()
            expected=(account,agent_id,developer_id,reserved,platform_bps)
            if row:
                if tuple(row)!=expected:
                    raise UsageError("run_conflict")
                self.store.execute(cur,"SELECT 1 FROM agentix_usage_settlements WHERE run_id=?",(run_id,))
                return {"duplicate":True,"reserved":reserved,"state":"settled" if cur.fetchone() else "reserved"}
            if balance<reserved:
                raise UsageError("insufficient_credits")
            now=self.now()
            self.store.execute(cur,"""INSERT INTO agentix_usage_reservations
                (run_id,user_id,agent_id,developer_id,reserved,platform_bps,created_ms)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",(run_id,*expected,now))
            if cur.rowcount!=1:
                raise UsageError("run_conflict")
            self.store.execute(cur,"""UPDATE users SET token_balance=COALESCE(token_balance,0)-?,updated_at=?
                WHERE user_id=? AND COALESCE(token_balance,0)>=?""",(reserved,self.stamp(now),account,reserved))
            if cur.rowcount!=1:
                raise UsageError("balance_update_failed")
            return {"duplicate":False,"reserved":reserved,"state":"reserved"}

    def settle(self, account, run_id, actual):
        """Call after durable completion or confirmed cancellation (actual=0)."""
        self.require_enabled()
        if type(actual) is not int or not 0<=actual<=MAX_BALANCE:
            raise UsageError("invalid_actual")
        with self.store.transaction() as cur:
            balance=self.store._lock_user(cur,account)
            self.store.execute(cur,"""SELECT reserved,platform_bps FROM agentix_usage_reservations
                WHERE run_id=? AND user_id=?""",(run_id,account))
            row=cur.fetchone()
            if not row:
                raise UsageError("run_not_found")
            reserved,bps=row
            if actual>reserved:
                raise UsageError("actual_exceeds_reservation")
            self.store.execute(cur,"""SELECT charged,platform,developer,refunded
                FROM agentix_usage_settlements WHERE run_id=?""",(run_id,))
            old=cur.fetchone()
            if old:
                if old[0]!=actual:
                    raise UsageError("settlement_conflict")
                return dict(zip(("charged","platform","developer","refunded"),old),duplicate=True)
            split=allocate_usage(actual,bps) if actual else None
            platform,developer=(split.platform,split.developer) if split else (0,0)
            refund=reserved-actual
            if balance>MAX_BALANCE-refund:
                raise UsageError("refund_balance_limit")
            now=self.now()
            self.store.execute(cur,"INSERT INTO agentix_usage_settlements VALUES (?,?,?,?,?,?)",
                (run_id,actual,platform,developer,refund,now))
            self.store.execute(cur,"UPDATE users SET token_balance=COALESCE(token_balance,0)+?,updated_at=? WHERE user_id=?",
                (refund,self.stamp(now),account))
            if cur.rowcount!=1:
                raise UsageError("balance_update_failed")
            return {"charged":actual,"platform":platform,"developer":developer,"refunded":refund,"duplicate":False}

    def developer_summary(self, developer_id):
        """Read-only gross accrual, not payable balance. No redemption."""
        self.require_enabled()
        with self.store.transaction() as cur:
            self.store.execute(cur,"""SELECT COUNT(*),COALESCE(SUM(s.developer),0)
                FROM agentix_usage_settlements s JOIN agentix_usage_reservations r ON r.run_id=s.run_id
                WHERE r.developer_id=? AND s.charged>0""",(user_id(developer_id),))
            count,credits=cur.fetchone()
            return {"completed_paid_runs":count,"gross_accrued_credits":str(credits),"withdrawals_enabled":False}

"""Disabled-by-default treasury reconciliation primitives.

Run only from the existing trusted account authority after explicit migration.
No private keys, withdrawal, network broadcast or startup hook.
"""
from dataclasses import dataclass
import logging
import time
import uuid

from agentix.economy_draft import EconomyError, address_payload
from agentix.tron_topup import TopupError

log = logging.getLogger(__name__)
DAY = 86400000


@dataclass(frozen=True)
class Claim:
    invoice_id: str
    account: int
    expires_ms: int
    lease: str
    failures: int


class Treasury:
    def __init__(self, store, service, *, enabled=False, clock=time.time):
        self.store, self.service, self.clock = store, service, clock
        self.enabled = enabled is True

    def now(self):
        return int(self.clock()*1000)

    def initialize(self):
        """Explicit migration after TopupStore.initialize."""
        with self.store.transaction() as cur:
            if not self.store.sqlite:
                cur.execute("SELECT pg_advisory_xact_lock(1450731743)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tron_reconcile (
                invoice_id TEXT PRIMARY KEY REFERENCES velia_tron_invoices(id),
                state TEXT NOT NULL DEFAULT 'pending'
                  CHECK(state IN ('pending','paid','review')),
                next_ms BIGINT NOT NULL, lease TEXT, lease_until_ms BIGINT NOT NULL DEFAULT 0,
                failures INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
                updated_ms BIGINT NOT NULL
            )""")
            cur.execute("""CREATE INDEX IF NOT EXISTS velia_tron_reconcile_due
                ON velia_tron_reconcile(state,next_ms,lease_until_ms)""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tron_operator_audit (
                event_id TEXT PRIMARY KEY, operator_id TEXT NOT NULL,
                action TEXT NOT NULL, detail TEXT NOT NULL, created_ms BIGINT NOT NULL
            )""")

    def import_addresses(self, operator_id, addresses):
        """Trusted operator only; control of addresses must be proven externally."""
        if not isinstance(operator_id,str) or not 1<=len(operator_id)<=128:
            raise TopupError("invalid_operator")
        addresses=tuple(addresses)
        if not 1<=len(addresses)<=500:
            raise TopupError("invalid_address_batch")
        for address in addresses:
            address_payload(address)
        inserted=0
        with self.store.transaction() as cur:
            for address in sorted(set(addresses)):
                self.store.execute(cur,"INSERT INTO velia_tron_addresses(address) VALUES (?) ON CONFLICT DO NOTHING",(address,))
                inserted+=cur.rowcount
            self.store.execute(cur,"INSERT INTO velia_tron_operator_audit VALUES (?,?,?,?,?)",
                (uuid.uuid4().hex,operator_id,"import_addresses",str(inserted),self.now()))
        return inserted

    def seed(self):
        """Persistent queue, including older invoices for explicit review."""
        now=self.now()
        with self.store.transaction() as cur:
            self.store.execute(cur,"""INSERT INTO velia_tron_reconcile(invoice_id,next_ms,updated_ms)
                SELECT i.id,?,? FROM velia_tron_invoices i
                WHERE NOT EXISTS(SELECT 1 FROM velia_tron_reconcile r WHERE r.invoice_id=i.id)
                  AND NOT EXISTS(SELECT 1 FROM velia_tron_settlements s WHERE s.invoice_id=i.id)
                ORDER BY i.created_ms,i.id LIMIT 100 ON CONFLICT DO NOTHING""",(now,now))
            self.store.execute(cur,"""UPDATE velia_tron_reconcile SET state='paid',lease=NULL,lease_until_ms=0,
                reason='',updated_ms=? WHERE state<>'paid'
                AND EXISTS(SELECT 1 FROM velia_tron_settlements s WHERE s.invoice_id=velia_tron_reconcile.invoice_id)""",(now,))

    def claim(self):
        now=self.now()
        lease=uuid.uuid4().hex
        with self.store.transaction() as cur:
            self.store.execute(cur,"""SELECT r.invoice_id,i.user_id,i.expires_ms,r.failures
                FROM velia_tron_reconcile r JOIN velia_tron_invoices i ON i.id=r.invoice_id
                WHERE r.state='pending' AND r.next_ms<=? AND r.lease_until_ms<=?
                ORDER BY r.next_ms,r.invoice_id LIMIT 1"""+
                ("" if self.store.sqlite else " FOR UPDATE OF r SKIP LOCKED"),(now,now))
            row=cur.fetchone()
            if not row:
                return None
            self.store.execute(cur,"""UPDATE velia_tron_reconcile SET lease=?,lease_until_ms=?,updated_ms=?
                WHERE invoice_id=?""",(lease,now+120000,now,row[0]))
            return Claim(row[0],row[1],row[2],lease,row[3])

    def finish(self, claim, state, reason="", delay_ms=0, failures=0):
        now=self.now()
        if state not in ("pending","paid","review"):
            raise ValueError("invalid_state")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""UPDATE velia_tron_reconcile SET state=?,reason=?,next_ms=?,
                lease=NULL,lease_until_ms=0,failures=?,updated_ms=?
                WHERE invoice_id=? AND lease=?""",
                (state,reason,now+delay_ms,failures,now,claim.invoice_id,claim.lease))
            return cur.rowcount==1

    def tick(self, limit=5):
        """Bounded synchronous tick for the existing process's background loop."""
        if not self.enabled or not self.service.enabled:
            return 0
        if type(limit) is not int or not 1<=limit<=20:
            raise ValueError("invalid_limit")
        self.seed()
        processed=0
        for _ in range(limit):
            claim=self.claim()
            if not claim:
                break
            processed+=1
            try:
                if self.now()>claim.expires_ms+DAY:
                    self.finish(claim,"review","reconciliation_window_ended")
                    continue
                result=self.service.discover(claim.account,claim.invoice_id)
                if result["state"]=="paid":
                    self.finish(claim,"paid")
                else:
                    delay=30000 if self.now()<=claim.expires_ms else 300000
                    self.finish(claim,"pending","",delay)
            except TopupError as exc:
                code=str(exc)
                if code in ("payment_requires_review","payment_event_already_used","invoice_already_paid","balance_limit","user_not_found"):
                    self.finish(claim,"review",code)
                else:
                    self.retry(claim)
            except EconomyError:
                self.finish(claim,"review","receipt_validation_failed")
            except Exception:
                log.warning("TRON reconciliation tick failed")
                self.retry(claim)
        return processed

    def retry(self, claim):
        failures=min(claim.failures+1,20)
        self.finish(claim,"pending","temporary_failure",min(900000,30000*2**min(failures,5)),failures)

    def overview(self):
        """Trusted operator only. Counts and recorded deposits, not wallet balances."""
        with self.store.transaction() as cur:
            cur.execute("SELECT COUNT(*),COUNT(assigned_invoice) FROM velia_tron_addresses")
            total,assigned=cur.fetchone()
            cur.execute("SELECT state,COUNT(*) FROM velia_tron_reconcile GROUP BY state")
            states=dict(cur.fetchall())
            cur.execute("SELECT COUNT(*),COALESCE(SUM(amount_sun),0),COALESCE(SUM(credits),0) FROM velia_tron_settlements")
            count,amount,credits=cur.fetchone()
            return {"addresses_total":total,"addresses_available":total-assigned,
                    "reconciliation":states,"settled_count":count,
                    "settled_usdt_atomic":str(amount),"credited_tokens":str(credits)}

    def review_queue(self):
        """Trusted operator only. Read-only bounded review list."""
        with self.store.transaction() as cur:
            cur.execute("""SELECT r.invoice_id,i.user_id,i.recipient,r.reason,r.updated_ms
                FROM velia_tron_reconcile r JOIN velia_tron_invoices i ON i.id=r.invoice_id
                WHERE r.state='review' ORDER BY r.updated_ms,r.invoice_id LIMIT 100""")
            return [{"invoice_id":r[0],"account":r[1],"recipient":r[2],"reason":r[3],"updated_ms":r[4]} for r in cur.fetchall()]

"""Opt-in TRON top-up backend draft for the existing users.token_balance.

No routes are registered, no keys are generated, and no schema is initialized
on import. Only authenticated account-authority code may call these methods.
Prices and wallet inventory must be supplied by trusted operator configuration.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import re
import time
import uuid

from agentix.economy_draft import (
    DepositInvoice, EconomyError, address_payload, hex_value, units,
    verify_solidified_receipt,
)

# Existing database uses INTEGER for token_balance.
MAX_BALANCE = 2147483647
MAINNET_RECEIPT_URL = "https://api.trongrid.io/walletsolidity/gettransactioninfobyid"
KEY = re.compile(r"[A-Za-z0-9_-]{8,100}")


class TopupError(EconomyError):
    pass


@dataclass(frozen=True)
class Pack:
    amount_sun: int
    credits: int

    def __post_init__(self):
        units(self.amount_sun)
        units(self.credits)
        if self.credits > MAX_BALANCE:
            raise TopupError("pack_too_large")


def user_id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise TopupError("invalid_user")
    return value


class TronGrid:
    """Read-only fixed-mainnet RPC. No redirect, signing or broadcast."""
    def __init__(self, api_key, *, post=None):
        if not isinstance(api_key, str) or not api_key.strip():
            raise TopupError("rpc_not_configured")
        if post is None:
            import requests
            post = requests.post
        self._post, self._key = post, api_key

    def receipt(self, txid):
        txid = hex_value(txid, 64)
        try:
            response = self._post(MAINNET_RECEIPT_URL, json={"value": txid},
                                  headers={"TRON-PRO-API-KEY": self._key},
                                  timeout=(3, 8), allow_redirects=False)
            if response.status_code != 200:
                raise TopupError("rpc_unavailable")
            result = response.json()
            if not isinstance(result, dict) or any(k in result for k in ("Error", "error", "code")):
                raise TopupError("rpc_unavailable")
            return result
        except Exception:
            raise TopupError("rpc_unavailable") from None


class TopupStore:
    def __init__(self, connect=None, *, sqlite=False, clock=time.time):
        if connect is None:
            from db.database import get_connection
            connect = get_connection
        self.connect, self.sqlite, self.clock = connect, sqlite, clock

    def execute(self, cur, sql, args=()):
        cur.execute(sql if self.sqlite else sql.replace("?", "%s"), args)

    @contextmanager
    def transaction(self):
        conn = self.connect()
        cur = conn.cursor()
        try:
            if self.sqlite:
                cur.execute("BEGIN IMMEDIATE")
            yield cur
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            cur.close()
            conn.close()

    def initialize(self):
        """Explicit migration; existing user and Creem schemas stay unchanged."""
        with self.transaction() as cur:
            if not self.sqlite:
                cur.execute("SELECT pg_advisory_xact_lock(1450731742)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tron_addresses (
                address TEXT PRIMARY KEY, assigned_invoice TEXT UNIQUE
            )""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tron_invoices (
                id TEXT PRIMARY KEY, user_id BIGINT NOT NULL,
                attempt TEXT NOT NULL, pack_id TEXT NOT NULL,
                recipient TEXT NOT NULL UNIQUE REFERENCES velia_tron_addresses(address),
                amount_sun BIGINT NOT NULL CHECK(amount_sun>0),
                credits BIGINT NOT NULL CHECK(credits>0),
                created_ms BIGINT NOT NULL, expires_ms BIGINT NOT NULL,
                UNIQUE(user_id,attempt), CHECK(expires_ms>created_ms)
            )""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tron_settlements (
                invoice_id TEXT PRIMARY KEY REFERENCES velia_tron_invoices(id),
                txid TEXT NOT NULL, log_index INTEGER NOT NULL CHECK(log_index>=0),
                user_id BIGINT NOT NULL, amount_sun BIGINT NOT NULL CHECK(amount_sun>0),
                credits BIGINT NOT NULL CHECK(credits>0), settled_ms BIGINT NOT NULL,
                UNIQUE(txid,log_index)
            )""")

    def add_addresses(self, addresses):
        """Operator-only import of controlled, unused addresses; never recycle."""
        with self.transaction() as cur:
            for address in addresses:
                address_payload(address)
                self.execute(cur, "INSERT INTO velia_tron_addresses(address) VALUES (?) ON CONFLICT DO NOTHING", (address,))

    def _lock_user(self, cur, account):
        self.execute(cur, "SELECT COALESCE(token_balance,0) FROM users WHERE user_id=?" +
                     ("" if self.sqlite else " FOR UPDATE"), (user_id(account),))
        row = cur.fetchone()
        if row is None:
            raise TopupError("user_not_found")
        return row[0]

    def _invoice(self, cur, account, invoice_id):
        self.execute(cur, """SELECT id,user_id,recipient,amount_sun,credits,created_ms,expires_ms
                            FROM velia_tron_invoices WHERE id=? AND user_id=?""", (invoice_id, user_id(account)))
        row = cur.fetchone()
        if not row:
            raise TopupError("invoice_not_found")
        return DepositInvoice(row[0], str(row[1]), *row[2:])

    def invoice(self, account, invoice_id):
        with self.transaction() as cur:
            return self._invoice(cur, account, invoice_id)

    def create(self, account, attempt, pack_id, pack, *, ttl_ms=900000):
        if not isinstance(attempt, str) or not KEY.fullmatch(attempt):
            raise TopupError("invalid_attempt")
        if not isinstance(pack_id, str) or not KEY.fullmatch(pack_id) or not isinstance(pack, Pack):
            raise TopupError("invalid_pack")
        if type(ttl_ms) is not int or not 60000 <= ttl_ms <= 3600000:
            raise TopupError("invalid_expiry")
        with self.transaction() as cur:
            self._lock_user(cur, account)
            self.execute(cur, "SELECT id,pack_id FROM velia_tron_invoices WHERE user_id=? AND attempt=?", (account, attempt))
            old = cur.fetchone()
            if old:
                if old[1] != pack_id:
                    raise TopupError("attempt_conflict")
                return self._invoice(cur, account, old[0])
            self.execute(cur, """SELECT address FROM velia_tron_addresses
                WHERE assigned_invoice IS NULL ORDER BY address LIMIT 1""" +
                ("" if self.sqlite else " FOR UPDATE SKIP LOCKED"))
            row = cur.fetchone()
            if not row:
                raise TopupError("address_pool_unavailable")
            invoice_id = uuid.uuid4().hex
            now = int(self.clock()*1000)
            invoice = DepositInvoice(invoice_id, str(account), row[0], pack.amount_sun, pack.credits, now, now+ttl_ms)
            self.execute(cur, "UPDATE velia_tron_addresses SET assigned_invoice=? WHERE address=? AND assigned_invoice IS NULL", (invoice_id, row[0]))
            if cur.rowcount != 1:
                raise TopupError("address_pool_unavailable")
            self.execute(cur, """INSERT INTO velia_tron_invoices
                (id,user_id,attempt,pack_id,recipient,amount_sun,credits,created_ms,expires_ms)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (invoice_id, account, attempt, pack_id, row[0], pack.amount_sun, pack.credits, now, now+ttl_ms))
            return invoice

    def _settled(self, cur, invoice_id):
        self.execute(cur, "SELECT txid,log_index,credits FROM velia_tron_settlements WHERE invoice_id=?", (invoice_id,))
        return cur.fetchone()

    def status(self, account, invoice_id):
        with self.transaction() as cur:
            invoice = self._invoice(cur, account, invoice_id)
            row = self._settled(cur, invoice_id)
            state = "paid" if row else "expired" if int(self.clock()*1000)>invoice.expires_ms else "pending"
            return {"state": state, "invoice": invoice, "txid": row[0] if row else None}

    def settle(self, account, invoice_id, txid, receipt):
        """Internal only: receipt must originate from configured solidity RPC.
        The event consumption and existing balance update share one transaction.
        """
        txid = hex_value(txid, 64)
        with self.transaction() as cur:
            balance = self._lock_user(cur, account)
            invoice = self._invoice(cur, account, invoice_id)
            old = self._settled(cur, invoice_id)
            if old:
                if old[0] != txid:
                    raise TopupError("invoice_already_paid")
                return {"state": "paid", "credits_granted": 0, "duplicate": True}
            verified = verify_solidified_receipt(invoice, txid, receipt)
            if balance > MAX_BALANCE-verified.credits:
                raise TopupError("balance_limit")
            now = int(self.clock()*1000)
            self.execute(cur, """INSERT INTO velia_tron_settlements
                (invoice_id,txid,log_index,user_id,amount_sun,credits,settled_ms)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (invoice_id, txid, verified.log_index, account, verified.amount_sun, verified.credits, now))
            if cur.rowcount != 1:
                raise TopupError("payment_event_already_used")
            self.execute(cur, """UPDATE users SET token_balance=COALESCE(token_balance,0)+?,
                updated_at=? WHERE user_id=?""",
                (verified.credits, datetime.fromtimestamp(now/1000, timezone.utc).isoformat(), account))
            if cur.rowcount != 1:
                raise TopupError("balance_update_failed")
            return {"state": "paid", "credits_granted": verified.credits, "duplicate": False}


class TopupService:
    """Disabled by default. Catalog is operator-owned; clients choose pack ID."""
    def __init__(self, store, rpc, packs, *, enabled=False):
        self.store, self.rpc, self.packs = store, rpc, dict(packs)
        self.enabled = enabled is True

    def _require_enabled(self):
        if not self.enabled or not self.packs:
            raise TopupError("tron_topup_disabled")

    def create(self, account, attempt, pack_id):
        self._require_enabled()
        if not isinstance(pack_id, str) or pack_id not in self.packs:
            raise TopupError("unknown_pack")
        return self.store.create(account, attempt, pack_id, self.packs[pack_id])

    def status(self, account, invoice_id):
        self._require_enabled()
        return self.store.status(account, invoice_id)

    def confirm(self, account, invoice_id, txid):
        self._require_enabled()
        txid = hex_value(txid, 64)
        state = self.store.status(account, invoice_id)
        if state["state"] == "paid":
            if state["txid"] != txid:
                raise TopupError("invoice_already_paid")
            return {"state": "paid", "credits_granted": 0, "duplicate": True}
        receipt = self.rpc.receipt(txid)
        if not receipt:
            return {"state": "awaiting_confirmation", "credits_granted": 0}
        return self.store.settle(account, invoice_id, txid, receipt)

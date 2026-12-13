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
    DepositInvoice, EconomyError, USDT_MAINNET, address_payload, hex_value, units,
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
    def __init__(self, api_key, *, post=None, get=None):
        if not isinstance(api_key, str) or not api_key.strip():
            raise TopupError("rpc_not_configured")
        if post is None:
            import requests
            post = requests.post
        if get is None:
            import requests
            get = requests.get
        self._post, self._get, self._key = post, get, api_key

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

    def candidate_txids(self, invoice):
        """Bounded confirmed-history lookup, never a settlement authority."""
        address_payload(invoice.recipient)
        url = f"https://api.trongrid.io/v1/accounts/{invoice.recipient}/transactions/trc20"
        params = {"only_confirmed":"true", "only_to":"true", "limit":50,
                  "contract_address":USDT_MAINNET, "min_timestamp":invoice.created_ms,
                  "max_timestamp":invoice.expires_ms}
        candidates = set()
        fingerprints = set()
        try:
            for _ in range(3):
                response = self._get(url, params=params,
                    headers={"TRON-PRO-API-KEY":self._key},
                    timeout=(3, 5), allow_redirects=False)
                if response.status_code != 200:
                    raise TopupError("rpc_unavailable")
                payload = response.json()
                if not isinstance(payload, dict) or payload.get("success") is not True:
                    raise TopupError("rpc_unavailable")
                rows = payload.get("data")
                if not isinstance(rows,list) or len(rows)>50:
                    raise TopupError("rpc_unavailable")
                for row in rows:
                    if not isinstance(row,dict) or row.get("type")!="Transfer":
                        continue
                    token = row.get("token_info")
                    if not isinstance(token,dict) or token.get("address")!=USDT_MAINNET:
                        continue
                    ts = row.get("block_timestamp")
                    if row.get("to")!=invoice.recipient or type(ts) is not int or not invoice.created_ms<=ts<=invoice.expires_ms:
                        continue
                    if row.get("value") != str(invoice.amount_sun):
                        continue
                    candidates.add(hex_value(row.get("transaction_id"),64))
                    if len(candidates)>1:
                        raise TopupError("payment_requires_review")
                meta = payload.get("meta") or {}
                if not isinstance(meta,dict):
                    raise TopupError("rpc_unavailable")
                fingerprint = meta.get("fingerprint")
                if not fingerprint:
                    return sorted(candidates)
                if not isinstance(fingerprint,str) or len(fingerprint)>512 or fingerprint in fingerprints:
                    raise TopupError("payment_requires_review")
                fingerprints.add(fingerprint)
                params = {**params,"fingerprint":fingerprint}
            raise TopupError("payment_requires_review")
        except TopupError:
            raise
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
            now = int(self.clock()*1000)
            self.execute(cur, """SELECT COUNT(*) FROM velia_tron_invoices i
                LEFT JOIN velia_tron_settlements s ON s.invoice_id=i.id
                WHERE i.user_id=? AND i.expires_ms>=? AND s.invoice_id IS NULL""",(account,now))
            if cur.fetchone()[0]>=3:
                raise TopupError("active_invoice_limit")
            self.execute(cur,"SELECT COUNT(*) FROM velia_tron_invoices WHERE user_id=? AND created_ms>=?",(account,now-86400000))
            if cur.fetchone()[0]>=10:
                raise TopupError("daily_invoice_limit")
            self.execute(cur, """SELECT address FROM velia_tron_addresses
                WHERE assigned_invoice IS NULL ORDER BY address LIMIT 1""" +
                ("" if self.sqlite else " FOR UPDATE SKIP LOCKED"))
            row = cur.fetchone()
            if not row:
                raise TopupError("address_pool_unavailable")
            invoice_id = uuid.uuid4().hex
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

    def history(self, account):
        with self.transaction() as cur:
            self.execute(cur, """SELECT i.id,i.recipient,i.amount_sun,i.credits,i.created_ms,i.expires_ms,
                s.txid,s.settled_ms FROM velia_tron_invoices i
                LEFT JOIN velia_tron_settlements s ON s.invoice_id=i.id
                WHERE i.user_id=? ORDER BY i.created_ms DESC,i.id DESC LIMIT 50""",(user_id(account),))
            now=int(self.clock()*1000)
            return [{"invoice_id":r[0],"recipient":r[1],"amount_sun":r[2],"credits":r[3],
                     "created_ms":r[4],"expires_ms":r[5],"txid":r[6],"settled_ms":r[7],
                     "state":"paid" if r[6] else "expired" if now>r[5] else "pending"}
                    for r in cur.fetchall()]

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

    def history(self, account):
        self._require_enabled()
        return self.store.history(account)

    def discover(self, account, invoice_id):
        self._require_enabled()
        state=self.store.status(account,invoice_id)
        if state["state"]=="paid":
            return {"state":"paid","credits_granted":0,"duplicate":True}
        candidates=self.rpc.candidate_txids(state["invoice"])
        if len(candidates)>1:
            raise TopupError("payment_requires_review")
        if not candidates:
            return {"state":state["state"],"credits_granted":0}
        return self.confirm(account,invoice_id,candidates[0])

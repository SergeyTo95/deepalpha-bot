"""Company-only credit storage primitives. No checkout route or personal-balance fallback.

Call grant only from a server-verified, company-bound finalized USDT TRON
settlement. Call charge only from a trusted company-scoped metering action.
Neither is a browser API. An unbound receipt is never acceptable.
"""
import re

_CID = re.compile(r"[0-9a-f]{32}\Z")
_TX = re.compile(r"[0-9a-f]{64}:[0-9]{1,10}\Z")
_KEY = re.compile(r"[A-Za-z0-9._:-]{12,128}\Z")
MAX_DELTA = 100_000
MAX_BALANCE = 1_000_000_000


class CompanyCreditsError(ValueError):
    pass


def _cid(cid):
    if not isinstance(cid, str) or not _CID.fullmatch(cid):
        raise CompanyCreditsError("invalid_company")
    return cid


def _amount(amount):
    if type(amount) is not int or not 0 < amount <= MAX_DELTA:
        raise CompanyCreditsError("invalid_credit_amount")
    return amount


class CompanyCredits:
    def __init__(self, company_store):
        self.company = company_store
        self.q = company_store.q

    def initialize(self):
        with self.company.transaction(True) as cur:
            if self.company.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(1648593032)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_credit_wallet_v1 (
                company TEXT PRIMARY KEY REFERENCES velia_company_v1(id),
                balance BIGINT NOT NULL CHECK (balance >= 0 AND balance <= 1000000000))""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_credit_events_v1 (
                kind TEXT NOT NULL CHECK (kind IN ('usdt_tron','use')),
                reference TEXT NOT NULL, company TEXT NOT NULL REFERENCES velia_company_v1(id),
                delta BIGINT NOT NULL CHECK ((kind='usdt_tron' AND delta BETWEEN 1 AND 100000)
                    OR (kind='use' AND delta BETWEEN -100000 AND -1)),
                actor TEXT, recorded_at BIGINT NOT NULL,
                PRIMARY KEY(kind, reference),
                CHECK ((kind='usdt_tron' AND actor IS NULL) OR (kind='use' AND actor IS NOT NULL)))""")

    def _balance(self, cur, cid):
        self.q(cur, "SELECT balance FROM velia_company_credit_wallet_v1 WHERE company=?", cid)
        row = cur.fetchone()
        return int(row[0]) if row else 0

    def balance(self, account, cid):
        cid = _cid(cid)
        actor = self.company.identity(account)
        with self.company.transaction() as cur:
            doc = self.company.read(cur, cid, actor=actor)
            if actor not in doc["members"]:
                raise CompanyCreditsError("company_not_found")
            return self._balance(cur, cid)

    def _apply(self, cur, cid, kind, ref, delta, actor):
        self.q(cur, """INSERT INTO velia_company_credit_events_v1(kind,reference,company,delta,actor,recorded_at)
             VALUES(?,?,?,?,?,?) ON CONFLICT(kind,reference) DO NOTHING""", kind, ref, cid, delta, actor, int(self.company.clock()))
        if cur.rowcount != 1:
            self.q(cur, """SELECT company,delta,actor FROM velia_company_credit_events_v1
                WHERE kind=? AND reference=?""", kind, ref)
            row = cur.fetchone()
            if not row or tuple(row) != (cid, delta, actor):
                raise CompanyCreditsError("idempotency_conflict")
            return {"changed":False,"balance":self._balance(cur,cid)}
        balance = self._balance(cur, cid) + delta
        if balance < 0:
            raise CompanyCreditsError("insufficient_company_credits")
        if balance > MAX_BALANCE:
            raise CompanyCreditsError("company_credit_limit")
        self.q(cur, """INSERT INTO velia_company_credit_wallet_v1(company,balance) VALUES(?,?)
            ON CONFLICT(company) DO UPDATE SET balance=excluded.balance""", cid, balance)
        return {"changed":True,"balance":balance}

    def grant_verified_tron(self, cid, *, transfer_ref, credits):
        """Trusted internal call: only after unique finalized matching to an intent for cid.

        transfer_ref identifies the TRON transaction hash and TRC20 event index.
        This store does not inspect the chain or grant a validated amount by itself.
        """
        cid, credits = _cid(cid), _amount(credits)
        if not isinstance(transfer_ref, str) or not _TX.fullmatch(transfer_ref):
            raise CompanyCreditsError("invalid_tron_transfer_reference")
        with self.company.transaction(True) as cur:
            self.company.read(cur, cid, lock=True)
            return self._apply(cur, cid, "usdt_tron", transfer_ref, credits, None)

    def charge(self, account, cid, *, meter_key, credits):
        """Trusted internal call: scoped to this company's role and activity."""
        cid, credits = _cid(cid), _amount(credits)
        if not isinstance(meter_key, str) or not _KEY.fullmatch(meter_key):
            raise CompanyCreditsError("invalid_meter_key")
        actor = self.company.identity(account)
        with self.company.transaction(True) as cur:
            doc = self.company.read(cur, cid, lock=True, actor=actor)
            member = doc["members"].get(actor) or {}
            if member.get("role") not in {"owner","manager","member"}:
                raise CompanyCreditsError("company_meter_access_denied")
            return self._apply(cur, cid, "use", meter_key, -credits, actor)


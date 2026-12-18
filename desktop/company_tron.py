"""Dormant Company TRON payment lane. No live route/configuration or keys."""
from dataclasses import dataclass, replace
import hashlib
import os
import re
import secrets

from desktop.company_credits import CompanyCreditsError, _amount, _cid

RECEIVER_ENV = "VELIA_COMPANY_TRON_DEPOSIT_ADDRESS"
TRON_USDT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
CODE = re.compile(r"[a-z][a-z0-9_]{2,39}\Z")
REQUEST = re.compile(r"[A-Za-z0-9._:-]{12,100}\Z")
TX_HASH = re.compile(r"[0-9a-f]{64}\Z")
ATOMIC = 10**6
TTL = 1800
ACTIVE_INVOICES = 4


def _address(value):
    if not isinstance(value, str) or not re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", value):
        return None
    n=0
    for c in value:
        n=n*58+BASE58.index(c)
    raw=n.to_bytes((n.bit_length()+7)//8,"big")
    if len(raw)!=25 or raw[0]!=0x41 or hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4]!=raw[-4:]:
        return None
    return value


def company_receiver(personal_address, *, env=None):
    """Never inherit personal address or accept malformed/checksum-invalid corporate address."""
    source = os.environ if env is None else env
    address = source.get(RECEIVER_ENV)
    if not _address(address) or not _address(personal_address) or address == personal_address:
        return None
    return address


def company_watch_adapter(personal_config, *, env=None):
    """Build a separate receiver lane on the existing allowlisted read-only TRON adapter."""
    from services.payments.chains.tron import TronUSDTAdapter
    address = company_receiver(personal_config.deposit_address, env=env)
    if not address or personal_config.network != "tron" or personal_config.canonical_asset_identifier != TRON_USDT:
        return None
    config=replace(personal_config, enabled=True, deposit_address=address)
    return TronUSDTAdapter(config) if config.configured else None


@dataclass(frozen=True)
class Pack:
    code: str
    base_atomic: int
    credits: int


class CompanyTron:
    def __init__(self, credits, *, receiver, personal_address, packs, random_suffix=None):
        if not _address(receiver) or not _address(personal_address) or receiver == personal_address:
            raise CompanyCreditsError("company_tron_receiver_unavailable")
        self.credits, self.company = credits, credits.company
        self.receiver, self.q = receiver, self.company.q
        self.packs = {}
        for pack in packs:
            if (type(pack) is not Pack or not CODE.fullmatch(pack.code) or pack.code in self.packs
                    or type(pack.base_atomic) is not int or not ATOMIC<=pack.base_atomic<=10000*ATOMIC
                    or pack.base_atomic % 10000 != 0):
                raise CompanyCreditsError("invalid_company_credit_pack")
            _amount(pack.credits)
            self.packs[pack.code]=pack
        if not self.packs or len(self.packs)>12:
            raise CompanyCreditsError("invalid_company_credit_pack")
        self.suffix=random_suffix or (lambda:secrets.randbelow(9_999)+1)

    def initialize(self):
        self.credits.initialize()
        with self.company.transaction(True) as cur:
            if self.company.db.sqlite_path is None:
                cur.execute("SELECT pg_advisory_xact_lock(1648593033)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_company_tron_intents_v1(
                id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES velia_company_v1(id),
                actor TEXT NOT NULL, request_key TEXT NOT NULL, pack TEXT NOT NULL,
                receiver TEXT NOT NULL, amount_atomic BIGINT NOT NULL CHECK(amount_atomic>0),
                credits BIGINT NOT NULL CHECK(credits BETWEEN 1 AND 100000),
                created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL CHECK(expires_at>created_at),
                fulfilled_ref TEXT UNIQUE, UNIQUE(company,actor,request_key), UNIQUE(receiver,amount_atomic))""")

    @staticmethod
    def _view(row):
        return {"id":row[0],"pack":row[1],"receiver":row[2],"amount_atomic":row[3],
                "credits":row[4],"expires_at":row[5],"status":"fulfilled" if row[6] else "unpaid",
                "network":"tron","asset":"USDT","decimals":6}

    def create_invoice(self, account, cid, *, pack_code, request_key):
        _cid(cid)
        if not isinstance(request_key,str) or not REQUEST.fullmatch(request_key):
            raise CompanyCreditsError("invalid_company_invoice_request")
        pack = self.packs.get(pack_code) if isinstance(pack_code,str) else None
        if not pack: raise CompanyCreditsError("invalid_company_credit_pack")
        actor=self.company.identity(account)
        now=int(self.company.clock())
        with self.company.transaction(True) as cur:
            doc=self.company.read(cur,cid,lock=True,actor=actor)
            if doc["members"].get(actor,{}).get("role") not in {"owner","manager"}:
                raise CompanyCreditsError("company_invoice_access_denied")
            self.q(cur, """SELECT id,pack,receiver,amount_atomic,credits,expires_at,fulfilled_ref
                FROM velia_company_tron_intents_v1 WHERE company=? AND actor=? AND request_key=?""",cid,actor,request_key)
            existing=cur.fetchone()
            if existing:
                if existing[1]!=pack_code or existing[2]!=self.receiver:
                    raise CompanyCreditsError("idempotency_conflict")
                if not existing[6] and now>=existing[5]:
                    raise CompanyCreditsError("invoice_expired")
                return self._view(existing)
            self.q(cur, """SELECT COUNT(*) FROM velia_company_tron_intents_v1
                WHERE company=? AND expires_at>? AND fulfilled_ref IS NULL""",cid,now)
            if cur.fetchone()[0]>=ACTIVE_INVOICES:
                raise CompanyCreditsError("too_many_company_invoices")
            invoice=secrets.token_hex(16)
            for _ in range(24):
                suffix=self.suffix()
                if type(suffix) is not int or not 1<=suffix<10000:
                    raise CompanyCreditsError("invalid_company_quote_suffix")
                amount=pack.base_atomic+suffix
                self.q(cur, """INSERT INTO velia_company_tron_intents_v1
                    (id,company,actor,request_key,pack,receiver,amount_atomic,credits,created_at,expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(receiver,amount_atomic) DO NOTHING""",
                    invoice,cid,actor,request_key,pack_code,self.receiver,amount,pack.credits,now,now+TTL)
                if cur.rowcount==1:
                    return self._view((invoice,pack_code,self.receiver,amount,pack.credits,now+TTL,None))
            raise CompanyCreditsError("company_quote_capacity_exhausted")

    def read_invoice(self, account, cid, invoice_id):
        _cid(cid)
        if not isinstance(invoice_id,str) or not re.fullmatch(r"[0-9a-f]{32}", invoice_id):
            raise CompanyCreditsError("invalid_company_invoice")
        actor=self.company.identity(account)
        with self.company.transaction() as cur:
            doc=self.company.read(cur,cid,actor=actor)
            if doc["members"].get(actor,{}).get("role") not in {"owner","manager"}:
                raise CompanyCreditsError("company_invoice_access_denied")
            self.q(cur, """SELECT id,pack,receiver,amount_atomic,credits,expires_at,fulfilled_ref
                FROM velia_company_tron_intents_v1 WHERE company=? AND id=?""",cid,invoice_id)
            row=cur.fetchone()
            if not row or row[2]!=self.receiver:
                raise CompanyCreditsError("unknown_company_invoice")
            view=self._view(row)
            if view["status"]=="unpaid" and int(self.company.clock())>=row[5]:
                view["status"]="expired"
            return view

    def recent_invoices(self, account, cid):
        _cid(cid)
        actor=self.company.identity(account)
        now=int(self.company.clock())
        with self.company.transaction() as cur:
            doc=self.company.read(cur,cid,actor=actor)
            if doc["members"].get(actor,{}).get("role") not in {"owner","manager"}:
                raise CompanyCreditsError("company_invoice_access_denied")
            self.q(cur, """SELECT id,pack,receiver,amount_atomic,credits,expires_at,fulfilled_ref
                FROM velia_company_tron_intents_v1 WHERE company=? AND receiver=?
                ORDER BY created_at DESC,id DESC LIMIT 12""",cid,self.receiver)
            invoices=[self._view(row) for row in cur.fetchall()]
        for invoice in invoices:
            if invoice["status"]=="unpaid" and now>=invoice["expires_at"]:
                invoice["status"]="expired"
        return invoices

    def settle_observed(self, observed, *, watcher_receiver, watcher_contract,
                        expected_cid=None, expected_invoice=None, confirming_account=None):
        """Only the trusted finalized observer may call this; never expose as an HTTP API."""
        from desktop.company_tron_receipt import VerifiedTronEvent

        now=int(self.company.clock())
        if (type(observed) is not VerifiedTronEvent or
                watcher_receiver!=self.receiver or watcher_contract!=TRON_USDT or
                getattr(observed,"network",None)!="tron" or getattr(observed,"asset",None)!="USDT"
                or getattr(observed,"recipient_address",None)!=self.receiver
                or getattr(observed,"finality",None)!="finalized"
                or type(getattr(observed,"confirmations",None)) is not int or observed.confirmations<1
                or type(getattr(observed,"amount_atomic",None)) is not int or observed.amount_atomic<=0
                or type(getattr(observed,"block_timestamp",None)) is not int
                or observed.block_timestamp>now+60 or observed.block_timestamp<=0
                or not isinstance(getattr(observed,"tx_hash",None),str) or not TX_HASH.fullmatch(observed.tx_hash)
                or type(getattr(observed,"transfer_index",None)) is not int or not 0<=observed.transfer_index<=2147483647):
            return {"matched":False,"reason":"untrusted_observation"}
        ref=f"{observed.tx_hash}:{observed.transfer_index}"
        with self.company.transaction(True) as cur:
            self.q(cur, """SELECT id,company,credits,created_at,expires_at,fulfilled_ref
                FROM velia_company_tron_intents_v1 WHERE receiver=? AND amount_atomic=?""",
                self.receiver,observed.amount_atomic)
            row=cur.fetchone()
            if row is None:
                return {"matched":False,"reason":"unknown_quote"}
            id_, cid, amount, start, expiry, already = row
            if (expected_cid is not None and cid!=expected_cid or
                    expected_invoice is not None and id_!=expected_invoice):
                return {"matched":False,"reason":"quote_is_not_this_company_invoice"}
            if not start<=observed.block_timestamp<expiry:
                return {"matched":False,"reason":"outside_quote_window"}
            actor=self.company.identity(confirming_account) if confirming_account is not None else None
            doc=self.company.read(cur,cid,lock=True,actor=actor)
            if actor is not None and doc["members"].get(actor,{}).get("role") not in {"owner","manager"}:
                raise CompanyCreditsError("company_invoice_access_denied")
            self.q(cur, "SELECT fulfilled_ref FROM velia_company_tron_intents_v1 WHERE id=?", id_)
            already=cur.fetchone()[0]
            if already:
                return ({"matched":True,"changed":False} if already==ref
                        else {"matched":False,"reason":"quote_already_settled"})
            self.q(cur, "SELECT id FROM velia_company_tron_intents_v1 WHERE fulfilled_ref=?",ref)
            if cur.fetchone():
                return {"matched":False,"reason":"transfer_already_used"}
            result=self.credits._apply(cur,cid,"usdt_tron",ref,amount,None)
            self.q(cur,"UPDATE velia_company_tron_intents_v1 SET fulfilled_ref=? WHERE id=?",ref,id_)
            return {"matched":True,"changed":result["changed"]}

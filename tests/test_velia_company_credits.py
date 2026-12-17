from contextlib import contextmanager
import sqlite3
import pytest
from desktop.company_credits import CompanyCredits, CompanyCreditsError

A, B = "a"*32, "b"*32
REF = "c"*64+":1"

class StubCompany:
    db = type("DB", (), {"sqlite_path":"fixture"})()
    def __init__(self):
        self.conn=sqlite3.connect(":memory:")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("CREATE TABLE velia_company_v1(id TEXT PRIMARY KEY)")
        for cid in (A,B):
            self.conn.execute("INSERT INTO velia_company_v1 VALUES(?)",(cid,))
        self.conn.commit()
    def identity(self, account): return account
    def clock(self): return 10
    def q(self, cur, sql, *args): cur.execute(sql,args)
    def read(self, cur, cid, *, lock=False, actor=None):
        members={"owner":{"role":"owner"},"manager":{"role":"manager"},"observer":{"role":"viewer"}} if cid==A else {"other":{"role":"owner"}}
        if actor is not None and actor not in members: raise CompanyCreditsError("company_not_found")
        return {"members":members}
    @contextmanager
    def transaction(self,write=False):
        if write:self.conn.execute("BEGIN IMMEDIATE")
        cur=self.conn.cursor()
        try:
            yield cur
            if write:self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise
        finally:cur.close()

@pytest.fixture
def credits():
    store=CompanyCredits(StubCompany())
    store.initialize();store.initialize()
    return store

def test_company_balances_and_replay_cannot_cross_accounts(credits):
    assert credits.balance("owner",A)==0 and credits.balance("other",B)==0
    assert credits.grant_verified_tron(A,transfer_ref=REF,credits=100)=={"changed":True,"balance":100}
    assert credits.grant_verified_tron(A,transfer_ref=REF,credits=100)=={"changed":False,"balance":100}
    with pytest.raises(CompanyCreditsError,match="idempotency_conflict"):
        credits.grant_verified_tron(B,transfer_ref=REF,credits=100)
    with pytest.raises(CompanyCreditsError,match="company_not_found"):
        credits.balance("owner",B)
    assert credits.balance("other",B)==0

def test_scoped_charge_is_atomic_and_rollback_allows_safe_retry(credits):
    with pytest.raises(CompanyCreditsError,match="insufficient"):
        credits.charge("manager",A,meter_key="company-task-123",credits=20)
    assert credits.grant_verified_tron(A,transfer_ref=REF,credits=100)["changed"]
    assert credits.charge("manager",A,meter_key="company-task-123",credits=20)=={"changed":True,"balance":80}
    assert credits.charge("manager",A,meter_key="company-task-123",credits=20)=={"changed":False,"balance":80}
    with pytest.raises(CompanyCreditsError,match="access_denied"):
        credits.charge("observer",A,meter_key="company-task-124",credits=1)
    with pytest.raises(CompanyCreditsError,match="idempotency_conflict"):
        credits.charge("owner",A,meter_key="company-task-123",credits=20)

def test_no_other_chain_or_negative_credit_accepted(credits):
    for ref in ("solana:fakesig","tron:manual",REF.replace(":1",":-1")):
        with pytest.raises(CompanyCreditsError,match="invalid_tron"):
            credits.grant_verified_tron(A,transfer_ref=ref,credits=100)
    for amount in (True,0,-1,100_001):
        with pytest.raises(CompanyCreditsError,match="invalid_credit_amount"):
            credits.grant_verified_tron(A,transfer_ref=REF,credits=amount)


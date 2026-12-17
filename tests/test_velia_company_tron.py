from types import SimpleNamespace
import hashlib
import pytest
from desktop.company_credits import CompanyCredits, CompanyCreditsError
from desktop.company_tron import CompanyTron, Pack, RECEIVER_ENV, TRON_USDT, company_receiver
from desktop.company_tron_receipt import VerifiedTronEvent, parse_solidity_receipt, _evm_address, TRANSFER_TOPIC
from test_velia_company_credits import A, B, StubCompany

def address(n):
    root=bytes([0x41])+bytes([n])*20
    raw=root+hashlib.sha256(hashlib.sha256(root).digest()).digest()[:4]
    alpha="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    value=int.from_bytes(raw,"big")
    s=""
    while value:
        value, i=divmod(value,58)
        s=alpha[i]+s
    return s

CORP=address(1);PERSONAL=address(2)

@pytest.fixture
def pilot():
    store=StubCompany()
    store.t=1_800_000_000
    store.clock=lambda:store.t
    ctr=iter(range(1,9999))
    ledger=CompanyCredits(store)
    lane=CompanyTron(ledger,receiver=CORP,personal_address=PERSONAL,
                     packs=[Pack("credits_100",1_740_000,100)],random_suffix=lambda:next(ctr))
    lane.initialize()
    return lane,ledger,store

def transfer(amount, block=1_800_000_001, **changes):
    return VerifiedTronEvent(**dict({"network":"tron","asset":"USDT","recipient_address":CORP,
       "finality":"finalized","confirmations":1,"amount_atomic":amount, "block_timestamp":block,
       "tx_hash":"a"*64,"transfer_index":123},**changes))

def settle(lane, obs, receiver=CORP, contract=TRON_USDT):
    return lane.settle_observed(obs,watcher_receiver=receiver,watcher_contract=contract)

def test_owner_quote_and_finalized_receipt_replay_only_change_company(pilot):
    lane,credits,store=pilot
    quote=lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-123")
    assert lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-123")==quote
    store.t+=2
    discovery_only=SimpleNamespace(**vars(transfer(quote["amount_atomic"])))
    assert settle(lane,discovery_only)["reason"]=="untrusted_observation"
    receipt={"id":"a"*64,"receipt":{"result":"SUCCESS"},"blockNumber":8_000_000,
             "blockTimeStamp":1_800_000_001_500,"log":[{"address":_evm_address(TRON_USDT),
               "topics":[TRANSFER_TOPIC,"0"*24+_evm_address(PERSONAL),"0"*24+_evm_address(CORP)],
               "data":format(quote["amount_atomic"],"064x")}]}
    obs,=parse_solidity_receipt(receipt,expected_txid=receipt["id"],receiver=CORP)
    assert settle(lane,obs)=={"matched":True,"changed":True}
    assert settle(lane,obs)=={"matched":True,"changed":False}
    assert credits.balance("owner",A)==100 and credits.balance("other",B)==0
    assert settle(lane,transfer(quote["amount_atomic"],tx_hash="b"*64))["reason"]=="quote_already_settled"

def test_late_transfer_wrong_contract_chain_and_personal_fail_closed(pilot):
    lane,credits,store=pilot
    quote=lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-123")
    store.t=quote["expires_at"]+5
    obs=transfer(quote["amount_atomic"],block=quote["expires_at"]+1)
    assert settle(lane,obs)["reason"]=="outside_quote_window"
    assert settle(lane,obs,receiver=PERSONAL)["reason"]=="untrusted_observation"
    assert settle(lane,obs,contract=PERSONAL)["reason"]=="untrusted_observation"
    for change in [dict(recipient_address=PERSONAL),dict(network="ton"),dict(finality="confirmed")]:
        assert settle(lane,transfer(quote["amount_atomic"],**change))["reason"]=="untrusted_observation"
    assert credits.balance("owner",A)==0

def test_expired_fingerprint_never_reallocated_and_wrong_role_fails(pilot):
    lane,_,store=pilot
    old=lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-123")
    store.t=old["expires_at"]+1
    ctr=iter([1,2]);lane.suffix=lambda:next(ctr)
    new=lane.create_invoice("other",B,pack_code="credits_100",request_key="company-quote-124")
    assert old["amount_atomic"]!=new["amount_atomic"]
    with pytest.raises(CompanyCreditsError,match="access_denied"):
        lane.create_invoice("observer",A,pack_code="credits_100",request_key="company-quote-129")
    with pytest.raises(CompanyCreditsError,match="expired"):
        lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-123")

def test_corporate_receiver_config_fails_closed():
    assert company_receiver(PERSONAL,env={RECEIVER_ENV:CORP})==CORP
    assert company_receiver(CORP,env={RECEIVER_ENV:CORP}) is None
    assert company_receiver(PERSONAL,env={RECEIVER_ENV:CORP[:-1]+("2" if CORP[-1]=="1" else "1")}) is None
    assert company_receiver(PERSONAL,env={}) is None

def test_transfer_event_cannot_credit_second_quote_or_company(pilot):
    lane,credits,store=pilot
    first=lane.create_invoice("owner",A,pack_code="credits_100",request_key="company-quote-131")
    second=lane.create_invoice("other",B,pack_code="credits_100",request_key="company-quote-132")
    store.t+=2
    assert settle(lane,transfer(first["amount_atomic"]))["changed"]
    assert settle(lane,transfer(second["amount_atomic"]))["reason"]=="transfer_already_used"
    assert credits.balance("other",B)==0

def test_existing_adapter_builds_one_distinct_receiver_without_fetch(monkeypatch):
    import sys
    from dataclasses import dataclass
    from desktop.company_tron import company_watch_adapter
    @dataclass(frozen=True)
    class Config:
        deposit_address: str
        enabled: bool=False
        network: str="tron"
        canonical_asset_identifier: str=TRON_USDT
        @property
        def configured(self): return self.enabled
    config=Config(PERSONAL)
    built=[]
    def adapter(c):
        built.append(c)
        return c
    monkeypatch.setitem(sys.modules,"services.payments.chains.tron",SimpleNamespace(TronUSDTAdapter=adapter))
    assert company_watch_adapter(config,env={RECEIVER_ENV:PERSONAL}) is None
    assert built==[]
    assert company_watch_adapter(config,env={RECEIVER_ENV:CORP}).deposit_address==CORP
    assert len(built)==1 and config.deposit_address==PERSONAL and not config.enabled


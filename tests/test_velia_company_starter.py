from concurrent.futures import ThreadPoolExecutor

import pytest

from desktop.company import CompanyStore
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore


def test_starter_isolated_replay_seats_and_expiry(tmp_path):
    now=[1797700000]
    store=CompanyStore(MissionStore(session_key="offline-billing",sqlite_path=tmp_path/"company.sqlite3"),
                       "https://velyoncore.ai",clock=lambda:now[0])
    store.initialize()
    store.initialize_starter()
    owner,*members=(store.account(i) for i in range(1,7))
    first,other=[store.create(owner,"Owner",{"name":x})["company"]["id"] for x in ("First","Other")]
    def invite(member,role="member"):
        return store.edit(owner,"Owner",first,"invite.create",
            {"target":store.invite_code(member),"role":role})["invite"]["id"]
    start=now[0]
    end=start+30*86400
    order=dict(owner_account=owner,receipt_ref="invoice_test_01",expected_product="prod_company_test",
               provider_product="prod_company_test",paid_minor=1999,currency="USD",
               period_start=start,period_end=end,allowance=10)
    offer=store.view(owner,first)["starter"]
    assert offer["offer"]["price_cents"]==1999 and offer["offer"]["seats"]==5
    assert not offer["checkout_enabled"] and not offer["active"]
    ids=[invite(m,"viewer" if i==0 else "member") for i,m in enumerate(members)]
    for m,inv in zip(members[:3],ids[:3]):
        store.accept(m,"Member",inv)
    assert store.view(members[0],first)["starter"] is None
    assert "offer" not in store.view(members[1],first)["starter"]
    for changes in ({"paid_minor":1499},{"currency":"EUR"},{"provider_product":"prod_personal_test"},
                    {"allowance":0},{"period_start":now[0]+1}):
        with pytest.raises(MissionError):
            store.apply_verified_starter_period(first,**{**order,**changes})
    assert store.apply_verified_starter_period(first,**order) is True
    assert store.apply_verified_starter_period(first,**order) is False
    with pytest.raises(MissionError,match="company_billing_conflict"):
        store.apply_verified_starter_period(other,**order)
    with pytest.raises(MissionError,match="company_billing_conflict"):
        store.apply_verified_starter_period(first,**{**order,"receipt_ref":"invoice_same_period_02"})
    store.accept(members[3],"Fifth",ids[3])
    with pytest.raises(MissionError,match="company_starter_seats"):
        store.accept(members[4],"Sixth",ids[4])
    with pytest.raises(MissionError,match="company_forbidden"):
        store.charge_starter(members[0],first,usage_ref="usage_observer_01",credits=1)
    def consume(i):
        try:
            return store.charge_starter(members[1],first,usage_ref=f"usage_collision_{i}",credits=7)
        except MissionError as e:
            return e.code
    with ThreadPoolExecutor(max_workers=2) as e:
        result=list(e.map(consume,(1,2)))
    assert result.count(True)==1 and result.count("company_billing_insufficient")==1
    assert consume(result.index(True)+1) is False
    assert store.view(owner,first)["starter"]["available_credits"]==3
    assert store.view(owner,other)["starter"]["available_credits"] is None
    assert store.edit(owner,"Owner",first,"record.create",{"kind":"task","title":"Normal work"})["record"]
    assert store.view(owner,first)["starter"]["available_credits"]==3
    now[0]=end
    assert store.view(owner,first)["starter"]["retained_credits"]==3
    with pytest.raises(MissionError,match="company_billing_inactive"):
        store.charge_starter(members[1],first,usage_ref="usage_after_month",credits=1)
    assert store.apply_verified_starter_period(first,**{**order,"receipt_ref":"invoice_renew_02",
          "period_start":end,"period_end":end+31*86400}) is True
    assert store.view(owner,first)["starter"]["available_credits"]==13
    now[0]+=31*86400
    assert not store.view(owner,first)["starter"]["active"]
    assert store.view(owner,first)["records"][0]["title"]=="Normal work"


def test_company_treasury_aggregates_without_decrypting_projects(tmp_path):
    from desktop.company_treasury import summary
    db=MissionStore(session_key="synthetic-treasury",sqlite_path=tmp_path/"treasury.sqlite3")
    store=CompanyStore(db,"https://velyoncore.ai")
    store.initialize();store.initialize_starter()
    owner=store.account(7)
    cid=store.create(owner,"Owner",{"name":"private fixture"})["company"]["id"]
    now=int(store.clock())
    store.apply_verified_starter_period(cid,owner_account=owner,receipt_ref="fixture_invoice_123",
        expected_product="prod_company_test",provider_product="prod_company_test",paid_minor=1999,
        currency="USD",period_start=now-1,period_end=now+30*86400-1,allowance=10)
    store.charge_starter(owner,cid,usage_ref="fixture_usage_123",credits=3)
    result=summary(db)
    assert result=={"companies":1,"events":[("invoice",1,10,1),("usage",1,3,1)]}
    assert "private fixture" not in str(result) and cid not in str(result)

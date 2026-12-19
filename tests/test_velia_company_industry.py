import pytest
from desktop.company import CompanyStore, INDUSTRY, TEMPLATES, industry_config
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore


@pytest.mark.parametrize("template",sorted(TEMPLATES))
def test_industry_workflow_round_trip_and_completion_gate(tmp_path, template):
    assert set(INDUSTRY)==TEMPLATES
    store=CompanyStore(MissionStore(session_key="industry-fixture",sqlite_path=tmp_path/"company.sqlite3"),"https://velyoncore.ai")
    store.initialize()
    owner,worker,viewer,other=[store.account(i) for i in range(1,5)]
    cid=store.create(owner,"Owner",{"name":"Компания","template":template})["company"]["id"]
    cfg=industry_config(template)
    assert store.view(owner,cid)["industry"]==cfg
    for a,role in ((worker,"member"),(viewer,"viewer")):
        invite=store.edit(owner,"Owner",cid,"invite.create",{"target":store.invite_code(a),"role":role})["invite"]
        store.accept(a,role,invite["id"])
    member_id=next(x["id"] for x in store.view(owner,cid)["members"] if x["role"]=="member")
    assert len(cfg["checks"])==3 and len(cfg["fields"])==2 and 3<=len(cfg["stages"])<=4
    initial=dict(stage=0,fields=["Пункт","Уточнить"],checks=[False]*3,blocker="Ждём подтверждение")
    row=store.edit(owner,"Owner",cid,"record.create",{"title":cfg["title"],"kind":cfg["kind"],"assignee":member_id,
                "industry":initial})["record"]
    assert row["status"]=="todo" and row["industry"]==initial
    assert store.view(worker,cid)["records"][0]["industry"]==initial
    assert store.view(viewer,cid)["industry"] is None
    assert "industry" not in store.view(viewer,cid)["records"][0]
    def update(a, revision, value):
        return store.edit(a,"User",cid,"record.update",{"revision":revision,"industry":value},row["id"])["record"]
    final=len(cfg["stages"])-1
    for a,reason,v in ((owner,"company_industry_checklist",{**initial,"stage":final}),
                       (worker,"company_industry_checklist",{**initial,"stage":final,"checks":[True]*3}),
                       (owner,"company_industry_invalid",{**initial,"stage":True}),
                       (owner,"company_industry_invalid",{**initial,"fields":["x"]}),
                       (viewer,"company_forbidden",{**initial,"stage":1}),
                       (other,"company_not_found",{**initial,"stage":1})):
        with pytest.raises(MissionError) as exc:
            update(a,row["revision"],v)
        assert exc.value.code==reason
    second=update(worker,row["revision"],{**initial,"stage":final,"checks":[True]*3,"blocker":""})
    assert second["industry"]["stage"]==final and second["status"]=="todo"
    with pytest.raises(MissionError) as exc:
        update(worker,row["revision"],initial)
    assert exc.value.code=="company_conflict"
    bad_kind="task" if cfg["kind"]!="task" else "deal"
    with pytest.raises(MissionError):
        store.edit(owner,"Owner",cid,"record.create",{"title":"Wrong","kind":bad_kind,"industry":initial})
    normal=store.edit(owner,"Owner",cid,"record.update",{"revision":second["revision"],"title":"Новое название"},row["id"])["record"]
    assert normal["industry"]==second["industry"]

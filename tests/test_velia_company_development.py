import json

import pytest

from desktop.company import CompanyStore
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore


def test_development_release_is_scoped_and_needs_exact_evidence(tmp_path):
    store = CompanyStore(MissionStore(session_key="it-fixture", sqlite_path=tmp_path/"company.sqlite3"),
                         "https://velyoncore.ai")
    store.initialize()
    owner, worker, viewer, other = [store.account(x) for x in (1,2,3,4)]
    cid = store.create(owner,"Owner",{"name":"Software","template":"software"})["company"]["id"]
    for u,role in ((worker,"member"),(viewer,"viewer")):
        invite = store.edit(owner,"Owner",cid,"invite.create",
                            {"target":store.invite_code(u),"role":role})["invite"]
        store.accept(u,role,invite["id"])
    member_id = next(m["id"] for m in store.view(owner,cid)["members"] if m["role"]=="member")
    project, service, env = (f"{n:08x}-0000-0000-0000-000000000000" for n in (1,2,3))
    rail_token = "fixture-railway-only-"+"A"*30
    gh_token = "github_pat_"+"X"*30
    cfg = {"repo":"example/repo","railway":f"https://railway.com/project/{project}/service/{service}?environmentId={env}",
           "railway_token":rail_token,"github_token":gh_token}
    for u, expected in ((worker,403),(viewer,403),(other,404)):
        with pytest.raises(MissionError) as e:
            store.edit(u,"Denied",cid,"development.update",cfg)
        assert e.value.status==expected
        with pytest.raises(MissionError) as e:
            store.dev_brief(u,cid,fetch=lambda *a:pytest.fail("no network expected"))
        assert e.value.status==expected
    out=store.edit(owner,"Owner",cid,"development.update",cfg)
    assert gh_token not in json.dumps(out) and rail_token not in json.dumps(out)
    for u in (owner,worker,viewer):
        raw=json.dumps(store.view(u,cid))
        assert gh_token not in raw and rail_token not in raw
    with store.transaction() as cur:
        store.q(cur,"SELECT encrypted FROM velia_company_v1 WHERE id=?",cid)
        encrypted=cur.fetchone()[0]
        assert rail_token not in encrypted and gh_token not in encrypted
    with pytest.raises(MissionError):
        store.edit(owner,"Owner",cid,"development.update",{**cfg,"railway":"https://evil.example"})
    task=store.edit(owner,"Owner",cid,"record.create",{"kind":"task","title":"Fix issue","assignee":member_id,
        "dev":{"kind":"bug","stage":"review","blocker":"Need QA","pr":"https://github.com/example/repo/pull/1"}})["record"]
    assert "dev" not in store.view(viewer,cid)["records"][0]
    task=store.edit(worker,"Worker",cid,"record.update",{"revision":task["revision"],"dev":{**task["dev"],"stage":"qa"}},task["id"])["record"]
    assert task["dev"]["stage"]=="qa"
    sha="a"*40
    signals={"merged":True,"deploy_sha":sha,"status":"SUCCESS","scope":env}
    calls=[]
    def fetch(url, headers, payload=None):
        calls.append(url)
        if url=="https://api.github.com/repos/example/repo/pulls/1":
            assert headers["Authorization"] == "Bearer "+gh_token and payload is None
            return {"number":1,"merged":signals["merged"],"state":"closed" if signals["merged"] else "open","merge_commit_sha":sha}
        assert url=="https://backboard.railway.com/graphql/v2" and headers["Project-Access-Token"]==rail_token
        payload=json.loads(payload)
        assert "mutation" not in payload["query"]
        if "projectToken" in payload["query"]:
            return {"data":{"projectToken":{"projectId":project,"environmentId":signals["scope"]}}}
        assert payload["variables"]=={"service":service,"environment":env}
        return {"data":{"serviceInstance":{"latestDeployment":{"status":signals["status"],"meta":{"commitHash":signals["deploy_sha"]}}}}}
    def brief():
        return store.dev_brief(owner,cid,fetch=fetch)["release"]["records"][task["id"]]
    assert brief()=={"deployment":"released","pr":"merged"}
    assert len(calls)==3
    signals["status"]="FAILED"
    assert brief()["deployment"]=="failed"
    signals["deploy_sha"]="b"*40
    assert brief()["deployment"]=="unverified"
    signals.update(merged=False,deploy_sha=sha,status="SUCCESS")
    assert brief()=={"deployment":"unverified","pr":"open"}
    signals.update(merged=True,scope=project)
    calls.clear()
    assert brief()["deployment"]=="unverified" and len(calls)==2
    with pytest.raises(MissionError):
        store.dev_brief(owner,cid,"f"*32,fetch=lambda *a:pytest.fail("no network expected"))

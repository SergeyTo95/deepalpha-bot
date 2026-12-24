from agent_core.browser.cloud_flash import configuration,planning_payload

def test_browser_only_initial_safe_planning(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_TIER_ROUTING_ENABLED","1")
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY","fixture-luna")
    monkeypatch.setenv("VELIA_FLASH_QWEN_API_KEY","fixture-qwen")
    monkeypatch.setenv("VELIA_FLASH_QWEN_WORKSPACE_HOST","ws-example.eu-central-1.maas.aliyuncs.com")
    monkeypatch.setenv("VELIA_FLASH_QWEN_SCOPE","global")
    base={"messages":[{"role":"system","content":"You are VELIA."},{"role":"user","content":"Find the museum"}],"stream":True,"max_tokens":256}
    assert planning_payload(configuration(),base)["model"]=="qwen3.5-flash"
    assert planning_payload(configuration(True),base)["model"]=="gpt-6-luna"
    assert not planning_payload(configuration(True),{**base,"messages":base["messages"]+[{"role":"tool","content":"private account page"}]})
    assert not planning_payload(configuration(True),{**base,"messages":[{"role":"user","content":"password: secret-value"}]})
    assert not planning_payload(configuration(True),{**base,"messages":[{"role":"user","content":"contact test@example.org"}]})

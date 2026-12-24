import datetime
from dataclasses import replace
import pytest
import velia_free_models as fm
import velia_quantum_provider as qp
import velia_quantum_transport as transport

@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_TEXT_PROVIDER", "qwen")
    for key,value in {"VELIA_FREE_API_TIERS_ENABLED":"true","VELIA_FLASH_TIER_ROUTING_ENABLED":"1",
        "VELIA_FLASH_QWEN_API_KEY":"fixture-qwen","VELIA_FLASH_LUNA_API_KEY":"fixture-luna",
        "VELIA_FLASH_QWEN_WORKSPACE_HOST":"ws-example.eu-central-1.maas.aliyuncs.com",
        "VELIA_FLASH_QWEN_SCOPE":"global","VELIA_ZAI_API_KEY":"fixture-zai"}.items():
        monkeypatch.setenv(key,value)

@pytest.mark.parametrize("agent,paid,expected",[(False,False,"flash_qwen"),(False,True,"flash_qwen"),(True,False,"flash_qwen"),(True,True,"flash_luna")])
def test_route_matrix(configured,agent,paid,expected):
    config=fm.cloud_flash_configuration(agent=agent,paid=paid)
    assert config.provider==expected
    body=qp.payload(config,[{"role":"user","content":"hello"}],stream=True,max_tokens=500)
    assert body["model"]==config.model and body["stream_options"]["include_usage"]
    if expected=="flash_luna":
        assert body["max_completion_tokens"]==500 and not body["store"] and body["reasoning_effort"]=="none"
        assert "max_tokens" not in body
    else:
        assert body["max_tokens"]==500 and body["enable_thinking"] is False
        assert "max_completion_tokens" not in body
    assert fm.configuration("quantum").provider=="zai"
    assert fm.configuration("pro").provider=="zai"

def test_missing_keys_and_unsafe_hosts_fail_closed(configured,monkeypatch):
    monkeypatch.delenv("VELIA_FLASH_LUNA_API_KEY")
    assert fm.cloud_flash_configuration(agent=True,paid=True).provider=="flash_qwen"
    monkeypatch.setenv("VELIA_FLASH_QWEN_WORKSPACE_HOST","ws-example.eu-central-1.maas.aliyuncs.com.evil.invalid")
    assert fm.cloud_flash_configuration(agent=True,paid=True) is None
    assert fm.configuration("flash").provider=="zai"
    monkeypatch.setenv("VELIA_FLASH_TIER_ROUTING_ENABLED","0")
    assert fm.cloud_flash_configuration() is None

def test_non_authorized_route_and_fallback(configured):
    cloud=fm.cloud_flash_configuration(agent=True,paid=True)
    with pytest.raises(qp.QuantumError):
        fm.require_cloud_flash(replace(cloud,base_url="https://evil.invalid"))
    body=qp.payload(cloud,[{"role":"user","content":"hello"}],stream=True)
    error=qp.QuantumError("quantum_quota_exhausted",429)
    reserve=fm.configuration("flash")
    with pytest.raises(qp.QuantumError):transport._backup_body(cloud,reserve,body,error)
    error.cloud_flash_rejected=True
    assert transport._backup_body(cloud,reserve,body,error)["model"]==reserve.model
    with pytest.raises(qp.QuantumError):transport._backup_body(cloud,fm.cloud_flash_configuration(),body,error)

def test_subscription_expired_and_unknown_are_free():
    now=datetime.datetime.now(datetime.timezone.utc)
    assert fm.active_paid_account({"plan_code":"plus","subscription_until":(now+datetime.timedelta(days=1)).isoformat()})
    for account in ({},{"plan_code":"max","subscription_until":None},{"plan_code":"pro","subscription_until":now.isoformat()},
        {"plan_code":"free","subscription_until":(now+datetime.timedelta(days=1)).isoformat()}):
        assert not fm.active_paid_account(account)

def test_ordinary_persisted_flash_uses_qwen_stream(configured,monkeypatch):
    from services import velia_quantum_service as service
    from test_velia_quantum_chat import Client,Response
    client=Client(Response())
    monkeypatch.setattr(service.requests,"Session",lambda:client)
    value=service.generate("Привет",chat_mode="flash",ordinary_flash=True)
    assert value["ok"] and value["model"]=="velia-flash:qwen"
    assert client.calls[0][1]["json"]["model"]=="qwen3.5-flash"
    assert client.calls[0][0].endswith(".aliyuncs.com/compatible-mode/v1/chat/completions")
    assert client.calls[0][1]["allow_redirects"] is False
    client=Client(Response())
    monkeypatch.setattr(service.requests,"Session",lambda:client)
    value=service.generate("Привет",chat_mode="flash",ordinary_flash=False)
    assert value["ok"] and client.calls[0][1]["json"]["model"]=="glm-4.5-flash"

@pytest.mark.parametrize("agent,paid,expected",[(False,False,"flash_deepinfra"),(False,True,"flash_deepinfra"),(True,False,"flash_deepinfra"),(True,True,"flash_luna")])
def test_deepinfra_route_matrix(configured,monkeypatch,agent,paid,expected):
    monkeypatch.setenv("VELIA_FLASH_TEXT_PROVIDER","deepinfra")
    monkeypatch.setenv("VELIA_FLASH_DEEPINFRA_API_KEY","fixture-deepinfra")
    config=fm.cloud_flash_configuration(agent=agent,paid=paid)
    assert config.provider==expected
    body=qp.payload(config,[{"role":"user","content":"hello"}],stream=True,max_tokens=500)
    if expected=="flash_deepinfra":
        assert config.base_url=="https://api.deepinfra.com/v1/openai"
        assert body["model"]=="deepseek-ai/DeepSeek-V4.1-Flash-1214"
        assert body["reasoning_effort"]=="none" and body["max_tokens"]==500
        assert "enable_thinking" not in body
        assert body["stream_options"]=={"include_usage":True}
        assert fm.cloud_flash_cost(config,{"prompt_tokens":1500,"completion_tokens":250})==pytest.approx(.0002205)
        with pytest.raises(qp.QuantumError):
            fm.require_cloud_flash(replace(config,base_url="https://evil.invalid"))
        tools=[{"type":"function","function":{"name":"web_search","parameters":{"type":"object"}}}]
        assert qp.payload(config,[{"role":"user","content":"hello"}],stream=True,tools=tools)["parallel_tool_calls"] is False
        exc=qp.QuantumError("quantum_unavailable",503)
        exc.cloud_flash_rejected=True
        assert transport._backup_body(config,fm.configuration("flash"),body,exc)["model"]==fm.configuration("flash").model
    else:
        assert config.model=="gpt-6-luna"

def test_deepinfra_missing_key_does_not_use_qwen(configured,monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_TEXT_PROVIDER","deepinfra")
    monkeypatch.delenv("VELIA_FLASH_DEEPINFRA_API_KEY",raising=False)
    assert fm.cloud_flash_configuration() is None
    assert fm.cloud_flash_configuration(agent=True,paid=True).provider=="flash_luna"
    monkeypatch.delenv("VELIA_FLASH_LUNA_API_KEY")
    assert fm.cloud_flash_configuration(agent=True,paid=True) is None
    monkeypatch.setenv("VELIA_FLASH_DEEPINFRA_API_KEY","fixture-deepinfra")
    monkeypatch.setenv("VELIA_FLASH_TEXT_PROVIDER","invalid")
    assert fm.cloud_flash_configuration() is None

def test_persisted_deepinfra_stream(configured,monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_TEXT_PROVIDER","deepinfra")
    monkeypatch.setenv("VELIA_FLASH_DEEPINFRA_API_KEY","fixture-deepinfra")
    from services import velia_quantum_service as service
    from test_velia_quantum_chat import Client,Response
    client=Client(Response())
    monkeypatch.setattr(service.requests,"Session",lambda:client)
    value=service.generate("Привет",chat_mode="flash",ordinary_flash=True)
    assert value["ok"] and value["model"]=="velia-flash:deepseek"
    assert client.calls[0][0]=="https://api.deepinfra.com/v1/openai/chat/completions"
    sent=client.calls[0][1]
    assert sent["json"]["model"]=="deepseek-ai/DeepSeek-V4.1-Flash-1214"
    assert sent["json"]["reasoning_effort"]=="none" and sent["allow_redirects"] is False

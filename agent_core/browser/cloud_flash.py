"""Explicit per-run cloud planning route, never browse output or secrets."""
import os
import re
import json
from agent_core.browser.privacy_shield import PrivacyScope, PrivacyBlocked

def configuration(paid=False):
    if os.getenv("VELIA_FLASH_TIER_ROUTING_ENABLED", "").strip() != "1":
        return None
    def key(name):
        v=os.getenv(name, "").strip()
        return v if v and "${{" not in v and not any(c.isspace() for c in v) else ""
    if paid and (k:=key("VELIA_FLASH_LUNA_API_KEY")):
        return ("flash_luna","https://api.openai.com/v1/chat/completions","gpt-6-luna",k)
    provider=os.getenv("VELIA_FLASH_TEXT_PROVIDER","qwen").strip().lower()
    if provider=="deepinfra":
        k=key("VELIA_FLASH_DEEPINFRA_API_KEY")
        return ("flash_deepinfra","https://api.deepinfra.com/v1/openai/chat/completions","deepseek-ai/DeepSeek-V4.1-Flash-1214",k) if k else None
    if provider!="qwen":
        return None
    host=os.getenv("VELIA_FLASH_QWEN_WORKSPACE_HOST","").strip().lower()
    scope=os.getenv("VELIA_FLASH_QWEN_SCOPE","").strip().lower()
    k=key("VELIA_FLASH_QWEN_API_KEY")
    if k and scope in {"global","eu"} and re.fullmatch(r"[a-z0-9][a-z0-9-]{1,80}\.eu-central-1\.maas\.aliyuncs\.com",host):
        return ("flash_qwen","https://"+host+"/compatible-mode/v1/chat/completions","qwen3.5-flash",k)
    return None

def planning_payload(config,payload):
    # Never send a signed-in page, browser tool result or previous assistant/tool
    # history to the external planner. A potentially sensitive question stays local.
    messages=payload.get("messages",[])
    if not config or not messages or not payload.get("stream") or any(
        m.get("role") not in {"system","user"} or m.get("tool_calls")
        or not isinstance(m.get("content"),str) for m in messages):
        return None
    if sum(m.get("role")=="user" for m in messages)!=1:
        return None
    if len(json.dumps(messages,ensure_ascii=False))>24000:
        return None
    try:
        # Apply existing local privacy detection without enabling egress of masked
        # data: if it would alter any text, leave the whole step on the local model.
        if PrivacyScope().content(messages)!=messages:
            return None
    except PrivacyBlocked:
        return None
    route,_,model,_=config
    body={"model":model,"messages":messages,"stream":True,"stream_options":{"include_usage":True},
          "max_tokens":payload["max_tokens"]}
    for name in ("tools","tool_choice"):
        if name in payload:body[name]=payload[name]
    if body.get("tools"):body["parallel_tool_calls"]=False
    if route=="flash_luna":
        body["max_completion_tokens"]=body.pop("max_tokens")
        body.update(reasoning_effort="none",store=False)
    elif route=="flash_deepinfra":body["reasoning_effort"]="none"
    else:body["enable_thinking"]=False
    return body


def usage_receipt(route, usage):
    """Metadata-only, provider-reported counts. Missing usage is never zero cost."""
    from decimal import Decimal
    allowed={"flash_luna":("0.10","0.50"),"flash_deepinfra":("0.098","0.294")}
    if route not in allowed:
        return {"priced":False}
    if not isinstance(usage,dict):
        return {"priced":False}
    inp,out=usage.get("prompt_tokens"),usage.get("completion_tokens")
    if type(inp) is not int or type(out) is not int or min(inp,out)<0 or not 0<inp+out<=100_000_000:
        return {"priced":False}
    rates=allowed[route]
    cost=(inp*Decimal(rates[0])+out*Decimal(rates[1]))/Decimal(1_000_000)
    return {"priced":True,"input":inp,"output":out,"estimated_cost_usd":str(cost)}

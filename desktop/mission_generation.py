"""Text-only mission calls through the gateway's pinned selected-model routes.

The caller owns account authorization and the background admission slot. No
conversation sender, agent router, tools or provider fallback runs in this path.
"""
from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
import asyncio
import logging
import os
import time
import velia_free_models as free_models
import velia_quantum_provider as quantum
from velia_quantum_transport import completion_async
from velia_desktop_routes import (FLASH_ID, QUANTUM_ID, flash_enabled,
    flash_endpoint, validate_payload, check_flash_context)
from desktop.mission_schema import MissionError, require

MODEL_TIMEOUT_SECONDS=330
MODEL_READ_TIMEOUT_SECONDS=120
LOG=logging.getLogger(__name__)
SAFE_ERROR_CODES=quantum.ERRORS | frozenset({'mission_model_unavailable','mission_model_incomplete','mission_result_too_large','mission_cloud_route_unavailable','mission_cloud_privacy_blocked','flash_unavailable','credit_meter_unavailable','credit_meter_unpriced_provider','daily_budget_exhausted','insufficient_credits','plan_upgrade_required','operation_conflict'})


async def read_text(response, *, on_usage=None):
    require('text/event-stream' in response.headers.get('Content-Type',''), 'mission_model_unavailable',502)
    decoder=quantum.StreamDecoder();parts=[];size=0
    async for chunk in response.content.iter_chunked(8192):
        for event in decoder.feed(chunk):
            delta=event['choices'][0]['delta']
            require(not delta.get('tool_calls'),'mission_model_unavailable',502)
            text=delta.get('content','');size+=len(text)
            require(size<=8000,'mission_result_too_large',502);parts.append(text)
        # [DONE] is the provider's completion boundary. Some SSE servers keep
        # the HTTP connection open after it; waiting for EOF loses a valid answer.
        if decoder.done:break
    # Receipt can arrive even when the provider stops at its output cap.
    if on_usage is not None:on_usage(decoder.usage)
    decoder.finish()
    require(decoder.finish_reason=='stop','mission_model_incomplete',502)
    result=''.join(parts).strip()
    require(bool(result),'mission_model_unavailable',502)
    return result


async def generate_text(model,messages,*,max_tokens=4096,agent=False,paid=False,meter_owner=None,strict_cloud=False,usage_callback=None,route_callback=None,required_provider=None):
    started=time.monotonic()
    try:return await _generate_text(model,messages,max_tokens=max_tokens,agent=agent,paid=paid,meter_owner=meter_owner,strict_cloud=strict_cloud,usage_callback=usage_callback,route_callback=route_callback,required_provider=required_provider)
    except asyncio.TimeoutError:
        LOG.warning('VELIA_MISSION_MODEL_TIMEOUT model=%s elapsed_ms=%d',model,int((time.monotonic()-started)*1000))
        raise MissionError('mission_model_timeout',504) from None
    except Exception as exc:
        # Types and durations only; do not record provider bodies, prompts or keys.
        code=getattr(exc,'code','unknown')
        if not isinstance(code,str) or code not in SAFE_ERROR_CODES:code='unknown'
        LOG.warning('VELIA_MISSION_MODEL_FAILURE model=%s error_type=%s code=%s elapsed_ms=%d',model,type(exc).__name__,code,int((time.monotonic()-started)*1000))
        raise


async def _generate_text(model,messages,*,max_tokens,agent=False,paid=False,meter_owner=None,strict_cloud=False,usage_callback=None,route_callback=None,required_provider=None):
    if model==FLASH_ID:require(flash_enabled(),'flash_unavailable',503)
    # Use exactly the same payload builder, model IDs, credentials and limits as
    # ordinary gateway chat. In particular, free-tier misconfiguration fails closed.
    payload=validate_payload({'model':model,'messages':messages,'stream':True,'max_tokens':max_tokens})
    config=(free_models.configuration(model.removeprefix('velia-')) if free_models.enabled()
        else quantum.configuration() if model==QUANTUM_ID else None)
    reserve_config=config
    cloud=free_models.cloud_flash_configuration(agent=True,paid=paid) if agent and model==FLASH_ID else None
    if cloud and not free_models.cloud_text_allowed(payload["messages"]):
        if strict_cloud:raise MissionError("mission_cloud_privacy_blocked",403)
        cloud=None
    if strict_cloud:
        require(cloud is not None and cloud.provider in {"flash_deepinfra","flash_luna"} and (required_provider is None or cloud.provider==required_provider),"mission_cloud_route_unavailable" if required_provider is not None else "mission_model_unavailable",503)
        if route_callback is not None:route_callback(cloud.provider)
    if cloud:
        config=cloud
        payload=quantum.payload(config,payload["messages"],stream=True,max_tokens=max_tokens)
    if model==QUANTUM_ID or free_models.enabled():require(config is not None,'mission_model_unavailable',503)
    async with ClientSession(timeout=ClientTimeout(total=MODEL_TIMEOUT_SECONDS,connect=20,sock_read=MODEL_READ_TIMEOUT_SECONDS),cookie_jar=DummyCookieJar(),trust_env=False) as client:
        if config:
            # Existing spend guard and overload handling; no alternate model/key.
            selected=config
            def route(actual):
                nonlocal selected
                selected=actual
            def usage(raw):
                if not isinstance(raw,dict):return
                inp,out=raw.get("prompt_tokens"),raw.get("completion_tokens")
                if selected.provider in free_models.CLOUD_FLASH_PROVIDERS and type(inp) is int and type(out) is int and inp>=0 and out>=0 and inp+out>0:
                    LOG.info("VELIA_MISSION_COST route=%s input=%d output=%d cost=%.9f",
                        selected.provider,inp,out,free_models.cloud_flash_cost(selected,raw))
                else:
                    LOG.info("VELIA_MISSION_COST unpriced=true")
            from desktop import agent_credit_client as billing
            admission=None; observed=None; success=False
            try:
                if billing.enabled() and cloud:
                    if meter_owner is None:
                        raise billing.MeterError("credit_meter_unavailable")
                    admission=billing.Admission(meter_owner,"gateway")
                    await admission.reserve(config.provider,payload)
                def receive(raw):
                    nonlocal observed
                    usage(raw);observed=raw if selected.provider==config.provider else None
                    if usage_callback is not None and isinstance(raw,dict) and type(raw.get("prompt_tokens")) is int and type(raw.get("completion_tokens")) is int:usage_callback(selected.provider,raw,free_models.cloud_flash_cost(selected,raw))
                async with completion_async(client,config,payload,retry_overload=not cloud,backup=reserve_config if cloud and not strict_cloud else None,on_route=route) as response:
                    answer=await read_text(response,on_usage=receive)
                if admission:await admission.observe(observed)
                success=True
                return answer
            except billing.MeterError as exc:
                raise MissionError(exc.code,exc.status) from None
            finally:
                if admission:await admission.finish(success)
        is_flash=model==FLASH_ID
        key=os.getenv('VELIA_DESKTOP_FLASH_API_KEY' if is_flash else 'KIMI_API_KEY','').strip()
        require(bool(key),'mission_model_unavailable',503)
        endpoint=flash_endpoint() if is_flash else os.getenv('KIMI_BASE_URL','https://api.moonshot.ai/v1').rstrip('/')
        headers={'Authorization':'Bearer '+key}
        if is_flash:await check_flash_context(client,endpoint,headers,payload)
        async with client.post(endpoint+('/v1/chat/completions' if is_flash else '/chat/completions'),
                json=payload,headers=headers,allow_redirects=False) as response:
            require(response.status==200,'mission_model_unavailable',502)
            return await read_text(response)

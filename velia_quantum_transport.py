"""Bounded Z.ai overload handling shared by sync and async Quantum chat.

Only an explicit HTTP 429/1305 before the first completion starts is retried.
No network, stream, quota or authentication failure is replayed. Cooldowns are
process-local, scoped to endpoint/model/key, and never contain user messages.
An explicitly configured Groq reserve can handle pre-response Z.ai capacity
failures; no stream or tool continuation can trigger a provider switch.
"""
import asyncio
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager, contextmanager
import hashlib
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import os
import random
import threading
import time

from velia_quantum_provider import (QuantumError, provider_error_details,
    read_provider_error, response_error, verify_zero_spend, verify_zero_spend_async, payload)

LOG = logging.getLogger(__name__)
HEADERS = {"Accept": "text/event-stream", "Accept-Encoding": "identity",
    "User-Agent": "VELIA-Quantum/1.0"}
_LOCK = threading.Lock()
_CIRCUITS = {}
COOLDOWN_SECONDS = 30


def _identity(config):
    return (os.getpid(), config.provider, config.base_url, config.model,
        hashlib.sha256(config.api_key.encode()).digest())


def check_overload(config):
    if config.provider != "zai":
        return
    with _LOCK:
        state = _CIRCUITS.get(_identity(config))
        if state and state[1] > time.monotonic():
            LOG.info("VELIA_QUANTUM_OVERLOAD_COOLDOWN active=true")
            error = QuantumError("quantum_overloaded", 503)
            error.before_response = True
            error.voice_retryable = True
            raise error


def _rejected(config, status, code):
    if config.provider != "zai" or status != 429 or code != "1305":
        return False
    with _LOCK:
        key = _identity(config)
        count, until = _CIRCUITS.get(key, (0, 0))
        now = time.monotonic()
        if until and until <= now:
            count = 0
        count += 1
        # Two actual overload responses open the circuit for this worker/key.
        until = max(until, now + COOLDOWN_SECONDS) if count >= 2 else 0
        if key not in _CIRCUITS and len(_CIRCUITS) >= 256:
            _CIRCUITS.pop(next(iter(_CIRCUITS)))
        _CIRCUITS[key] = (count, until)
        return not until


def _healthy(config):
    with _LOCK:
        _CIRCUITS.pop(_identity(config), None)


def _delay(response_headers):
    delay = random.uniform(1, 2)
    retry_after = response_headers.get("Retry-After")
    if retry_after is not None:
        try:
            seconds = float(retry_after)
        except (ValueError, TypeError):
            return None  # Date-form/unknown advice: do not retry early.
        if not 0 <= seconds <= 2:
            return None
        delay = max(delay, seconds)
    return delay


def sync_error_details(response):
    raw = bytearray()
    deadline = time.monotonic() + 3
    try:
        for chunk in response.iter_content(1):
            raw.extend(chunk)
            if len(raw) > 8192:
                return "oversized_error", "none"
            if time.monotonic() >= deadline:
                return "unreadable_error", "none"
        return provider_error_details(raw)
    except (OSError, ValueError, TypeError):
        return "unreadable_error", "none"


@contextmanager
def _completion(client, config, body, *, timeout, retry_overload=False):
    for attempt in range(2):
        check_overload(config)
        verify_zero_spend(client, config)
        with client.post(config.base_url + "/chat/completions", json=body,
                headers={**HEADERS, "Authorization": "Bearer " + config.api_key},
                timeout=timeout, stream=True, allow_redirects=False) as response:
            if response.status_code == 200:
                _healthy(config)
                yield response
                return
            code, reason = sync_error_details(response)
            LOG.warning("VELIA_QUANTUM_HTTP_REJECTED phase=answer status=%d provider_code=%s quota_reason=%s",
                response.status_code, code, reason)
            can_retry = _rejected(config, response.status_code, code)
            delay = _delay(response.headers) if retry_overload and attempt == 0 and can_retry else None
            if delay is None:
                error = response_error(response.status_code, provider_code=code, quota_reason=reason)
                error.before_response = response.status_code == 429 and code in {"1302", "1305"}
                error.cloud_flash_rejected = response.status_code in {401, 402, 403, 404, 429}
                error.voice_retryable = response.status_code in {402,429,502,503,529} and code not in {"1301","1000","1001","1003","1005","1220"}
                error.voice_retry_after = _voice_delay(response.headers)
                raise error
        LOG.info("VELIA_QUANTUM_OVERLOAD_RETRY attempt=2")
        time.sleep(delay)  # Response closed before waiting; one retry maximum.


@asynccontextmanager
async def _completion_async(client, config, body, *, retry_overload=False):
    for attempt in range(2):
        check_overload(config)
        await verify_zero_spend_async(client, config)
        async with client.post(config.base_url + "/chat/completions", json=body,
                headers={**HEADERS, "Authorization": "Bearer " + config.api_key},
                allow_redirects=False) as response:
            if response.status == 200:
                _healthy(config)
                yield response
                return
            code, reason = await read_provider_error(response)
            LOG.warning("VELIA_QUANTUM_HTTP_REJECTED phase=tool_turn status=%d provider_code=%s quota_reason=%s",
                response.status, code, reason)
            can_retry = _rejected(config, response.status, code)
            delay = _delay(response.headers) if retry_overload and attempt == 0 and can_retry else None
            if delay is None:
                error = response_error(response.status, provider_code=code, quota_reason=reason)
                error.before_response = response.status == 429 and code in {"1302", "1305"}
                error.cloud_flash_rejected = response.status in {401, 402, 403, 404, 429}
                error.voice_retryable = response.status in {402,429,502,503,529} and code not in {"1301","1000","1001","1003","1005","1220"}
                error.voice_retry_after = _voice_delay(response.headers)
                raise error
        LOG.info("VELIA_QUANTUM_OVERLOAD_RETRY attempt=2")
        await asyncio.sleep(delay)


def _backup_body(config, backup, body, exc):
    if config.provider in {"flash_qwen", "flash_luna", "flash_deepinfra"} and getattr(exc, "cloud_flash_rejected", False):
        from velia_free_models import configuration, require_cloud_flash
        require_cloud_flash(config)
        if backup is None or backup != configuration("flash"):
            raise exc
        LOG.info("VELIA_FLASH_RESERVE from=%s reason=%s", config.provider, exc.code)
        converted=payload(backup, body["messages"], stream=True,
            max_tokens=body.get("max_completion_tokens", body.get("max_tokens")),
            tools=body.get("tools"), tool_choice=body.get("tool_choice"))
        if converted.get("tools") and backup.provider == "zai":
            converted["tool_stream"] = True
        return converted
    # Free Flash reserve: same official endpoint and credential, only the two
    # explicitly pinned zero-priced Z.ai models. Never switch after streaming.
    from velia_free_models import enabled
    from velia_quantum_provider import ZAI_URL, ZAI_FREE_MODEL
    if (enabled() and config.provider == "zai" and config.base_url == ZAI_URL
            and config.model == "glm-4.5-flash" and backup is not None
            and backup.provider == "zai" and backup.base_url == ZAI_URL
            and backup.model == ZAI_FREE_MODEL and backup.api_key == config.api_key
            and not backup.thinking_enabled and getattr(exc, "before_response", False)
            and exc.code in {"quantum_overloaded", "quantum_rate_limited"}):
        LOG.info("VELIA_FLASH_FREE_RESERVE reason=%s", exc.code)
        converted = payload(backup, body["messages"], stream=True,
            max_tokens=body.get("max_tokens"), tools=body.get("tools"), tool_choice=body.get("tool_choice"))
        if converted.get("tools"):
            converted["tool_stream"] = True
        return converted
    if (config.provider != "zai" or backup is None or backup.provider != "groq"
            or not getattr(exc, "before_response", False)
            or exc.code not in {"quantum_overloaded", "quantum_rate_limited"}):
        raise exc
    LOG.info("VELIA_QUANTUM_BACKUP from=zai to=groq reason=%s", exc.code)
    return payload(backup, body["messages"], stream=True,
        max_tokens=body.get("max_tokens"), tools=body.get("tools"), tool_choice=body.get("tool_choice"))


@contextmanager
def completion(client, config, body, *, timeout, retry_overload=False, backup=None, on_route=None, reserves=()):
    # Catch only entry failures: exceptions while consuming a successful stream
    # propagate to the caller and can never restart a turn on another provider.
    if reserves:
        with _voice_completion(client, config, body, timeout=timeout, reserves=reserves, on_route=on_route) as response:
            yield response
        return
    with ExitStack() as stack:
        try:
            response = stack.enter_context(_completion(client, config, body,
                timeout=timeout, retry_overload=retry_overload))
        except QuantumError as exc:
            converted = _backup_body(config, backup, body, exc)
            if on_route:
                on_route(backup)
            response = stack.enter_context(_completion(client, backup, converted, timeout=timeout))
        yield response


@asynccontextmanager
async def completion_async(client, config, body, *, retry_overload=False, backup=None, on_route=None, reserves=()):
    if reserves:
        async with _voice_completion_async(client, config, body, reserves=reserves, on_route=on_route) as response:
            yield response
        return
    async with AsyncExitStack() as stack:
        try:
            response = await stack.enter_async_context(_completion_async(client, config, body,
                retry_overload=retry_overload))
        except QuantumError as exc:
            converted = _backup_body(config, backup, body, exc)
            if on_route:
                on_route(backup)
            response = await stack.enter_async_context(_completion_async(client, backup, converted))
        yield response


_VOICE_CIRCUITS = {}


def _voice_ready(config):
    with _LOCK:
        return _VOICE_CIRCUITS.get(_identity(config),0)<=time.monotonic()


def _voice_delay(headers):
    value=headers.get('Retry-After')
    if value is None:return 30
    try:
        seconds=float(value)
    except (ValueError,TypeError):
        try:
            seconds=(parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()
        except (ValueError,TypeError,OverflowError):
            return 30
    return max(30,seconds) if math.isfinite(seconds) else 30


def _voice_failed(config, delay=30):
    with _LOCK:
        if len(_VOICE_CIRCUITS)>=256:_VOICE_CIRCUITS.pop(next(iter(_VOICE_CIRCUITS)))
        _VOICE_CIRCUITS[_identity(config)]=time.monotonic()+delay


def _voice_candidates(config, reserves, body):
    from velia_free_models import require_voice_reserve
    if config.provider!='zai' or len(reserves)>5 or any(m.get('role')=='tool' or m.get('tool_calls') for m in body['messages']):
        raise QuantumError('quantum_free_guard_required',503)
    for candidate in reserves:require_voice_reserve(candidate)
    preferred=[route for route in reserves if route.provider=='voice_groq_qwen']
    return [*preferred,config,*[route for route in reserves if route.provider!='voice_groq_qwen']]


def _voice_body(config, primary, body):
    return body if config==primary else payload(config,body['messages'],stream=True,max_tokens=body.get('max_tokens'),
        tools=body.get('tools'),tool_choice=body.get('tool_choice'))


@contextmanager
def _voice_completion(client, config, body, *, timeout, reserves, on_route):
    last=QuantumError('quantum_overloaded',503)
    with ExitStack() as stack:
        for candidate in _voice_candidates(config,reserves,body):
            if not _voice_ready(candidate):continue
            try:
                response=stack.enter_context(_completion(client,candidate,_voice_body(candidate,config,body),timeout=timeout))
            except QuantumError as exc:
                if not getattr(exc,'voice_retryable',False):raise
                last=exc;_voice_failed(candidate,getattr(exc,'voice_retry_after',30))
                continue
            if candidate!=config:
                LOG.info("VELIA_VOICE_RESERVE provider=%s",candidate.provider)
                if on_route:on_route(candidate)
            # Yield outside the except block: a failed stream is never replayed.
            yield response
            return
    raise last


@asynccontextmanager
async def _voice_completion_async(client, config, body, *, reserves, on_route):
    last=QuantumError('quantum_overloaded',503)
    async with AsyncExitStack() as stack:
        for candidate in _voice_candidates(config,reserves,body):
            if not _voice_ready(candidate):continue
            try:
                response=await stack.enter_async_context(_completion_async(client,candidate,_voice_body(candidate,config,body)))
            except QuantumError as exc:
                if not getattr(exc,'voice_retryable',False):raise
                last=exc;_voice_failed(candidate,getattr(exc,'voice_retry_after',30))
                continue
            if candidate!=config:
                LOG.info("VELIA_VOICE_RESERVE provider=%s",candidate.provider)
                if on_route:on_route(candidate)
            yield response
            return
    raise last

"""Bounded, opt-in transcription using the existing free Groq account only."""
import asyncio
import json
import logging
import math
import os
import re
import time
from collections import deque
from aiohttp import ClientSession, ClientTimeout, ClientError, FormData, web
from velia_desktop_routes import AuthenticationUnavailable

LOG = logging.getLogger(__name__)
MAX_AUDIO = 1024 * 1024
TYPES = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg"}
WEB_VOICE_PROMPTS = {
    "ru": "Русская речь. Название помощника — Велия. Передавай произнесённые слова на русском языке, без перевода.",
    "en": "Names: Velia, Velyon Core, Agentix, Railway, Creem, GitHub.",
    "tr": "İsimler: Velia, Velyon Core, Agentix, Railway, Creem, GitHub.",
}

class TranscriptionLimited(RuntimeError):
    pass

def enabled():
    return bool(os.getenv("GROQ_API_KEY")) and os.getenv("VELIA_VOICE_GROQ_FREE_ACCOUNT", "").lower() in {"true", "1"}

def audio_type(data, mime):
    mime = mime.split(";", 1)[0].lower()
    if mime == "audio/webm" and data.startswith(b"\x1aE\xdf\xa3"):
        return mime
    if mime == "audio/mp4" and len(data) >= 12 and data[4:8] == b"ftyp":
        return mime
    if mime == "audio/ogg" and data.startswith(b"OggS"):
        return mime
    raise ValueError("invalid_audio")

def all_segments_non_speech(segments):
    """Do not suppress uncertain results or discard individual words."""
    if not isinstance(segments, list) or not 1 <= len(segments) <= 128:
        return False
    for row in segments:
        if not isinstance(row, dict):
            return False
        probability, logp = row.get("no_speech_prob"), row.get("avg_logprob")
        if (type(probability) not in (int, float) or not 0.8 <= probability <= 1
                or type(logp) not in (int, float) or not math.isfinite(logp) or logp >= -1.3):
            return False
    return True


def timed_segments(rows, duration_limit=75, *, preserve_uncertain=False, max_segments=200):
    if not isinstance(rows, list):
        return []
    result = []
    for row in rows[:max_segments]:
        if not isinstance(row, dict):
            continue
        start, end, text = row.get("start"), row.get("end"), row.get("text")
        if (type(start) in (int,float) and type(end) in (int,float)
                and 0 <= start < end <= duration_limit+1 and isinstance(text,str)
                and text.strip() and len(text) <= 2000):
            uncertain = all_segments_non_speech([row])
            if uncertain and not preserve_uncertain:
                continue
            item = {"start": start, "end": end, "text": text.strip()}
            if uncertain:
                item["needs_review"] = True
            result.append(item)
    return result


async def transcribe(data, mime, language, *, timeout=15, max_text=12000, prompt="", filter_noise=False, timestamps=False, timestamp_duration=None):
    form = FormData()
    extension={**TYPES,'audio/mpeg':'mp3','audio/wav':'wav','audio/flac':'flac'}[mime]
    form.add_field("file", data, filename="utterance." + extension, content_type=mime)
    form.add_field("model", "whisper-large-v3-turbo")
    form.add_field("response_format", "verbose_json" if filter_noise or timestamps else "json")
    form.add_field("temperature", "0")
    if language:form.add_field("language", language)
    if prompt:
        form.add_field("prompt", prompt)
    async with ClientSession(timeout=ClientTimeout(total=timeout, connect=4)) as client:
        async with client.post("https://api.groq.com/openai/v1/audio/transcriptions", data=form,
                headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]}, allow_redirects=False) as response:
            if response.status == 429:
                raise TranscriptionLimited()
            if response.status != 200:
                raise RuntimeError("stt_unavailable")
            raw = bytearray()
            async for part in response.content.iter_chunked(8192):
                raw.extend(part)
                if len(raw) > max(2*1024*1024 if timestamp_duration is not None else 262144 if filter_noise or timestamps else 65536,max_text*6+1024):
                    raise RuntimeError("stt_invalid_response")
            try:
                result = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                raise RuntimeError("stt_invalid_response") from None
            text = result.get("text") if isinstance(result, dict) else None
            if not isinstance(text, str) or len(text) > max_text:
                raise RuntimeError("stt_invalid_response")
            if timestamps:
                # Meeting review must never remove words solely on the basis of ASR scores.
                segments = (timed_segments(result.get("segments"), timestamp_duration, preserve_uncertain=True, max_segments=1000)
                            if timestamp_duration is not None else timed_segments(result.get("segments")))
                return {"text": text.strip(), "segments": segments}
            return "" if filter_noise and all_segments_non_speech(result.get("segments")) else text.strip()

def setup_transcription(app, *, session_for, same_origin, json_response):
    histories = {}
    slots = asyncio.Semaphore(2)
    async def recognize(request):
        if not same_origin(request):
            return json_response({"error": "invalid_origin"}, 403)
        try:
            session = await session_for(request)
            if not session:
                return json_response({"error": "unauthorized"}, 401)
            if not enabled():
                return json_response({"error": "stt_not_configured"}, 503)
            language = request.query.get("language", "")
            if not re.fullmatch(r"[a-z]{2}", language) or request.content_type not in TYPES:
                return json_response({"error": "invalid_audio"}, 400)
            now = time.monotonic()
            for owner in list(histories):
                if histories[owner][-1] <= now - 60:
                    del histories[owner]
            history = histories.setdefault(session.user_id, deque())
            while history and history[0] <= now - 60:
                history.popleft()
            if slots.locked() or len(history) >= 8:
                return json_response({"error": "stt_rate_limit"}, 429)
            history.append(now)
            async with slots, asyncio.timeout(20):
                # Streaming reads enforce our route-specific limit without
                # increasing the gateway's small authentication JSON limit.
                data = bytearray()
                async for part in request.content.iter_chunked(65536):
                    data.extend(part)
                    if len(data) > MAX_AUDIO:
                        return json_response({"error": "request_too_large"}, 413)
                mime = audio_type(data, request.content_type)
                text = await transcribe(bytes(data), mime, language, prompt=WEB_VOICE_PROMPTS.get(language, ""),
                                        filter_noise=True)
            LOG.info("VELIA_VOICE_STT provider=groq language=%s audio_bytes=%d text_chars=%d total_ms=%d", language, len(data), len(text), round((time.monotonic()-now)*1000))
            return json_response({"text": text})
        except AuthenticationUnavailable:
            return json_response({"error": "authentication_unavailable"}, 503)
        except (ValueError, UnicodeDecodeError):
            return json_response({"error": "invalid_audio"}, 400)
        except TranscriptionLimited:
            return json_response({"error": "stt_rate_limit"}, 429)
        except (ClientError, TimeoutError, RuntimeError):
            return json_response({"error": "stt_unavailable"}, 503)
    app.router.add_post("/web-api/v1/voice/transcribe", recognize)

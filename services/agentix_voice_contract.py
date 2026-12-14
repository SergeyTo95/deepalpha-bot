"""Shared, bounded voice-pilot wire contract. No network or storage."""
import base64
import binascii
import hashlib
import io
import re
import wave

MAX_INPUT=1024*1024
MAX_OUTPUT=4*1024*1024
MAX_BODY=4*((MAX_INPUT+2)//3)+4096
MAX_RESPONSE=4*((MAX_OUTPUT+2)//3)+4096
LANGUAGES=frozenset("en_us en_gb fr_fr de es it pt_br ja cmn ko ar bn bg cs da nl fi ka el gu he hi hu id kn ms ml mr no or pl pa ro ru sk sv tl ta te th tr uk ur vi".split())


class VoiceError(ValueError):
    def __init__(self,code,status=400):
        super().__init__(code)
        self.code,self.status=code,status


def decode(value,maximum):
    if not isinstance(value,str) or not value or len(value)>4*((maximum+2)//3):
        raise VoiceError("invalid_audio_size",413)
    try:
        raw=base64.b64decode(value,validate=True)
    except (ValueError,binascii.Error):
        raise VoiceError("invalid_audio") from None
    if not raw or len(raw)>maximum:
        raise VoiceError("invalid_audio_size",413)
    return raw


def pcm_wav(raw,*,maximum=MAX_INPUT,seconds=15,mono=True):
    """Validate and re-encode PCM, stripping metadata and trailing bytes."""
    if not isinstance(raw,bytes) or len(raw)>maximum or len(raw)<44:
        raise VoiceError("invalid_audio",415)
    try:
        with wave.open(io.BytesIO(raw),"rb") as source:
            rate=source.getframerate()
            channels=source.getnchannels()
            frames=source.getnframes()
            if (source.getcomptype()!="NONE" or source.getsampwidth()!=2
                    or channels not in ((1,) if mono else (1,2))
                    or not 8000<=rate<=48000 or not 1<=frames<=seconds*rate):
                raise VoiceError("unsupported_audio_format",415)
            pcm=source.readframes(frames)
            if len(pcm)!=frames*channels*2:
                raise VoiceError("truncated_audio",415)
        buf=io.BytesIO()
        with wave.open(buf,"wb") as dest:
            dest.setnchannels(channels)
            dest.setsampwidth(2)
            dest.setframerate(rate)
            dest.writeframes(pcm)
        output=buf.getvalue()
        if len(output)>maximum:
            raise VoiceError("invalid_audio_size",413)
        return output,(frames*1000+rate-1)//rate
    except VoiceError:
        raise
    except (wave.Error,EOFError,ValueError,OverflowError):
        raise VoiceError("invalid_audio",415) from None


def normalize(kind,data):
    if not isinstance(data,dict):
        raise VoiceError("invalid_request")
    if kind=="transcribe":
        if set(data)-{"audio_base64","language"}:
            raise VoiceError("unsupported_parameter")
        language=data.get("language","")
        if not isinstance(language,str) or (language and not re.fullmatch("[a-z]{2}",language)):
            raise VoiceError("invalid_language")
        raw,duration=pcm_wav(decode(data.get("audio_base64"),MAX_INPUT))
        return {"audio_base64":base64.b64encode(raw).decode("ascii"),"language":language}, {
            "digest":hashlib.sha256(raw).hexdigest(),"duration_ms":duration,"language":language}
    if kind=="speech":
        if set(data)-{"input","voice","language"} or data.get("voice")!="velia-velvet":
            raise VoiceError("unsupported_voice")
        value=data.get("input")
        language=data.get("language","")
        if not isinstance(value,str) or not 1<=len(value.strip())<=240:
            raise VoiceError("invalid_text")
        if not isinstance(language,str) or (language and language not in LANGUAGES):
            raise VoiceError("invalid_language")
        value=value.strip()
        try:
            encoded=value.encode("utf-8")
        except UnicodeError:
            raise VoiceError("invalid_text") from None
        if len(encoded)>960 or any(ord(c)<32 and c not in "\n\t" for c in value):
            raise VoiceError("invalid_text")
        return {"input":value,"voice":"velia-velvet","language":language}, {
            "digest":hashlib.sha256(encoded).hexdigest(),"characters":len(value),"language":language}
    raise VoiceError("unsupported_operation",404)


def validate_result(kind,value):
    if not isinstance(value,dict):
        raise VoiceError("invalid_voice_response",502)
    if kind=="transcribe":
        text=value.get("text")
        if not isinstance(text,str) or not text.strip() or len(text)>12000:
            raise VoiceError("invalid_voice_response",502)
        return {"text":text.strip()},{"characters":len(text.strip())}
    if kind!="speech" or value.get("voice")!="velia-velvet" or value.get("format")!="wav":
        raise VoiceError("invalid_voice_response",502)
    raw,duration=pcm_wav(decode(value.get("audio_base64"),MAX_OUTPUT),
        maximum=MAX_OUTPUT,seconds=40,mono=False)
    return {"voice":"velia-velvet","format":"wav",
        "audio_base64":base64.b64encode(raw).decode("ascii"),"duration_ms":duration},{"duration_ms":duration}

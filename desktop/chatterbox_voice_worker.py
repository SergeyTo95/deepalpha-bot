"""Private experimental Chatterbox V3 CPU worker. No changes to live MOSS."""
import base64
import hashlib
import io
import json
import os
import socket
import tempfile
import threading
import time
import wave
import re
import unicodedata
import gc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np
import torch
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

MAX_WAV=4*1024*1024
LOCK=threading.Lock()
MODEL=None
ACCENTOR=None
PUBLIC_REF_SHA='b6133f3616fcc685892f96101880302dc07e23d0e5464cf5aa83a2f0c7d6cf5b'
PUBLIC_CONDS=None
Q4=None
LANGUAGES={}
THREADS=int(os.environ.get("VOICE_CPU_THREADS","4"))

def validate_reference(raw):
    if not raw or len(raw)>MAX_WAV:
        raise ValueError("invalid_reference")
    with wave.open(io.BytesIO(raw),"rb") as w:
        rate,n,ch=w.getframerate(),w.getnframes(),w.getnchannels()
        if ch not in (1,2) or w.getsampwidth()!=2 or not 8000<=rate<=48000 or not 1<=n/rate<=20 or len(w.readframes(n))!=n*ch*2:
            raise ValueError("invalid_reference")

def russian_stress(text):
    text=unicodedata.normalize("NFC",text)
    if "\u0301" in text:
        return text
    try:
        marked=ACCENTOR(text) if ACCENTOR is not None else text
        marked=re.sub(r"\+([аеёиоуыэюяАЕЁИОУЫЭЮЯ])",lambda m:m.group(1)+"\u0301",marked)
        # Preserve the original wording, allowing only accents and restored ё.
        clean=lambda v:unicodedata.normalize("NFC",v.replace("\u0301","")).replace("ё","е").replace("Ё","Е")
        return marked if clean(marked)==clean(text) else text
    except Exception as exc:
        print("CHATTERBOX_STRESS_FALLBACK",type(exc).__name__,flush=True)
        return text

def install_accentor():
    global ACCENTOR
    from silero_stress import load_accentor
    from chatterbox.models.tokenizers import tokenizer
    ACCENTOR=load_accentor()
    sample=russian_stress("Над чем мы будем работать?")
    if "\u0301" not in sample:
        raise RuntimeError("stress_smoke_failed")
    tokenizer.add_russian_stress=russian_stress
    print("CHATTERBOX_STRESS_READY",flush=True)

def wrap_stage(obj,name):
    original=getattr(obj,name)
    def timed(*args,**kwargs):
        started=time.monotonic()
        try:return original(*args,**kwargs)
        finally:print(f"CHATTERBOX_STAGE {name} ms={(time.monotonic()-started)*1000:.0f}",flush=True)
    setattr(obj,name,timed)

def load_native():
    global MODEL,Q4,PUBLIC_CONDS
    if MODEL is not None:return
    Q4=None
    PUBLIC_CONDS=None
    gc.collect()
    started=time.monotonic()
    MODEL=ChatterboxMultilingualTTS.from_local("/opt/chatterbox/models","cpu",t3_model="v3")
    for obj,name in ((MODEL,"prepare_conditionals"),(MODEL.t3,"inference"),(MODEL.s3gen,"inference")):
        if hasattr(obj,name):wrap_stage(obj,name)
    print(f"CHATTERBOX_LOAD_MS={(time.monotonic()-started)*1000:.0f} threads={THREADS}",flush=True)

def load_q4():
    global MODEL,Q4,PUBLIC_CONDS
    if Q4 is not None:return
    MODEL=None
    PUBLIC_CONDS=None
    gc.collect()
    from chatterbox_q4 import Q4Engine
    started=time.monotonic()
    Q4=Q4Engine("/opt/chatterbox/q4",THREADS,russian_stress)
    print(f"CHATTERBOX_Q4_LOAD_MS={(time.monotonic()-started)*1000:.0f}",flush=True)

def pack_audio(pcm,rate,started,language,backend):
    pcm=np.asarray(pcm,dtype=np.float32).reshape(-1)
    if not pcm.size or not np.isfinite(pcm).all() or pcm.size*2+44>MAX_WAV:
        raise ValueError("invalid_audio")
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(np.round(np.clip(pcm,-1,1)*32767).astype("<i2").tobytes())
    print(f"CHATTERBOX_V3_DONE backend={backend} language={language} total_ms={(time.monotonic()-started)*1000:.0f} audio_s={pcm.size/rate:.3f}",flush=True)
    return out.getvalue()

def synthesize(text,raw,language,seed,backend="native"):
    validate_reference(raw)
    if language not in LANGUAGES:
        raise ValueError("unsupported_language")
    global PUBLIC_CONDS
    started=time.monotonic()
    if backend=="q4":
        load_q4()
        pcm=Q4.generate(text,raw,language,seed,hashlib.sha256(raw).hexdigest()==PUBLIC_REF_SHA)
        return pack_audio(pcm,Q4.sr,started,language,backend)
    load_native()
    torch.manual_seed(seed)
    with tempfile.TemporaryDirectory(prefix="velia-cb-") as tmp:
        p=Path(tmp)/"reference.wav"
        p.write_bytes(raw)
        started=time.monotonic()
        with torch.inference_mode():
            is_public=hashlib.sha256(raw).hexdigest()==PUBLIC_REF_SHA
            if is_public and PUBLIC_CONDS is not None:
                MODEL.conds=PUBLIC_CONDS
                print("CHATTERBOX_PUBLIC_REFERENCE_CACHE_HIT",flush=True)
            else:
                MODEL.prepare_conditionals(str(p),exaggeration=0.5)
                if is_public:PUBLIC_CONDS=MODEL.conds
            # Lower sampling variability without changing voice conditioning.
            audio=MODEL.generate(text,language_id=language,audio_prompt_path=None,exaggeration=0.5,cfg_weight=0.5,temperature=0.55,repetition_penalty=1.15,min_p=0.05,top_p=0.95)
        return pack_audio(audio.detach().cpu().numpy(),int(MODEL.sr),started,language,backend)

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*args):pass
    def respond(self,status,body,kind="application/json"):
        self.send_response(status);self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store");self.send_header("Connection","close");self.close_connection=True
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health":
            self.respond(200,json.dumps({"ok":True,"engine":"chatterbox-multilingual-v3","languages":list(LANGUAGES),"pcm_stream":False}).encode())
        else:self.respond(404,b'{"error":"not_found"}')
    def do_POST(self):
        if self.path!="/v1/audio/speech":return self.respond(404,b'{"error":"not_found"}')
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=6*1024*1024:return self.respond(413,b'{"error":"invalid_length"}')
            self.connection.settimeout(20)
            data=json.loads(self.rfile.read(n))
            text=data.get("input");seed=data.get("seed",42);language=data.get("language_id")
            if not isinstance(text,str) or not text.strip() or len(text)>400 or type(seed)!=int or not 0<=seed<=2147483647 or language not in LANGUAGES:
                raise ValueError("invalid_request")
            backend=data.get("backend","native")
            if backend not in ("native","q4"):raise ValueError("invalid_backend")
            raw=base64.b64decode(data.get("reference_audio",""),validate=True)
            validate_reference(raw)
        except (ValueError,TypeError,AttributeError,EOFError,wave.Error,OSError):
            return self.respond(400,b'{"error":"invalid_request"}')
        if not LOCK.acquire(blocking=False):return self.respond(429,b'{"error":"generation_busy"}')
        try:
            print(f"CHATTERBOX_REQUEST_BEGIN backend={backend} language={language}",flush=True)
            result=synthesize(text,raw,language,seed,backend)
            self.respond(200,result,"audio/wav")
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            safe_reasons={"speech_eos_missing","empty_speech","q4_time_budget","invalid_speech_token","unexpected_kv_contract","unexpected_tokenizer_contract","nonfinite_logits","invalid_audio","q4_language_unqualified","invalid_reference","unsupported_language"}
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in safe_reasons else type(exc).__name__
            import traceback
            frames=traceback.extract_tb(exc.__traceback__)
            location=">".join(f"{Path(frame.filename).name}:{frame.name}:{frame.lineno}" for frame in frames[-4:])
            print(f"CHATTERBOX_V3_ERROR backend={backend} reason={reason} location={location}",flush=True)
            try:self.respond(502,json.dumps({"error":"q4_unqualified" if backend=="q4" else "engine_error"}).encode())
            except OSError:pass
        finally:
            # Never retain user-specific conditioning between requests.
            if MODEL is not None:MODEL.conds=None
            LOCK.release()

class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True

if __name__=="__main__":
    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    install_accentor()
    load_native()
    LANGUAGES=MODEL.get_supported_languages()
    if not {"ru","en","tr"}.issubset(LANGUAGES):
        raise RuntimeError("required_languages_missing")
    print("CHATTERBOX_V3_READY",len(LANGUAGES),flush=True)
    Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()

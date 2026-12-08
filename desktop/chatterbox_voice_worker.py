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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np
import torch
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

MAX_WAV=4*1024*1024
LOCK=threading.Lock()
MODEL=None
LANGUAGES={}
THREADS=int(os.environ.get("VOICE_CPU_THREADS","4"))

def validate_reference(raw):
    if not raw or len(raw)>MAX_WAV:
        raise ValueError("invalid_reference")
    with wave.open(io.BytesIO(raw),"rb") as w:
        rate,n,ch=w.getframerate(),w.getnframes(),w.getnchannels()
        if ch not in (1,2) or w.getsampwidth()!=2 or not 8000<=rate<=48000 or not 1<=n/rate<=20 or len(w.readframes(n))!=n*ch*2:
            raise ValueError("invalid_reference")

def synthesize(text,raw,language,seed):
    validate_reference(raw)
    if language not in LANGUAGES:
        raise ValueError("unsupported_language")
    torch.manual_seed(seed)
    with tempfile.TemporaryDirectory(prefix="velia-cb-") as tmp:
        p=Path(tmp)/"reference.wav"
        p.write_bytes(raw)
        started=time.monotonic()
        with torch.inference_mode():
            audio=MODEL.generate(text,language_id=language,audio_prompt_path=str(p),exaggeration=0.5,cfg_weight=0.5,temperature=0.8)
        pcm=audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
        if not pcm.size or not np.isfinite(pcm).all() or pcm.size*2+44>MAX_WAV:
            raise ValueError("invalid_audio")
        rate=int(MODEL.sr)
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
            w.writeframes(np.round(np.clip(pcm,-1,1)*32767).astype("<i2").tobytes())
        print(f"CHATTERBOX_V3_DONE language={language} total_ms={(time.monotonic()-started)*1000:.0f} audio_s={pcm.size/rate:.3f}",flush=True)
        return out.getvalue()

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*args):pass
    def respond(self,status,body,kind="application/json"):
        self.send_response(status);self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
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
            raw=base64.b64decode(data.get("reference_audio",""),validate=True)
            validate_reference(raw)
        except (ValueError,TypeError,AttributeError,EOFError,wave.Error,OSError):
            return self.respond(400,b'{"error":"invalid_request"}')
        if not LOCK.acquire(blocking=False):return self.respond(429,b'{"error":"generation_busy"}')
        try:
            result=synthesize(text,raw,language,seed)
            self.respond(200,result,"audio/wav")
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            print("CHATTERBOX_V3_ERROR",type(exc).__name__,flush=True)
            try:self.respond(502,b'{"error":"engine_error"}')
            except OSError:pass
        finally:
            # Never retain user-specific conditioning between requests.
            MODEL.conds=None
            LOCK.release()

class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True

if __name__=="__main__":
    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    MODEL=ChatterboxMultilingualTTS.from_local("/opt/chatterbox/models","cpu",t3_model="v3")
    LANGUAGES=MODEL.get_supported_languages()
    if not {"ru","en","tr"}.issubset(LANGUAGES):
        raise RuntimeError("required_languages_missing")
    print("CHATTERBOX_V3_READY",len(LANGUAGES),flush=True)
    Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()

"""Private, bounded CPU signature TTS adapter for the existing VELIA gateway."""
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import onnxruntime as ort
from scipy.signal import resample_poly
from onnx_tts_runtime import OnnxTtsRuntime

MAX_WAV=4*1024*1024
REFERENCE_SHA="b6133f3616fcc685892f96101880302dc07e23d0e5464cf5aa83a2f0c7d6cf5b"
REFERENCE=Path("/opt/moss/velia-preview.wav").read_bytes()
assert hashlib.sha256(REFERENCE).hexdigest()==REFERENCE_SHA

def read_pcm(raw, rate, channels):
    if len(raw)>MAX_WAV:
        raise ValueError("reference_too_large")
    with wave.open(io.BytesIO(raw),"rb") as w:
        n=w.getnchannels(); hz=w.getframerate(); frames=w.getnframes()
        if n not in (1,2) or w.getsampwidth()!=2 or not 8000<=hz<=48000 or not 1<=frames/hz<=20:
            raise ValueError("invalid_reference")
        pcm=w.readframes(frames)
        if len(pcm)!=frames*n*2:
            raise ValueError("invalid_reference")
    x=np.frombuffer(pcm,dtype="<i2").reshape(-1,n).astype(np.float32).T/32768
    if hz!=rate:
        g=math.gcd(hz,rate)
        x=resample_poly(x,rate//g,hz//g,axis=1).astype(np.float32)
    if n==1 and channels==2:
        x=np.repeat(x,2,axis=0)
    elif n==2 and channels==1:
        x=x.mean(axis=0,keepdims=True)
    elif n!=channels:
        raise ValueError("invalid_channels")
    return np.ascontiguousarray(x[None,:,:],dtype=np.float32)

class SignatureRuntime(OnnxTtsRuntime):
    def _session(self,path_value):
        # Independent ONNX graphs run sequentially on one worker; idle thread
        # pools must not busy-spin and compete with the active graph.
        options=ort.SessionOptions()
        options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.intra_op_num_threads=self.thread_count
        options.inter_op_num_threads=1
        options.add_session_config_entry("session.intra_op.allow_spinning","0")
        options.add_session_config_entry("session.inter_op.allow_spinning","0")
        return ort.InferenceSession(str(path_value),sess_options=options,providers=self.ort_providers)
    def generate_audio_frames(self,*args,**kwargs):
        start=time.monotonic()
        frames=super().generate_audio_frames(*args,**kwargs)
        print(f"MOSS_FRAME_GENERATION_MS={(time.monotonic()-start)*1000:.0f} frames={len(frames)}",flush=True)
        return frames
    def decode_full_audio_safe(self,frames):
        start=time.monotonic()
        audio=super().decode_full_audio_safe(frames)
        print(f"MOSS_FULL_DECODE_MS={(time.monotonic()-start)*1000:.0f}",flush=True)
        return audio
    def _load_reference_audio(self,path):
        meta=self.codec_meta["codec_config"]
        return read_pcm(Path(path).read_bytes(),int(meta["sample_rate"]),int(meta["channels"]))
    def resolve_prompt_audio_codes(self,*,voice,prompt_audio_path):
        if not prompt_audio_path:
            raise ValueError("reference_required")
        raw=Path(prompt_audio_path).read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        if digest==REFERENCE_SHA:
            return self.signature_codes
        # One bounded private override. Never persist private audio to the image.
        if getattr(self,"private_hash",None)==digest:
            return self.private_codes
        codes=self.encode_reference_audio(prompt_audio_path)
        self.private_hash=digest
        self.private_codes=codes
        return codes

def mono_wav(result):
    audio=np.asarray(result["waveform"],dtype=np.float32)
    if audio.ndim==2:
        audio=audio.mean(axis=1)
    if audio.ndim!=1 or not audio.size or not np.isfinite(audio).all():
        raise ValueError("invalid_audio")
    rate=int(result["sample_rate"])
    if rate!=48000:
        g=math.gcd(rate,48000)
        audio=resample_poly(audio,48000//g,rate//g)
    if audio.size*2+44>MAX_WAV:
        raise ValueError("audio_too_large")
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000)
        w.writeframes(np.round(np.clip(audio,-1,1)*32767).astype("<i2").tobytes())
    return buf.getvalue()

def generate(text, raw, seed, *, incremental=False):
    with tempfile.TemporaryDirectory(prefix="velia-moss-") as tmp:
        ref=Path(tmp)/"ref.wav"
        ref.write_bytes(raw)
        start=time.monotonic()
        result=runtime.synthesize(text=text,prompt_audio_path=ref,
            output_audio_path=Path(tmp)/"output.wav",streaming=incremental,
            sample_mode="fixed",do_sample=True,max_new_frames=375,
            enable_wetext=False,enable_normalize_tts_text=True,seed=seed)
        audio=mono_wav(result)
        elapsed=time.monotonic()-start
        seconds=(len(audio)-44)/96000
        print(f"MOSS_TTS_DONE incremental={incremental} elapsed_ms={elapsed*1000:.0f} audio_seconds={seconds:.3f} rtf={elapsed/seconds:.3f}",flush=True)
        return audio

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def respond(self,status,body,kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health":
            self.respond(200,b'{"ok":true,"engine":"moss-tts-nano","signature_ready":true}')
        else:
            self.respond(404,b'{"error":"not_found"}')
    def do_POST(self):
        if self.path!="/v1/audio/speech":
            return self.respond(404,b'{"error":"not_found"}')
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=6*1024*1024:
                return self.respond(413,b'{"error":"invalid_length"}')
            body=json.loads(self.rfile.read(length))
            text=body.get("input"); seed=body.get("seed",42)
            if not isinstance(text,str) or not text.strip() or len(text)>400 or type(seed)!=int or not 0<=seed<=2147483647:
                raise ValueError("invalid_request")
            if not isinstance(body.get("reference_audio"),str):
                return self.respond(400,b'{"error":"reference_required"}')
            raw=base64.b64decode(body["reference_audio"],validate=True)
            read_pcm(raw,48000,1)
        except (ValueError,TypeError,AttributeError,EOFError,wave.Error):
            return self.respond(400,b'{"error":"invalid_request"}')
        if not lock.acquire(blocking=False):
            return self.respond(429,b'{"error":"generation_busy"}')
        try:
            audio=generate(text,raw,seed,incremental=use_incremental)
            self.respond(200,audio,"audio/wav")
        except (BrokenPipeError,ConnectionResetError):
            pass
        except Exception as exc:
            print("MOSS_TTS_ERROR",type(exc).__name__,flush=True)
            self.respond(502,b'{"error":"engine_error"}')
        finally:
            lock.release()

class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True

if __name__=="__main__":
    started=time.monotonic()
    use_incremental=False
    runtime=SignatureRuntime(model_dir="/opt/moss/models",thread_count=4,max_new_frames=375,
        sample_mode="fixed",execution_provider="cpu",output_dir="/tmp/velia-moss-output")
    runtime.signature_codes=runtime.encode_reference_audio("/opt/moss/velia-preview.wav")
    if not runtime.signature_codes:
        raise RuntimeError("signature_encoding_failed")
    print(f"MOSS_SIGNATURE_READY frames={len(runtime.signature_codes)} init_ms={(time.monotonic()-started)*1000:.0f}",flush=True)
    # Do not pass health until the actual approved signature produces valid speech.
    try:
        sample=generate("Привет! Я Велия.",REFERENCE,42)
        if len(sample)<48044:
            raise RuntimeError("signature_smoke_too_short")
    except Exception:
        # The original incremental codec remains available if batch decode fails.
        sample=generate("Привет! Я Велия.",REFERENCE,42,incremental=True)
        if len(sample)<48044:
            raise RuntimeError("signature_smoke_too_short")
        use_incremental=True
    print("MOSS_SIGNATURE_SMOKE_OK",flush=True)
    lock=threading.Lock()
    Server(("::",int(os.environ.get("PORT","8080"))),Handler).serve_forever()

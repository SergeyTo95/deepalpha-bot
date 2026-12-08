"""Private, bounded CPU signature TTS adapter for the existing VELIA gateway."""
import base64
import hashlib
import io
import json
import math
import os
import re
from pathlib import Path
import socket
import struct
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

def cpu_snapshot():
    """Read only local process and cgroup CPU counters; never log speech."""
    stats={}
    try:
        for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines():
            key,value=line.split()
            if key in ("usage_usec","user_usec","system_usec","nr_periods","nr_throttled","throttled_usec"):
                stats[key]=int(value)
    except (OSError,ValueError):
        pass
    return time.monotonic(),time.process_time(),stats

def log_cpu_delta(start,streaming):
    try:
        end=cpu_snapshot()
        elapsed=max(0.001,end[0]-start[0])
        delta={k:max(0,v-start[2][k]) for k,v in end[2].items() if k in start[2]}
        print("MOSS_CPU_REQUEST "+json.dumps({
            "streaming":streaming,"wall_ms":round(elapsed*1000),
            "process_cpu_ms":round((end[1]-start[1])*1000),
            "process_cores":round((end[1]-start[1])/elapsed,3),
            **delta
        },separators=(",",":")),flush=True)
    except Exception:
        pass

def log_cpu_limits():
    try:
        info={"affinity_count":len(os.sched_getaffinity(0)),
              "logical_cpu_count":os.cpu_count()}
        for name in ("cpu.max","cpu.weight","cpuset.cpus.effective"):
            path=Path("/sys/fs/cgroup")/name
            if path.is_file():info[name]=path.read_text().strip()[:256]
        print("MOSS_CPU_LIMITS "+json.dumps(info,separators=(",",":")),flush=True)
    except (OSError,AttributeError,ValueError):
        pass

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
        deadline=getattr(self,"quality_deadline",None)
        if deadline is not None:
            original=kwargs.get("on_frame")
            def guard(frames,step,frame):
                if time.monotonic()>deadline:raise TimeoutError("quality_time_budget")
                if original is not None:original(frames,step,frame)
            kwargs["on_frame"]=guard
        frames=super().generate_audio_frames(*args,**kwargs)
        if deadline is not None and len(frames)>=int(self.manifest["generation_defaults"]["max_new_frames"]):
            raise ValueError("quality_frame_limit")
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
            if not isinstance(voice,str) or voice not in builtin_voice_ids(self):
                raise ValueError("invalid_preset")
            return super().resolve_prompt_audio_codes(voice=voice,prompt_audio_path=None)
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

def builtin_voice_ids(rt):
    return [row["voice"] for row in rt.list_builtin_voices() if isinstance(row.get("voice"),str) and 0<len(row["voice"])<=100]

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

def normalize_velia_pronunciation(text):
    # Only remove the combining acute accent from the Russian brand name.
    # SentencePiece may tokenize this extra character separately. Keep all
    # other words, languages, casing and visible chat text unchanged.
    return re.sub(r"(?<!\w)(ве)\u0301(?=лия(?!\w))",r"\1",text,flags=re.IGNORECASE)

def generate(text, raw, seed, *, incremental=False, preset=None):
    text=normalize_velia_pronunciation(text)
    with tempfile.TemporaryDirectory(prefix="velia-moss-") as tmp:
        ref=Path(tmp)/"ref.wav"
        if raw is not None:ref.write_bytes(raw)
        start=time.monotonic()
        kwargs={"prompt_audio_path":ref} if preset is None else {"voice":preset,"prompt_audio_path":None}
        result=runtime.synthesize(text=text,**kwargs,
            output_audio_path=Path(tmp)/"output.wav",streaming=incremental,
            sample_mode="fixed",do_sample=True,max_new_frames=375,
            enable_wetext=False,enable_normalize_tts_text=True,seed=seed)
        audio=mono_wav(result)
        elapsed=time.monotonic()-start
        seconds=(len(audio)-44)/96000
        print(f"MOSS_TTS_DONE incremental={incremental} elapsed_ms={elapsed*1000:.0f} audio_seconds={seconds:.3f} rtf={elapsed/seconds:.3f}",flush=True)
        return audio

def validate_quality(value):
    if not isinstance(value,dict) or set(value)!={"temperature","top_p","top_k","repetition_penalty"}:
        raise ValueError("invalid_quality")
    for key,low,high in (("temperature",0.4,1.3),("top_p",0.5,1.0),("top_k",5,100),("repetition_penalty",1.0,1.5)):
        v=value[key]
        if type(v) not in (int,float) or not math.isfinite(v) or not low<=v<=high or (key=="top_k" and type(v)!=int):
            raise ValueError("invalid_quality")
    return value

def generate_quality(text,raw,seed,quality):
    # Full sampler uses actual host-side logits; fixed exported graph stays unchanged.
    quality=validate_quality(quality)
    text=normalize_velia_pronunciation(text)
    defaults=runtime.manifest["generation_defaults"]
    previous=dict(defaults)
    rng=runtime.rng
    start=time.monotonic()
    runtime.quality_deadline=start+60
    try:
        defaults.update(audio_temperature=quality["temperature"],audio_top_p=quality["top_p"],
                        audio_top_k=quality["top_k"],audio_repetition_penalty=quality["repetition_penalty"])
        with tempfile.TemporaryDirectory(prefix="velia-moss-quality-") as tmp:
            ref=Path(tmp)/"ref.wav";ref.write_bytes(raw)
            result=runtime.synthesize(text=text,prompt_audio_path=ref,output_audio_path=Path(tmp)/"output.wav",
                streaming=False,sample_mode="full",do_sample=True,max_new_frames=250,
                enable_wetext=False,enable_normalize_tts_text=True,seed=seed)
            audio=mono_wav(result)
        print(f"MOSS_QUALITY_DONE elapsed_ms={(time.monotonic()-start)*1000:.0f} audio_seconds={(len(audio)-44)/96000:.3f}",flush=True)
        return audio
    finally:
        defaults.clear();defaults.update(previous)
        runtime.rng=rng
        runtime.quality_deadline=None
        runtime.codec_streaming_session.reset()

def generate_stream(text,raw,seed,emit,*,first_frames=None):
    """Same sampler and reference; release decoded PCM as codec frames arrive."""
    text=normalize_velia_pronunciation(text)
    started=time.monotonic()
    sent=0
    first_frames=first_frames if first_frames is not None else getattr(runtime,"first_frames",8)
    with tempfile.TemporaryDirectory(prefix="velia-moss-stream-") as tmp:
        ref=Path(tmp)/"ref.wav";ref.write_bytes(raw)
        prepared=runtime.prepare_synthesis_text(text=text,voice="",enable_wetext=False,enable_normalize_tts_text=True)
        chunks=runtime.split_voice_clone_text(str(prepared["text"]),max_tokens=75)
        codes=runtime.resolve_prompt_audio_codes(voice=None,prompt_audio_path=ref)
        rate=int(runtime.codec_meta["codec_config"]["sample_rate"])
        runtime.rng=np.random.default_rng(seed)
        defaults=runtime.manifest["generation_defaults"]
        defaults.update(sample_mode="fixed",do_sample=True,max_new_frames=375)
        def send(audio):
            nonlocal sent
            audio=np.asarray(audio,dtype=np.float32)
            if not audio.size:return
            if not np.isfinite(audio).all():raise ValueError("invalid_audio")
            if rate!=48000:
                g=math.gcd(rate,48000)
                audio=resample_poly(audio,48000//g,rate//g)
            pcm=np.round(np.clip(audio,-1,1)*32767).astype("<i2").tobytes()
            if sent+len(pcm)>MAX_WAV-44:raise ValueError("audio_too_large")
            if not sent:print(f"MOSS_FIRST_PCM_MS={(time.monotonic()-started)*1000:.0f}",flush=True)
            emit(pcm);sent+=len(pcm)
        for index,chunk in enumerate(chunks):
            pending=[]
            runtime.codec_streaming_session.reset()
            def flush(force=False):
                # Decode a small initial packet, then retain efficient 8-frame batches.
                budget=first_frames if not sent else 8
                if not pending or (not force and len(pending)<budget):return
                frames=pending[:];pending.clear()
                decoded=runtime.codec_streaming_session.run_frames(frames)
                if decoded is not None:
                    audio,length=decoded
                    if length>0:send(audio[0,:,:length].mean(axis=0))
            def on_frame(_frames,_step,frame):
                pending.append(list(frame));flush()
            try:
                runtime.generate_audio_frames(runtime.build_voice_clone_request_rows(codes,runtime.encode_text(chunk)),on_frame=on_frame)
                flush(True)
            finally:
                runtime.codec_streaming_session.reset()
            if index<len(chunks)-1:
                send(np.zeros(round(rate*runtime.estimate_voice_clone_inter_chunk_pause_seconds(chunk)),dtype=np.float32))
    if not sent:raise ValueError("empty_audio")
    elapsed=time.monotonic()-started
    print(f"MOSS_STREAM_DONE elapsed_ms={elapsed*1000:.0f} audio_seconds={sent/96000:.3f} rtf={elapsed/(sent/96000):.3f}",flush=True)

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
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
            self.respond(200,b'{"ok":true,"engine":"moss-tts-nano","signature_ready":true,"pcm_stream":true,"nano_quality":true,"bundled_reference_sha256":"b6133f3616fcc685892f96101880302dc07e23d0e5464cf5aa83a2f0c7d6cf5b"}')
        elif self.path=="/voices":
            self.respond(200,json.dumps({"ok":True,"voices":builtin_voice_ids(runtime)},ensure_ascii=False).encode("utf-8"))
        else:
            self.respond(404,b'{"error":"not_found"}')
    def do_POST(self):
        streaming=self.path=="/v1/audio/speech/stream"
        if self.path!="/v1/audio/speech" and not streaming:
            return self.respond(404,b'{"error":"not_found"}')
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=6*1024*1024:
                return self.respond(413,b'{"error":"invalid_length"}')
            body=json.loads(self.rfile.read(length))
            text=body.get("input"); seed=body.get("seed",42)
            if not isinstance(text,str) or not text.strip() or len(text)>400 or type(seed)!=int or not 0<=seed<=2147483647:
                raise ValueError("invalid_request")
            quality=body.get("nano_quality")
            preset=body.get("preset_voice")
            if quality is not None:
                if streaming or preset is not None or len(text)>100:raise ValueError("invalid_quality_request")
                validate_quality(quality)
            if preset is not None:
                if streaming or not isinstance(preset,str) or preset not in builtin_voice_ids(runtime) or "reference_audio" in body or "reference_sha256" in body:
                    raise ValueError("invalid_preset")
                raw=None
            elif body.get("reference_sha256")==REFERENCE_SHA and "reference_audio" not in body:
                raw=REFERENCE
            elif isinstance(body.get("reference_audio"),str):
                raw=base64.b64decode(body["reference_audio"],validate=True)
                if hashlib.sha256(raw).hexdigest()!=REFERENCE_SHA:
                    read_pcm(raw,48000,1)
            else:
                return self.respond(400,b'{"error":"reference_required"}')
        except (ValueError,TypeError,AttributeError,EOFError,wave.Error):
            return self.respond(400,b'{"error":"invalid_request"}')
        if not lock.acquire(blocking=False):
            return self.respond(429,b'{"error":"generation_busy"}')
        headers_sent=False
        cpu_started=cpu_snapshot()
        try:
            if streaming:
                self.send_response(200)
                self.send_header("Content-Type","audio/wav")
                self.send_header("Cache-Control","no-store")
                self.send_header("Transfer-Encoding","chunked")
                self.send_header("Connection","close")
                self.end_headers();headers_sent=True
                def emit(pcm):
                    self.wfile.write(f"{len(pcm):x}\r\n".encode()+pcm+b"\r\n");self.wfile.flush()
                emit(struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",0x7fffffff,b"WAVE",b"fmt ",16,1,1,48000,96000,2,16,b"data",0x7fffffdb))
                generate_stream(text,raw,seed,emit)
                self.wfile.write(b"0\r\n\r\n");self.wfile.flush()
                self.close_connection=True
            else:
                if quality is not None:
                    audio=generate_quality(text,raw,seed,quality)
                elif preset is None:
                    audio=generate(text,raw,seed,incremental=use_incremental)
                else:
                    audio=generate(text,None,seed,incremental=use_incremental,preset=preset)
                    print(f"MOSS_PRESET_PREVIEW_OK bytes={len(audio)}",flush=True)
                self.respond(200,audio,"audio/wav")
        except (BrokenPipeError,ConnectionResetError):
            pass
        except Exception as exc:
            print("MOSS_TTS_ERROR",type(exc).__name__,flush=True)
            if headers_sent:
                # Abrupt close; gateway must not treat partial audio as success.
                self.close_connection=True
                try:self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            else:self.respond(502,b'{"error":"nano_quality_failed"}' if quality is not None else b'{"error":"engine_error"}')
        finally:
            log_cpu_delta(cpu_started,streaming)
            lock.release()

class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True
    def handle_error(self,request,client_address):
        import sys
        if isinstance(sys.exc_info()[1],(ConnectionResetError,BrokenPipeError)):return
        super().handle_error(request,client_address)

def runtime_warmup():
    """Prime actual serving sessions using only synthetic, public brand text."""
    for index, phrase in enumerate(("Привет! Я Ве́лия.", "Hello, how can I help you?")):
        first=[None]
        started=time.monotonic()
        size=[0]
        def receive(pcm):
            if first[0] is None:
                first[0]=time.monotonic()-started
            size[0]+=len(pcm)
        try:
            generate_stream(phrase,REFERENCE,42,receive)
            if first[0] is None or size[0]<24000:
                raise ValueError("short_warmup")
            print(f"MOSS_RUNTIME_WARM case={index} first_ms={first[0]*1000:.0f} total_ms={(time.monotonic()-started)*1000:.0f} bytes={size[0]}",flush=True)
        except Exception as exc:
            print(f"MOSS_RUNTIME_WARM_FAILED case={index} type={type(exc).__name__}",flush=True)

def runtime_rust_probe():
    """Measure the isolated candidate on deployed CPU, never serve its audio."""
    import subprocess
    binary=Path("/opt/rust-candidate/velia-moss-bench")
    if not binary.is_file():
        print("MOSS_RUNTIME_RUST_NOT_AVAILABLE",flush=True)
        return
    env=dict(os.environ,LD_LIBRARY_PATH="/opt/rust-candidate",OMP_NUM_THREADS="4")
    try:
        result=subprocess.run([str(binary)],env=env,timeout=45,check=False)
        print(f"MOSS_RUNTIME_RUST_EXIT code={result.returncode}",flush=True)
    except (OSError,subprocess.TimeoutExpired) as exc:
        print(f"MOSS_RUNTIME_RUST_FAILED type={type(exc).__name__}",flush=True)
    finally:
        for index in range(4):
            Path(f"/tmp/velia-rust-{index}.wav").unlink(missing_ok=True)

def initialize(threads=4):
    return SignatureRuntime(model_dir="/opt/moss/models",thread_count=threads,max_new_frames=375,
        sample_mode="fixed",execution_provider="cpu",output_dir="/tmp/velia-moss-output")

def qualify_image():
    global runtime
    runtime=initialize()
    assert normalize_velia_pronunciation("Привет! Я Ве\u0301лия.")=="Привет! Я Велия."
    assert normalize_velia_pronunciation("ВЕ\u0301ЛИЯ, Ве\u0301лия, Велия.")=="ВЕЛИЯ, Велия, Велия."
    assert normalize_velia_pronunciation("И\u0301мя, Velia, Ве\u0301лиями")=="И\u0301мя, Velia, Ве\u0301лиями"
    plain="Привет! Я Велия."
    accented="Привет! Я Ве\u0301лия."
    print("MOSS_BRAND_TOKEN_CHECK "+json.dumps({"plain_tokens":len(runtime.encode_text(plain)),
        "accented_tokens":len(runtime.encode_text(accented)),
        "same_after_normalization":runtime.encode_text(normalize_velia_pronunciation(accented))==runtime.encode_text(plain)}),flush=True)
    runtime.signature_codes=runtime.encode_reference_audio("/opt/moss/velia-preview.wav")
    if not runtime.signature_codes:
        raise RuntimeError("signature_encoding_failed")
    incremental=False
    try:
        sample=generate("Привет! Я Велия.",REFERENCE,42)
        if len(sample)<48044:raise RuntimeError("signature_smoke_too_short")
    except Exception:
        sample=generate("Привет! Я Велия.",REFERENCE,42,incremental=True)
        if len(sample)<48044:raise RuntimeError("signature_smoke_too_short")
        incremental=True
    stream_sample=bytearray()
    generate_stream("Привет! Я Велия.",REFERENCE,42,stream_sample.extend)
    if len(stream_sample)<48000 or len(stream_sample)%2:raise RuntimeError("stream_smoke_failed")
    # Compare warm runtime configurations on identical text/seed/codes.
    # Keep the known-good 4-thread mode when qualification is inconclusive.
    codes=runtime.signature_codes
    best_threads,best=4,float("inf")
    import gc,statistics
    for threads in (4,2,1):
        try:
            if threads!=4:
                runtime=None;gc.collect()
                runtime=initialize(threads)
                runtime.signature_codes=codes
            measurements=[]
            for phrase in ("Привет! Я Велия.","Рада тебя слышать. Чем могу помочь?"):
                first=[None];count=[0];start=time.monotonic()
                def receive(pcm):
                    if first[0] is None:first[0]=time.monotonic()-start
                    count[0]+=len(pcm)
                generate_stream(phrase,REFERENCE,42,receive)
                elapsed=time.monotonic()-start
                if count[0]<24000 or first[0] is None:raise ValueError("short_audio")
                # Score both first packet and sustained generation; do not
                # select a fast first packet with a worse real-time factor.
                measurements.append(first[0]+elapsed/(count[0]/96000))
            score=statistics.median(measurements)
            print(f"MOSS_THREAD_BENCH threads={threads} score={score:.3f}",flush=True)
            if score<best*.90:best_threads,best=threads,score
        except Exception as exc:
            print(f"MOSS_THREAD_BENCH_FAILED threads={threads} type={type(exc).__name__}",flush=True)
    # Compare the same seeded utterance against the original 8-frame codec.
    # Reject changes in length or PCM waveform, and avoid a large throughput loss.
    runtime=None;gc.collect()
    runtime=initialize(best_threads);runtime.signature_codes=codes
    def packet_test(phrase,n):
        pcm=bytearray();first=[None];start=time.monotonic()
        def receive(chunk):
            if first[0] is None:first[0]=time.monotonic()-start
            pcm.extend(chunk)
        generate_stream(phrase,REFERENCE,42,receive,first_frames=n)
        return bytes(pcm),first[0],time.monotonic()-start
    first_frames=8
    try:
        phrases=("Привет! Я Ве́лия.","Рада тебя слышать. Чем могу помочь?")
        baseline=[packet_test(phrase,8) for phrase in phrases]
        baseline_first=statistics.median(x[1] for x in baseline)
        best_first=baseline_first
        for n in (1,2,4):
            try:
                samples=[packet_test(phrase,n) for phrase in phrases]
                quality=True
                for (reference_pcm,_,old_total),(candidate_pcm,_,new_total) in zip(baseline,samples):
                    if len(reference_pcm)!=len(candidate_pcm) or new_total>old_total*1.15:
                        quality=False;break
                    x=np.frombuffer(reference_pcm,dtype="<i2").astype(np.float64)
                    y=np.frombuffer(candidate_pcm,dtype="<i2").astype(np.float64)
                    relative_error=np.linalg.norm(x-y)/max(1.,np.linalg.norm(x))
                    if relative_error>0.03:
                        quality=False;break
                first=statistics.median(x[1] for x in samples)
                print(f"MOSS_PACKET_BENCH frames={n} first_ms={first*1000:.0f} quality_ok={quality}",flush=True)
                if quality and first<best_first*.90:first_frames,best_first=n,first
            except Exception as exc:
                print(f"MOSS_PACKET_BENCH_FAILED frames={n} type={type(exc).__name__}",flush=True)
        print(f"MOSS_PACKET_SELECTED frames={first_frames} first_ms={best_first*1000:.0f} baseline_ms={baseline_first*1000:.0f}",flush=True)
    except Exception as exc:
        print(f"MOSS_PACKET_BENCH_FAILED type={type(exc).__name__}",flush=True)
    Path("/opt/moss/signature-qualified.json").write_text(json.dumps({
        "sha256":REFERENCE_SHA,"codes":codes,"incremental":incremental,"threads":best_threads,"first_frames":first_frames
    }))
    print(f"MOSS_THREAD_SELECTED threads={best_threads}",flush=True)
    print("MOSS_SIGNATURE_SMOKE_OK MOSS_STREAM_SMOKE_OK IMAGE_QUALIFIED",flush=True)
    try:
        before=dict(runtime.manifest["generation_defaults"])
        sample=generate_quality("Привет! Я Велия.",REFERENCE,42,{"temperature":0.65,"top_p":0.9,"top_k":25,"repetition_penalty":1.2})
        if len(sample)<48044 or before!=runtime.manifest["generation_defaults"]:raise ValueError("quality_smoke_failed")
        print("MOSS_QUALITY_SMOKE_OK",flush=True)
    except Exception as exc:
        print(f"MOSS_QUALITY_SMOKE_FAILED type={type(exc).__name__}",flush=True)
    # Native preset smoke test; do not disable the working live signature if upstream presets fail.
    try:
        voices=builtin_voice_ids(runtime)
        if not voices:raise ValueError("no_builtin_presets")
        sample=generate("Привет! Я Велия.",None,42,incremental=incremental,preset=voices[0])
        if len(sample)<48044:raise ValueError("preset_audio_too_short")
        print(f"MOSS_PRESET_SMOKE_OK voices={len(voices)} bytes={len(sample)}",flush=True)
    except Exception as exc:
        print(f"MOSS_PRESET_SMOKE_FAILED type={type(exc).__name__}",flush=True)

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--qualify"]:
        qualify_image()
    else:
        started=time.monotonic()
        qualified=json.loads(Path("/opt/moss/signature-qualified.json").read_text())
        if qualified["sha256"]!=REFERENCE_SHA or not qualified["codes"]:
            raise RuntimeError("signature_image_not_qualified")
        runtime_rust_probe()
        runtime=initialize(int(qualified.get("threads",4)))
        runtime.signature_codes=qualified["codes"]
        runtime.first_frames=int(qualified.get("first_frames",8))
        log_cpu_limits()
        print(f"MOSS_RUNTIME_CONFIG threads={runtime.thread_count} first_frames={runtime.first_frames}",flush=True)
        use_incremental=bool(qualified["incremental"])
        runtime_warmup()
        print(f"MOSS_SIGNATURE_READY frames={len(runtime.signature_codes)} init_ms={(time.monotonic()-started)*1000:.0f} prequalified=true",flush=True)
        lock=threading.Lock()
        Server(("::",int(os.environ.get("PORT","8080"))),Handler).serve_forever()

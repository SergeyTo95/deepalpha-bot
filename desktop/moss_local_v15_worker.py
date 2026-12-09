"""Owner-only canary for MOSS Local v1.5. No production stream routing."""
import base64,hashlib,hmac,io,json,math,os,socket,tempfile,threading,time,wave
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import numpy as np
import torch
from transformers import AutoModel,AutoProcessor

LANGUAGES=dict(zip("zh yue en ar cs da nl fi fr de el he hi hu it ja ko mk ms fa pl pt ro ru es sw sv tl th tr vi".split(),
"Chinese|Cantonese|English|Arabic|Czech|Danish|Dutch|Finnish|French|German|Greek|Hebrew|Hindi|Hungarian|Italian|Japanese|Korean|Macedonian|Malay|Persian|Polish|Portuguese|Romanian|Russian|Spanish|Swahili|Swedish|Tagalog|Thai|Turkish|Vietnamese".split("|")))
MODEL=None;PROCESSOR=None
LOCK=threading.Lock()
MAX_WAV=4*1024*1024
MODEL_DIR="/data/models/model"
CODEC_DIR="/data/models/codec"
MODEL_REVISION="d6c6076c164060c822fbc6ef9fce409cb5f99cc6"
CODEC_REVISION="f6e20e543b33d2c252a7ef71bdf8aa71e5ff9169"
RECEIPT=Path("/data/models/qualified-v2.json")
TOKEN=os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")

def prepare_weights():
    from huggingface_hub import snapshot_download
    marker=Path("/data/models/weights-v1.json")
    expected={"model":MODEL_REVISION,"codec":CODEC_REVISION}
    if marker.exists() and json.loads(marker.read_text())==expected:return
    for name,rev,dest in (("OpenMOSS-Team/MOSS-TTS-Local-Transformer-v1.5",MODEL_REVISION,MODEL_DIR),("OpenMOSS-Team/MOSS-Audio-Tokenizer-v2",CODEC_REVISION,CODEC_DIR)):
        print("VELIA_LOCAL_V15_DOWNLOAD_START "+name,flush=True)
        snapshot_download(name,revision=rev,local_dir=dest,allow_patterns=["*.json","*.py","*.txt","*.jinja","*.safetensors","README.md","LICENSE"],max_workers=2)
        print("VELIA_LOCAL_V15_DOWNLOAD_DONE "+name,flush=True)
    temp=marker.with_suffix(".tmp");temp.write_text(json.dumps(expected));temp.replace(marker)

def load():
    global MODEL,PROCESSOR
    if MODEL is not None:return
    t=time.monotonic()
    prepare_weights()
    # The pinned remote processor passes arbitrary kwargs to ProcessorMixin;
    # local_files_only is not accepted there. Both paths are already local.
    print("VELIA_LOCAL_V15_PROCESSOR_LOADING",flush=True)
    proc=AutoProcessor.from_pretrained(MODEL_DIR,trust_remote_code=True,codec_path=CODEC_DIR,
        codec_weight_dtype="bf16",codec_compute_dtype="bf16",codec_attention_implementation="sdpa")
    proc.audio_tokenizer=proc.audio_tokenizer.to("cpu").eval()
    print("VELIA_LOCAL_V15_PROCESSOR_READY",flush=True)
    model=AutoModel.from_pretrained(MODEL_DIR,trust_remote_code=True,dtype=torch.bfloat16,
        attn_implementation="eager",low_cpu_mem_usage=True,local_files_only=True).eval()
    PROCESSOR,MODEL=proc,model
    print(f"VELIA_LOCAL_V15_LOADED_MS={(time.monotonic()-t)*1000:.0f}",flush=True)

def validate_reference(raw):
    if not 44<=len(raw)<=MAX_WAV:raise ValueError("invalid_reference")
    with wave.open(io.BytesIO(raw),"rb") as w:
        if w.getsampwidth()!=2 or w.getnchannels() not in (1,2) or not 8000<=w.getframerate()<=48000 or not 1<=w.getnframes()/w.getframerate()<=20:
            raise ValueError("invalid_reference")

def target_frames(text,lang):
    # The v1.5 processor supports a native duration hint at 12.5 frames/s.
    # This is a conditioning hint, not a hard truncation or padding rule.
    chars=sum(not ch.isspace() for ch in text)
    cps=5.0 if lang in {"zh","yue","ja","ko"} else 12.0
    return round(12.5*min(12.0,max(1.5,chars/cps+0.6)))

def generate(text,lang,raw,seed,temperature,top_p,top_k,penalty):
    started=time.monotonic();load();loaded=time.monotonic()
    torch.manual_seed(seed)
    with tempfile.TemporaryDirectory(prefix="velia-local-v15-") as tmp:
        ref=Path(tmp)/"reference.wav";ref.write_bytes(raw)
        with torch.inference_mode():
            with wave.open(io.BytesIO(raw),"rb") as w:
                ref_rate=w.getframerate();ref_channels=w.getnchannels()
                pcm=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(np.float32).reshape(-1,ref_channels).T.copy()/32768.0
            reference_codes=PROCESSOR.encode_audios_from_wav(torch.from_numpy(pcm),ref_rate)
            hint=target_frames(text,lang)
            batch=PROCESSOR([[PROCESSOR.build_user_message(text=text,reference=reference_codes,language=LANGUAGES[lang],tokens=hint)]],mode="generation")
            prepared=time.monotonic()
            outputs=MODEL.generate(input_ids=batch["input_ids"],attention_mask=batch["attention_mask"],
                max_new_frames=180,do_sample=True,text_temperature=0.7,audio_temperature=temperature,audio_top_p=top_p,audio_top_k=top_k,audio_repetition_penalty=penalty)
            generated=time.monotonic()
            if len(outputs)!=1:raise ValueError("invalid_generation")
            start_length,ids=outputs[0]
            frames=len(ids)-int(start_length)-1
            print(f"VELIA_LOCAL_V15_FRAMES lang={lang} hint={hint} frames={frames} generation_ms={(generated-prepared)*1000:.0f}",flush=True)
            if frames>=180:raise ValueError("frame_limit")
            messages=PROCESSOR.decode(outputs)
            if len(messages)!=1 or messages[0] is None or len(messages[0].audio_codes_list)!=1:raise ValueError("empty_audio")
            audio=messages[0].audio_codes_list[0].detach().float().cpu().numpy()
    if audio.ndim==2:audio=audio.mean(axis=0)
    rate=int(PROCESSOR.model_config.sampling_rate)
    if audio.ndim!=1 or not audio.size or not np.isfinite(audio).all() or rate!=48000 or not 0.3<=audio.size/rate<=20:raise ValueError("invalid_audio")
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(np.round(np.clip(audio,-1,1)*32767).astype("<i2").tobytes())
    elapsed=time.monotonic()-started
    print(f"VELIA_LOCAL_V15_DONE lang={lang} total_ms={elapsed*1000:.0f} load_ms={(loaded-started)*1000:.0f} reference_ms={(prepared-loaded)*1000:.0f} generation_ms={(generated-prepared)*1000:.0f} audio_s={audio.size/rate:.3f} rtf={elapsed/(audio.size/rate):.3f}",flush=True)
    return out.getvalue()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,data,kind="application/json"):
        self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path=="/health":return self.reply(200,json.dumps({"ok":True,"engine":"moss-local-v1.5","loaded":MODEL is not None,"language_tags":True,"qualified":RECEIPT.exists()}).encode())
        self.reply(404,b'{"error":"not_found"}')
    def do_POST(self):
        if self.path!="/v1/audio/speech":return self.reply(404,b'{"error":"not_found"}')
        if not TOKEN or not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+TOKEN):
            return self.reply(401,b'{"error":"unauthorized"}')
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=6*1024*1024:raise ValueError("invalid_length")
            d=json.loads(self.rfile.read(length));text=d.get("input");lang=d.get("language");seed=d.get("seed",42)
            if d.get("model")!="moss-local-v1.5" or not isinstance(text,str) or not 0<len(text.strip())<=100 or lang not in LANGUAGES or type(seed)!=int or not 0<=seed<=2147483647:raise ValueError("invalid_request")
            raw=base64.b64decode(d["reference_audio"],validate=True);validate_reference(raw)
            temp=d.get("audio_temperature",1.7);top_p=d.get("audio_top_p",.8);top_k=d.get("audio_top_k",25);pen=d.get("audio_repetition_penalty",1.0)
            for v,lo,hi in ((temp,.4,2.),(top_p,.5,1.),(top_k,5,100),(pen,1.,1.5)):
                if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError("invalid_sampling")
            if type(top_k)!=int:raise ValueError("invalid_sampling")
        except (ValueError,TypeError,AttributeError,KeyError,EOFError,wave.Error):return self.reply(400,b'{"error":"invalid_request"}')
        if not LOCK.acquire(blocking=False):return self.reply(429,b'{"error":"generation_busy"}')
        try:self.reply(200,generate(text,lang,raw,seed,temp,top_p,top_k,pen),"audio/wav")
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            import traceback
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in {"frame_limit","invalid_generation","empty_audio","invalid_audio"} else "local_v15_generation_failed"
            print("VELIA_LOCAL_V15_ERROR",type(exc).__name__,reason,[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)[-6:]],flush=True)
            try:self.reply(502,json.dumps({"error":reason}).encode())
            except OSError:pass
        finally:LOCK.release()
class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True
if __name__=="__main__":
    if not TOKEN:raise RuntimeError("missing_internal_token")
    torch.set_num_threads(int(os.getenv("VOICE_CPU_THREADS","4")))
    torch.set_num_interop_threads(1)
    # Run one cold + two warm multilingual probes on first provision. Retain
    # only non-personal metrics on volume; later wake-ups do not re-run probes.
    if not RECEIPT.exists():
        ref=Path("/opt/velia/reference.wav").read_bytes()
        validate_reference(ref)
        results=[]
        for lang,phrase in (("ru","Привет! Я Велия. Как ты себя сегодня чувствуешь?"),("en","Hello, I am Velia."),("tr","Merhaba, ben Velia.")):
            start=time.monotonic()
            raw=generate(phrase,lang,ref,42,1.7,.8,25,1.0)
            with wave.open(io.BytesIO(raw),"rb") as w:duration=w.getnframes()/w.getframerate()
            elapsed=time.monotonic()-start
            results.append({"lang":lang,"seconds":round(elapsed,3),"audio_seconds":round(duration,3),"rtf":round(elapsed/duration,3)})
            print("VELIA_LOCAL_V15_SMOKE "+json.dumps(results[-1]),flush=True)
        temp=RECEIPT.with_suffix(".tmp");temp.write_text(json.dumps(results));temp.replace(RECEIPT)
    print("VELIA_LOCAL_V15_HTTP_READY",flush=True)
    Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()

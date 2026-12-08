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
MODEL_DIR="/opt/velia/model"
CODEC_DIR="/opt/velia/codec"
TOKEN=os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")

def load():
    global MODEL,PROCESSOR
    if MODEL is not None:return
    t=time.monotonic()
    proc=AutoProcessor.from_pretrained(MODEL_DIR,trust_remote_code=True,codec_path=CODEC_DIR,
        codec_weight_dtype="bf16",codec_compute_dtype="bf16",codec_attention_implementation="sdpa",local_files_only=True)
    proc.audio_tokenizer=proc.audio_tokenizer.to("cpu").eval()
    model=AutoModel.from_pretrained(MODEL_DIR,trust_remote_code=True,dtype=torch.bfloat16,
        attn_implementation="eager",low_cpu_mem_usage=True,local_files_only=True).eval()
    PROCESSOR,MODEL=proc,model
    print(f"VELIA_LOCAL_V15_LOADED_MS={(time.monotonic()-t)*1000:.0f}",flush=True)

def validate_reference(raw):
    if not 44<=len(raw)<=MAX_WAV:raise ValueError("invalid_reference")
    with wave.open(io.BytesIO(raw),"rb") as w:
        if w.getsampwidth()!=2 or w.getnchannels() not in (1,2) or not 8000<=w.getframerate()<=48000 or not 1<=w.getnframes()/w.getframerate()<=20:
            raise ValueError("invalid_reference")

def generate(text,lang,raw,seed,temperature,top_p,top_k,penalty):
    started=time.monotonic();load();loaded=time.monotonic()
    torch.manual_seed(seed)
    with tempfile.TemporaryDirectory(prefix="velia-local-v15-") as tmp:
        ref=Path(tmp)/"reference.wav";ref.write_bytes(raw)
        with torch.inference_mode():
            batch=PROCESSOR([[PROCESSOR.build_user_message(text=text,reference=[str(ref)],language=LANGUAGES[lang])]],mode="generation")
            prepared=time.monotonic()
            outputs=MODEL.generate(input_ids=batch["input_ids"],attention_mask=batch["attention_mask"],
                max_new_frames=180,do_sample=True,audio_temperature=temperature,audio_top_p=top_p,audio_top_k=top_k,audio_repetition_penalty=penalty)
            generated=time.monotonic()
            if len(outputs)!=1:raise ValueError("invalid_generation")
            start_length,ids=outputs[0]
            if len(ids)-int(start_length)-1>=180:raise ValueError("frame_limit")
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
        if self.path=="/health":return self.reply(200,json.dumps({"ok":True,"engine":"moss-local-v1.5","loaded":MODEL is not None,"language_tags":True}).encode())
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
            print("VELIA_LOCAL_V15_ERROR",type(exc).__name__,[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)[-6:]],flush=True)
            try:self.reply(502,b'{"error":"local_v15_generation_failed"}')
            except OSError:pass
        finally:LOCK.release()
class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True
if __name__=="__main__":
    if not TOKEN:raise RuntimeError("missing_internal_token")
    torch.set_num_threads(int(os.getenv("VOICE_CPU_THREADS","4")))
    torch.set_num_interop_threads(1)
    print("VELIA_LOCAL_V15_HTTP_READY",flush=True)
    Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()

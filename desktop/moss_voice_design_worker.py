"""Private MOSS voice design worker, deliberately separate from realtime Nano."""
import io,json,os,re,socket,threading,time,wave,math
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import numpy as np
import torch
from transformers import AutoModel, AutoProcessor
LOCK=threading.Lock()
MODEL=None
PROCESSOR=None
MAX_WAV=4*1024*1024
MODEL_PATH="/opt/voicegen/models/voicegen"
CODEC_PATH="/opt/voicegen/models/codec"

def load():
    global MODEL,PROCESSOR
    if MODEL is not None and PROCESSOR is not None:return
    start=time.monotonic()
    # Keep the large language model in BF16 on CPU; test actual host performance.
    dtype=torch.bfloat16
    processor=AutoProcessor.from_pretrained(MODEL_PATH,trust_remote_code=True,codec_path=CODEC_PATH,normalize_inputs=True)
    processor.audio_tokenizer=processor.audio_tokenizer.to("cpu").eval()
    model=AutoModel.from_pretrained(MODEL_PATH,trust_remote_code=True,attn_implementation="eager",dtype=dtype).eval()
    PROCESSOR,MODEL=processor,model
    print(f"MOSS_DESIGN_LOADED_MS={(time.monotonic()-start)*1000:.0f}",flush=True)

def generate(text,instruction,seed,temperature):
    started=time.monotonic()
    load()
    torch.manual_seed(seed)
    batch=PROCESSOR([[PROCESSOR.build_user_message(text=text,instruction=instruction)]],mode="generation")
    start=time.monotonic()
    with torch.inference_mode():
        outputs=MODEL.generate(input_ids=batch["input_ids"],attention_mask=batch["attention_mask"],
            max_new_tokens=350,audio_temperature=temperature,audio_top_p=0.6,audio_top_k=50,audio_repetition_penalty=1.1)
        if not outputs or not (outputs[0][1][:,0]==MODEL.config.im_end_token_id).any():
            raise ValueError("speech_incomplete")
        print(f"MOSS_DESIGN_TOKENS_MS={(time.monotonic()-start)*1000:.0f}",flush=True)
        decoded=PROCESSOR.decode(outputs)
        if len(decoded)!=1 or len(decoded[0].audio_codes_list)!=1:raise ValueError("invalid_audio")
        audio=decoded[0].audio_codes_list[0].detach().float().cpu().numpy()
    rate=int(PROCESSOR.model_config.sampling_rate)
    if audio.ndim!=1 or not np.isfinite(audio).all() or not 8000<=rate<=48000 or not 1<=audio.size/rate<=20:
        raise ValueError("invalid_audio")
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(np.round(np.clip(audio,-1,1)*32767).astype("<i2").tobytes())
    result=out.getvalue()
    if len(result)>MAX_WAV:raise ValueError("invalid_audio")
    print(f"MOSS_DESIGN_DONE total_ms={(time.monotonic()-started)*1000:.0f} audio_s={audio.size/rate:.3f}",flush=True)
    return result

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,body,kind="application/json"):
        self.send_response(status);self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health":
            self.reply(200,json.dumps({"ok":True,"engine":"moss-voicegenerator","loaded":MODEL is not None,"languages":["en","zh"]}).encode())
        else:self.reply(404,b'{"error":"not_found"}')
    def do_POST(self):
        if self.path!="/v1/audio/speech":return self.reply(404,b'{"error":"not_found"}')
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=8192:return self.reply(413,b'{"error":"invalid_length"}')
            data=json.loads(self.rfile.read(n))
            text=data.get("input");instruction=data.get("instruction")
            seed=data.get("seed",42);temp=data.get("audio_temperature",1.5)
            if data.get("model")!="moss-voicegenerator" or not isinstance(text,str) or not 0<len(text.strip())<=140 or re.search(r"[\u0400-\u052f]",text) or not isinstance(instruction,str) or not 0<len(instruction.strip())<=600 or type(seed)!=int or not 0<=seed<=2147483647 or type(temp) not in (int,float) or not math.isfinite(temp) or not .1<=temp<=1.5:
                raise ValueError("invalid_request")
        except (ValueError,TypeError,AttributeError):return self.reply(400,b'{"error":"invalid_request"}')
        if not LOCK.acquire(blocking=False):return self.reply(429,b'{"error":"generation_busy"}')
        try:self.reply(200,generate(text,instruction,seed,temp),"audio/wav")
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            import traceback
            print("MOSS_DESIGN_ERROR",type(exc).__name__,[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)[-4:]],flush=True)
            try:self.reply(502,b'{"error":"design_generation_failed"}')
            except OSError:pass
        finally:LOCK.release()
class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True
if __name__=="__main__":
    torch.set_num_threads(int(os.getenv("VOICE_CPU_THREADS","4")))
    torch.set_num_interop_threads(1)
    print("MOSS_DESIGN_HTTP_READY",flush=True)
    Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()

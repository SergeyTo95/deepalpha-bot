"""Private VELIA adapter for official ZONOS3 C++ GGML server."""
import audioop,base64,hashlib,hmac,io,json,os,re,secrets,socket,struct,subprocess,threading,time,urllib.error,urllib.request,wave
from collections import OrderedDict
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import numpy as np
from huggingface_hub import snapshot_download

ROOT=Path("/data/zonos3")
REFERENCE=Path("/opt/velia/reference.wav").read_bytes()
REFERENCE_SHA=hashlib.sha256(REFERENCE).hexdigest()
LANGUAGES={x["code"] for x in json.loads(Path("/opt/velia/languages.json").read_text())["server"]}
LACI_DIR=Path("/opt/velia/laci_heads")
LACI_SUFFIX={"en_us":"","en_gb":"","fr_fr":"_fr","pt_br":"_pt","cmn":"_zh"}
LACI_LANGUAGES=set()

def laci_args():
    args=[]
    for lang in sorted(LANGUAGES):
        path=LACI_DIR/("zonos3_mini_heads"+LACI_SUFFIX.get(lang,"_"+lang)+".json")
        if not path.is_file():raise RuntimeError("missing_laci_heads_"+lang)
        args.extend(["--laci-heads",lang+"="+str(path)])
    return args
TOKEN=os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
NATIVE_TOKEN=secrets.token_hex(32)
NATIVE="http://127.0.0.1:1919"
LOCK=threading.Lock()
CACHE=OrderedDict()
SESSION=secrets.token_hex(24)
MAX_WAV=4*1024*1024
SERVER=None

def native(path,payload=None,timeout=120):
    req=urllib.request.Request(NATIVE+path,data=None if payload is None else json.dumps(payload).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+NATIVE_TOKEN,"X-TTS-Session-ID":SESSION})
    return urllib.request.urlopen(req,timeout=timeout)

def language(text,requested=None,hint=None):
    aliases={"en":"en_us","fr":"fr_fr","pt":"pt_br","zh":"cmn","nb":"no","fil":"tl"}
    if requested not in (None,"","auto"):
        code=aliases.get(requested,requested)
        if code not in LANGUAGES:raise ValueError("unsupported_language")
        return code
    if re.search(r"[\u3040-\u30ff]",text):return "ja"
    if re.search(r"[\uac00-\ud7af]",text):return "ko"
    if re.search(r"[\u4e00-\u9fff]",text):return "cmn"
    if re.search(r"[\u0400-\u04ff]",text):
        if re.search("[іїєґІЇЄҐ]",text):return "uk"
        if re.search("[ыэёЫЭЁ]",text):return "ru"
        if hint in {"ru","uk","bg"}:return hint
        if len(text.strip())<60:return "ru"
    import langid
    code=langid.classify(text)[0]
    return aliases.get(code,code) if aliases.get(code,code) in LANGUAGES else ("ru" if re.search(r"[\u0400-\u04ff]",text) else "en_us")

def ref_from(body):
    if body.get("reference_sha256")==REFERENCE_SHA and not body.get("reference_audio"):return REFERENCE
    if not isinstance(body.get("reference_audio"),str):raise ValueError("reference_required")
    raw=base64.b64decode(body["reference_audio"],validate=True)
    if len(raw)>MAX_WAV:raise ValueError("invalid_reference")
    with wave.open(io.BytesIO(raw),"rb") as w:
        if w.getnchannels() not in (1,2) or w.getsampwidth()!=2 or not 8000<=w.getframerate()<=48000 or not 1<=w.getnframes()/w.getframerate()<=20:raise ValueError("invalid_reference")
    return raw

def embedding(raw):
    sha=hashlib.sha256(raw).hexdigest()
    if sha in CACHE:
        CACHE.move_to_end(sha);return CACHE[sha]
    # Native session isolates cached references. Keep only embeddings, not
    # user audio in adapter state; cache has a hard bound and dies on restart.
    payload={"speaker_audio_base64":base64.b64encode(raw).decode(),"speaker_audio_name":"reference.wav","label":"VELIA"}
    with native("/v2/speakers",payload) as r:result=json.load(r)
    ident=result.get("id")
    if not ident:raise ValueError("speaker_registration_failed")
    with native("/v2/speakers/"+urllib.parse.quote(ident,safe="")+"/embedding") as r:result=json.load(r)
    emb=np.asarray(result["embedding"],dtype=np.float32)
    if emb.shape!=(192,) or not np.isfinite(emb).all():raise ValueError("invalid_embedding")
    buf=io.BytesIO();np.save(buf,emb,allow_pickle=False);encoded=base64.b64encode(buf.getvalue()).decode()
    CACHE[sha]=encoded
    if len(CACHE)>8:CACHE.popitem(last=False)
    return encoded

CONTROL_LIMITS={"identity.gender":(-2,2),"identity.age":(-2,2),"pitch.pitch":(-2,2),"pitch.pitch_range":(-2,2),"texture.soft":(0,4)}

def validate_controls(value):
    if not isinstance(value,dict) or len(value)>len(CONTROL_LIMITS):raise ValueError("invalid_controls")
    for k,v in value.items():
        if k not in CONTROL_LIMITS or type(v) not in (int,float) or not np.isfinite(v) or not CONTROL_LIMITS[k][0]<=v<=CONTROL_LIMITS[k][1]:raise ValueError("invalid_controls")
    return value

def request_for(text,lang,raw,seed,quality=False,controls=None):
    lang=language(text,lang)
    req={"text":text,"language":lang,"stream":True,"format":"pcm","seed":seed,
        "speaker_mode":"embedding","speaker_embedding_base64":embedding(raw),
        "stream_codebooks":10 if quality else 1,"stream_codebooks_scope":"first",
        "max_tokens":min(360,max(160,len(text)*3+45))}
    if lang in LACI_LANGUAGES:
        req["laci"]=True
        req["short_text"]="auto"
    if controls:req["controls"]=validate_controls(controls)
    return req

def pcm_chunks(request):
    start=time.monotonic();state=None;tail=b"";count=0;first=None
    with native("/v2/generate",request,timeout=180) as response:
        while True:
            chunk=response.read1(16384)
            if not chunk:break
            chunk=tail+chunk;size=len(chunk)//4*4;tail=chunk[size:]
            if not size:continue
            values=np.frombuffer(chunk[:size],dtype="<f4")
            if not np.isfinite(values).all():raise ValueError("invalid_audio")
            s16=np.rint(np.clip(values,-1,1)*32767).astype("<i2").tobytes()
            pcm,state=audioop.ratecv(s16,2,1,44100,48000,state)
            count+=len(pcm)
            if count>MAX_WAV-44:raise ValueError("audio_limit")
            if pcm:
                if first is None:
                    first=(time.monotonic()-start)*1000
                    print(f"ZONOS3_FIRST_PCM_MS={first:.0f}",flush=True)
                yield pcm
    if tail or count<9600:raise ValueError("empty_audio")
    elapsed=time.monotonic()-start
    print(f"ZONOS3_DONE lang={request['language']} elapsed_ms={elapsed*1000:.0f} audio_s={count/96000:.3f} rtf={elapsed/(count/96000):.3f}",flush=True)

def wav_bytes(pcm):
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000);w.writeframes(pcm)
    return out.getvalue()

def prepare():
    files=["gguf/backbone-ptq.gguf","gguf/zac-keep2.gguf","gguf/spk-encoder.gguf","gguf/steer.gguf"]
    snapshot_download("Zyphra/ZONOS3-Mini",revision="15fb29d",local_dir=ROOT,allow_patterns=files,max_workers=2)
    print("ZONOS3_WEIGHTS_READY",flush=True)
    g=ROOT/"gguf"
    env=dict(os.environ,ZONOS3_ACCESS_TOKEN=NATIVE_TOKEN)
    process=subprocess.Popen(["/usr/local/bin/zonos3-server",str(g/"backbone-ptq.gguf"),"--zac",str(g/"zac-keep2.gguf"),"--spk-encoder",str(g/"spk-encoder.gguf"),"--steer",str(g/"steer.gguf"),"--cpu","--host","127.0.0.1","--port","1919","--batch","1","--zac-threads","1","--max","360",*laci_args()],env=env)
    deadline=time.monotonic()+240
    while time.monotonic()<deadline:
        if process.poll() is not None:raise RuntimeError("native_process_exited")
        try:
            with native("/v2/health",timeout=2) as r:
                if json.load(r).get("status")=="ok":break
        except (OSError,ValueError):pass
        time.sleep(1)
    else:raise RuntimeError("native_not_ready")
    with native("/v2/capabilities",timeout=5) as response:
        supported=json.load(response).get("laci_languages",[])
    LACI_LANGUAGES.update(supported)
    if LACI_LANGUAGES!=LANGUAGES:raise RuntimeError("laci_languages_mismatch")
    print(f"ZONOS3_LACI_READY languages={len(LACI_LANGUAGES)}",flush=True)
    return process

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*args):pass
    def respond(self,status,body,kind="application/json"):
        self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health":
            if SERVER is None or SERVER.poll() is not None:return self.respond(503,b'{"ok":false}')
            return self.respond(200,json.dumps({"ok":True,"engine":"zonos3-mini","signature_ready":True,"pcm_stream":True,"language_tags":True,"voice_design_ready":True,"reference_prepare":True,"laci_languages":sorted(LACI_LANGUAGES),"bundled_reference_sha256":REFERENCE_SHA}).encode())
        self.respond(404,b'{"error":"not_found"}')
    def do_POST(self):
        stream=self.path=="/v1/audio/speech/stream"
        warm=self.path=="/v1/audio/prepare"
        if not warm and not stream and self.path!="/v1/audio/speech":return self.respond(404,b'{"error":"not_found"}')
        if not TOKEN or not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+TOKEN):return self.respond(401,b'{"error":"unauthorized"}')
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=6*1024*1024:raise ValueError("invalid_length")
            body=json.loads(self.rfile.read(n));text=body.get("input");seed=body.get("seed",42)
            raw=ref_from(body)
            if not warm:
                if not isinstance(text,str) or not text.strip() or len(text)>400 or type(seed)!=int or not 0<=seed<=2147483647:raise ValueError("invalid_request")
                lang=language(text,body.get("language"),body.get("language_hint"))
                controls=validate_controls(body.get("controls",{}))
        except (ValueError,TypeError,AttributeError,EOFError,wave.Error):return self.respond(400,b'{"error":"invalid_request"}')
        if not (LOCK.acquire(blocking=False) if warm else LOCK.acquire(timeout=8)):return self.respond(429,b'{"error":"generation_busy"}')
        headers=False
        try:
            if warm:
                start=time.monotonic();embedding(raw)
                print(f"ZONOS3_REFERENCE_READY_MS={(time.monotonic()-start)*1000:.0f}",flush=True)
                return self.respond(200,b'{"ok":true}')
            request=request_for(text,lang,raw,seed,body.get("quality") is True,controls)
            chunks=pcm_chunks(request)
            first=next(chunks)
            if stream:
                self.send_response(200);self.send_header("Content-Type","audio/wav");self.send_header("Cache-Control","no-store");self.send_header("Transfer-Encoding","chunked");self.send_header("Connection","close");self.end_headers();headers=True
                def emit(p):self.wfile.write(f"{len(p):x}\r\n".encode()+p+b"\r\n");self.wfile.flush()
                emit(struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",0x7fffffff,b"WAVE",b"fmt ",16,1,1,48000,96000,2,16,b"data",0x7fffffdb))
                emit(first)
                for chunk in chunks:emit(chunk)
                self.wfile.write(b"0\r\n\r\n");self.wfile.flush();self.close_connection=True
            else:self.respond(200,wav_bytes(first+b"".join(chunks)),"audio/wav")
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:
            print("ZONOS3_ERROR",type(exc).__name__,getattr(exc,"code",None),flush=True)
            if headers:
                self.close_connection=True
                try:self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            else:self.respond(502,b'{"error":"zonos3_generation_failed"}')
        finally:LOCK.release()
class Server(ThreadingHTTPServer):
    address_family=socket.AF_INET6
    daemon_threads=True
if __name__=="__main__":
    if not TOKEN:raise RuntimeError("missing_internal_token")
    assert language("Хорошо, я тебя слышу.","auto","ru")=="ru"
    assert language("Я тебе чую, привіт.","auto","ru")=="uk"
    assert language("Hello, how are you?","auto","ru")=="en_us"
    assert language("Merhaba, nasılsın?","auto","ru")=="tr"
    SERVER=prepare()
    for lang,phrase in (("ru","Привет! Я Велия."),("en_us","Hello, I am Velia."),("tr","Merhaba, ben Velia.")):
        start=time.monotonic()
        wav=wav_bytes(b"".join(pcm_chunks(request_for(phrase,lang,REFERENCE,42))))
        with wave.open(io.BytesIO(wav),"rb") as w:duration=w.getnframes()/w.getframerate()
        print(f"ZONOS3_SMOKE_OK lang={lang} total_ms={(time.monotonic()-start)*1000:.0f} audio_s={duration:.3f}",flush=True)
    sample=wav_bytes(b"".join(pcm_chunks(request_for("Привет! Я Велия.","ru",REFERENCE,42,True,{"texture.soft":1.0,"pitch.pitch_range":0.5}))))
    print("ZONOS3_STEERING_SMOKE_OK bytes="+str(len(sample)),flush=True)
    short=wav_bytes(b"".join(pcm_chunks(request_for("Поняла.","ru",REFERENCE,42,True))))
    print("ZONOS3_LACI_SHORT_SMOKE_OK bytes="+str(len(short)),flush=True)
    print("ZONOS3_HTTP_READY",flush=True)
    try:Server(("::",int(os.getenv("PORT","8080"))),Handler).serve_forever()
    finally:SERVER.terminate()

"""Local CPU worker: one model load, bounded private socket, idle exit."""
import sys
import os
import time
import io
import socket
import struct
from PIL import Image
import torch
from transformers import AutoProcessor, AutoModelForVision2Seq


def load(model_dir):
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    processor=AutoProcessor.from_pretrained(model_dir,local_files_only=True,trust_remote_code=False)
    model=AutoModelForVision2Seq.from_pretrained(model_dir,local_files_only=True,
        trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32,
        attn_implementation="eager").eval()
    if os.getenv("VELIA_VISION_INT8")=="1":
        model=torch.ao.quantization.quantize_dynamic(model,{torch.nn.Linear},dtype=torch.qint8,inplace=True).eval()
    return processor,model


def caption(raw,processor,model,detail=False):
    image=Image.open(io.BytesIO(raw)).convert("RGB")
    prompt=processor.apply_chat_template([{"role":"user","content":[{"type":"image"},
        {"type":"text","text":"Describe this image accurately. Start with prominent subjects, including animals or people if visible. Then describe the main objects, colors and positions. Only report clearly visible things; do not guess or invent objects. English, concise."}]}],add_generation_prompt=True)
    if not detail:
        prompt=processor.apply_chat_template([{"role":"user","content":[{"type":"image"},{"type":"text","text":"Accurately describe the visible scene and main subjects, animals, objects and colors. Do not guess. English, 1–3 sentences."}]}],add_generation_prompt=True)
    processor.image_processor.do_image_splitting=bool(detail)
    inputs=processor(text=prompt,images=[image],return_tensors="pt")
    with torch.inference_mode():
        generated=model.generate(**inputs,max_new_tokens=112 if detail else 64,do_sample=False,use_cache=True)
    answer=processor.batch_decode(generated[:,inputs["input_ids"].shape[1]:],skip_special_tokens=True)[0].strip()
    if not answer:
        raise ValueError("empty caption")
    return answer.encode("utf-8")


def receive(channel,n):
    result=bytearray()
    while len(result)<n:
        piece=channel.recv(n-len(result))
        if not piece:
            raise EOFError()
        result.extend(piece)
    return bytes(result)


def benchmark(model_dir):
    from PIL import ImageDraw
    import json
    image=Image.new("RGB",(768,512),"white")
    draw=ImageDraw.Draw(image)
    draw.rectangle((45,70,335,450),fill="red")
    draw.ellipse((430,120,700,390),fill="blue")
    out=io.BytesIO()
    image.save(out,format="PNG")
    raw=out.getvalue()
    processor,model=load(model_dir)
    result={}
    def measure(label,detail):
        start=time.monotonic()
        text=caption(raw,processor,model,detail).decode().lower()
        result[label+"_ms"]=int((time.monotonic()-start)*1000)
        result[label+"_ok"]="red" in text and "blue" in text
    measure("fast",False)
    measure("detail",True)
    try:
        model=torch.ao.quantization.quantize_dynamic(model,{torch.nn.Linear},dtype=torch.qint8,inplace=True).eval()
        measure("int8",False)
    except Exception:
        result["int8_ok"]=False
        result["int8_ms"]=None
    print(json.dumps(result),flush=True)
    return 0


def main():
    model_dir=sys.argv[1]
    if len(sys.argv)==3 and sys.argv[2]=="--benchmark":
        return benchmark(model_dir)
    if len(sys.argv)!=4 or sys.argv[2]!="--socket":
        return 2
    with socket.socket(fileno=int(sys.argv[3])) as channel:
        channel.settimeout(180)
        processor,model=load(model_dir)
        while True:
            try:
                size=struct.unpack("!I",receive(channel,4))[0]
                if size>8*1024*1024:
                    return 2
                detail=receive(channel,1)==b"\x01"
                if size==0:
                    channel.sendall(struct.pack("!I",5)+b"ready")
                    continue
                raw=receive(channel,size)
                answer=caption(raw,processor,model,detail)
                channel.sendall(struct.pack("!I",len(answer))+answer)
                del raw,answer
            except (EOFError,TimeoutError,BrokenPipeError,ConnectionResetError):
                return 0


if __name__=="__main__":
    raise SystemExit(main())

"""Build-time lossless safetensors re-sharding; avoid Railway 8 GiB layer limit."""
import json, struct, shutil
from pathlib import Path
from huggingface_hub import snapshot_download

MODEL="OpenMOSS-Team/MOSS-TTS-Local-Transformer-v1.5"
CODEC="OpenMOSS-Team/MOSS-Audio-Tokenizer-v2"
root=Path("/stage")
meta=root/"model-meta";meta.mkdir(parents=True)
src=Path("/tmp/model")
snapshot_download(MODEL,revision="d6c6076c164060c822fbc6ef9fce409cb5f99cc6",local_dir=src,allow_patterns=["*.json","*.py","*.txt","*.jinja","*.safetensors","README.md","LICENSE"])
for file in src.iterdir():
    if file.is_file() and file.suffix!=".safetensors":shutil.copy2(file,meta/file.name)
path=src/"model.safetensors"
with path.open("rb") as f:
    header_size=struct.unpack("<Q",f.read(8))[0]
    original=json.loads(f.read(header_size))
    metadata=original.pop("__metadata__",{"format":"pt"})
    ordered=sorted(original,key=lambda name:original[name]["data_offsets"][0])
    groups=[[]];size=0
    for name in ordered:
        a,b=original[name]["data_offsets"];length=b-a
        if groups[-1] and size+length>3_000_000_000:
            groups.append([]);size=0
        groups[-1].append(name);size+=length
    assert len(groups)<=6
    weight_map={};total=0
    for idx in range(6):
        directory=root/f"model-part-{idx+1}";directory.mkdir()
        if idx>=len(groups):
            (directory/f"empty-{idx+1}").touch();continue
        group=groups[idx]
        name=f"model-{idx+1:05d}-of-{len(groups):05d}.safetensors"
        h={"__metadata__":metadata};offset=0
        for k in group:
            item=original[k];a,b=item["data_offsets"]
            h[k]={**item,"data_offsets":[offset,offset+b-a]}
            offset+=b-a;weight_map[k]=name
        assert offset<7_500_000_000
        raw=json.dumps(h,separators=(",",":")).encode()
        raw+=b" "*((-len(raw))%8)
        with (directory/name).open("wb") as out:
            out.write(struct.pack("<Q",len(raw)));out.write(raw)
            for k in group:
                a,b=original[k]["data_offsets"];f.seek(8+header_size+a);remaining=b-a
                while remaining:
                    chunk=f.read(min(8*1024*1024,remaining))
                    if not chunk:raise IOError("truncated weights")
                    out.write(chunk);remaining-=len(chunk)
        total+=offset
    (meta/"model.safetensors.index.json").write_text(json.dumps({"metadata":{"total_size":total},"weight_map":weight_map}))
assert len(weight_map)==len(original)
shutil.rmtree(src)
codec=root/"codec-meta";codec.mkdir()
snapshot_download(CODEC,revision="f6e20e543b33d2c252a7ef71bdf8aa71e5ff9169",local_dir=codec,allow_patterns=["*.json","*.py","LICENSE","README.md"])
for i in range(1,4):
    folder=root/f"codec-part-{i}";folder.mkdir()
    snapshot_download(CODEC,revision="f6e20e543b33d2c252a7ef71bdf8aa71e5ff9169",local_dir=folder,allow_patterns=[f"model-{i:05d}-of-00003.safetensors"])
    shutil.rmtree(folder/".cache",ignore_errors=True)
shutil.rmtree(codec/".cache",ignore_errors=True)
print("VELIA_LOCAL_V15_WEIGHTS_SHARDED",len(groups),total,flush=True)

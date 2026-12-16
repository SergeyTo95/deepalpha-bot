"""Pinned assets and redistributed licenses for the opt-in speaker worker."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parent
out = Path(sys.argv[1])
seg = "https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/9403a6902bb58e3d5ae8c7e77c3422de279db2e0"
emb = "https://huggingface.co/moeru-ai/sherpaw-campplus-zh-en-advanced/resolve/5fc23543ac94200ae77514cf1c40596c5d70f6e8"


def get(url, digest, limit):
    with urlopen(Request(url, headers={"User-Agent": "VELIA-build"}), timeout=55) as r:
        data = r.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != digest:
        raise ValueError("Speaker asset checksum mismatch")
    return data


(out / "voice-speaker-segment.onnx").write_bytes(get(seg + "/model.onnx", "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079", 5992913))
(out / "voice-speaker-embedding.onnx").write_bytes(get(emb + "/install/bin/wasm/preload.data", "aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2", 28281164))
package = root / "node_modules/@sherpaw/speaker-diarization"
shutil.copyfile(package / "dist/prebuilt/sherpa-onnx-wasm-main-speaker-diarization.wasm", out / "voice-speaker-runtime.wasm")
(out / "voice-speaker-LICENSES.txt").write_bytes(b"\n\n".join([
    b"Sherpa / Sherpaw", (package / "LICENSE").read_bytes(),
    b"Pyannote segmentation model", get(seg + "/LICENSE", "14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba", 32768),
    b"CAM++ packaged embedding model", get(emb + "/LICENSE", "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4", 32768),
]))

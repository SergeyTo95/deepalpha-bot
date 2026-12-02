"""Copy pinned local-inference assets and license notices into the web release."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DIST = Path(sys.argv[1])
ORT = ROOT / "node_modules/onnxruntime-web/dist"
DIST.mkdir(parents=True, exist_ok=True)
SILERO = "https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2"
SMART = "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93"
ORT_TAG = "https://cdn.jsdelivr.net/gh/microsoft/onnxruntime@v1.22.0"


def fetch(url, digest, limit):
    with urlopen(Request(url, headers={"User-Agent": "VELIA-build"}), timeout=50) as response:
        data = response.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != digest:
        raise ValueError(f"voice asset integrity check failed: {url}")
    return data


for name, url, digest, limit in (
    ("voice-turn-speech.onnx", f"{SILERO}/src/silero_vad/data/silero_vad.onnx",
     "2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f", 3000000),
    ("voice-turn-end.onnx", f"{SMART}/smart-turn-v3.2-cpu.onnx",
     "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f", 10000000),
):
    (DIST / name).write_bytes(fetch(url, digest, limit))

for ext in ("wasm", "mjs"):
    shutil.copyfile(ORT / f"ort-wasm-simd-threaded.{ext}", DIST / f"voice-turn-runtime.{ext}")

notices = []
for label, url, digest in (
    ("Silero VAD (MIT)", f"{SILERO}/LICENSE",
     "2e63e9a38b6e8fc0c7bc37ce174caca1862870856c6daf5697cfb785e925520b"),
    ("Smart Turn v3.2 (BSD-2-Clause)", "https://raw.githubusercontent.com/pipecat-ai/smart-turn/main/LICENSE",
     "0d66364067f678c08586ebb60a16a2aed4fa081ec11057df35585759ce0e774f"),
    ("ONNX Runtime Web (MIT)", f"{ORT_TAG}/LICENSE",
     "2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c"),
    ("ONNX Runtime Third-Party Notices", f"{ORT_TAG}/ThirdPartyNotices.txt",
     "e9e90971a8e75a9a8ac0c6412e29c1202d079998389915aa485f46c816c3b4cc"),
):
    notices += [label.encode(), b"\n", fetch(url, digest, 500000), b"\n\n"]
(DIST / "voice-turn-LICENSES.txt").write_bytes(b"".join(notices))

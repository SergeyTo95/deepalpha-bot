"""Apply a bounded one-entry reference encoding cache to the pinned VoxCPM2 runtime."""
from pathlib import Path

root = Path("/src/tools/omni/voxcpm2")
header = root / "voxcpm2_runtime.h"
source = root / "voxcpm2_runtime.cpp"

def once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError("Pinned source mismatch: " + old[:100])
    return text.replace(old, new, 1)

h = header.read_text()
h = once(h, "    } cached_front_half;\n", """    } cached_front_half;
    // One exact-match reference cache, bounded to 20 seconds at 48 kHz.
    std::vector<float> cached_reference_wav;
    std::vector<float> cached_reference_features;
    int cached_reference_sr = 0;
""")
s = source.read_text()
anchor = "    const int          actual_sample_rate = sample_rate > 0 ? sample_rate : audio_vae.config.sample_rate;\n"
s = once(s, anchor, anchor + """    if (!cached_reference_features.empty() && cached_reference_sr == actual_sample_rate &&
            cached_reference_wav == reference_wav) {
        LOG_INF("VoxCPM2Runtime: reference encoding cache hit\\n");
        return cached_reference_features;
    }
""")
anchor = "    auto result = tensor_to_vector(patch_major);\n    ggml_gallocr_free(galloc);\n    return result;"
s = once(s, anchor, """    auto result = tensor_to_vector(patch_major);
    ggml_gallocr_free(galloc);
    if (!result.empty() && reference_wav.size() <= 960000) {
        cached_reference_wav = reference_wav;
        cached_reference_features = result;
        cached_reference_sr = actual_sample_rate;
    }
    return result;""")
s = once(s, "void VoxCPM2Runtime::free() {\n", """void VoxCPM2Runtime::free() {
    cached_reference_wav.clear();
    cached_reference_features.clear();
    cached_reference_sr = 0;
""")
header.write_text(h)
source.write_text(s)


# This private worker accepts <=400 characters, <=20 seconds of reference
# audio and <=200 generated patches through the gateway. 8192 positions
# preserve a large safety margin while reducing allocation/clearing of KV.
llm = root / "voxcpm2_llm.cpp"
llm.write_text(once(llm.read_text(),
    "cparams_local.n_ctx       = 32768;",
    "cparams_local.n_ctx       = 8192;"))
source.write_text(once(source.read_text(),
    "config.max_length     = 32768;",
    "config.max_length     = 8192;"))

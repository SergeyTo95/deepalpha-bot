"""Experimental V3 Q4 CPU path; same reference, pinned graphs, no live chat."""
import io
import time
import hashlib
import wave
from pathlib import Path
import numpy as np
import onnxruntime as ort
import soundfile as sf
from scipy.signal import resample_poly
from tokenizers import Tokenizer
from math import gcd
import perth

class Q4Engine:
    sr=24000
    def __init__(self,root,threads,normalize):
        self.normalize=normalize
        root=Path(root)
        self.tokenizer=Tokenizer.from_file(str(root/"tokenizer.json"))
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=threads
        opts.inter_op_num_threads=1
        opts.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.add_session_config_entry("session.intra_op.allow_spinning","0")
        opts.add_session_config_entry("session.inter_op.allow_spinning","0")
        def session(name):
            return ort.InferenceSession(str(root/"onnx"/(name+".onnx")),sess_options=opts,providers=["CPUExecutionProvider"])
        self.encoder=session("speech_encoder")
        self.embed=session("embed_tokens")
        self.lm=session("language_model_q4")
        self.decoder=session("conditional_decoder")
        self.watermarker=perth.PerthImplicitWatermarker()
        self.public=None

    def generate(self,text,raw,language,seed,public=False):
        started=time.monotonic()
        if language not in ("ru","en","tr","de","fr","es","it","pt","ar","da","el","fi","hi","ms","nl","no","pl","sv","sw"):
            raise ValueError("q4_language_unqualified")
        if public and self.public is not None:
            cond,prompt,speaker,features=self.public
        else:
            ref,rate=sf.read(io.BytesIO(raw),dtype="float32",always_2d=True)
            ref=ref.mean(axis=1)
            if rate!=24000:
                g=gcd(rate,24000)
                ref=resample_poly(ref,24000//g,rate//g).astype(np.float32)
            cond,prompt,speaker,features=self.encoder.run(None,{"audio_values":ref[None,:]})
            if public:self.public=(cond,prompt,speaker,features)
        print(f"CHATTERBOX_Q4_CONDITION_MS={(time.monotonic()-started)*1000:.0f}",flush=True)
        text=self.normalize(text) if language=="ru" else text
        ids=np.array([self.tokenizer.encode(f"[{language}]{text}").ids],dtype=np.int64)
        if not ids.size:raise ValueError("empty_tokens")
        pos=np.where(ids>=6561,0,np.arange(ids.shape[1])[None,:]-1).astype(np.int64)
        def embedding(ids,pos):
            return self.embed.run(None,{"input_ids":ids,"position_ids":pos,"exaggeration":np.array([0.5],np.float32)})[0]
        emb=np.concatenate((cond,embedding(ids,pos)),axis=1)
        cache_names=[x.name for x in self.lm.get_inputs() if x.name.startswith("past_key_values.")]
        if len(cache_names)!=60:raise ValueError("unexpected_kv_contract")
        cache={name:np.zeros((1,16,0,64),dtype=np.float32) for name in cache_names}
        mask=np.ones((1,emb.shape[1]),dtype=np.int64)
        generated=[]
        t3=time.monotonic()
        # Greedy decoding is intentional for first Q4 intelligibility comparison.
        # Never silently truncate: fail if EOS is not produced within the bound.
        for step in range(1000):
            outputs=self.lm.run(None,{"inputs_embeds":emb,"attention_mask":mask,**cache})
            logits=outputs[0][0,-1,:].copy()
            if generated:
                unique=np.unique(generated)
                logits[unique]=np.where(logits[unique]<0,logits[unique]*1.2,logits[unique]/1.2)
            # Keep the speech vocabulary and EOS only; reject BOS/invalid tokens.
            logits[6561]=-np.inf
            logits[6563:]=-np.inf
            token=int(np.argmax(logits))
            if token==6562:break
            generated.append(token)
            cache=dict(zip(cache_names,outputs[1:]))
            mask=np.concatenate((mask,np.ones((1,1),dtype=np.int64)),axis=1)
            emb=embedding(np.array([[token]],np.int64),np.array([[step+1]],np.int64))
        else:raise ValueError("speech_eos_missing")
        if not generated:raise ValueError("empty_speech")
        print(f"CHATTERBOX_Q4_T3_MS={(time.monotonic()-t3)*1000:.0f} tokens={len(generated)}",flush=True)
        decode=time.monotonic()
        tokens=np.concatenate((prompt,np.array([generated],np.int64)),axis=1)
        pcm=np.asarray(self.decoder.run(None,{"speech_tokens":tokens,"speaker_embeddings":speaker,"speaker_features":features})[0],dtype=np.float32).reshape(-1)
        if pcm.size>960:pcm=pcm[:-960]
        pcm=self.watermarker.apply_watermark(pcm,sample_rate=self.sr)
        print(f"CHATTERBOX_Q4_DECODER_MS={(time.monotonic()-decode)*1000:.0f}",flush=True)
        return np.asarray(pcm,dtype=np.float32)

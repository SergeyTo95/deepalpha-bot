"""Experimental V3 Q4 CPU path; same reference, pinned graphs, no live chat."""
import io
import time
import hashlib
import wave
import re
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
        self.cache_names=[f"past_key_values.{i}.{kv}" for i in range(30) for kv in ("key","value")]
        self.output_names=["logits"]+[name.replace("past_key_values.","present.",1) for name in self.cache_names]
        if not set(self.cache_names).issubset({x.name for x in self.lm.get_inputs()}) or not set(self.output_names).issubset({x.name for x in self.lm.get_outputs()}):
            raise ValueError("unexpected_kv_contract")

    def condition(self,raw,public=False):
        started=time.monotonic()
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
        return cond,prompt,speaker,features

    def generate(self,text,raw,language,seed,public=False,emit=None,combined=True):
        if language not in ("ru","en","tr","de","fr","es","it","pt","ar","da","el","fi","hi","ms","nl","no","pl","sv","sw"):
            raise ValueError("q4_language_unqualified")
        cond,prompt,speaker,features=self.condition(raw,public)
        # Short clauses reduce autoregressive runaway. The ONNX export has
        # no native alignment analyzer and no validated Russian WER result.
        text=" ".join(text.split())
        clauses=re.split(r"(?<=[.!?…;])\s+|(?<=[,:])\s+",text)
        segments=[]
        for clause in clauses:
            words=clause.split()
            part=""
            for word in words:
                if part and len(part)+len(word)>100:
                    segments.append(part)
                    part=""
                part=(part+" "+word).strip()
            if part:segments.append(part)
        if not segments:raise ValueError("empty_speech")
        rng=np.random.default_rng(seed)
        pieces=[]
        all_codes=[]
        deadline=time.monotonic()+90
        pause=np.zeros(int(self.sr*0.12),np.float32)
        def decode(codes):
            started=time.monotonic()
            tokens=np.concatenate((prompt,np.array([codes],np.int64)),axis=1)
            pcm=np.asarray(self.decoder.run(None,{"speech_tokens":tokens,"speaker_embeddings":speaker,"speaker_features":features})[0],dtype=np.float32).reshape(-1)
            pcm=pcm[:max(0,(len(codes)-1)*960)]
            if pcm.size==0 or not np.isfinite(pcm).all():raise ValueError("invalid_audio")
            print(f"CHATTERBOX_Q4_DECODER_MS={(time.monotonic()-started)*1000:.0f} tokens={len(codes)}",flush=True)
            return pcm
        def mark(pcm):
            started=time.monotonic()
            pcm=np.asarray(self.watermarker.apply_watermark(pcm,sample_rate=self.sr),dtype=np.float32).reshape(-1)
            if not pcm.size or not np.isfinite(pcm).all():raise ValueError("invalid_audio")
            print(f"CHATTERBOX_Q4_WATERMARK_MS={(time.monotonic()-started)*1000:.0f}",flush=True)
            return pcm
        for index,segment in enumerate(segments):
            if not segment.endswith((".", "!", "?", "…", ",", ";", ":")):segment+="."
            plain=segment.replace("\u0301","")
            marked=self.normalize(segment) if language=="ru" else segment
            # Retry a different token sequence even when text was already accented.
            attempts=[(marked,0.0),(plain,0.65)]
            t3=time.monotonic()
            for attempt,(candidate,temperature) in enumerate(attempts):
                try:
                    generated=self.decode_tokens(candidate,language,cond,rng,temperature,deadline)
                    break
                except ValueError as exc:
                    if str(exc) not in ("speech_eos_missing","empty_speech","invalid_speech_token") or attempt==len(attempts)-1:
                        raise
                    print("CHATTERBOX_Q4_RETRY_SAMPLED",flush=True)
            print(f"CHATTERBOX_Q4_T3_MS={(time.monotonic()-t3)*1000:.0f} tokens={len(generated)} segment={index+1}/{len(segments)}",flush=True)
            all_codes.extend(generated)
            if emit is not None:
                pcm=mark(decode(generated))
                if index:pcm=np.concatenate((pause,pcm))
                emit(pcm)
                pieces.append(pcm)
            elif not combined:
                pieces.append(decode(generated))
        if emit is not None:
            return np.concatenate(pieces)
        if combined:
            # One decoder pass with one speaker prompt, not N repeated prompts.
            # Experimental: compare pronunciation and transitions with segmented mode.
            pcm=decode(all_codes)
        else:
            pcm=np.concatenate([v for i,piece in enumerate(pieces) for v in ((pause,piece) if i else (piece,))])
        return mark(pcm)

    def decode_tokens(self,text,language,cond,rng,temperature,deadline):
        ids=np.array([self.tokenizer.encode(f"[{language}]{text}").ids],dtype=np.int64)
        if not ids.size or ids.shape[1]<3 or ids[0,-2:].tolist()!=[6561,6561]:
            raise ValueError("unexpected_tokenizer_contract")
        pos=np.where(ids>=6561,0,np.arange(ids.shape[1])[None,:]-1).astype(np.int64)
        def embedding(ids,pos):
            return self.embed.run(None,{"input_ids":ids,"position_ids":pos,"exaggeration":np.array([0.5],np.float32)})[0]
        emb=np.concatenate((cond,embedding(ids,pos)),axis=1)
        cache={name:np.zeros((1,16,0,64),dtype=np.float32) for name in self.cache_names}
        mask=np.ones((1,emb.shape[1]),dtype=np.int64)
        generated=[]
        seen={6561}
        budget=min(450,max(110,len(text)*4+70))
        for step in range(budget):
            if time.monotonic()>deadline:raise ValueError("q4_time_budget")
            outputs=self.lm.run(self.output_names,{"inputs_embeds":emb,"attention_mask":mask,**cache})
            logits=outputs[0][0,-1,:].copy()
            if not np.isfinite(logits).all():raise ValueError("nonfinite_logits")
            unique=np.fromiter(seen,dtype=np.int64)
            logits[unique]=np.where(logits[unique]<0,logits[unique]*1.2,logits[unique]/1.2)
            # Only valid audio codes or STOP; prevent special-token loops.
            logits[6561]=-np.inf
            logits[6563:]=-np.inf
            if temperature>0:
                top=np.argpartition(logits,-40)[-40:]
                scores=logits[top].astype(np.float64)/temperature
                probs=np.exp(scores-scores.max())
                token=int(rng.choice(top,p=probs/probs.sum()))
            else:
                token=int(np.argmax(logits))
            if token==6562:
                if len(generated)<5:raise ValueError("empty_speech")
                # Only audio codes are valid decoder inputs, never special ids.
                result=[v for v in generated if 0<=v<6561]
                if not result:raise ValueError("empty_speech")
                return result
            generated.append(token)
            seen.add(token)
            cache=dict(zip(self.cache_names,outputs[1:]))
            mask=np.concatenate((mask,np.ones((1,1),dtype=np.int64)),axis=1)
            emb=embedding(np.array([[token]],np.int64),np.array([[step+1]],np.int64))
            if (step+1)%100==0:
                print(f"CHATTERBOX_Q4_PROGRESS tokens={step+1} budget={budget}",flush=True)
        print(f"CHATTERBOX_Q4_EOS_MISSING tokens={len(generated)} budget={budget}",flush=True)
        raise ValueError("speech_eos_missing")

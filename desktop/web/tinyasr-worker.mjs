// TinyASR runtime glue based on dkaraush/tinyasr (Apache-2.0), ded454fb.
// No API requests. Only GETs to versioned, same-origin, immutable assets.
// The worker never posts audio, and is terminated on cancellation or timeout.
const prefix='/web/tinyasr-ded454fb-';
const pack={en:'en-ru-uk',ru:'en-ru-uk',uk:'en-ru-uk',tr:'tr-az',az:'tr-az',fr:'fr-de',de:'fr-de',es:'en-es-it-pt',it:'en-es-it-pt',pt:'en-es-it-pt'};
let x,m=0,current='',vad,para,working=false;
const progress=(stage,percent=0)=>postMessage({type:'progress',stage,percent});
async function bytes(name,gzip=false){
 const r=await fetch(prefix+name,{credentials:'same-origin',cache:'force-cache',redirect:'error'});
 if(!r.ok)throw Error('local_unavailable');
 if(gzip)return new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
 return new Uint8Array(await r.arrayBuffer());
}
const mem=()=>new Uint8Array(x.memory.buffer);
function str(p){if(!p)return '';const b=mem();let e=p;while(e<b.length&&b[e])e++;return new TextDecoder().decode(b.subarray(p,e));}
function put(b){const p=x.tinyasr_alloc(b.byteLength);if(!p)throw Error('local_unavailable');mem().set(b,p);return [p,b.byteLength];}
function free(a){x.tinyasr_dealloc(...a);}
function cstr(value){return put(new TextEncoder().encode(value+'\0'));}
function pcmAddress(pcm){return put(new Uint8Array(pcm.buffer,pcm.byteOffset,pcm.byteLength));}
async function init(){
 if(x)return;
 progress('loading');
 const [wasm,v,p]=await Promise.all([bytes('relaxed.wasm'),bytes('silero_vad.onnx.bin',true),bytes('tinypar.tpar.bin',true)]);
 const use=WebAssembly.validate(wasm)?wasm:await bytes('baseline.wasm');
 x=(await WebAssembly.instantiate(use,{env:{now:()=>performance.now()/1000}})).instance.exports;
 vad=v;para=p;
}
async function detect(pcm){
 progress('language');
 const a=put(await bytes('tinylid.bin',true));let lid=0;
 try{
  lid=x.tinylid_load(...a);if(!lid)throw Error('local_unavailable');
  const v=put(vad);try{x.tinylid_set_vad(lid,...v);}finally{free(v);}
  // Consider at most the first minute, and classify only the detected speech.
  const clip=pcm.subarray(0,960000),input=pcmAddress(clip),out=put(new Uint8Array(clip.length*4));
  const n=x.tinylid_num_languages(lid),probs=put(new Uint8Array(n*4));
  try{
   const count=Number(x.tinylid_speech(lid,input[0],clip.length,out[0]));
   if(!Number.isSafeInteger(count)||count<16000||count>clip.length)throw Error('local_language_unclear');
   if(x.tinylid_predict(lid,out[0],Math.min(count,480000),16000,0,probs[0])!==0)throw Error('local_language_unclear');
   const p=new Float32Array(x.memory.buffer,probs[0],n);let best=0;for(let i=1;i<n;i++)if(p[i]>p[best])best=i;
   const lang=str(x.tinylid_language(lid,best));
   if(!(p[best]>=0.62)||!Object.hasOwn(pack,lang))throw Error(Object.hasOwn(pack,lang)?'local_language_unclear':'local_language');
   return lang;
  }finally{free(input);free(out);free(probs);}
 }finally{free(a);if(lid)x.tinylid_free(lid);}
}
async function load(language){
 const file=pack[language];if(!file)throw Error('local_language');
 if(m&&current===file)return;
 if(m){x.tinyasr_free(m);m=0;current='';}
 progress('loading');
 const a=put(await bytes(file+'.tzf.bin',true)),v=put(vad),err=put(new Uint8Array(512));
 try{m=x.tinyasr_load(a[0],a[1],v[0],v[1],err[0],512);}
 finally{free(a);free(v);free(err);}
 if(!m)throw Error('local_unavailable');
 const p=put(para),pe=put(new Uint8Array(256));
 try{x.tinyasr_set_para(m,p[0],p[1],pe[0],256);}finally{free(p);free(pe);}
 current=file;
}
function resultFromWords(words,duration,language){
 let text='',part='',start=null,end=null,segments=[];
 function flush(){
  const clean=part.trim();
  if(clean&&start!==null&&end>start&&segments.length<1000)segments.push({text:clean,start,end});
  part='';start=null;end=null;
 }
 for(const w of words){
  if(typeof w.text!=='string')continue;
  if(/^\s*$/u.test(w.text)){flush();text+='\n\n';continue;}
  const join=w.join===true,sep=text&&!/\s$/u.test(text)&&!join?' ':'';
  text+=sep+w.text;part+=(part&&!join?' ':'')+w.text;
  if(Number.isFinite(w.start)&&Number.isFinite(w.end)&&w.start>=0&&w.end>w.start&&w.end<=duration+0.2){
   start??=Math.min(duration,w.start);end=Math.min(duration,w.end);
  }
  if(part.length>=250||/[.!?。！？]$/u.test(w.text))flush();
  if(text.length>30000)throw Error('local_duration');
 }
 flush();return {text:text.trim(),segments,duration_seconds:duration,language,local:true,ok:true};
}
async function recognize(pcm,language){
 await init();language=language||await detect(pcm);await load(language);
 const l=cstr(language),err=put(new Uint8Array(512));let f=0;
 try{f=x.tinyasr_file_new(m,l[0],1,err[0],512);}finally{free(l);free(err);}
 if(!f)throw Error('local_unavailable');
 const words=[],duration=pcm.length/16000;let last=-1;
 function drain(){for(let r;(r=x.tinyasr_file_next(f));){const next=JSON.parse(str(r));if(!Array.isArray(next)||words.length+next.length>20000)throw Error('local_duration');words.push(...next);}}
 try{
  for(let i=0;i<pcm.length;i+=80000){
   const chunk=pcm.subarray(i,Math.min(i+80000,pcm.length)),a=pcmAddress(chunk);
   try{x.tinyasr_file_push(f,a[0],chunk.length);}finally{free(a);}
   drain();const p=Math.round(i/pcm.length*100);if(p!==last){last=p;progress('recognizing',p);}
  }
  x.tinyasr_file_finish(f);drain();return resultFromWords(words,duration,language);
 }finally{x.tinyasr_file_free(f);}
}
self.onmessage=async({data})=>{
 if(working)return;working=true;
 try{
  if(!(data.pcm instanceof Float32Array)||data.pcm.length<1600||data.pcm.length>4800000||typeof data.language!=='string'||data.language&&!Object.hasOwn(pack,data.language))throw Error('local_invalid_audio');
  const result=await recognize(data.pcm,data.language);postMessage({type:'result',result});
 }catch(e){postMessage({type:'error',code:/^local_[a-z_]+$/.test(e?.message)?e.message:'local_unavailable'});}
 finally{working=false;}
};

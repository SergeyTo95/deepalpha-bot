// Small, pinned adapter for the Tesseract.js 6.0.1 browser worker.
// Only receives the selected JPEG crop; all model files are immutable same-origin assets.
const ASSETS='/web/page-ocr-v1/';
export const OCR_LANGS=[['rus','Русский'],['eng','English'],['tur','Türkçe']];
export function defaultOCRLanguage(language=''){
  return /^ru(?:-|$)/i.test(language)?'rus':/^tr(?:-|$)/i.test(language)?'tur':'eng';
}

export async function scanPageEvidence(file,{language='eng',signal,workerFactory=path=>new Worker(path),origin=location.origin,timeout=45000}={}){
  if(file?.type!=='image/jpeg'||!file.size||file.size>2*1024*1024||!OCR_LANGS.some(([key])=>key===language))throw Error('invalid_scan');
  if(signal?.aborted)throw signal.reason;
  const worker=workerFactory(ASSETS+'worker.min.js');
  let rejectPending=null,sequence=0,stopped=null;
  const stop=reason=>{stopped=reason;const reject=rejectPending;rejectPending=null;worker.terminate();reject?.(reason);};
  const abort=()=>stop(signal?.reason||Error('scan_aborted'));
  const expires=setTimeout(()=>stop(Error('scan_timeout')),timeout);
  signal?.addEventListener('abort',abort,{once:true});
  function step(action,payload,transfer=[]){
    if(stopped)throw stopped;
    if(signal?.aborted)throw signal.reason;
    const jobId='scan-'+(++sequence);
    return new Promise((resolve,reject)=>{
      rejectPending=reject;
      worker.onmessage=({data})=>{
        if(data?.jobId!==jobId||data.action!==action||data.workerId!=='velia-page-ocr')return;
        if(data.status==='resolve'){rejectPending=null;resolve(data.data);}
        if(data.status==='reject'){rejectPending=null;reject(Error('scan_failed'));}
      };
      worker.onerror=()=>{rejectPending=null;reject(Error('scan_worker_failed'));};
      worker.onmessageerror=worker.onerror;
      worker.postMessage({workerId:'velia-page-ocr',jobId,action,payload},transfer);
    });
  }
  try{
    // Absolute URLs avoid worker-relative resolution and disable vendor CDN defaults.
    const assets=new URL(ASSETS,origin).href;
    await step('load',{options:{corePath:assets,lstmOnly:true,logging:false}});
    await step('loadLanguage',{langs:language,options:{langPath:assets,gzip:true,lstmOnly:true,cacheMethod:'none'}});
    await step('initialize',{langs:language,oem:1,config:{}});
    await step('setParameters',{params:{tessedit_pageseg_mode:'11'}});
    const buffer=await file.arrayBuffer();
    const value=await step('recognize',{image:new Uint8Array(buffer),options:{},output:{blocks:true,text:false}},[buffer]);
    return value?.blocks;
  } finally{
    clearTimeout(expires);signal?.removeEventListener('abort',abort);worker.terminate();
  }
}

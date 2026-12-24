// Tesseract.js 6.0.1's shipped worker protocol. Direct ownership of the
// dedicated worker allows definite termination even during initialization.
// The worker's own CSP only permits same-origin assets, never a CDN.
const LANGUAGES=new Set(['eng','rus','tur']);
const PIXEL_LIMIT=2500000;
const TIME_LIMIT=120000;
const PAGE_LIMIT=3;
const MAX_BYTES=8*1024*1024;
export function validOcrSelection(pages,missing,language){
  return LANGUAGES.has(language)&&Array.isArray(pages)&&pages.length>0&&pages.length<=PAGE_LIMIT&&new Set(pages).size===pages.length&&pages.every(p=>Number.isSafeInteger(p)&&p>=1&&p<=12&&missing.includes(p));
}
function job(worker,action,payload,signal,progress){
  signal.throwIfAborted();
  const jobId='document-'+action+Math.random().toString(36).slice(2);
  return new Promise((resolve,reject)=>{
    function clean(){worker.removeEventListener('message',onMessage);worker.removeEventListener('error',onError);signal.removeEventListener('abort',onAbort);}
    const fail=error=>{clean();reject(error);};
    const onAbort=()=>fail(signal.reason||Error('Cancelled.'));
    const onError=()=>fail(Error('OCR engine unavailable.'));
    const onMessage=({data})=>{
      if(data?.jobId!==jobId||data.action!==action)return;
      if(data.status==='progress'){progress(action,Number(data.data?.progress)||0);return;}
      if(data.status==='reject'){fail(Error('OCR step could not finish.'));return;}
      if(data.status==='resolve'){clean();resolve(data.data);}
    };
    worker.addEventListener('message',onMessage);worker.addEventListener('error',onError);signal.addEventListener('abort',onAbort,{once:true});
    try{worker.postMessage({workerId:'velia-doc-ocr',jobId,action,payload});}catch(error){fail(error);}
  });
}
export async function recognizeDocumentPages(file,pages,missing,language,{signal,progress=()=>{},loadPdf=()=>import('/web/pdf-engine.mjs'),createWorker=()=>new Worker('/web/document-ocr-worker.js')}={}){
  if(file?.type!=='application/pdf'||file.size>MAX_BYTES||await file.slice(0,5).text()!=='%PDF-'||!validOcrSelection(pages,missing,language))throw Error('Select 1–3 available scan pages and an OCR language.');
  const budget=new AbortController(),timer=setTimeout(()=>budget.abort(Error('OCR time limit reached.')),TIME_LIMIT);
  const stopped=signal?AbortSignal.any([signal,budget.signal]):budget.signal;
  let worker,task,render;
  const onAbort=()=>{worker?.terminate();render?.cancel();task?.destroy().catch(()=>{});};
  stopped.addEventListener('abort',onAbort,{once:true});
  try{
    stopped.throwIfAborted();
    const pdf=await loadPdf();stopped.throwIfAborted();
    pdf.GlobalWorkerOptions.workerSrc='/web/pdf-worker.mjs';
    const data=new Uint8Array(await file.arrayBuffer());stopped.throwIfAborted();
    task=pdf.getDocument({data,isEvalSupported:false,useWasm:false,disableFontFace:true,useSystemFonts:true,maxImageSize:10000000});
    const doc=await task.promise;stopped.throwIfAborted();
    if(doc.numPages>12||pages.some(p=>p>doc.numPages))throw Error('PDF page limit exceeded.');
    worker=createWorker();
    await job(worker,'load',{options:{lstmOnly:true,corePath:'/web/document-ocr-core.wasm.js',logging:false}},stopped,progress);
    await job(worker,'loadLanguage',{langs:language,options:{langPath:'/web',cacheMethod:'none',gzip:true,lstmOnly:true}},stopped,progress);
    await job(worker,'initialize',{langs:language,oem:1,config:{}},stopped,progress);
    const results=[];
    for(const number of pages){
      stopped.throwIfAborted();progress('page',number);
      const page=await doc.getPage(number);stopped.throwIfAborted();
      const canvas=document.createElement('canvas');
      try{
        const base=page.getViewport({scale:1});
        if(!Number.isFinite(base.width)||!Number.isFinite(base.height)||base.width<=0||base.height<=0)throw Error('Invalid page dimensions.');
        const scale=Math.min(2.5,Math.sqrt(PIXEL_LIMIT/(base.width*base.height)),2000/base.width,2000/base.height);
        const viewport=page.getViewport({scale});
        canvas.width=Math.max(1,Math.floor(viewport.width));canvas.height=Math.max(1,Math.floor(viewport.height));
        render=page.render({canvas,canvasContext:canvas.getContext('2d',{alpha:false}),viewport,background:'#ffffff'});
        await render.promise;render=null;stopped.throwIfAborted();
        const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Could not render page.')),'image/png'));
        stopped.throwIfAborted();
        const image=new Uint8Array(await blob.arrayBuffer());
        const result=await job(worker,'recognize',{image,options:{tessedit_pageseg_mode:'3'},output:{text:true}},stopped,progress);
        const original=String(result?.text||'').trim();
        results.push({page:number,text:original.slice(0,12000),truncated:original.length>12000,confidence:Number.isFinite(result?.confidence)?Math.max(0,Math.min(100,result.confidence)):null});
      }finally{canvas.width=canvas.height=0;page.cleanup?.();}
    }
    return results;
  }finally{
    clearTimeout(timer);stopped.removeEventListener('abort',onAbort);worker?.terminate();render?.cancel();await task?.destroy().catch(()=>{});
  }
}

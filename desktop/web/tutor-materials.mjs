import {localDocumentText} from './document-tools.mjs';

export const SOURCE_LIMIT=44000;
const MAX_PAGES=16;

export async function studyMaterial({file,text,start,end,signal,copy}){
  const name=file?.name.slice(0,160)||copy.source;
  const excerpt=text.trim().replace(/\0/g,'');
  if(excerpt) return textMaterial(copy.source,excerpt);
  if(!file)throw Error(copy.missingFile);
  const extension=file.name.split('.').at(-1).toLowerCase();
  if(!['pdf','txt','md','docx'].includes(extension)||!file.size||file.size>15*1024*1024)throw Error(copy.badFile);
  if(extension!=='pdf'){
    const type=extension==='docx'?'application/vnd.openxmlformats-officedocument.wordprocessingml.document':'text/plain';
    let source;
    try{source=await localDocumentText(new File([file],name,{type}));}
    catch{throw Error(copy.unreadable);}
    signal.throwIfAborted();
    return textMaterial(name,source);
  }
  const pdf=await import('/web/pdf-engine.mjs');
  signal.throwIfAborted();
  pdf.GlobalWorkerOptions.workerSrc='/web/pdf-worker.mjs';
  const data=new Uint8Array(await file.arrayBuffer());
  signal.throwIfAborted();
  const task=pdf.getDocument({data,isEvalSupported:false,useWasm:false,disableFontFace:true});
  const destroy=()=>{void task.destroy().catch(()=>{});};
  signal.addEventListener('abort',destroy,{once:true});
  try {
    const document=await task.promise;
    const first=Number(start),last=end?Number(end):document.numPages;
    if(!Number.isInteger(first)||!Number.isInteger(last)||first<1||last>Math.min(document.numPages,9999)
      ||last<first||last-first>=MAX_PAGES)throw Error(copy.badPages);
    const sections=[];
    let length=0;
    for(let number=first;number<=last;number++){
      signal.throwIfAborted();
      const page=await document.getPage(number);
      const content=await page.getTextContent();
      const text=content.items.map(item=>(item.str||'')+(item.hasEOL?'\n':' ')).join('').replace(/\0/g,'').trim();
      page.cleanup();
      if(!text)continue;
      length+=text.length;
      if(length>SOURCE_LIMIT)throw Error(copy.tooMuchText);
      sections.push({page:number,text});
    }
    if(!sections.length)throw Error(copy.unreadable);
    return {kind:'pdf',name,sections};
  }catch(error){
    signal.throwIfAborted();
    if([copy.badPages,copy.tooMuchText,copy.unreadable].includes(error.message))throw error;
    throw Error(copy.unreadable);
  }finally{
    signal.removeEventListener('abort',destroy);
    if(!signal.aborted)destroy();
  }

  function textMaterial(name,text){
    if(text.length>SOURCE_LIMIT)throw Error(copy.tooMuchText);
    return {kind:'text',name,sections:[{page:0,text:text.replace(/\0/g,'')}]};
  }
}

// Keep excerpts contiguous, with their actual PDF page numbers. Prefer passages
// that match the requested skill while still giving plan generation broad coverage.
export function materialExcerpts(source,focus){
  const terms=[...new Set((focus.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)||[]))].slice(0,35);
  const passages=source.sections.flatMap(({page,text})=>{
    const chunks=[];
    const width=source.sections.length>1?1500:2200;
    for(let offset=0;offset<text.length;offset+=width-200){
      const excerpt=text.slice(offset,offset+width).trim();
      const lower=excerpt.toLowerCase();
      chunks.push({page,offset,text:excerpt,score:terms.filter(term=>lower.includes(term)).length});
      if(offset+width>=text.length)break;
    }
    return chunks;
  });
  const mostRelevant=passages.some(row=>row.score);
  const best=mostRelevant?passages.toSorted((a,b)=>b.score-a.score):passages;
  const chosen=[];
  let length=0;
  for(const row of best){
    if(length+row.text.length>9600||chosen.length>=8)continue;
    chosen.push(row);length+=row.text.length;
  }
  return chosen.sort((a,b)=>a.page-b.page||a.offset-b.offset).map(({page,text})=>({page,text}));
}

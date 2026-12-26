// Explicit document recognition. Nothing is sent until the user confirms.
const TYPES=new Set(['application/pdf','image/jpeg','image/png','image/webp','application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']);
export const mineruSupported=file=>TYPES.has(file?.type)&&file.size>0&&file.size<=8*1024*1024;
export function validRecognition(result){return result?.ok===true&&result.engine==='MinerU'&&['basic','flash'].includes(result.tier)&&typeof result.markdown==='string'&&result.markdown.trim().length>0&&result.markdown.length<=180000;}
export async function mineruAvailable(signal){
  try{const response=await fetch('/web-api/v1/documents/recognition',{signal,credentials:'same-origin',cache:'no-store'});return response.ok&&(await response.json()).available===true;}catch{return false;}
}
export async function mountMineru(body,file,signal,download){
  if(!mineruSupported(file)||signal.aborted||!await mineruAvailable(signal)||signal.aborted)return;
  const ru=document.documentElement.lang?.startsWith('ru'),tr=(a,b)=>ru?a:b;
  const el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
  const panel=el('details');panel.className='document-local-tools';
  const note=el('p',tr('Расширенное распознавание MinerU. До 6 страниц PDF или одно фото, до 8 МБ. Для этого распознавания файл отправляется на сервер Велии, не сторонней модели. Результат нужно сверить с оригиналом.','Advanced recognition with MinerU. Up to 6 PDF pages or one photo, 8 MB. This recognition sends the file to VELIA’s processing server, not a third-party model. Verify the result against the original.'));
  const label=el('label'),check=el('input');check.type='checkbox';label.append(check,document.createTextNode(tr(' Разрешаю отправить этот файл на распознавание.',' Allow this file to be submitted for recognition.')));
  const run=el('button',tr('Распознать документ','Recognize document'));run.type='button';run.disabled=true;
  const status=el('p');status.setAttribute('aria-live','polite');const out=el('div');
  let busy=false,done=false;check.onchange=()=>{run.disabled=!check.checked||busy||done;};
  run.onclick=async()=>{
    if(busy||done||!check.checked||signal.aborted)return;
    busy=true;run.disabled=true;check.disabled=true;out.replaceChildren();status.textContent=tr('Распознаю документ…','Recognizing document…');
    try{
      const r=await fetch('/web-api/v1/documents/recognize',{method:'POST',credentials:'same-origin',signal,headers:{'Content-Type':file.type,'X-Velia-Request':'1','X-Velia-Document-Consent':'1'},body:file});
      const result=await r.json();signal.throwIfAborted();
      if(!r.ok||!validRecognition(result)){status.textContent=r.status===429?tr('Распознавание занято или достигнут лимит. Попробуй позже.','Recognition is busy or limited. Try later.'):tr('Распознавание не завершилось. Проверь формат и размер документа.','Recognition did not complete. Check the file format and size.');return;}
      done=true;status.textContent=tr('Готово. Проверь текст, таблицы, цифры и формулы.','Done. Check the text, tables, numbers and equations.');
      const edit=el('textarea');edit.className='file-redaction-preview';edit.setAttribute('aria-label',tr('Распознанный текст','Recognized text'));edit.value=result.markdown;edit.maxLength=180000;out.append(edit);
      const button=(text,handler)=>{const b=el('button',text);b.type='button';b.onclick=handler;return b;};
      const base=file.name.replace(/\.[^.]+$/u,'');
      out.append(button(tr('Скачать Markdown','Download Markdown'),()=>download(edit.value,base+'-ocr.md','text/markdown')),button(tr('Скачать TXT','Download TXT'),()=>download(edit.value,base+'-ocr.txt','text/plain')),button(tr('Скачать JSON','Download JSON'),()=>download(JSON.stringify({engine:'MinerU',tier:result.tier,source:file.name,requires_review:true,markdown:edit.value},null,2),base+'-ocr.json','application/json')));
      if(result.structured&&typeof result.structured==='object')out.append(button(tr('Скачать структуру страниц JSON','Download page structure JSON'),()=>download(JSON.stringify(result.structured,null,2),base+'-structure.json','application/json')));
      const hint=el('p',tr('Для дальнейшего анализа приложи проверенный текст или Markdown в нужный чат. Ничего не отправляется автоматически.','Attach the reviewed text or Markdown to the relevant chat for further analysis. Nothing is sent automatically.'));out.append(hint);
    }catch{if(!signal.aborted)status.textContent=tr('Распознавание недоступно.','Recognition is unavailable.');}
    finally{busy=false;check.checked=false;check.disabled=done;run.disabled=true;}
  };
  panel.append(el('summary',tr('Расширенное распознавание','Advanced recognition')),note,label,run,status,out);body.append(panel);
}

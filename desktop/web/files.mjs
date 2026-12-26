import {mountMineru} from './mineru-ui.mjs';
import {mountAdvancedDocuments} from './document-advanced-ui.mjs';
import {isSpreadsheet,spreadsheetType} from './table-tools.mjs';
import {mountPDF} from './pdf-preview.mjs';
import {mountTable} from './file-table-preview.mjs';
import {canExtractLocalText,localDocumentText,redactContactData,readPersonalDocuments,personalDocumentReview,documentDraftText} from './document-tools.mjs';

const MIME={jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',pdf:'application/pdf',xlsx:spreadsheetType,docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',txt:'text/plain',md:'text/plain',csv:'text/plain',json:'text/plain',srt:'text/plain',vtt:'text/plain',mp3:'audio/mpeg',m4a:'audio/mp4',wav:'audio/wav',ogg:'audio/ogg',webm:'audio/webm',flac:'audio/flac'};
export function prepareFile(file) {
  const ext=file.name.split('.').at(-1).toLowerCase(),type=MIME[ext];
  if(!type)throw new Error('Поддерживаются JPEG, PNG, WebP, PDF, DOCX, XLSX, TXT, MD, CSV, JSON, SRT, VTT и аудиозаписи встреч (MP3, M4A, WAV, OGG, WebM, FLAC).');
  if(!file.size)throw new Error('Пустой файл нельзя отправить.');
  if(file.size>15*1024*1024)throw new Error('Максимальный размер файла — 15 МБ.');
  return file.type===type?file:new File([file],file.name,{type,lastModified:file.lastModified});
}
// Display-only shortening: keep the real filename for uploads and downloads.
export function shortFileName(name,max=24) {
  const chars=Array.from(String(name||'Файл'));
  if(chars.length<=max)return chars.join('');
  const dot=chars.lastIndexOf('.');
  const ext=dot>0&&chars.length-dot<=8?chars.slice(dot):[];
  const base=ext.length?chars.slice(0,dot):chars;
  const room=Math.max(5,max-ext.length-1);
  const tail=Math.min(6,Math.floor(room/2));
  return base.slice(0,room-tail).join('')+'…'+base.slice(-tail).join('')+ext.join('');
}
export function imageAnalysisMode(prompt) {
  const text=String(prompt||'').trim().toLowerCase();
  if(/^(?:подробно|детально|детальный анализ|describe in detail|analy[sz]e in detail)\b/iu.test(text)||/^(?:подробно|детально)\s/iu.test(text))return 'detail';
  if(/^(?:извлеки|распознай|прочитай|перепиши)\s+(?:весь\s+|видимый\s+)?текст(?:\s|[.!?]|$)/iu.test(text)&&!/(?:опиши|объекты|предметы|сцену|и\s+расскажи)/iu.test(text))return 'ocr';
  if(/^(?:что (?:на картинке|изображено на картинке|на фото|изображено на фото)|what (?:is|s) in (?:this|the) (?:image|photo))[\s?.!]*$/iu.test(text))return 'visual';
  return 'auto';
}
const FLASH_PHOTO_FAILURES=new Set(['flash_provider_error','flash_timeout','flash_invalid_response','flash_unavailable','flash_overloaded','flash_rate_limited','idempotency_mode_mismatch']);
export function nutritionPhotoRecovery(chat,question,answer){
  const names=question?.fileNames;
  return chat?.nutritionCenter===true&&question?.role==='user'&&answer?.role==='assistant'&&
    !!answer.failed&&answer.model==='velia-flash'&&FLASH_PHOTO_FAILURES.has(answer.failureCode)&&
    Array.isArray(names)&&names.length>0&&names.length<=4&&names.every(name=>typeof name==='string'&&/\.(?:jpe?g|png|webp)$/iu.test(name));
}
export const fileSize = bytes => bytes<1024*1024 ? Math.ceil(bytes/1024)+' КБ' : (bytes/1024/1024).toFixed(1)+' МБ';
export function setupFileTools({toast}) {
  const dialog=document.createElement('dialog');dialog.className='file-dialog';dialog.setAttribute('aria-labelledby','file-view-title');
  const header=document.createElement('div');header.className='file-view-header';
  const title=document.createElement('h2');title.id='file-view-title';
  const close=document.createElement('button');close.type='button';close.textContent='Закрыть';close.onclick=()=>dialog.close();header.append(title,close);
  const body=document.createElement('div');body.className='file-view-body';const actions=document.createElement('div');actions.className='feature-actions';dialog.append(header,body,actions);document.body.append(dialog);
  let owned=[],ticket=0,controller;const cache=new Map();
  const reset=()=>{controller?.abort();controller=new AbortController();ticket++;for(const url of owned)URL.revokeObjectURL(url);owned=[];body.replaceChildren();actions.replaceChildren();};dialog.addEventListener('close',reset);
  const begin=name=>{reset();title.textContent=name.slice(0,160); if(!dialog.open)dialog.showModal();return ticket;};
  const link=(url,name,label)=>{const a=document.createElement('a');a.textContent=label;a.href=url;a.download=name;a.target='_blank';a.rel='noopener';actions.append(a);};
  function image(url,name){const img=document.createElement('img');img.src=url;img.alt=name;body.append(img);const b=document.createElement('button');b.type='button';b.textContent='Увеличить';b.setAttribute('aria-pressed','false');b.onclick=()=>{const zoom=img.classList.toggle('zoomed');b.textContent=zoom?'По размеру окна':'Увеличить';b.setAttribute('aria-pressed',String(zoom));};actions.append(b);img.onerror=()=>{body.replaceChildren();const p=document.createElement('p');p.textContent='Не удалось показать изображение.';body.append(p);};}
  const button=(title,handler)=>{const control=document.createElement('button');control.type='button';control.textContent=title;control.onclick=handler;return control;};
  async function previewFile(file,page=1){const current=begin(file.name),signal=controller.signal;const p=document.createElement('p');p.textContent=fileSize(file.size)+' · '+(file.type||'Файл');body.append(p);
    if(isSpreadsheet(file)){
      const url=URL.createObjectURL(file);owned.push(url);link(url,file.name,'Скачать оригинал');
      try {await mountTable(body,file,signal,button,downloadText);} catch(error) {if(!signal.aborted)p.textContent=error.message;}
    }
    else if(file.type.startsWith('image/')){const url=URL.createObjectURL(file);owned.push(url);image(url,file.name);link(url,file.name,'Скачать');}
    else if(file.type.startsWith('audio/')){const url=URL.createObjectURL(file);owned.push(url);const audio=document.createElement('audio');audio.controls=true;audio.preload='metadata';audio.src=url;body.append(audio);link(url,file.name,'Скачать запись');}
    else if(file.type==='text/plain'){const text=await file.slice(0,100000).text();if(current!==ticket)return;const pre=document.createElement('pre');pre.textContent=text;body.append(pre);const copy=document.createElement('button');copy.type='button';copy.textContent='Копировать текст';copy.onclick=async()=>{try{await navigator.clipboard.writeText(text);toast('Скопировано.');}catch{toast('Не удалось скопировать. Выдели текст вручную.');}};actions.append(copy);const url=URL.createObjectURL(file);owned.push(url);link(url,file.name,'Скачать оригинал');if(file.size>100000){const note=document.createElement('p');note.textContent='Показано начало файла — до 100 КБ.';body.append(note);}}
    else if(file.type==='application/pdf'){
      if(await file.slice(0,5).text()!=='%PDF-'){if(current===ticket)toast('Файл не похож на PDF.');return;}
      if(signal.aborted)return;
      const url=URL.createObjectURL(file);owned.push(url);link(url,file.name,'Открыть / скачать PDF');
      try {await mountPDF(body,file,page,signal,button);}
      catch {if(!signal.aborted)p.textContent='Предпросмотр недоступен. PDF можно открыть отдельно.';}
    }
    else {const note=document.createElement('p');note.textContent='DOCX можно отправить Велии для анализа. Встроенный предпросмотр этого формата пока недоступен.';body.append(note);const url=URL.createObjectURL(file);owned.push(url);link(url,file.name,'Скачать оригинал');}
    if(!signal.aborted)void mountMineru(body,file,signal,downloadText);
    if(!signal.aborted&&canExtractLocalText(file))actions.append(button('Скрыть контакты',()=>redactFile(file)));
  }
  async function compareFiles(before,after) {
    begin('Сравнение документов');
    const signal=controller.signal;
    try {
      const [{diffWords},left,right]=await Promise.all([
        import('/web/productivity-index.mjs'), localDocumentText(before), localDocumentText(after)
      ]);
      signal.throwIfAborted();
      const changes=diffWords(left,right,{timeout:1600,ignoreWhitespace:false});
      if(!changes)throw Error('Слишком много различий. Сравни документы по частям.');
      const note=document.createElement('p');
      note.textContent=before.name+' → '+after.name;
      const output=document.createElement('pre');
      output.className='file-diff';
      for(const part of changes){
        const value=document.createElement(part.added?'ins':part.removed?'del':'span');
        value.textContent=part.value;output.append(value);
      }
      body.replaceChildren(note,output);
    } catch(error){if(!signal.aborted)body.textContent=error.message;}
  }
  async function redactFile(file) {
    begin('Копия с закрытыми контактами');
    const signal=controller.signal;
    try {
      const before=await localDocumentText(file);
      signal.throwIfAborted();
      const {masked,emails,phones}=redactContactData(before);
      const note=document.createElement('p');
      note.textContent=`Скрыто: адресов почты ${emails}, телефонов ${phones}. Проверь текст перед скачиванием.`;
      const preview=document.createElement('textarea');
      preview.className='file-redaction-preview';
      preview.setAttribute('aria-label','Текст копии');
      preview.value=masked;
      body.replaceChildren(note,preview);
      actions.append(button('Скачать копию TXT',()=>downloadText(preview.value,'VELIA-contacts-hidden.txt','text/plain')));
    } catch(error){if(!signal.aborted)body.textContent=error.message;}
  }
  async function reviewPersonalDocuments(files){
    begin('Документы / Documents');
    const signal=controller.signal,ru=document.documentElement.lang?.startsWith('ru');
    const tr=(a,b)=>ru?a:b;
    const intro=document.createElement('p');intro.textContent=tr('Локальная проверка: файлы и черновики не покидают устройство. Ищем упоминания по словам, не выносим юридических или финансовых заключений.','On-device review: documents and drafts stay on this device. Keyword-based excerpts, not legal or financial conclusions.');body.append(intro);
    try{
      const docs=await readPersonalDocuments(files,signal);signal.throwIfAborted();
      const {excerpts,fields,missingTopics,ambiguousTopics}=personalDocumentReview(docs);
      const labels={amount:tr('Суммы и платежи','Amounts and payments'),date:tr('Сроки','Dates'),parties:tr('Стороны','Parties'),terms:tr('Условия','Terms'),coverage:tr('Страхование','Insurance'),fields:tr('Поля и реквизиты','Fields and details')};
      const stats=document.createElement('p');stats.textContent=docs.map(d=>d.name+' · '+d.sections.length+' '+tr('фрагментов','sections')+(d.missing?.length?' · '+tr('Без текста: ','No text: ')+d.missing.join(', '):'')).join(' | ');body.append(stats);
      mountAdvancedDocuments(body,files,docs,signal,ru);
      for(const file of files)void mountMineru(body,file,signal,downloadText);
      const h=document.createElement('h3');h.textContent=tr('Найденные фрагменты — сверить с оригиналом','Found excerpts — check the original');body.append(h);
      if(!excerpts.length){const p=document.createElement('p');p.textContent=tr('Совпадений нет. Это не означает, что условий нет в документе.','No matches. This does not mean the terms are absent.');body.append(p);}
      if(missingTopics.length||ambiguousTopics.length){const p=document.createElement('p');p.textContent=(missingTopics.length?tr('Не найдены по ключевым словам: ','Not found by keyword: ')+missingTopics.map(k=>labels[k]).join(', '):'')+(ambiguousTopics.length?' · '+tr('Несколько упоминаний, проверь какое относится к делу: ','Several mentions; confirm which applies: ')+ambiguousTopics.map(k=>labels[k]).join(', '):'');body.append(p);}
      for(const e of excerpts){const wrapper=document.createElement('details');const summary=document.createElement('summary');summary.textContent=labels[e.topic]+' · '+e.name+' · '+e.ref;const q=document.createElement('p');q.textContent=(e.clipped?'… ':'')+e.quote+(e.clipped?' …':'');wrapper.append(summary,q);body.append(wrapper);}
      const formTitle=document.createElement('h3');formTitle.textContent=tr('Черновик заполнения','Draft fields');body.append(formTitle);
      const hint=document.createElement('p');hint.textContent=tr('Заполни значения вручную. Не отправляем форму и не изменяем оригинал. Перед скачиванием проверь каждую строку.','Enter the values manually. The original stays unchanged and nothing is submitted. Review every field before downloading.');body.append(hint);
      for(const field of fields){const label=document.createElement('label');label.textContent=field.label+' · '+field.name+' · '+field.ref;const input=document.createElement('input');input.type='text';input.autocomplete='off';input.maxLength=1000;input.oninput=()=>{field.value=input.value;};label.append(input);body.append(label);}
      const note=document.createElement('textarea');note.className='file-redaction-preview';note.maxLength=8000;note.placeholder=tr('Дополнительные поля, вопросы, черновик письма…','Additional fields, questions, draft letter…');note.setAttribute('aria-label',note.placeholder);body.append(note);
      const check=document.createElement('label'),confirm=document.createElement('input');confirm.type='checkbox';check.append(confirm,document.createTextNode(tr(' Черновик проверен; это не поданная форма.',' Draft reviewed; this is not a submitted form.')));body.append(check);
      const exported=button(tr('Скачать черновик TXT','Download draft TXT'),()=>{if(!signal.aborted&&confirm.checked)downloadText(documentDraftText(fields,note.value,excerpts),'VELIA-document-draft.txt','text/plain');});exported.disabled=true;confirm.onchange=()=>exported.disabled=!confirm.checked;
      const invalidate=()=>{confirm.checked=false;exported.disabled=true;};body.addEventListener('input',e=>{if(e.target!==confirm)invalidate();},{signal});actions.append(exported);
    }catch(error){if(!signal.aborted){const p=document.createElement('p');p.textContent=error.message;body.append(p);}}
  }
  function openImage(path,name='Изображение Studio'){const url=new URL(path,location.origin);if(url.origin!==location.origin||!url.pathname.startsWith('/web-api/v1/features/media/'))return;begin(name);image(url.href,name);link(url.href,'VELIA-image','Скачать');}
  function downloadText(text,name,mime='text/markdown'){const url=URL.createObjectURL(new Blob([text],{type:mime+';charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name.replace(/[\\/\x00-\x1f]/g,'_');a.hidden=true;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);}
  function remember(id,file){cache.set(id,file);let total=[...cache.values()].reduce((n,f)=>n+f.size,0);while(total>60*1024*1024||cache.size>12){const key=cache.keys().next().value;total-=cache.get(key).size;cache.delete(key);}}
  function clear(){cache.clear();if(dialog.open)dialog.close();else reset();}
  return {previewFile,compareFiles,reviewPersonalDocuments,openImage,downloadText,remember,get:id=>cache.get(id),clear};
}

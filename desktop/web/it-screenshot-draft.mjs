/** Converts written notes about a locally previewed screenshot into a bug draft. */
const MAX_BYTES=10*1024*1024;
const TYPES={'image/png':'.png','image/jpeg':'.jpg,.jpeg','image/webp':'.webp'};
const LABELS={
  ru:{title:'Черновик задачи по скриншоту',description:'Открой скриншот и опиши, что видно. Велия не читает и не отправляет изображение.',file:'Выбрать скриншот',
    paste:'Чтобы вставить скриншот, выдели эту строку и нажми Ctrl+V / ⌘V.',actual:'Что происходит',expected:'Что должно происходить',repro:'Шаги воспроизведения',
    preview:'Предпросмотр скриншота',image:'Локальный скриншот',remove:'Убрать скриншот',draft:'Передать текст в черновик',task:'Исправить ошибку интерфейса',
    privacy:'Передаётся только текст из полей. Скриншот не прикрепляется.',ready:'Скриншот показан только в браузере.',
    busy:'Открываю скриншот…',invalid:'Подойдёт целый PNG, JPEG или WebP до 10 МБ.',missing:'Сначала выбери скриншот или вставь изображение из буфера.',
    incomplete:'Заполни все три поля.',done:'Текст передан в черновик. Скриншот не отправлен.',failed:'Не удалось передать текст. Попробуй снова.'},
  en:{title:'Draft a task from a screenshot',description:'Open a screenshot and describe what you see. Velia does not read or send the image.',file:'Choose screenshot',
    paste:'Focus this area and press Ctrl+V / ⌘V to paste a screenshot.',actual:'Actual behavior',expected:'Expected behavior',repro:'Steps to reproduce',
    preview:'Screenshot preview',image:'Local screenshot',remove:'Remove screenshot',draft:'Use text in draft',task:'Fix a UI bug',
    privacy:'Only the written fields are used. The image is not attached.',ready:'Screenshot is only visible in this browser.',
    busy:'Opening screenshot…',invalid:'Choose a valid PNG, JPEG, or WebP up to 10 MB.',missing:'Choose a screenshot or paste an image first.',
    incomplete:'Fill in all three fields.',done:'Text added to the draft. The screenshot was not sent.',failed:'Could not add the text. Try again.'},
  tr:{title:'Ekran görüntüsünden görev taslağı',description:'Ekran görüntüsünü aç ve gördüklerini yaz. Velia görseli okumaz ve göndermez.',file:'Ekran görüntüsü seç',
    paste:'Ekran görüntüsü yapıştırmak için bu alana odaklan ve Ctrl+V / ⌘V tuşlarına bas.',actual:'Gerçekleşen davranış',expected:'Beklenen davranış',repro:'Yeniden oluşturma adımları',
    preview:'Ekran görüntüsü önizlemesi',image:'Yerel ekran görüntüsü',remove:'Ekran görüntüsünü kaldır',draft:'Metni taslağa ekle',task:'Arayüz hatasını düzelt',
    privacy:'Yalnızca yazılan alanlar kullanılır. Görsel eklenmez.',ready:'Ekran görüntüsü yalnızca bu tarayıcıda gösterilir.',
    busy:'Ekran görüntüsü açılıyor…',invalid:'Geçerli bir PNG, JPEG veya WebP seç (en fazla 10 MB).',missing:'Önce ekran görüntüsü seç veya yapıştır.',
    incomplete:'Üç alanı da doldur.',done:'Metin taslağa eklendi. Ekran görüntüsü gönderilmedi.',failed:'Metin taslağa eklenemedi. Yeniden dene.'},
};
const labelFor=locale=>LABELS[String(locale||'ru').split('-')[0].toLowerCase()]||LABELS.en;
const field=(value,limit)=>typeof value==='string'?value.replace(/\r\n?/gu,'\n').trim().slice(0,limit):'';

export function screenshotTaskText({actual,expected,repro},locale){
 const c=labelFor(locale),parts=[field(actual,1200),field(expected,1200),field(repro,2500)];
 return parts.every(Boolean)?c.task+'\n\n'+[c.actual,c.expected,c.repro].map((title,i)=>title+':\n'+parts[i]).join('\n\n'):'';
}

export async function validLocalScreenshot(file){
 if(!file||typeof file.slice!=='function'||!Object.hasOwn(TYPES,file.type)||file.size<12||file.size>MAX_BYTES)return false;
 try{
  const bytes=new Uint8Array(await file.slice(0,16).arrayBuffer());
  const matches=(at,s)=>[...s].every((ch,i)=>bytes[at+i]===ch.charCodeAt(0));
  if(file.type==='image/png')return [137,80,78,71,13,10,26,10].every((b,i)=>bytes[i]===b)&&matches(12,'IHDR');
  if(file.type==='image/jpeg')return bytes[0]===255&&bytes[1]===216&&bytes[2]===255;
  return matches(0,'RIFF')&&matches(8,'WEBP');
 }catch{return false;}
}

export function mountScreenshotDraft(host,{element,button,locale,signal,onDraft}={}){
 const doc=host.ownerDocument, c=labelFor(locale), urls=doc.defaultView?.URL||globalThis.URL;
 const el=(tag,text,cls)=>{const node=element?element(tag,text,cls):doc.createElement(tag);
  if(text!==undefined&&!element)node.textContent=text;if(cls&&!element)node.className=cls;return node;};
 const btn=(text,run)=>{const b=button?button(text,run):el('button',text);b.type='button';if(!button)b.onclick=run;return b;};
 const panel=el('section',undefined,'feature-card'), f=el('form',undefined,'feature-form');
 const file=el('input');file.type='file';file.accept=Object.entries(TYPES).flatMap(([mime,ext])=>[mime,ext]).join(',');
 const child=(title,control)=>{const row=el('label',undefined,'feature-input');row.append(el('span',title),control);return row;};
 const paste=el('p',c.paste,'field-hint');paste.tabIndex=0;
 const status=el('p',undefined,'feature-notice');status.setAttribute('role','status');status.hidden=true;
 const wrap=el('figure');wrap.hidden=true;
 const image=el('img');image.alt=c.image;image.decoding='async';
 const imgContainer=el('div');imgContainer.append(image);
 // Explicitly bound the intrinsic screenshot dimensions to its local preview area.
 image.style.display='block';image.style.maxInlineSize='100%';image.style.maxBlockSize='18rem';image.style.objectFit='contain';
 const remove=btn(c.remove,()=>{clear();say('');});
 wrap.append(el('figcaption',c.preview),imgContainer,remove);
 const actual=el('textarea'),expected=el('textarea'),repro=el('textarea');
 for(const [input,limit] of [[actual,1200],[expected,1200],[repro,2500]]){
  input.rows=2;input.maxLength=limit;input.required=true;
  input.addEventListener('input',()=>input.setCustomValidity(''));
 }
 const use=el('button',c.draft,'feature-primary');use.type='submit';
 let objectSrc='',serial=0,confirmed=false,dead=false,submitting=false;
 const alive=()=>!dead&&!signal?.aborted;
 const say=message=>{status.textContent=message;status.hidden=!message;};
 function clear(){
  serial++;confirmed=false;image.onload=null;image.onerror=null;image.removeAttribute('src');wrap.hidden=true;file.value='';
  if(objectSrc){urls.revokeObjectURL(objectSrc);objectSrc='';}
 }
 async function preview(blob){
  clear();const epoch=serial;say(c.busy);
  if(!await validLocalScreenshot(blob)){if(alive()&&epoch===serial)say(c.invalid);return;}
  if(!alive()||epoch!==serial)return;
  try{
   objectSrc=urls.createObjectURL(blob);
   image.onload=()=>{
    if(!alive()||epoch!==serial)return;
    confirmed=true;wrap.hidden=false;say(c.ready);
   };
   image.onerror=()=>{if(alive()&&epoch===serial){clear();say(c.invalid);}};
   image.src=objectSrc;
  }catch{if(alive()&&epoch===serial){clear();say(c.invalid);}}
 }
 file.addEventListener('change',()=>{const blob=file.files?.[0];if(blob&&alive())void preview(blob);});
 paste.addEventListener('paste',e=>{
  if(!alive())return;
  const blob=Array.from(e.clipboardData?.items||[]).find(item=>item.kind==='file'&&Object.hasOwn(TYPES,item.type))?.getAsFile?.();
  if(!blob)return;e.preventDefault();void preview(blob);
 });
 f.onsubmit=async e=>{
  e.preventDefault();if(!alive()||submitting)return;
  if(!confirmed){say(c.missing);file.focus();return;}
  const text=screenshotTaskText({actual:actual.value,expected:expected.value,repro:repro.value},locale);
  if(!text){say(c.incomplete);return;}
  if(typeof onDraft!=='function'){say(c.failed);return;}
  submitting=true;use.disabled=true;
  try{const result=await onDraft(text);if(alive())say(result===false?c.failed:c.done);}
  catch{if(alive())say(c.failed);}
  finally{if(alive())use.disabled=false;submitting=false;}
 };
 f.append(child(c.file,file),paste,wrap,child(c.actual,actual),child(c.expected,expected),child(c.repro,repro),el('p',c.privacy,'field-hint'),use);
 panel.append(el('h3',c.title),el('p',c.description),f,status);host.append(panel);
 function destroy(){if(dead)return;dead=true;clear();signal?.removeEventListener('abort',destroy);panel.remove();}
 if(signal?.aborted)destroy();else signal?.addEventListener('abort',destroy,{once:true});
 return {destroy};
}

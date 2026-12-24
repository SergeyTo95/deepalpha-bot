import {openEditablePDF} from './document-pdf-form.mjs';
import {recognizeDocumentPages} from './document-ocr.mjs';

function control(name,text){const e=document.createElement(name);if(text!==undefined)e.textContent=text;return e;}
function clickButton(text,handler){const e=control('button',text);e.type='button';e.onclick=handler;return e;}
function downloadLocal(data,name,type){
  const url=URL.createObjectURL(new Blob([data],{type}));
  const a=control('a');a.download=name.replace(/[\\/\x00-\x1f]/g,'_');a.href=url;a.hidden=true;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function commonNote(ru){return ru?'Данные остаются на устройстве. Ничего не отправляется.':'Data stays on the device. Nothing is submitted.';}
export function mountAdvancedDocuments(body,files,docs,signal,ru){
  const tr=(a,b)=>ru?a:b;
  let activeOcr=false;
  for(const [i,file] of files.entries()){
    if(file.type!=='application/pdf')continue;
    const panel=control('details');panel.className='document-local-tools';
    panel.append(control('summary',tr('PDF: заполнить форму / распознать скан','PDF: fill form / recognize scan')+' · '+file.name),control('p',commonNote(ru)));
    const fill=control('section'),status=control('p');status.setAttribute('aria-live','polite');
    const open=clickButton(tr('Открыть заполняемые поля','Open editable PDF fields'),async()=>{
      open.disabled=true;status.textContent=tr('Читаю поля PDF…','Reading PDF fields…');
      try{
        const editor=await openEditablePDF(file,signal);signal.throwIfAborted();
        status.textContent=editor.editable.length?tr('Меняй только нужные поля. Подпись, XFA и сложные поля не редактируются.','Change only the needed fields. Signatures, XFA and complex fields are not edited.'):tr('Поддерживаемых полей AcroForm нет. Обычный черновик TXT остаётся доступным.','No supported AcroForm fields. The standard TXT draft is still available.');
        if(editor.unsupported.length)status.textContent+=' '+tr('Не редактируются: ','Not editable: ')+editor.unsupported.length;
        if(!editor.editable.length)return;
        const changes=Object.create(null),formArea=control('div');
        const check=control('input');check.type='checkbox';
        const save=clickButton(tr('Скачать заполненную копию PDF','Download filled PDF copy'),async()=>{
          if(!check.checked||signal.aborted)return;
          save.disabled=true;status.textContent=tr('Создаю копию…','Creating copy…');
          try{const bytes=await editor.save({...changes},signal);signal.throwIfAborted();downloadLocal(bytes,file.name.replace(/\.pdf$/iu,'')+'-filled.pdf','application/pdf');status.textContent=tr('Копия скачана. Открой её и проверь видимые значения перед использованием.','Copy downloaded. Open it and verify the visible values before use.');}
          catch(error){if(!signal.aborted)status.textContent=tr('Не удалось сохранить поля: ','Could not save fields: ')+error.message;}
          finally{check.checked=false;save.disabled=true;}
        });save.disabled=true;
        for(const field of editor.editable){
          const label=control('label',field.name),input=control(field.type==='select'?'select':'input');
          if(field.type==='checkbox'){input.type='checkbox';input.checked=field.value;}
          else if(field.type==='select'){
            if(!field.value){const placeholder=control('option',tr('Выбрать…','Choose…'));placeholder.value='';placeholder.disabled=true;input.append(placeholder);}
            for(const value of field.options){const option=control('option',value);option.value=value;input.append(option);}
            input.value=field.value;
          }else{input.type='text';input.maxLength=field.maxLength;input.autocomplete='off';input.value=field.value;}
          input.oninput=()=>{changes[field.name]=field.type==='checkbox'?input.checked:input.value;check.checked=false;save.disabled=true;};
          label.append(input);formArea.append(label);
        }
        const review=control('label');review.append(check,document.createTextNode(tr(' Проверил значения. Это отдельная копия, не отправленная форма.',' Values checked. This is a separate copy, not a submitted form.')));
        check.onchange=()=>{save.disabled=!check.checked||!editor.editable.some(f=>Object.hasOwn(changes,f.name)&&f.value!==changes[f.name]);};
        fill.append(formArea,review,save);
      }catch(error){if(!signal.aborted){status.textContent=tr('Редактирование недоступно. ','Editing unavailable. ')+error.message;open.disabled=false;}}
    });
    fill.append(open,status);panel.append(fill);
    const missing=docs[i]?.missing||[];
    if(missing.length){
      const ocr=control('section'),label=control('label',tr('Язык скана','Scan language')),select=control('select');
      for(const [lang,name] of [['eng','English'],['rus','Русский'],['tur','Türkçe']]){const opt=control('option',name);opt.value=lang;select.append(opt);}
      select.value=ru?'rus':'eng';label.append(select);ocr.append(control('p',tr('OCR распознаёт текст сканированных страниц, до 3 за запуск. Первый запуск загрузит несколько МБ движка и выбранного языка. Сверяй текст и цифры: распознавание может ошибаться.','OCR reads scanned pages, up to 3 per run. The first run downloads a few MB of engine and language assets. Verify text and numbers: recognition can be wrong.')),label);
      const checks=missing.map(number=>{const l=control('label',tr('Страница ','Page ')+number),c=control('input');c.type='checkbox';c.value=String(number);l.prepend(c);ocr.append(l);return c;});
      const out=control('div'),progress=control('p');progress.setAttribute('aria-live','polite');
      const run=clickButton(tr('Распознать выбранные страницы','Recognize selected pages'),async()=>{
        if(activeOcr||signal.aborted)return;
        const pages=checks.filter(c=>c.checked).map(c=>Number(c.value));
        if(!pages.length||pages.length>3){progress.textContent=tr('Выбери от 1 до 3 страниц.','Select 1–3 pages.');return;}
        activeOcr=true;run.disabled=true;out.replaceChildren();
        progress.textContent=tr('Загружаю локальный OCR…','Loading local OCR…');
        try{
          const results=await recognizeDocumentPages(file,pages,missing,select.value,{signal,progress:(stage,value)=>{if(stage==='page')progress.textContent=tr('Распознаю страницу ','Recognizing page ')+value+'…';}});signal.throwIfAborted();
          progress.textContent=tr('Распознавание завершено. Это приблизительный текст, не проверенные цитаты.','Recognition complete. This is estimated text, not verified quotations.');
          const edited=[];
          for(const result of results){const heading=control('h4',tr('Страница ','Page ')+result.page+(result.confidence!==null?' · OCR '+Math.round(result.confidence)+'%':''));const text=control('textarea');text.className='file-redaction-preview';text.value=result.text;text.maxLength=12000;text.setAttribute('aria-label',heading.textContent);out.append(heading,text);if(result.truncated)out.append(control('p',tr('Показаны первые 12 000 знаков.','Only the first 12,000 characters are shown.')));if(!result.text)out.append(control('p',tr('Читаемый текст не найден.','No readable text found.')));edited.push([result.page,text]);}
          if(results.some(r=>r.text))out.append(clickButton(tr('Скачать OCR-текст TXT','Download OCR text TXT'),()=>downloadLocal(tr('OCR-ЧЕРНОВИК — сверь с оригиналом','OCR DRAFT — verify against original')+'\n\n'+edited.map(([p,e])=>`Page ${p}\n${e.value}`).join('\n\n'),file.name.replace(/\.pdf$/iu,'')+'-ocr-draft.txt','text/plain;charset=utf-8')));
        }catch{if(!signal.aborted)progress.textContent=tr('Не удалось распознать за отведённое время. Попробуй одну страницу или другой язык.','Recognition did not complete within limits. Try one page or a different language.');}
        finally{activeOcr=false;run.disabled=false;}
      });
      ocr.append(run,progress,out);panel.append(ocr);
    }
    body.append(panel);
  }
}

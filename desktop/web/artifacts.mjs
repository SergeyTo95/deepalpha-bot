import {documentExportControl} from './document-exports.mjs';
const LIMIT=50000;
export function artifactText(value){
 if(typeof value!=='string'||!value.trim()||value.length>LIMIT)throw Error('Документ должен содержать от 1 до 50 000 символов.');
 return value;
}
// Only a standalone, rectangular, plain Markdown table is eligible for grid editing.
// Refuse ambiguous syntax rather than silently dropping surrounding material.
export function parseArtifactTable(text){
 if(typeof text!=='string'||text.length>LIMIT)return null;
 const lines=text.trim().split(/\r?\n/);
 if(lines.length<2||lines.length>31)return null;
 const cells=line=>{
   if(!/^\|.*\|$/.test(line.trim())||line.includes('\\'))return null;
   const parts=line.trim().slice(1,-1).split('|').map(v=>v.trim());
   return parts.length>=1&&parts.length<=20&&parts.every(v=>v.length<=500)?parts:null;
 };
 const rows=lines.map(cells);
 if(rows.some(r=>!r)||rows.some(r=>r.length!==rows[0].length)||!rows[1].every(v=>/^:?-{3,}:?$/.test(v)))return null;
 return {rows:[rows[0],...rows.slice(2)],separator:rows[1]};
}
export function formatArtifactTable(rows,separator){
 if(!Array.isArray(rows)||rows.length<1||rows.length>30||!Array.isArray(separator)||separator.length<1||separator.length>20||!separator.every(v=>typeof v==='string'&&/^:?-{3,}:?$/.test(v)))throw Error('Некорректная таблица.');
 if(rows.some(r=>!Array.isArray(r)||r.length!==separator.length||r.some(v=>typeof v!=='string'||v.length>500||/[|\\\r\n]/.test(v))))throw Error('Ячейки не должны содержать переносы, обратную черту или вертикальную черту.');
 const line=r=>'| '+r.map(v=>v.trim()).join(' | ')+' |';
 return artifactText([line(rows[0]),line(separator),...rows.slice(1).map(line)].join('\n'));
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n;};
let active=null;
// This check runs on chat/account transitions; ordinary rerenders do not reset the draft.
export function closeInvalidArtifact(){if(active){try{active.guard();}catch{active.close();}}}
export function openArtifact({content,title='Документ VELIA',guard=()=>{},signal,saveCopy,toast=()=>{}}){
 guard();artifactText(content);
 if(active){active.dialog.focus();return;}
 const dialog=el('dialog',undefined,'artifact-dialog');dialog.setAttribute('aria-label','Редактор результата VELIA');
 const controller=new AbortController(), editor=el('textarea'),name=el('input'),status=el('p','','field-hint'),grid=el('div'),preview=el('pre',undefined,'artifact-preview');
 const toolbar=el('div',undefined,'feature-actions'),header=el('div',undefined,'artifact-header'),footer=el('div',undefined,'feature-actions');
 name.value=String(title).slice(0,200);name.maxLength=200;name.setAttribute('aria-label','Название копии');
 editor.value=content;editor.maxLength=LIMIT;editor.rows=14;editor.setAttribute('aria-label','Текст документа');
 status.setAttribute('role','status');preview.hidden=true;grid.hidden=true;
 let original=content,initialTitle=name.value,writing=false,savedFingerprint=null,tableDraft=null;
 const checked=()=>{controller.signal.throwIfAborted();signal?.throwIfAborted();guard();};
 const current=()=>{checked();if(tableDraft)throw Error('Примени или отмени изменения таблицы.');return artifactText(editor.value);};
 function close(){controller.abort();signal?.removeEventListener('abort',close);if(active?.dialog===dialog)active=null;dialog.close();dialog.remove();}
 const dirty=()=>tableDraft!==null||JSON.stringify([name.value,editor.value])!==(savedFingerprint||JSON.stringify([initialTitle,original]));
 function askClose(){if(writing)return;if(!dirty()||confirm('Закрыть редактор? Несохранённая копия будет потеряна.'))close();}
 dialog.addEventListener('cancel',e=>{e.preventDefault();askClose();});dialog.addEventListener('close',()=>{if(active?.dialog===dialog)close();},{once:true});
 header.append(el('h2','Редактор результата'),button('Закрыть',askClose));
 const show=button('Предпросмотр текста',()=>{try{preview.textContent=current();preview.hidden=!preview.hidden;editor.hidden=!preview.hidden;show.textContent=preview.hidden?'Предпросмотр текста':'Вернуться к тексту';}catch(e){status.textContent=e.message;}});
 const tableButton=button('Редактировать таблицу',()=>{
   try{checked();if(tableDraft)return;const parsed=parseArtifactTable(editor.value);if(!parsed)throw Error('Табличный режим доступен только для одной простой Markdown-таблицы без окружающего текста (до 30 строк и 20 столбцов).');
     tableDraft=parsed;grid.hidden=false;editor.hidden=true;preview.hidden=true;show.disabled=true;tableButton.disabled=true;
     const table=el('table'),body=el('tbody'),controls=[];for(const [i,row] of parsed.rows.entries()){
       const tr=el('tr'),inputs=[];for(const [j,value] of row.entries()){const cell=el(i===0?'th':'td'),input=el('input');input.value=value;input.maxLength=500;input.setAttribute('aria-label','Строка '+(i+1)+', столбец '+(j+1));cell.append(input);tr.append(cell);inputs.push(input);}body.append(tr);controls.push(inputs);}
     table.append(body);const scroll=el('div',undefined,'artifact-grid-scroll');scroll.append(table);
     const finish=()=>{tableDraft=null;grid.replaceChildren();grid.hidden=true;editor.hidden=false;show.disabled=false;show.textContent='Предпросмотр текста';tableButton.disabled=false;};
     grid.replaceChildren(scroll,button('Применить изменения',()=>{try{checked();editor.value=formatArtifactTable(controls.map(r=>r.map(i=>i.value)),parsed.separator);finish();status.textContent='Таблица изменена.';}catch(e){status.textContent=e.message;}}),button('Отменить изменения таблицы',finish));
   }catch(e){status.textContent=e.message;}
 });
 toolbar.append(show,tableButton);
 const copy=button('Копировать текст',async()=>{try{await navigator.clipboard.writeText(current());checked();status.textContent='Скопировано.';}catch(e){if(!controller.signal.aborted)status.textContent=e.message;}});
 footer.append(copy,documentExportControl(current,toast,{guard:checked,signal:controller.signal}));
 if(saveCopy){const save=button('Сохранить копию в заметки',async()=>{
   if(writing)return;
   try{const value=current(),label=name.value.trim();if(!label)throw Error('Укажи название.');const fingerprint=JSON.stringify([name.value,value]);
     if(savedFingerprint===fingerprint){status.textContent='Эта версия уже сохранена.';return;}
     writing=true;save.disabled=true;await saveCopy({title:label,content:value});checked();savedFingerprint=fingerprint;status.textContent='Отдельная копия сохранена в заметках VELIA.';
   }catch(e){if(!controller.signal.aborted)status.textContent=e.message;}
   finally{writing=false;if(!controller.signal.aborted)save.disabled=false;}
 });save.className='feature-primary';footer.prepend(save);}
 dialog.append(header,el('p','Редактируется отдельная копия. Исходный ответ, согласование и файлы поручения не меняются. Экспорт Excel сохраняет значения, не формулы.','field-hint'),name,toolbar,editor,preview,grid,footer,status);
 active={dialog,guard:checked,close};signal?.addEventListener('abort',close,{once:true});document.body.append(dialog);
 try{dialog.showModal();editor.focus();}catch(e){close();throw e;}
}

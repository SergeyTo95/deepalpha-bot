import {secretaryDueLabel,secretaryNoteEntry} from './secretary-draft-flow.mjs';

const saving=new WeakSet();
const matching=(record,expected)=>record?.kind==='list'&&record.items?.length===expected.items.length&&
 expected.items.every((item,i)=>item.text===record.items[i]?.text);

export function mountSecretaryDraft(root,{draft,notebook,owner,isCurrent,persist,openNote}){
 if(!draft||!Array.isArray(draft.tasks)||!draft.tasks.length||draft.tasks.length>6||
    typeof draft.id!=='string'||!/^[0-9a-f-]{36}$/.test(draft.id))return;
 const doc=root.ownerDocument;
 const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 const block=el('section',undefined,'secretary-draft-card'),controls=el('div',undefined,'secretary-draft-controls');
 const fieldset=el('fieldset'),live=el('p',undefined,'secretary-draft-status');live.setAttribute('role','status');
 const selected=new Set(Array.isArray(draft.chosen)?draft.chosen:[]);
 fieldset.append(el('legend','Черновик задач'));
 const checks=[];
 for(const [i,task] of draft.tasks.entries()){
  if(!task||typeof task.title!=='string'||typeof task.quote!=='string')return;
  const row=el('div',undefined,'secretary-draft-task'),label=el('label');
  const check=el('input');check.type='checkbox';check.checked=selected.has(i);checks.push(check);
  const summary=el('span');summary.append(el('strong',task.title));
  const when=secretaryDueLabel(task.due,draft.localDay||draft.at);
  if(task.assignee||when)summary.append(el('small',[task.assignee?'Ответственный: '+task.assignee:'',when?'Срок: '+when:''].filter(Boolean).join(' · ')));
  label.append(check,summary);row.append(label);
  const citation=el('details');citation.append(el('summary','Фраза из реплики'),el('blockquote',task.quote));row.append(citation);
  fieldset.append(row);
  check.onchange=()=>{if(check.checked)selected.add(i);else selected.delete(i);refresh();};
 }
 const save=el('button','Сохранить выбранные задачи'),open=el('button','Открыть список в заметках');
 save.type=open.type='button';
 const details=el('p','Список сохранится в твоих заметках. Названия и сроки не создают напоминаний, никому ничего не отправляется.');
 const active=()=>isCurrent()&&notebook.account===owner;
 function refresh(message){
  const locked=Array.isArray(draft.chosen),running=saving.has(draft);
  for(const check of checks)check.disabled=locked||running;
  save.hidden=Boolean(draft.saved||draft.conflict);
  save.disabled=!selected.size||running;
  save.textContent=running?'Сохраняю…':locked?'Проверить и сохранить выбранные':'Сохранить выбранные задачи';
  open.hidden=!draft.saved&&!draft.conflict;
  live.textContent=message||(draft.saved?'Сохранено задач: '+draft.saved+'.':
   draft.conflict?'Список уже существует в заметках и не был перезаписан.':'Выбрано: '+selected.size+' из '+draft.tasks.length+'.');
 }
 open.onclick=()=>{if(active())void openNote('secretary:'+draft.id);};
 save.onclick=async()=>{
  if(!active()||saving.has(draft)||draft.saved||draft.conflict||!selected.size)return;
  const indices=draft.chosen||[...selected].sort((a,b)=>a-b);
  let entry;
  try{entry=secretaryNoteEntry(draft,indices);}catch(error){refresh(error.message);return;}
  draft.chosen=indices;
  saving.add(draft);refresh();
  try{
   await persist();
   if(!active())return;
   // Read a receipt before retry. Use the same ID even if a previous PUT's
   // response was lost. Never overwrite an existing list or send notifications.
   const old=(await notebook.load(Boolean(draft.attempted))).find(row=>row.id===entry.id);
   if(!active())return;
   if(!old){
    draft.attempted=true;
    try{await notebook.save(entry,{ifAbsent:true});}
    catch(error){
     if(!active())return;
     // Reconcile exactly once after an uncertain write, without issuing
     // another save. The user decides whether to retry if no receipt exists.
     const receipt=(await notebook.load(true).catch(()=>[])).find(row=>row.id===entry.id);
     if(!receipt)throw error;
    }
   }
   if(!active())return;
   const stored=(await notebook.load()).find(row=>row.id===entry.id);
   if(!active())return;
   if(matching(stored,entry))draft.saved=entry.items.length;
   else if(stored)draft.conflict=true;
   else throw Error('Сохранение пока не подтверждено. Можно проверить и повторить тот же выбор.');
   await persist();
  }catch{
   if(active())refresh('Сохранение не подтверждено. Повторная проверка использует тот же список, без дубликата.');
  }finally{
   saving.delete(draft);
   if(active()&&root.isConnected){
    const prior=live.textContent;
    refresh(!draft.saved&&!draft.conflict&&prior.startsWith('Сохранение не подтверждено')?prior:undefined);
   }
  }
 };
 controls.append(save,open);block.append(fieldset,details,controls,live);root.append(block);refresh();
}

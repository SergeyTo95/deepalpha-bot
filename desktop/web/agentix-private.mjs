// Private declarative assistant versions stored as ordinary encrypted notebook records.
// No tool grants, dynamic imports, URLs fetched, publication, or payment execution.
const PREFIX='agentix-agent:';
const TAG='Agentix · помощник';
const fail=()=>{throw Error('Некорректная конфигурация помощника.');};
const clean=(v,max)=>typeof v==='string'&&v.trim()&&v.trim().length<=max?v.trim():null;
export function privateVersion(value,number){
 if(!value||!Number.isInteger(number)||number<1||number>9999)fail();
 const title=clean(value.title,100),description=clean(value.description,300),instruction=clean(value.instruction,1500);
 if(!title||!description||!instruction)fail();
 const source=value.source??null,author=value.author??null,license=value.license??null;
 if(source!==null&&(typeof source!=='string'||!/^https:\/\/github\.com\/lobehub\/lobe-chat-agents\/blob\/[a-f0-9]{40}\/src\/[a-zA-Z0-9._-]+\.json$/.test(source)||license!=='MIT'||!clean(author,100)))fail();
 if(source===null&&(license!==null||author!==null&&typeof author!=='string'))fail();
 return {title,description,instruction,number,source,author:source?author:null,license};
}
export function readPrivateAgent(entry){
 if(entry?.kind!=='note'||typeof entry.id!=='string'||!/^agentix-agent:[0-9a-f-]{36}$/.test(entry.id)||!entry.tags?.includes(TAG))return null;
 try{const v=JSON.parse(entry.content);if(v.schema!==1||!Array.isArray(v.versions)||!v.versions.length||v.versions.length>5)return null;
 const versions=v.versions.map(x=>privateVersion(x,x.number));
 if(versions.some((x,i)=>i>0&&x.number!==versions[i-1].number+1))return null;
 return {entry,versions};
 }catch{return null;}
}
export function privateSpec(value){
 const v=privateVersion(value,value.number);
 return {id:'private',title:v.title,description:v.description,instruction:v.instruction,version:v.number+'.0.0',category:'Мои помощники',origin:'private',author:v.author||'Владелец',source:v.source,license:v.license};
}
export async function savePrivateAgent(notebook,account,value,previous=null){
 if(!account||notebook.account!==account)throw new DOMException('Account changed','AbortError');
 const existing=previous?readPrivateAgent(previous):null;if(previous&&!existing)fail();
 const versions=existing?.versions||[],last=versions.at(-1),version=privateVersion(value,(last?.number||0)+1);
 const id=existing?.entry.id||PREFIX+crypto.randomUUID();
 const content=JSON.stringify({schema:1,versions:[...versions,version].slice(-5)});
 await notebook.mutate(entries=>{
   const index=entries.findIndex(e=>e.id===id);
   if(existing&&(index<0||entries[index].updated!==existing.entry.updated))throw Error('Помощник изменился. Обнови библиотеку.');
   if(!existing&&(index>=0||entries.filter(e=>e.id?.startsWith(PREFIX)).length>=20))throw Error('В личной библиотеке максимум 20 помощников.');
   const row={id,kind:'note',title:version.title,content,tags:[TAG],updated:Math.max(Date.now(),(existing?.entry.updated||0)+1)};
   if(index<0)entries.unshift(row);else entries[index]=row;
 });return id;
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n;};
function field(label,tag,max,value){const l=el('label',label),i=el(tag);i.maxLength=max;i.value=value||'';l.append(i);return [l,i];}
export function mountPrivateAgents(root,{notebook,account,valid,openAuth,toast,select}){
 const panel=el('div'),list=el('div'),editor=el('div'),status=el('p','','field-hint');status.setAttribute('role','status');root.append(panel);
 if(!notebook||!account){panel.append(el('p','Войди, чтобы создавать личных помощников.'),button('Войти',()=>openAuth?.()));return;}
 let writing=false;
 const ok=()=>valid()&&notebook.account===account;
 const refresh=button('Обновить библиотеку',()=>load());
 const create=button('＋ Создать помощника',()=>edit(null));
 panel.append(el('p','Личные шаблоны, до 20 помощников и 5 последних версий каждого. Публикация пока недоступна. Шаблон не получает права доступа к внешним инструментам.','field-hint'),create,refresh,status,editor,list);
 async function load(){
   if(!ok())return;refresh.disabled=true;status.textContent='Загрузка…';
   try{const rows=await notebook.load(true);if(!ok())return;list.replaceChildren();
     const saved=rows.map(readPrivateAgent).filter(Boolean);
     status.textContent=saved.length+' / 20 помощников';
     if(!saved.length)list.append(el('p','Пока нет сохранённых помощников.'));
     for(const a of saved){const latest=a.versions.at(-1),card=el('section',undefined,'feature-card'),versions=el('select');versions.setAttribute('aria-label','Версия помощника');
       for(const v of [...a.versions].reverse()){const o=el('option','Версия '+v.number);o.value=String(v.number);versions.append(o);}
       card.append(el('h3',latest.title),el('p',latest.description),versions,button('Использовать',()=>{if(ok())select(privateSpec(a.versions.find(v=>String(v.number)===versions.value)));}),button('Создать новую версию',()=>edit(a)),button('Удалить',async()=>{
         if(writing||!ok()||!confirm('Удалить помощника и все его сохранённые версии?'))return;writing=true;
         try{await notebook.mutate(entries=>{const i=entries.findIndex(e=>e.id===a.entry.id);if(i<0||entries[i].updated!==a.entry.updated)throw Error('Помощник изменился. Обнови библиотеку.');entries.splice(i,1);});if(ok()){editor.replaceChildren();await load();}}catch(e){if(ok())toast(e.message);}finally{writing=false;}
       }));list.append(card);
     }
   }catch(e){if(ok())status.textContent=e.message;}finally{if(ok())refresh.disabled=false;}
 }
 function edit(a){
   if(writing||!ok())return;const v=a?.versions.at(-1),form=el('section',undefined,'feature-card workbench-form');
   const [tl,title]=field('Название','input',100,v?.title),[dl,description]=field('Описание','input',300,v?.description),[il,instruction]=field('Инструкция помощника','textarea',1500,v?.instruction);instruction.rows=6;
   const save=button('Сохранить версию',async()=>{
     if(writing||!ok())return;writing=true;save.disabled=true;
     try{await savePrivateAgent(notebook,account,{title:title.value,description:description.value,instruction:instruction.value,source:v?.source,author:v?.author,license:v?.license},a?.entry);if(ok()){editor.replaceChildren();toast('Версия сохранена.');await load();}}
     catch(e){if(ok())toast(e.message);}finally{writing=false;if(ok())save.disabled=false;}
   });
   form.append(el('h3',a?'Новая версия':'Новый помощник'),tl,dl,il,el('p','Не добавляй пароли, ключи и персональные данные. Инструкция передаётся выбранной модели при запуске. Только текст, согласование и экспорт; права и оплата не настраиваются.','field-hint'),save,button('Отмена',()=>{if(!writing)editor.replaceChildren();}));editor.replaceChildren(form);
 }
 root.addEventListener('toggle',()=>{if(root.open&&ok())void load();});
}

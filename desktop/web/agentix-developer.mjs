import {readPrivateAgent} from './agentix-private.mjs';
// Owner-only signed candidate packages; never an actual moderation submission.
export function releaseManifest(agent,version){
 if(!agent?.entry?.id||!agent.versions?.includes(version))throw Error('Выбери сохранённую версию.');
 return {agent_id:agent.entry.id,version:version.number,title:version.title,description:version.description,instruction:version.instruction,source:version.source??null,author:version.source?version.author:null,license:version.license??null};
}
const TAG='Agentix · заявка';
const PREFIX='agentix-release:';
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.onclick=fn;return b;};
const errors={agentix_release_secret:'Обнаружен возможный секрет. Удали ключи и пароли из инструкции.',agentix_release_provenance:'Не подтверждено происхождение импортированного шаблона.',agentix_release_signature:'Подпись пакета недействительна.',agentix_release_expired:'Срок проверки истёк. Подготовь новую заявку.',agentix_release_owner:'Пакет принадлежит другому аккаунту.',agentix_release_unavailable:'Сервер проверки недоступен.',agentix_release_invalid:'Конфигурация не прошла структурную проверку.',unauthorized:'Войди в аккаунт заново.'};
async function request(action,data,signal){
 const r=await fetch('/web-api/v1/agentix/release/'+action,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data),signal});
 const v=await r.json();if(!r.ok||v.ok!==true)throw Error(errors[v.error]||'Не удалось проверить заявку.');return v;
}
export function mountAgentixDeveloper(root,{notebook,currentAccount=()=>null,signal,openAuth,toast=()=>{}}={}){
 const account=currentAccount(),valid=()=>!signal?.aborted&&root.isConnected&&currentAccount()===account&&notebook?.account===account;
 root.append(el('summary','Кабинет разработчика · Agentix Security'));
 const body=el('div',undefined,'feature-card workbench-form');root.append(body);
 body.append(el('h3','Подготовка к публикации'),el('p','Сервер проверяет структуру, известные признаки секретов и происхождение шаблона, подписывает неизменяемую версию. Это не модерация и не публикация. Заявки остаются личными; продажи и выплаты закрыты.','field-hint'));
 if(!account||!notebook){body.append(btn('Войти',()=>openAuth?.()));return;}
 const select=el('select'),version=el('select'),summary=el('pre',undefined,'artifact-preview'),status=el('p','','field-hint'),list=el('div'),check=el('input');check.type='checkbox';status.setAttribute('role','status');
 select.setAttribute('aria-label','Помощник');version.setAttribute('aria-label','Версия');
 const permission=el('label','Разрешаю отправить выбранную инструкцию на сервер Велии для проверки. Не содержит секретов и чужих закрытых данных.');permission.prepend(check);
 let rows=[],working=false,loading=false;
 const refresh=btn('Обновить',()=>load()),prepare=btn('Проверить и сохранить заявку',async()=>{
   if(working||!valid()||!check.checked)return;const a=rows.find(x=>x.entry.id===select.value),v=a?.versions.find(x=>String(x.number)===version.value);
   if(!a||!v)return;working=true;prepare.disabled=true;status.textContent='Проверяю версию…';
   try{
     const manifest=releaseManifest(a,v),result=await request('prepare',{manifest,confirmed:true},signal);
     if(!valid())return;
     const receipt=result.receipt;if(receipt?.payload?.publication_approved!==false||receipt?.payload?.economic_rights!==false||receipt?.payload?.status!=='private_candidate')throw Error('Неверный статус пакета.');
     const key=PREFIX+receipt.payload.manifest_sha256.slice(0,48);
     await notebook.mutate(entries=>{
       const i=entries.findIndex(x=>x.id===key);
       if(i<0&&entries.filter(x=>x.id?.startsWith(PREFIX)).length>=20)throw Error('Максимум 20 личных заявок. Удали ненужные.');
       const entry={id:key,kind:'note',title:('Заявка: '+manifest.title).slice(0,200),content:JSON.stringify(receipt),tags:[TAG],updated:Math.max(Date.now(),(entries[i]?.updated||0)+1)};
       if(i<0)entries.unshift(entry);else entries[i]=entry;
     });
     if(valid()){check.checked=false;toast('Подписанная личная заявка сохранена.');await load();}
   }catch(e){if(valid())status.textContent=e.message;}finally{working=false;if(valid())update();}
 });prepare.className='feature-primary';prepare.disabled=true;
 const update=()=>{const a=rows.find(x=>x.entry.id===select.value),v=a?.versions.find(x=>String(x.number)===version.value);summary.textContent=v?v.title+' · v'+v.number+'.0.0\n\n'+v.description+'\n\n'+v.instruction:'Сначала создай помощника в личной библиотеке.';prepare.disabled=working||loading||!v||!check.checked;};
 function versions(){version.replaceChildren();const a=rows.find(x=>x.entry.id===select.value);for(const v of [...(a?.versions||[])].reverse()){const o=el('option','Версия '+v.number);o.value=String(v.number);version.append(o);}check.checked=false;update();}
 select.onchange=versions;version.onchange=()=>{check.checked=false;update();};check.onchange=update;
 body.append(refresh,select,version,summary,permission,prepare,status,el('h3','Мои приватные заявки'),list);
 function download(value){
   if(!valid())return;const blob=new Blob([JSON.stringify(value,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download='agentix-release-candidate.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 async function load(){
   if(!valid()||loading)return;loading=true;refresh.disabled=true;prepare.disabled=true;status.textContent='Загрузка…';
   try{
     const entries=await notebook.load(true);if(!valid())return;rows=entries.map(readPrivateAgent).filter(Boolean);select.replaceChildren();
     for(const a of rows){const o=el('option',a.versions.at(-1).title);o.value=a.entry.id;select.append(o);}versions();
     list.replaceChildren();
     const packages=entries.filter(e=>e.id?.startsWith(PREFIX)&&e.tags?.includes(TAG));
     for(const entry of packages){
       let receipt;try{receipt=JSON.parse(entry.content);if(receipt?.payload?.status!=='private_candidate'||!receipt.payload.manifest)continue;}catch{continue;}
       const card=el('section',undefined,'feature-card'),result=el('p','Подпись не проверялась в этой сессии.','field-hint'),m=receipt.payload.manifest;
       const verify=btn('Проверить подпись',async()=>{if(working||!valid())return;verify.disabled=true;try{const v=await request('verify',{receipt},signal);if(valid())result.textContent=v.valid?'Подпись и владелец подтверждены. Не опубликован.':'Пакет не подтверждён.';}catch(e){if(valid())result.textContent=e.message;}finally{if(valid())verify.disabled=false;}});
       card.append(el('strong',String(m.title).slice(0,100)+' · v'+m.version+'.0.0'),el('p','Приватная заявка · не опубликовано'),result,verify,btn('Скачать JSON',()=>download(receipt)),btn('Удалить заявку',async()=>{if(working||!valid()||!confirm('Удалить эту приватную заявку?'))return;working=true;try{await notebook.mutate(values=>{const i=values.findIndex(e=>e.id===entry.id);if(i<0||values[i].updated!==entry.updated)throw Error('Заявка изменилась. Обнови список.');values.splice(i,1);});if(valid())await load();}catch(e){if(valid())toast(e.message);}finally{working=false;if(valid())update();}}));list.append(card);
     }
     if(!list.childElementCount)list.append(el('p','Заявок пока нет.'));
     status.textContent='Личные заявки: '+packages.length+' / 20';
   }catch(e){if(valid())status.textContent=e.message;}finally{loading=false;if(valid()){refresh.disabled=false;update();}}
 }
 root.addEventListener('toggle',()=>{if(root.open)void load();});
}

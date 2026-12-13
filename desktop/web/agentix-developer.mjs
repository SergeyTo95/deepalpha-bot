import {readPrivateAgent} from './agentix-private.mjs';
// Owner-only signed candidate packages; never an actual moderation submission.
export function releaseManifest(agent,version){
 if(!agent?.entry?.id||!agent.versions?.includes(version))throw Error('Выбери сохранённую версию.');
 return {agent_id:agent.entry.id,version:version.number,title:version.title,description:version.description,instruction:version.instruction,source:version.source??null,author:version.source?version.author:null,license:version.license??null};
}
// Stable retry ID for this owner and immutable manifest; no new random ID on refresh.
export async function submissionId(receipt,cryptoAPI=globalThis.crypto){
 const p=receipt?.payload;
 if(!/^[a-f0-9]{64}$/.test(p?.owner||'')||!/^[a-f0-9]{64}$/.test(p?.manifest_sha256||''))throw Error('Некорректный подписанный пакет.');
 const digest=new Uint8Array(await cryptoAPI.subtle.digest('SHA-256',new TextEncoder().encode('agentix-review-v1:'+p.owner+':'+p.manifest_sha256)));
 const bytes=digest.slice(0,16);bytes[6]=(bytes[6]&15)|128;bytes[8]=(bytes[8]&63)|128;
 const s=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');return [s.slice(0,8),s.slice(8,12),s.slice(12,16),s.slice(16,20),s.slice(20)].join('-');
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
async function reviewRequest(action,data,signal){
 const r=await fetch('/web-api/v1/agentix/review/'+action,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data),signal:signal?AbortSignal.any([signal,AbortSignal.timeout(15000)]):AbortSignal.timeout(15000)});
 const j=await r.json();if(!r.ok||!j.ok)throw Error(errors[j.error]||({agentix_review_disabled:'Модерация не активирована.',agentix_submission_limit:'Максимум 10 заявок.',agentix_revision_conflict:'Запись изменилась. Обнови список.'}[j.error])||'Не удалось выполнить действие.');return j.result;
}
export function mountAgentixDeveloper(root,{notebook,currentAccount=()=>null,signal,openAuth,toast=()=>{}}={}){
 const account=currentAccount(),valid=()=>!signal?.aborted&&root.isConnected&&currentAccount()===account&&notebook?.account===account;
 root.append(el('summary','Кабинет разработчика · Agentix Security'));
 const body=el('div',undefined,'feature-card workbench-form');root.append(body);
 body.append(el('h3','Подготовка к публикации'),el('p','Сервер проверяет структуру, известные признаки секретов и происхождение шаблона, подписывает неизменяемую версию. Это не модерация и не публикация. Подписанные пакеты остаются личными до отдельной передачи модератору; продажи и выплаты закрыты.','field-hint'));
 if(!account||!notebook){body.append(btn('Войти',()=>openAuth?.()));return;}
 const select=el('select'),version=el('select'),summary=el('pre',undefined,'artifact-preview'),status=el('p','','field-hint'),list=el('div'),check=el('input');check.type='checkbox';status.setAttribute('role','status');
 select.setAttribute('aria-label','Помощник');version.setAttribute('aria-label','Версия');
 const permission=el('label','Разрешаю отправить выбранную инструкцию на сервер Велии для проверки. Не содержит секретов и чужих закрытых данных.');permission.prepend(check);
 let rows=[],working=false,loading=false;
 const queue=el('div'),queueStatus=el('p','','field-hint');let queueEnabled=false,queueBusy=false;
 async function loadQueue(){
   if(!valid()||queueBusy)return;queueBusy=true;
   try{const state=await reviewRequest('status',{},signal);if(!valid())return;queueEnabled=state.queue_enabled;queue.replaceChildren();queueStatus.textContent=queueEnabled?'Закрытая модерация доступна. Публичная публикация отключена.':'Закрытая модерация ещё не активирована.';if(!queueEnabled)return;
     const mine=await reviewRequest('mine',{},signal);if(!valid())return;queue.append(el('h3','Переданные заявки'));
     for(const item of mine.items){const row=el('section',undefined,'feature-card');row.append(el('strong',item.manifest.title+' · v'+item.manifest.version),el('p',({pending:'Ожидает проверки',reviewed:'Проверено · не опубликовано',rejected:'Отклонено'})[item.state]),btn('Удалить переданную заявку',async()=>{if(!valid()||!confirm('Удалить заявку из очереди?'))return;try{await reviewRequest('remove',{id:item.id,revision:item.revision},signal);if(valid())await loadQueue();}catch(e){if(valid())toast(e.message);}}));queue.append(row);}
     if(state.reviewer){const pending=await reviewRequest('review',{},signal);if(!valid())return;queue.append(el('h3','Закрытая очередь модератора'));
       for(const item of pending.items){const row=el('section',undefined,'feature-card'),detail=el('details');detail.append(el('summary','Инструкция и источник'),el('pre',item.manifest.instruction,'artifact-preview'),el('p',item.manifest.source||'Авторский шаблон'),el('p',item.sha256));row.append(el('strong',item.manifest.title+' · v'+item.manifest.version),el('p',item.manifest.description),detail);
         for(const [state,label] of [['reviewed','Отметить проверенным'],['rejected','Отклонить']])row.append(btn(label,async()=>{if(!valid()||!confirm(label+'? Публичной публикации не будет.'))return;try{await reviewRequest('decide',{id:item.id,revision:item.revision,state},signal);if(valid())await loadQueue();}catch(e){if(valid())toast(e.message);}}));queue.append(row);}
     }
   }catch(e){if(valid())queueStatus.textContent=e.message;}finally{queueBusy=false;}
 }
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
 body.append(refresh,select,version,summary,permission,prepare,status,el('h3','Мои приватные заявки'),list,el('h3','Модерация'),queueStatus,btn('Обновить очередь',async()=>{await loadQueue();if(valid())await load();}),queue);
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
     await loadQueue();if(!valid())return;
     for(const entry of packages){
       let receipt;try{receipt=JSON.parse(entry.content);if(receipt?.payload?.status!=='private_candidate'||!receipt.payload.manifest)continue;}catch{continue;}
       const card=el('section',undefined,'feature-card'),result=el('p','Подпись не проверялась в этой сессии.','field-hint'),m=receipt.payload.manifest;
       const verify=btn('Проверить подпись',async()=>{if(working||!valid())return;verify.disabled=true;try{const v=await request('verify',{receipt},signal);if(valid())result.textContent=v.valid?'Подпись и владелец подтверждены. Не опубликован.':'Пакет не подтверждён.';}catch(e){if(valid())result.textContent=e.message;}finally{if(valid())verify.disabled=false;}});
       card.append(el('strong',String(m.title).slice(0,100)+' · v'+m.version+'.0.0'),el('p','Приватная заявка · не опубликовано'),result,verify,btn('Скачать JSON',()=>download(receipt)),btn('Удалить заявку',async()=>{if(working||!valid()||!confirm('Удалить эту приватную заявку?'))return;working=true;try{await notebook.mutate(values=>{const i=values.findIndex(e=>e.id===entry.id);if(i<0||values[i].updated!==entry.updated)throw Error('Заявка изменилась. Обнови список.');values.splice(i,1);});if(valid())await load();}catch(e){if(valid())toast(e.message);}finally{working=false;if(valid())update();}}));if(queueEnabled){const send=btn('Передать модератору',async()=>{if(!valid()||!confirm('Подтверждаю права на материал и согласен передать выбранную инструкцию модератору. В тексте нет секретов и частных данных.'))return;send.disabled=true;try{const id=await submissionId(receipt);if(!valid())return;await reviewRequest('submit',{id,receipt,confirmed:true},signal);if(valid()){toast('Заявка передана. Не опубликована.');await loadQueue();}}catch(e){if(valid())toast(e.message);}finally{if(valid())send.disabled=false;}});card.append(send);}list.append(card);
     }
     if(!list.childElementCount)list.append(el('p','Заявок пока нет.'));
     status.textContent='Личные заявки: '+packages.length+' / 20';
   }catch(e){if(valid())status.textContent=e.message;}finally{loading=false;if(valid()){refresh.disabled=false;update();}}
 }
 root.addEventListener('toggle',()=>{if(root.open)void load();});
}

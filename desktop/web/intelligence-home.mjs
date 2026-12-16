// Explicit, local navigation. No model call, permission expansion or paid-model switch.
const destinations=Object.freeze({
 'мой день':'today','сегодня':'today','today':'today','my day':'today',
 'deepalpha':'deepalpha','дипальфа':'deepalpha',
 'финансы':'finance','finance':'finance','инвестиции':'finance',
 'исследования':'research','research':'research',
 'здоровье':'medical','медицинский центр':'medical','health':'medical',
 'питание':'nutrition','nutrition':'nutrition',
 'рабочий центр':'workbench','выполнить работу':'workbench','workbench':'workbench',
 'поручения':'autopilot','задачи':'autopilot','tasks':'autopilot',
 'проекты':'projects','projects':'projects','напоминания':'pulse','reminders':'pulse',
 'заметки':'notes','notes':'notes','учёба':'tutor','учеба':'tutor','study':'tutor',
 'создание приложений':'agentix','agentix':'agentix','маркетплейс':'agentix','каталог агентов':'agentix',
 'тарифы':'balance','баланс':'balance','токены':'balance','pricing':'balance','balance':'balance'
});
export function navigationIntent(value){
 if(typeof value!=='string'||value.length>100)return null;
 const clean=value.normalize('NFKC').toLowerCase().trim().replace(/^(?:велия|velia)[,\s]+/u,'').replace(/[.!?]+$/u,'').trim();
 const match=clean.match(/^(?:открой|покажи|перейди в|open|show)\s+(.+)$/u);
 return match&&Object.hasOwn(destinations,match[1])?destinations[match[1]]:null;
}
// Deliberately narrow: an explicit named command only opens a prefilled form.
export function deepAlphaIntent(value){
 if(typeof value!=='string'||value.length>520)return null;
 const clean=value.normalize('NFKC').trim();
 const m=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deepalpha|дипальфа)[,:\s]+(?:(?:проанализируй|разбери|analyze)\s+)?(https:\/\/(?:www\.)?polymarket\.com\/(?:[a-z]{2}\/)?(?:event|market)\/[a-z0-9-]{1,200}(?:\/[a-z0-9-]{1,200})?\/?)(?:[?#]\S*)?$/iu);
 if(m)return {url:m[1]};
 const onlyLink=clean.match(/^(https:\/\/(?:www\.)?polymarket\.com\/(?:[a-z]{2}\/)?(?:event|market)\/[a-z0-9-]{1,200}(?:\/[a-z0-9-]{1,200})?\/?)(?:[?#]\S*)?$/iu);
 if(onlyLink)return {url:onlyLink[1]};
 const marketRequest=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deepalpha|дипальфа)[,:\s]+(?:прогноз\s+(?:на|по)|(?:найди|проверь|разбери)\s+рынок|forecast\s+(?:for|on))\s+(.{5,280})$/iu);
 if(marketRequest&&!/^https?:\/\//iu.test(marketRequest[1]))return {marketQuery:marketRequest[1]};
 const news=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deepalpha|дипальфа)[,:\s]+(?:новости(?:\s+про)?|разбери(?:\s+новости(?:\s+про)?)?|news(?:\s+about)?)\s+(.{8,280})$/iu);
 return news&&!/^https?:\/\//iu.test(news[1])?{topic:news[1]}:null;
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(label,fn)=>{const n=el('button',label);n.type='button';n.onclick=fn;return n;};
export function mountToday(root,{pulse,missions,attention,signal,open,openResource,toast}){
 const info=el('p','Здесь собраны напоминания и поручения из Велии. Подключённые почта и календарь открываются отдельно.','field-hint');
 const toolbar=el('div',undefined,'feature-actions'),status=el('p','Загрузка…','field-hint'),groups=el('div',undefined,'today-groups');
 status.setAttribute('role','status');
 const valid=()=>!signal.aborted&&root.isConnected;
 let syncing=false,loaded=false;
 const refresh=button('Обновить',async()=>{if(syncing||!valid())return;syncing=true;refresh.disabled=true;try{
   await pulse.sync();if(!valid())return;loaded=true;draw();
 }catch(e){if(valid()){status.textContent='Не удалось обновить данные. Последняя доступная сводка может быть неполной.';toast(e.message);}}
 finally{syncing=false;if(valid())refresh.disabled=false;}});
 toolbar.append(refresh,button('Напомнить',()=>open('pulse')),button('Новое поручение',()=>open('autopilot')));
 root.append(info,toolbar,status,groups);
 function draw(){
   if(!valid())return;
   const data=pulse.state(),zone=data.settings?.timezone||Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
   let summary;try{summary=attention(data,missions?.list()||[],{timezone:zone});}catch{status.textContent='Не удалось собрать сводку.';return;}
   status.textContent=(loaded?'Обновлено ':'Доступные данные · ')+new Intl.DateTimeFormat('ru',{dateStyle:'full',timeZone:zone}).format(new Date())+
    (missions&&!missions.loaded()?' · поручения ещё не загружены':'');
   groups.replaceChildren();
   for(const [key,label,empty] of [['decisions','Нужно твоё решение','Нет доступных записей'],['overdue','Просрочено','Нет доступных записей'],['today','Сегодня','Нет доступных записей на сегодня']]){
     const card=el('section',undefined,'feature-card today-card');card.append(el('h2',label+' · '+summary[key].length));
     if(!summary[key].length)card.append(el('p',empty,'field-hint'));
     for(const row of summary[key].slice(0,8)){
       const item=el('div',undefined,'today-row'),copy=el('div');copy.append(el('strong',row.title||'Поручение'));
       if(row.at!=null)copy.append(el('small',new Intl.DateTimeFormat('ru',{dateStyle:'short',timeStyle:'short',timeZone:zone}).format(row.at*1000)));
       item.append(copy,button('Открыть',()=>{if(row.resource)Promise.resolve(openResource(row.resource)).catch(e=>toast(e.message));else open('pulse');}));card.append(item);
     }
     if(summary[key].length>8)card.append(button('Показать остальные',()=>open('pulse')));
     groups.append(card);
   }
 }
 const unsub=pulse.subscribe(draw),unsubM=missions?.subscribe(draw);
 signal.addEventListener('abort',()=>{unsub();unsubM?.();},{once:true});
 draw();void refresh.onclick();
}

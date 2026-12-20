import {marketReference} from './deepalpha-link.mjs';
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
 'it студия':'it-studio','it-студия':'it-studio','it studio':'it-studio','написание кода':'it-studio',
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
// Work requests are navigation only: no prompt, snapshot, or company data goes to a model.
const companyShortcuts=[
 ['assign','Открыть форму задачи',/^(?:(?:поставить|назначить|создать) задачу в компании|(?:открой|покажи) форму задачи в компании|(?:assign|create) a company task)$/u],
 ['submit','Открыть мои задачи для сдачи',/^(?:(?:сдать|отправить) результат задачи в компании|(?:как|где) сдать результат задачи в компании|submit (?:my|a) company task result)$/u],
 ['review','Открыть результаты на проверке',/^(?:(?:покажи|открой) (?:результаты|задачи) на проверке в компании|(?:show|open) company tasks for review)$/u],
 ['workday','Открыть мой рабочий день',/^(?:что у меня сегодня по работе|(?:покажи|открой) (?:мой рабочий день|мои задачи (?:на работе|в компании))|(?:show|open) my (?:workday|company tasks))$/u],
 ['decisions','Открыть центр решений',/^(?:что (?:жд[её]т решения|нужно согласовать) в компании|(?:покажи|открой) (?:центр решений(?: компании)?|согласования в компании)|(?:show|open) (?:company decisions|the company decision center))$/u],
 ['answers','Открыть ответы по моим задачам',/^(?:есть ли ответы по моим (?:рабочим )?задачам|(?:покажи|открой) ответы по моим (?:рабочим )?задачам|(?:show|open) (?:replies on my work tasks|my company task replies))$/u],
 ['home','Открыть компанию',/^(?:открой (?:раздел )?компани[юя]|перейди в раздел компания|open (?:my company|company workspace))$/u],
];
export function companyShortcut(value){
 if(typeof value!=='string'||value.length>120||/[\r\n]/u.test(value))return null;
 const clean=value.normalize('NFKC').toLowerCase().trim().replace(/^(?:велия|velia)[,:\s]+/u,'').replace(/[.!?]+$/u,'').trim().replace(/\s+/gu,' ');
 const row=companyShortcuts.find(([, ,pattern])=>pattern.test(clean));
 return row?{section:row[0],label:row[1]}:null;
}
// Deliberately narrow: an explicit named command only opens a prefilled form.
export function deepAlphaIntent(value){
 if(typeof value!=='string'||value.length>520)return null;
 const clean=value.normalize('NFKC').trim();
 const command=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deep\s*alpha|дип\s*альфа)[,:\s]+(?:(?:проанализируй|разбери|analyze)\s+)?(https:\/\/\S+)$/iu);
 const link=marketReference(command?command[1]:clean);if(link)return {url:link};
 const marketRequest=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deep\s*alpha|дип\s*альфа)[,:\s]+(?:прогноз\s+(?:на|по)|(?:найди|проверь|разбери)\s+рынок|forecast\s+(?:for|on))\s+(.{5,280})$/iu);
 if(marketRequest&&!/^https?:\/\//iu.test(marketRequest[1]))return {marketQuery:marketRequest[1]};
 const venue=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:найди|покажи)\s+(?:на\s+)?(?:polymarket|поли?маркет(?:е)?)[,:\s]+(.{5,240})$/iu);
 if(venue&&!/^https?:\/\//iu.test(venue[1]))return {marketQuery:venue[1]};
 const news=clean.match(/^(?:(?:велия|velia)[,\s]+)?(?:deep\s*alpha|дип\s*альфа)[,:\s]+(?:новости(?:\s+про)?|разбери(?:\s+новости(?:\s+про)?)?|news(?:\s+about)?)\s+(.{8,280})$/iu);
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

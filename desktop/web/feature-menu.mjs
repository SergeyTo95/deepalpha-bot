import {sectionLabel} from './site-locale.mjs';
// Local menu catalog: existing sections only; no network, auth changes or generated HTML.
export const MENU_GROUPS = [
 {id:'workspace',title:'Рабочее пространство',icon:'folder',keywords:'работа workspace business',sections:[
  {title:'Организация',items:[['projects','проекты project files материалы'],['it-studio','it студия написание кода разработка репозиторий github тесты dev coding studio'],['shared','совместные team collaboration команда'],['company','компания бизнес сотрудники приглашения проекты crm бронирование company business team'],['autopilot','задачи миссии фоновые поручения automation tasks missions'],['secretary','секретарь встречи письма календарь assistant secretary meeting']]},
  {title:'Деньги и работа',items:[['finance','финансы бюджет инвестиции расходы доход financial finance portfolio'],['deepalpha','deepalpha дипальфа криптоактивы крипта корреляция просадка crypto risk comparison'],['work','заработок работа вакансии доход freelance income jobs']]}]},
 {id:'knowledge',title:'Здоровье и обучение',icon:'heart',keywords:'health education knowledge',sections:[
  {title:'Здоровье',items:[['medical','медицинский врач симптомы анализы обследование health medical'],['nutrition','нутрициологический питание продукты калории витамины рацион usda food nutrition']]},
  {title:'Знания',items:[['research','исследования наука статьи pubmed research science'],['tutor','учёба обучение преподаватель уроки языки education tutor study']]}]},
 {id:'creation',title:'ИИ и автоматизация',icon:'spark',keywords:'creative studio ai agent',sections:[
  {title:'Создание',items:[['studio','студия изображения картинки фото генерация image art media studio']]},
  {title:'Автоматизация',items:[['agents','агенты browser agent браузер инструменты'],['agentix','agentix marketplace маркетплейс каталог агенты saas бизнес приложения создание сервисов builder']]}]},
 {id:'personal',title:'Личное',icon:'bookmark',keywords:'personal life',sections:[
  {title:'Ежедневные',items:[['pulse','пульс напоминания уведомления расписание календарь pulse reminder notifications'],['notes','заметки блокнот списки избранное идеи идея notes notebook'],['map','места карта маршруты адрес map places location']]},
  {title:'Контекст',items:[['memory','память контекст запомнить memory']]}]},
 {id:'settings',title:'Настройки',icon:'settings',keywords:'settings preferences account',sections:[
  {title:'Аккаунт',items:[['profile','персонализация профиль аккаунт язык account profile settings'],['balance','баланс оплата тариф подписка токены лимиты billing subscription tokens'],['guardian','безопасность конфиденциальность privacy guardian security']]},
  {title:'Возможности',items:[['plugins','подключения плагины google gmail drive sheets github railway figma integrations connections'],['voice','голос озвучивание микрофон voice audio sound']]}]}
];
export function normalizeMenu(value){return String(value??'').normalize('NFKC').toLocaleLowerCase().replace(/ё/g,'е').trim();}
export function menuMatches(query,...fields){
 const terms=normalizeMenu(query).split(/\s+/).filter(Boolean);
 const hay=normalizeMenu(fields.join(' '));
 return terms.every(t=>hay.includes(t));
}
export function menuIds(){return MENU_GROUPS.flatMap(g=>g.sections.flatMap(s=>s.items.map(i=>i[0])));}
// One navigation catalog. Live menu entries supply the title and action; the
// existing menu groups enrich search, without becoming an access-control list.
const how={
 medical:'Вопросы о симптомах и результатах обследований.',
 nutrition:'Питание, рацион и состав продуктов.',
 company:'Рабочее пространство компании, задачи и приглашения.',
 projects:'Материалы, решения и работа по отдельным проектам.',
 'it-studio':'Задачи по коду, тесты и ревью изменений в репозитории.',
 shared:'Совместные обсуждения с приглашёнными участниками.',
 autopilot:'Поручения Велии, ход выполнения и результаты.',
 pulse:'Личные напоминания, расписание и план дня.',
 notes:'Личные заметки, идеи и списки.',
 tutor:'Уроки, обучение и продолжение занятий.',
 research:'Материалы и исследования из твоих диалогов.',
 deepalpha:'Прогнозы и разбор событий Polymarket.',
 plugins:'Подключение Google и других сервисов.',
 balance:'Тариф, подписка и баланс токенов.',
 finance:'Бюджет, расходы и инвестиции.',
};
const navWords=/^(?:где(?:\s+(?:мне|могу я|можно))?(?:\s+(?:найти|открыть|посмотреть|находится))?|как (?:найти|открыть|попасть в)|в каком разделе|куда (?:записать|сохранить|зайти)|какой раздел (?:нужен|выбрать)|покажи|открой|перейди в|where (?:is|are|can i find)|how (?:do i|to) (?:open|find)|open|show)(?=\s|$)\s*/u;
const filler=new Set('я мне мою мои свой свою свои в на и то чтобы где какой как что для можно найти открыть нужен раздел разделе по хочу нужно раздела the a my i to for and please'.split(' '));
const tokens=value=>normalizeMenu(value).match(/[\p{L}\p{N}]+/gu)||[];
const plain=value=>tokens(value).join(' ');
const rowTerms=(value)=>tokens(value).filter(x=>!filler.has(x));
const shares=(a,b)=>a===b||(Math.min(a.length,b.length)>=4&&a.slice(0,Math.min(6,a.length,b.length))===b.slice(0,Math.min(6,a.length,b.length)));
export function navigatorEntries(items,extras=[]){
 const meta=new Map(MENU_GROUPS.flatMap(g=>g.sections.flatMap(s=>s.items.map(([id,keywords])=>[id,{group:s.title,keywords}]))));
 return [...items,...extras].filter(x=>x.id&&x.label).map(x=>({
  ...x,...(meta.get(x.id)||{}),description:Object.hasOwn(how,x.id)?how[x.id]:(x.description||''),
 }));
}
export function findNavigator(value,entries,{search=false,alias=null}={}){
 if(typeof value!=='string'||value.length>180||/[\r\n]/u.test(value))return null;
 const clean=normalizeMenu(value).replace(/^(?:велия|velia)[,:\s]+/u,'').replace(/[.!?]+$/u,'').trim();
 const match=clean.match(navWords),query=(match?clean.slice(match[0].length):clean).replace(/^(?:раздел(?:е)?|section)(?=\s|$)\s*/u,'');
 if(!query)return search||match?{rows:[],browse:true}:null;
 const key=plain(query);
 if(!key)return search?{rows:[]}:null;
 const exact=entries.filter(e=>[e.label,e.id].some(v=>plain(v)===key));
 const aliasId=alias?.(query),byAlias=entries.find(e=>aliasId===e.id);
 if(exact.length||byAlias)return {rows:exact.length?exact.slice(0,5):[byAlias]};
 if(!search&&(!match||/^(?:покажи|открой|перейди|open|show)(?:\s|$)/u.test(match[0].trim())))return null;
 const terms=rowTerms(query);if(!terms.length)return {rows:[],browse:true};
 const found=entries.flatMap(row=>{
  const title=tokens(row.label),other=tokens(row.keywords),hint=tokens(row.description);
  const weights=terms.map(t=>title.some(w=>shares(t,w))?5:other.some(w=>shares(t,w))?3:hint.some(w=>shares(t,w))?1:0);
  const covered=weights.filter(Boolean).length;
  if(!covered||covered<Math.ceil(terms.length/2))return [];
  return [{row,score:weights.reduce((a,b)=>a+b,0)+covered*2}];
 }).sort((a,b)=>b.score-a.score);
 return {rows:found.filter(x=>x.score>=found[0].score-3).slice(0,search?8:3).map(x=>x.row),
  clarify:!found.length&&/^(?:где(?: находится)? раздел|в каком разделе|какой раздел|where is the section)(?:\s|$)/u.test(clean)};
}
export function makeNavigatorDialog({entries,resolve,select}){
 const dialog=el('dialog','velia-navigator'),heading=el('h2',null,'Навигатор Велии'),head=el('div','velia-navigator-head');
 heading.id='velia-navigator-title';dialog.setAttribute('aria-labelledby',heading.id);
 const close=el('button',null,'Закрыть');close.type='button';close.onclick=()=>dialog.close();
 head.append(heading,close);
 const label=el('label',null,'Какой раздел открыть?'),input=el('input');
 input.type='search';input.maxLength=170;input.autofocus=true;input.placeholder='Например, здоровье или приглашения';label.append(input);
 const copy=el('p','velia-navigator-copy');copy.setAttribute('role','status');
 const results=el('div','velia-navigator-results');
 const draw=()=>{
  const q=input.value.trim(),result=resolve(q,true);
  const rows=result?.browse?entries():result?.rows||[];
  copy.textContent=!q?'Назови раздел или опиши, что хочешь найти.':rows.length?
    (result?.browse?'Выбери раздел.':rows.length===1?'Подойдёт этот раздел.':'Вот ближайшие разделы. Выбери, что подходит.'):
    'Не нашла раздел. Попробуй «здоровье», «пригласить сотрудника» или «напоминания».';
  results.replaceChildren();
  for(const row of rows){
   const item=el('button','velia-navigator-choice');item.type='button';
   item.append(el('strong',null,row.label),el('small',null,row.description||row.group||'Раздел Велии'));
   item.onclick=()=>{dialog.close();select(row.id);};results.append(item);
  }
 };
 input.addEventListener('input',draw);
 dialog.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dialog.close();}});
 input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();if(results.childElementCount===1)results.firstElementChild.focus();}});
 dialog.append(head,label,copy,results);document.body.append(dialog);
 return {dialog,show(q=''){input.value=q;draw();if(!dialog.open)dialog.showModal();input.focus();},close(){if(dialog.open)dialog.close();}};
}
const icons={folder:'M3 7h7l2 2h9v11H3zM3 7V5h7l2 2',heart:'M20.8 8.5c0 4-8.8 10-8.8 10s-8.8-6-8.8-10a4.6 4.6 0 0 1 8.8-2 4.6 4.6 0 0 1 8.8 2z',spark:'m12 3 2.8 6.2L21 12l-6.2 2.8L12 21l-2.8-6.2L3 12l6.2-2.8z',bookmark:'M6 4h12v16l-6-4-6 4z',settings:'M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6l1.5 1.5m9.8 9.8 1.5 1.5M18.4 5.6l-1.5 1.5m-9.8 9.8-1.5 1.5M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8'};
function el(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;}
function svgIcon(key){
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d',icons[key]||icons.spark);svg.append(path);return svg;
}
export function setupFeatureMenu({nav,search,status,nutrition}){
 const buttons=new Map(Array.from(nav.querySelectorAll('button[data-section]'),b=>[b.dataset.section,b]));
 if(nutrition){nutrition.dataset.section='nutrition';nutrition.classList.remove('new-chat');buttons.set('nutrition',nutrition);}
 const known=new Set(menuIds());
 const friendly={shared:'Совместная работа',autopilot:'Задачи и поручения',medical:'Здоровье',nutrition:'Питание',agents:'ИИ-помощники',agentix:'Agentix',pulse:'Напоминания',map:'Места и маршруты',profile:'Мой профиль',plugins:'Подключить сервисы',balance:'Тариф и токены'};
 for(const [id,button] of buttons){if(!friendly[id])continue;const label=Array.from(button.childNodes).find(n=>n.nodeType===3&&n.textContent.trim());if(label)label.textContent=friendly[id];else{const span=button.querySelector('.feature-menu-text');if(span)span.textContent=friendly[id];}}
 const rawLabels=new Map();
 for(const [id,button] of buttons){
  const label=Array.from(button.childNodes).find(n=>n.nodeType===3&&n.textContent.trim())||button.querySelector('.feature-menu-text');
  if(label)rawLabels.set(id,{label,source:label.textContent});
 }
 // Preserve existing node identity, listeners, auth checks, badges and section actions.
 nav.replaceChildren();
 let saved={};try{const v=JSON.parse(localStorage.getItem('velia-menu-expanded-v1')||'{}');if(v&&typeof v==='object')saved=v;}catch{}
 const groups=[];
 for(const group of MENU_GROUPS){
  const details=el('details','feature-menu-group'),summary=el('summary','feature-menu-summary');
  summary.append(svgIcon(group.icon),el('span','feature-menu-title',group.title),el('span','feature-menu-chevron','›'));details.append(summary);
  details.open=typeof saved[group.id]==='boolean'?saved[group.id]:group.id==='workspace';
  const subgroups=[];
  for(const s of group.sections){
   const sub=el('div','feature-menu-subgroup');sub.append(el('div','feature-menu-subheading',s.title));
   const items=[];
   for(const [id,keywords] of s.items){
    const btn=buttons.get(id);if(!btn)continue;btn.classList.add('feature-menu-item');sub.append(btn);items.push({btn,keywords});
   }
   if(items.length){details.append(sub);subgroups.push({sub,items,title:s.title});}
  }
  if(!subgroups.length)continue;
  nav.append(details);groups.push({details,summary,group,subgroups});
  summary.addEventListener('click',event=>{if(search.value.trim()){event.preventDefault();return;}saved[group.id]=!details.open;try{localStorage.setItem('velia-menu-expanded-v1',JSON.stringify(saved));}catch{}});
 }
 // Fail open when a future section has not been assigned to the catalog.
 const extra=el('div','feature-menu-subgroup');
 for(const [id,btn] of buttons)if(!known.has(id))extra.append(btn);
 if(extra.childElementCount)nav.append(extra);
 const originalOpen=new Map();let searching=false;
 function apply(){
  const q=search.value.trim(),active=Boolean(q);let total=0;
  if(active&&!searching)for(const g of groups)originalOpen.set(g.group.id,g.details.open);
  for(const {details,group,subgroups} of groups){
   let count=0;
   for(const {sub,items,title} of subgroups){
    let visible=0;
    for(const {btn,keywords} of items){
     const match=!active||menuMatches(q,group.title,group.keywords,title,btn.textContent,keywords);
     btn.hidden=!match;if(match)visible++;
    }
    sub.hidden=visible===0;count+=visible;
   }
   details.hidden=count===0;total+=count;
   if(active)details.open=count>0;
   else if(searching)details.open=originalOpen.get(group.id)??false;
  }
  for(const btn of extra.children){btn.hidden=active&&!menuMatches(q,btn.textContent);if(!btn.hidden)total++;}
  extra.hidden=Array.from(extra.children).every(b=>b.hidden);
  searching=active;status.textContent=active?(total?'Найдено: '+total:'Ничего не найдено'):'';
  status.hidden=!active;
  if(!active)revealActive();
 }
 function revealActive(){
  if(searching)return;
  const current=nav.querySelector('[aria-current="page"]');
  const group=current?.closest('details');if(group)group.open=true;
 }
 const observer=new MutationObserver(revealActive);
 observer.observe(nav,{subtree:true,attributes:true,attributeFilter:['aria-current']});
 search.addEventListener('input',apply);
 search.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&search.value){e.preventDefault();e.stopPropagation();search.value='';apply();}
  else if(e.key==='Enter'&&search.value.trim()){e.preventDefault();const match=Array.from(nav.querySelectorAll('button[data-section]')).find(b=>!b.hidden&&!b.closest('[hidden]'));match?.click();}
 });
 apply();
 const entries=()=>navigatorEntries(Array.from(nav.querySelectorAll('button[data-section]')).filter(btn=>!btn.disabled).map(btn=>({
  id:btn.dataset.section,
  label:Array.from(btn.childNodes).filter(n=>n.nodeType===3||n.classList?.contains('feature-menu-text')).map(n=>n.textContent).join('').trim(),
 })));
 function localize(){
  for(const [id,{label,source}] of rawLabels)label.textContent=sectionLabel(id,source);
  for(const {group,summary} of groups)summary.querySelector('.feature-menu-title').textContent=sectionLabel(group.id==='personal'?'personalGroup':group.id,group.title);
  apply();
 }
 return {revealActive,entries,localize};
}

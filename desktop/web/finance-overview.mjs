import {financeRequest} from './finance.mjs';
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
// Never convert or sum different currencies; null is not zero.
export function overviewValues(report){
 return (report?.rows||[]).filter(r=>r.project===null).map(r=>({
   currency:r.currency,available:r.available??null,
   income:r.result==='no_data'?null:r.revenue??null,
   expense:r.result==='no_data'?null:r.expense??null,
   net:r.result==='no_data'?null:r.operating_cash_flow??null,
   asOf:r.balance_as_of??null
 }));
}
export async function mountFinanceOverview(root,{signal,request,toast,open,activate,backToChat,mountFinanceAutopilot}){
 const hero=el('div');hero.className='fin-hero';
 const intro=el('div');intro.append(el('span','VELIA · FINANCE'),el('h2','Финансы под контролем'),el('p','Твои деньги, планы и инвестиции в одном месте.'));
 const action=el('div');action.className='fin-actions';
 const plan=btn('Финансовые планы',()=>activate('planning'));plan.className='fin-primary';action.append(plan,btn('Открыть журнал',()=>activate('ledger')));
 if(backToChat)action.append(btn('К финансовому чату',backToChat));
 hero.append(intro,action);root.append(hero);
 const metrics=el('div');metrics.className='fin-kpis';
 const make=(name)=>{const box=el('article');box.className='fin-kpi';const title=el('span',name),value=el('div','—'),caption=el('small','Нет данных');value.className='fin-kpi-value';box.append(title,value,caption);metrics.append(box);return {value,caption};};
 const k={available:make('Доступные средства'),income:make('Доходы за месяц'),expense:make('Расходы за месяц'),net:make('Денежный результат'),alerts:make('Требуют внимания')};
 const currencyList=el('select');currencyList.setAttribute('aria-label','Валюта финансовой сводки');currencyList.hidden=true;
 const status=el('p','Загружаем финансовую сводку…');status.className='fin-status';status.setAttribute('role','status');
 const bar=el('div');bar.className='fin-overview-bar';bar.append(el('h2','Текущий месяц'),currencyList);
 const refresh=btn('Обновить',()=>load());bar.append(refresh);root.append(bar,metrics,status);
 let rows=[];
 const set=(key,value,caption)=>{k[key].value.textContent=value??'—';k[key].caption.textContent=caption;};
 function draw(){
   const r=rows.find(x=>x.currency===currencyList.value)||rows[0];
   for(const key of ['available','income','expense','net']){
     set(key,r?.[key]==null?null:r[key]+' '+r.currency,key==='available'?(r?.asOf?'Остаток на '+r.asOf:'Нет подтверждённого остатка'):'По внесённым операциям');
   }
 }
 currencyList.addEventListener('change',draw);
 const quick=el('div');quick.className='fin-quick';
 for(const [id,title,desc] of [['ledger','Учёт','Операции и выписки'],['planning','Планирование','Бюджеты и цели'],['investment','Инвестиции','Портфель и терминал'],['research','Исследования','Компании и экономика']]){
   const b=btn('',()=>activate(id));b.append(el('strong',title),el('small',desc));quick.append(b);
 }
 root.append(quick);
 async function load(){
   refresh.disabled=true;status.textContent='Загружаем сводку…';
   try{
     const tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
     const response=await financeRequest('analyze',{time_zone:tz,query:{preset:'month',time_zone:tz}},signal);
     signal?.throwIfAborted();if(!root.isConnected)return;
     const r=response.report;rows=overviewValues(r);const old=currencyList.value;currencyList.replaceChildren();
     for(const item of rows){const o=el('option',item.currency);o.value=item.currency;currencyList.append(o);}
     if(rows.some(x=>x.currency===old))currencyList.value=old;
     currencyList.hidden=rows.length<2;draw();status.textContent=rows.length?'Период: '+r.period_start+' — '+r.period_end+'. Данные пользователя, без банковской сверки.':'Пока нет операций и счетов.';
   }catch(e){
     if(signal?.aborted)return;rows=[];currencyList.hidden=true;currencyList.replaceChildren();draw();status.textContent=e.message||'Сводка недоступна.';
   }finally{if(!signal?.aborted)refresh.disabled=false;}
 }
 const attention=mountFinanceAutopilot(root,{request,signal,toast,open,onReport:r=>{
   set('alerts',r?String(r.alert_count+r.unusual_expense_count):null,r?(r.ledger_available?'По доступным данным':'Только по доступным планам'):'Проверка недоступна');
 }});
 await Promise.all([load(),attention]);
}

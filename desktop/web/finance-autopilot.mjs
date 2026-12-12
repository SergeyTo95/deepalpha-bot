// Financial attention dashboard. Pulse is an explicit reminder handoff, not automatic financial delivery.
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const button=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const labels={budget_exceeded:'Лимит превышен по записям',budget_projected_excess:'Возможное превышение бюджета',goal_overdue:'Срок цели прошёл',goal_due:'Приближается срок цели',invoice_overdue:'Просроченный счёт по введённым данным',invoice_due:'Приближается срок счёта',recurring_due:'Плановый платёж / поступление'};
export async function mountFinanceAutopilot(root,{request,signal,toast,open,onReport=()=>{}}){
 const box=el('section');box.className='feature-card';box.append(el('h3','Financial Autopilot'),el('p','Контроль сроков, сценарный прогноз и необычные расходы. Данные не сверены с банком.'));
 const output=el('div'),tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
 const weekly=button('Напоминать проверять финансы каждую неделю',()=>open('pulse',{title:'Проверить финансовый отчёт в VELIA',timezone:tz,schedule:{kind:'weekly',weekdays:[0],time:'09:00'}}));
 let latest=null;
 const download=button('Скачать сводку JSON',()=>{
   if(!latest||signal?.aborted)return;
   const url=URL.createObjectURL(new Blob([JSON.stringify(latest,null,2)],{type:'application/json'}));
   const link=el('a');link.href=url;link.download='velia-finance-'+latest.as_of+'.json';
   box.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 });
 download.disabled=true;
 const refresh=button('Обновить финансовую сводку',()=>load());
 async function load(){
   refresh.disabled=true;download.disabled=true;latest=null;output.replaceChildren(el('p','Проверяем финансовые события…'));
   try{
     const r=await request('attention',{time_zone:tz},signal);signal?.throwIfAborted();
     if(!box.isConnected)return;
     latest=r;download.disabled=false;onReport(r);
     output.replaceChildren(el('p','Состояние на '+r.as_of+'; ближайшие '+r.horizon_days+' дней.'));
     if(!r.ledger_available)output.append(el('p','Журнал не заполнен: анализ расходов недоступен.'));
     if(!r.alert_count)output.append(el('p','По доступным планам предупреждений нет.'));
     for(const a of r.alerts){
       const row=el('div');row.className='fin-alert';row.append(el('p',labels[a.code]+': '+a.name+(a.due?' · '+a.due:'')+' · '+a.currency));
       if(a.due&&a.due>=r.as_of)row.append(button('Напомнить в Pulse',()=>open('pulse',{title:'Проверить финансовое обязательство в VELIA',timezone:tz,schedule:{kind:'once',date:a.due,time:a.due===r.as_of?'':'09:00'}})));
       output.append(row);
     }
     if(r.alert_count>r.alerts.length)output.append(el('p','Показано '+r.alerts.length+' из '+r.alert_count+' предупреждений.'));
     for(const b of r.budget_forecasts)output.append(el('p','Бюджет '+b.name+': '+b.recorded+' / '+b.limit+' '+b.currency+'; сценарий к концу месяца: '+(b.projected_month_end??'недостаточно данных')));
     output.append(el('h4','Необычные расходы за 7 дней'));
     if(!r.unusual_expense_count)output.append(el('p','Нет обнаруженных отклонений по заданным правилам; это не подтверждает отсутствие проблем.'));
     for(const a of r.unusual_expenses)output.append(el('p',a.date+' · '+a.project+' / '+a.category+': '+a.amount+' '+a.currency+'; медиана предыдущих '+a.history_count+' расходов: '+a.historical_median+'; проверить вручную.'));
     const methodology=el('details');methodology.className='fin-fold';methodology.append(el('summary','Методика расчётов'),el('p','Прогноз: линейное продолжение записанных расходов. Отклонение: выше 3× медианы и медианы + 6 MAD, минимум 8 прошлых записей. Это не доказательство мошенничества.'));output.append(methodology);
   }catch(e){if(!signal?.aborted&&e.name!=='AbortError'){output.replaceChildren(el('p','Предупреждения пока недоступны.'));onReport(null);toast(e.message);}}
   finally{if(!signal?.aborted)refresh.disabled=false;}
 }
 const actions=el('div');actions.className='fin-actions';actions.append(refresh,weekly);const extra=el('details');extra.className='fin-fold';extra.append(el('summary','Экспорт и уведомления'),download);box.append(actions,extra,el('p','Pulse открывает форму напоминания: время и сохранение подтверждает пользователь. Суммы и названия счетов не передаются в уведомление. Автоматическая рассылка отчётов не включена.'),output);
 root.append(box);await load();
}

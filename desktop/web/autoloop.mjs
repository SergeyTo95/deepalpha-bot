// Safe natural-language drafts for the existing durable Agent scheduler.
const scheduleDays=['понедельник','вторник','среду','четверг','пятницу','субботу','воскресенье'];
const englishDays=['monday','tuesday','wednesday','thursday','friday','saturday','sunday'];
export function personalAutomationIntent(value,timezone){
  const text=String(value||'').normalize('NFKC').trim().toLowerCase();
  if(!text||text.length>1000||/\?/.test(text))return null;
  let timing=text.match(/^(?:кажд(?:ый|ую|ое)\s+(день|понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)|every\s+(day|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|ежедневно|daily)(?=\s|[,.:])/u);
  let calendarSpec=null;
  if(!timing){
    timing=text.match(/^(?:по\s+будням|каждый\s+будний\s+день|every\s+weekday|on\s+weekdays)(?=\s|[,.:])/u);
    if(timing)calendarSpec={kind:'weekly',weekdays:[0,1,2,3,4]};
  }
  if(!timing){
    timing=text.match(/^(?:каждого\s+(\d{1,2})\s+числа|каждый\s+месяц\s+(\d{1,2})\s+числа|every\s+month\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?|(?:в\s+)?последний\s+день\s+(?:каждого\s+)?месяца|every\s+last\s+day\s+of\s+the\s+month)(?=\s|[,.:])/u);
    if(timing){const day=Number(timing[1]||timing[2]||timing[3]||-1);if(day!==-1&&(day<1||day>31))return null;calendarSpec={kind:'monthly',monthday:day};}
  }
  if(!timing){
    timing=text.match(/^(?:each|every)\s+(first|second|third|fourth|fifth|last)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s+of\s+(?:the|each)\s+month(?=\s|[,.:])/u);
    if(timing)calendarSpec={kind:'monthly',ordinal:timing[1]==='last'?-1:['first','second','third','fourth','fifth'].indexOf(timing[1])+1,weekday:englishDays.indexOf(timing[2])};
  }
  if(!timing){
    timing=text.match(/^(?:каждый\s+)?(первый|второй|третий|четв[её]ртый|пятый|последний|первую|вторую|третью|четв[её]ртую|пятую|последнюю|первое|второе|третье|четв[её]ртое|пятое|последнее)\s+(понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\s+(?:каждого\s+)?месяца(?=\s|[,.:])/u);
    if(timing){const ordinal=timing[1].startsWith('послед')?-1:['перв','втор','трет','четв','пят'].findIndex(prefix=>timing[1].startsWith(prefix))+1;calendarSpec={kind:'monthly',ordinal,weekday:scheduleDays.indexOf(timing[2])};}
  }
  if(!timing)return null;
  const rest=text.slice(timing[0].length);
  if(!/(?:собира|провер|сводк|обзор|план|показыва|подготов|summari[sz]|collect|review|check|brief|plan|list|show|gather)/u.test(rest))return null;
  if(/(?:напомин|напомни|remind|отмени|cancel|удал|delete|публику|publish|отправ|send|куп[иу]|buy|оплач|pay|измен|change|назнач|invite|приглас|отвечай|reply|создавай|create|ставь\s+задач)/u.test(rest))return null;
  const task=/задач|поручен|\btasks?\b/u.test(rest);
  const calendar=/календар|встреч|\bcalendar\b|\bmeetings?\b/u.test(rest);
  const mail=/почт|письм|gmail|inbox|\bemail\b|\bmail\b/u.test(rest);
  if(!task&&!calendar&&!mail)return null;
  let unsupported=mail?['mail']:[];
  const day=timing[1]||timing[2],weekday=Math.max(scheduleDays.indexOf(day),englishDays.indexOf(day));
  const at=rest.match(/(?:^|\s)(?:в|at)\s+([01]?\d|2[0-3])(?::([0-5]\d))?(?=\s|[,.:]|$)/u);
  const time=at?String(Number(at[1])).padStart(2,'0')+':'+(at[2]||'00'):'';
  const extra={};
  const until=rest.match(/(?:^|\s)(?:до|until)\s+(\d{4}-\d{2}-\d{2})(?=\s|[,.:]|$)/u);
  if(until){if(!validDate(until[1]))return null;extra.until=until[1];}
  else if(/\buntil\b|(?:^|\s)до\s+(?:\d|конца|следующ|понедельник|вторник|сред|четверг|пятниц|суббот|воскресень)/u.test(rest))return null;
  const excluded=rest.match(/(?:^|\s)(?:кроме|except)\s+(\d{4}-\d{2}-\d{2}(?:\s*,\s*\d{4}-\d{2}-\d{2})*)(?=\s|[,.:]|$)/u);
  if(!excluded&&/(?:^|\s)(?:кроме|except)(?=\s|$)/u.test(rest))return null;
  if(excluded){const dates=excluded[1].split(/\s*,\s*/);if(dates.length>31||dates.some(d=>!validDate(d)))return null;extra.exclude_dates=dates;}
  const spec=calendarSpec||{kind:weekday<0?'daily':'weekly',weekday:Math.max(0,weekday)};
  return {instruction:({daily:'Ежедневный',weekly:'Еженедельный',monthly:'Ежемесячный'})[spec.kind]+' обзор',weekday:Math.max(0,weekday),...spec,...extra,time,timezone:String(timezone||''),tasks:task,calendar,unsupported};
}
const validDate=value=>{
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value)||value.startsWith('0000'))return false;
  const date=new Date(value+'T00:00:00Z');
  return Number.isFinite(+date)&&date.toISOString().slice(0,10)===value;
};
export function calendarScheduleSpec(d,{calendarConstraints=false,monthly=false}={}){
  if(d.kind==='interval_hours'){
    const hours=Number(d.hours);
    if(!Number.isInteger(hours)||hours<1||hours>168)throw Error('Укажи интервал от 1 до 168 часов.');
    return {kind:d.kind,hours};
  }
  if(!['daily','weekly','monthly'].includes(d.kind)||!/^([01]\d|2[0-3]):[0-5]\d$/.test(d.time))throw Error('Проверь период повторения и время.');
  if(d.kind==='monthly'&&!monthly)throw Error('Ежемесячный режим ещё недоступен на сервере.');
  const result={kind:d.kind,time:d.time};
  if(d.kind==='weekly'){
    const source=Array.isArray(d.weekdays)&&d.weekdays.length?[...new Set(d.weekdays.map(String))]:[d.weekday];
    if(source.length>7||source.some(x=>x===''||x==null||!Number.isInteger(Number(x))||Number(x)<0||Number(x)>6))throw Error('Выбери дни недели.');
    result.weekdays=[...new Set(source.map(Number))].sort((a,b)=>a-b);
  }
  if(d.kind==='monthly'){
    if(d.monthlyMode==='weekday'||(d.monthlyMode==null&&d.ordinal!=null)){
      const ordinal=Number(d.ordinal),weekday=Number(d.weekday);
      if(![-1,1,2,3,4,5].includes(ordinal)||!Number.isInteger(weekday)||weekday<0||weekday>6)throw Error('Выбери порядковый номер и день недели.');
      Object.assign(result,{ordinal,weekday});
    }else{
      const monthday=Number(d.monthday);
      if(!Number.isInteger(monthday)||monthday!==-1&&(monthday<1||monthday>31))throw Error('Выбери число месяца или последний день.');
      result.monthday=monthday;
    }
  }
  if(d.until){
    if(!calendarConstraints)throw Error('Дата окончания пока недоступна на сервере.');
    if(!validDate(d.until))throw Error('Проверь дату окончания.');
    result.until=d.until;
  }
  const dates=Array.isArray(d.exclude_dates)?d.exclude_dates:String(d.exclude_dates||'').trim().split(/[\s,;]+/).filter(Boolean);
  if(dates.length){
    if(!calendarConstraints)throw Error('Исключения по датам пока недоступны на сервере.');
    if(dates.length>31||dates.some(d=>!validDate(d)))throw Error('Укажи не более 31 даты в формате ГГГГ-ММ-ДД.');
    result.exclude_dates=[...new Set(dates)].sort();
  }
  return result;
}
export function personalSchedulePayload(d,{taskAvailable,calendarAvailable,calendarConstraints=false,monthly=false}){
  if(typeof d.instruction!=='string'||!d.instruction.trim()||!d.timezone)throw Error('Укажи время, название и часовой пояс.');
  try{new Intl.DateTimeFormat('en',{timeZone:d.timezone});}catch{throw Error('Проверь часовой пояс IANA.');}
  if(d.kind==='interval_hours')throw Error('Проверь период повторения.');
  const schedule=calendarScheduleSpec(d,{calendarConstraints,monthly});
  if(d.tasks&&!taskAvailable||d.calendar&&!calendarAvailable)throw Error('Источник недоступен. Обнови подключения.');
  const actions=[];
  if(d.tasks)actions.push({tool_name:'velia.tasks.list',arguments:{limit:50}});
  if(d.calendar)actions.push({tool_name:'google.calendar.events.list',arguments:{max_results:20}});
  if(!actions.length)throw Error('Выбери доступный источник.');
  return {instruction:d.instruction.trim().slice(0,200),timezone:d.timezone,schedule,actions};
}
export function calendarScheduleLabel(schedule){
  const days=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
  if(schedule.kind==='interval_hours')return 'Каждые '+schedule.hours+' ч.';
  const cadence=schedule.kind==='monthly'?(schedule.monthday===-1?'Последний день месяца':schedule.monthday!=null?String(schedule.monthday)+'-го числа месяца':(['Первый','Второй','Третий','Четвёртый','Пятый'][schedule.ordinal-1]||'Последний')+' '+days[schedule.weekday]+' месяца'):schedule.kind==='weekly'?'Еженедельно: '+(schedule.weekdays||[]).map(d=>days[d]).filter(Boolean).join(', '):'Ежедневно';
  return cadence+' в '+schedule.time+(schedule.until?' · до '+schedule.until+' включительно':'')+(schedule.exclude_dates?.length?' · пропусков: '+schedule.exclude_dates.length:'');
}
// Presentation-only plan from the bounded, persisted read results.
export function scheduledReview(job){
  const actions=job?.actions;
  if(!Array.isArray(actions)||!actions.length||!actions.every(a=>['velia.tasks.list','google.calendar.events.list'].includes(a.tool_name)))return null;
  const output={tasks:null,events:null,missing:[],limited:[]};
  for(const a of actions){
    const rows=a.result?.items;
    if(!Array.isArray(rows)){output.missing.push(a.tool_name);continue;}
    if(a.tool_name==='velia.tasks.list'){
      output.tasks=rows.slice(0,50).filter(t=>t&&t.completed===false&&typeof t.title==='string')
        .map(t=>({title:t.title.slice(0,300)}));
      if(rows.length>=50)output.limited.push(a.tool_name);
    }else{
      output.events=rows.slice(0,20).filter(e=>e&&typeof e.title==='string'&&e.status!=='cancelled')
        .map(e=>({title:e.title.slice(0,300),start:String(e.start?.dateTime||e.start?.date||'').slice(0,80)}));
      if(rows.length>=20)output.limited.push(a.tool_name);
    }
  }
  return output;
}
// Explicit requests only: ordinary discussion of schedules never creates one.
export function parseAutoloop(text){
  const match=String(text||'').match(/^\s*(?:повторяй\s+каждые|repeat\s+every)\s+(\d+)\s*(минут(?:у|ы)?|час(?:а|ов)?|minutes?|hours?)\s*:\s*([\s\S]+)$/i);
  if(!match)return null;
  const interval=Number(match[1])*(/^(час|hour)/i.test(match[2])?60:1);
  if(interval<15||interval>10080||match[3].trim().length>4000)throw Error('Укажи интервал от 15 минут до 7 дней и поручение до 4000 символов.');
  const instruction=match[3].trim();
  const coding=/(?:исправь|почини|доработай).*(?:баг|ошибк|код|репозитор)|\bfix\b.*\b(?:bug|code|repository|repo)\b/i.test(instruction);
  return {instruction,interval_minutes:interval,event_types:['manual'],max_runs_per_day:1,enabled:true,...(coding?{kind:'coding'}:{})};
}

export function setupAutoloop({request,profile,currentId,open,toast}){
  const panel=document.getElementById('autoloop-rules');
  let rules=[],owner=null,timer=null,generation=0;
  function reset(){generation++;owner=null;rules=[];clearTimeout(timer);timer=null;panel.replaceChildren();panel.hidden=true;}
  function render(){
    panel.replaceChildren();
    if(owner!==profile()?.account){panel.hidden=true;return;}
    for(const rule of rules.filter(r=>r.conversation_id===currentId())){
      const card=document.createElement('article');card.className='background-task';
      const heading=document.createElement('strong');heading.textContent='Фоновое поручение · '+(rule.enabled?'включено':'на паузе');
      const text=document.createElement('p');text.textContent=rule.instruction;
      const cadence=document.createElement('small');cadence.textContent=(rule.interval_minutes?`Интервал: ${rule.interval_minutes} мин. · `:'По событиям · ')+`До ${rule.max_runs_per_day} запусков в сутки`;
      const actions=document.createElement('div');actions.className='background-actions';
      const button=(label,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=async()=>{b.disabled=true;try{await fn();}catch(e){toast(e.message);}finally{b.disabled=false;}};actions.append(b);};
      button(rule.enabled?'Остановить повторы':'Возобновить повторы',async()=>{const account=profile()?.account;await request(`autoloop/rules/${rule.id}/${rule.enabled?'disable':'enable'}`,{});if(profile()?.account===account)await poll();});
      if(rule.enabled)button('Запустить сейчас',async()=>{await request(`autoloop/rules/${rule.id}/events`,{id:crypto.randomUUID(),type:'manual',subject:'manual',detail:''});toast('Событие принято. Задача появится в очереди с учётом дневного лимита.');});
      card.append(heading,text,cadence,actions);panel.append(card);
    }
    panel.hidden=!panel.childElementCount;
  }
  async function poll(){
    clearTimeout(timer);timer=null;
    const account=profile()?.account;
    if(!account||!profile()?.background_tasks){reset();return;}
    if(owner!==account){reset();owner=account;}
    const token=generation;
    try{const data=await request('autoloop/rules');if(generation!==token||profile()?.account!==account)return;rules=data.rules||[];render();}
    catch{/* Existing background tasks still work against an older backend. */}
    finally{if(generation===token)timer=setTimeout(poll,20000);}
  }
  async function create(cid,model,spec,key,webSearch){
    const account=profile()?.account;
    const data=await request('autoloop/rules',{...spec,conversation_id:cid,model,idempotency_key:key,web_search:!!webSearch});
    if(profile()?.account!==account)throw Error('Сессия изменилась.');
    await poll();return data.rule;
  }
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});
  return {create,poll,reset,render};
}

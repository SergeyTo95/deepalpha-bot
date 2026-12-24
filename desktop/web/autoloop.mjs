// Safe natural-language drafts for the existing durable Agent scheduler.
const scheduleDays=['понедельник','вторник','среду','четверг','пятницу','субботу','воскресенье'];
const englishDays=['monday','tuesday','wednesday','thursday','friday','saturday','sunday'];
export function personalAutomationIntent(value,timezone){
  const text=String(value||'').normalize('NFKC').trim().toLowerCase();
  if(!text||text.length>1000||/\?/.test(text))return null;
  let timing=text.match(/^(?:кажд(?:ый|ую|ое)\s+(день|понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)|every\s+(day|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|ежедневно|daily)(?=\s|[,.:])/u);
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
  return {instruction:(weekday<0?'Ежедневный':'Еженедельный')+' обзор',kind:weekday<0?'daily':'weekly',weekday:Math.max(0,weekday),time,timezone:String(timezone||''),tasks:task,calendar,unsupported};
}
export function personalSchedulePayload(d,{taskAvailable,calendarAvailable}){
  if(typeof d.instruction!=='string'||!d.instruction.trim()||!d.timezone||!/^([01]\d|2[0-3]):[0-5]\d$/.test(d.time))throw Error('Укажи время, название и часовой пояс.');
  const weekday=Number(d.weekday);
  if(!['daily','weekly'].includes(d.kind)||d.kind==='weekly'&&(!Number.isInteger(weekday)||weekday<0||weekday>6))throw Error('Проверь период повторения.');
  if(d.tasks&&!taskAvailable||d.calendar&&!calendarAvailable)throw Error('Источник недоступен. Обнови подключения.');
  const actions=[];
  if(d.tasks)actions.push({tool_name:'velia.tasks.list',arguments:{limit:50}});
  if(d.calendar)actions.push({tool_name:'google.calendar.events.list',arguments:{max_results:20}});
  if(!actions.length)throw Error('Выбери доступный источник.');
  return {instruction:d.instruction.trim().slice(0,200),timezone:d.timezone,schedule:{kind:d.kind,time:d.time,...(d.kind==='weekly'?{weekdays:[weekday]}:{})},actions};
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

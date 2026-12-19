import {mountWebPush} from './web-push.mjs';
import {localParts,pulseAttention,pulseWhen,pulseTimeZone} from './pulse.mjs';
import {localDate} from './visits.mjs';
import {MISSION_LABELS} from './missions.mjs';
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;};
const button=(text,fn)=>{const b=node('button',text);b.type='button';b.onclick=fn;return b;};
const labels={active:'Запланировано',waiting:'Ждёт предыдущий шаг',done:'Выполнено',cancelled:'Отменено'};
const weeklyDigestTitle='Недельная сводка Пульса';
const weeklyDigest=item=>item.title===weeklyDigestTitle&&item.schedule.kind==='weekly'&&!item.resource;
const days=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
export function reminderForm(parent,{pulse,toast,signal,draft={},onSaved=()=>{}}){
  const form=node('form',null,'feature-form pulse-editor'),id=crypto.randomUUID();
  const field=(label,type,value)=>{const l=node('label',label),input=node(type==='textarea'?'textarea':'input');if(type!=='textarea')input.type=type;input.value=value??'';l.append(input);form.append(l);return input;};
  const title=field('О чём напомнить','textarea',draft.title);title.required=true;title.maxLength=500;title.rows=2;
  const repeat=node('select');repeat.setAttribute('aria-label','Повторение');for(const [value,text] of [['once','Один раз'],['daily','Каждый день'],['weekly','Каждую неделю'],['after','После другого напоминания']]){const option=node('option',text);option.value=value;repeat.append(option);}repeat.value=draft.after_id?'after':draft.schedule?.kind||'once';form.append(repeat);
  const date=field('Дата','date',draft.schedule?.date||localDate());
  const time=field('Время','time',draft.schedule?.time||'');
  const weekday=node('select');weekday.setAttribute('aria-label','День недели');['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'].forEach((label,i)=>{const option=node('option',label);option.value=i;weekday.append(option);});weekday.value=draft.schedule?.weekdays?.[0]??0;form.append(weekday);
  const parentSelect=node('select');parentSelect.setAttribute('aria-label','Предыдущий шаг');for(const item of pulse.state().items.filter(p=>['active','waiting'].includes(p.state))){const option=node('option',item.title);option.value=item.item_id;parentSelect.append(option);}if(draft.after_id)parentSelect.value=draft.after_id;form.append(parentSelect);
  const delay=field('Минут после выполнения предыдущего шага','number',draft.after_minutes??0);delay.min=0;delay.max=10080;
  const tz=field('Часовой пояс','text',draft.timezone||pulseTimeZone());tz.required=true;
  const follow=field('Повторить один раз, если не выполнено · минут, 0 — без повтора','number',draft.followup_minutes||0);follow.min=0;follow.max=10080;
  const quietLabel=node('label','Учитывать тихие часы'),quiet=node('input');quiet.type='checkbox';quiet.checked=draft.respect_quiet!==false;quietLabel.prepend(quiet);form.append(quietLabel);
  const advanced=node('details');advanced.append(node('summary','Дополнительные настройки'),tz.parentElement,follow.parentElement,quietLabel);form.append(node('small','Время по часовому поясу '+tz.value),advanced);const save=node('button','Сохранить напоминание');save.type='submit';form.append(save);
  function toggle(){date.parentElement.hidden=repeat.value!=='once';date.required=repeat.value==='once';time.parentElement.hidden=repeat.value==='after';time.required=repeat.value!=='after';weekday.hidden=repeat.value!=='weekly';parentSelect.hidden=delay.parentElement.hidden=repeat.value!=='after';parentSelect.required=repeat.value==='after';}repeat.onchange=toggle;toggle();
  form.onsubmit=async event=>{event.preventDefault();save.disabled=true;try{
    const kind=repeat.value,schedule=kind==='once'?{kind,date:date.value,time:time.value}:kind==='weekly'?{kind,time:time.value,weekdays:[Number(weekday.value)]}:{kind,time:time.value};
    const value={title:title.value.trim(),timezone:tz.value.trim(),schedule,resource:draft.resource||null,followup_minutes:Number(follow.value),respect_quiet:quiet.checked,...(kind==='after'?{after_id:parentSelect.value,after_minutes:Number(delay.value)}:{})};
    const item=await pulse.create(value,id);if(signal.aborted)return;toast('Напоминание сохранено.');onSaved(item);
  }catch(error){if(!signal.aborted)toast(error.message);}finally{if(!signal.aborted)save.disabled=false;}};parent.append(form);return form;
}
export async function mountPulse(parent,{pulse,webPush,notebook,toast,signal,draft={},missions,productEvent=()=>{},openResource=()=>{},openVisits=()=>{}}){
  const toolbar=node('div',null,'feature-actions'),editor=node('div'),cards=node('div',null,'pulse-cards'),overview=node('section',null,'pulse-overview'),inbox=node('div'),settingsBox=node('details');
  const deviceBox=node('details',null,'feature-advanced');deviceBox.append(node('summary','Уведомления на этом устройстве'));const devicePanel=node('section',null,'feature-card');deviceBox.append(devicePanel);mountWebPush(devicePanel,{webPush,signal});
  const settingsTitle=node('summary','Сводки, доставка и тихие часы');settingsBox.append(settingsTitle);
  let period='today',selectedNotice=null,markingAll=false,archiveOpen=false,visibleLimit=30;
  const openedNotice=node('section',null,'feature-card pulse-opened-notice');openedNotice.hidden=true;
  inbox.className='pulse-inbox';
  inbox.tabIndex=-1;

  const attention=node('section',null,'pulse-attention');
  const filter=node('select');filter.setAttribute('aria-label','Показать напоминания');for(const [v,t] of [['active','Предстоящие и незавершённые'],['done','Выполненные'],['cancelled','Отменённые']]){const o=node('option',t);o.value=v;filter.append(o);}
  const add=button('＋ Напоминание',()=>edit());add.classList.add('feature-primary');toolbar.append(add,button('Обновить',()=>load()),filter);settingsBox.classList.add('feature-advanced');parent.append(toolbar,editor,attention,overview,node('h2','Напоминания'),cards,inbox,deviceBox,settingsBox);
  if(draft.showInbox)parent.prepend(inbox);
  let editing=false,settingsDrawn=false;
  function edit(value={}){editing=true;editor.replaceChildren();reminderForm(editor,{pulse,toast,signal,draft:value,onSaved:()=>{editing=false;editor.replaceChildren();load();}});editor.append(button('Закрыть форму',()=>{editing=false;editor.replaceChildren();}));}
  async function operation(fn){try{await fn();if(!signal.aborted)await load();}catch(error){if(!signal.aborted)toast(error.message);}}
  function draw(){if(signal.aborted||parent.contains(document.activeElement)&&['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName))return;const data=pulse.state(),items=data.items||[],notifications=data.notifications||[];
    drawAttention(data);
    drawOverview(data);
    if(!data.worker_enabled||!data.worker_last_tick||Date.now()/1000-data.worker_last_tick>120)overview.append(node('p','Доставка сейчас не подтверждена. Напоминания сохраняются; обнови Пульс перед проверкой.','feature-notice'));
    cards.replaceChildren();const visible=items.filter(p=>filter.value==='active'?['active','waiting'].includes(p.state):p.state===filter.value);
    if(!visible.length)cards.append(node('p','Здесь пока нет напоминаний. Можно сказать в чате: «Напомни завтра в 10 позвонить клиенту».','feature-empty'));
    for(const item of visible){const card=node('article',null,'feature-card pulse-card');card.dataset.pulseId=item.item_id;card.append(node('small',labels[item.state]),node('h3',item.title),node('p',pulseWhen(item)));
      if(item.schedule.kind==='daily')card.append(node('small','Ежедневно в '+item.schedule.time));if(item.schedule.kind==='weekly')card.append(node('small','Еженедельно в '+item.schedule.time));
      if(item.notify_at&&item.due_at&&item.notify_at>item.due_at)card.append(node('small','Тихие часы: уведомление '+new Date(item.notify_at*1000).toLocaleString('ru',{timeZone:data.settings?.timezone||item.timezone})));
      const done=item.result||notifications.find(n=>n.item_id===item.item_id&&n.status==='done'&&n.result)?.result;if(done)card.append(node('p','Результат: '+done));
      const actions=node('div',null,'feature-actions');if(item.resource)actions.append(button('Открыть связанное',()=>openResource(item.resource)));
      if(item.state==='active'){
        const result=node('textarea');result.rows=1;result.maxLength=2000;result.placeholder='Результат · необязательно';result.setAttribute('aria-label','Результат выполнения');card.append(result);
        actions.append(button(item.schedule.kind==='daily'||item.schedule.kind==='weekly'?'Выполнено в этот раз':'Выполнено',()=>operation(()=>pulse.act(item,'complete',{result:result.value}))));
        const later=node('details');later.append(node('summary','Позже'));actions.append(later);
        for(const [label,minutes] of [['Через 15 минут',15],['Через час',60]])later.append(button(label,()=>operation(()=>pulse.act(item,'snooze',{...localParts(Math.ceil((Date.now()+minutes*60000)/60000)*60000,item.timezone),timezone:item.timezone}))));
        later.append(button('Перенести',()=>{const form=node('form',null,'feature-form'),date=node('input'),time=node('input');date.type='date';time.type='time';date.required=time.required=true;const parts=localParts(Date.now()+3600000,item.timezone);date.value=parts.date;time.value=parts.time;date.setAttribute('aria-label','Новая дата');time.setAttribute('aria-label','Новое время');const save=node('button','Перенести');save.type='submit';form.append(date,time,save);form.onsubmit=event=>{event.preventDefault();operation(()=>pulse.act(item,'snooze',{date:date.value,time:time.value,timezone:item.timezone}));};card.append(form);}));
      }
      const more=node('details');more.append(node('summary','Ещё'));actions.append(more);
      if(['active','waiting'].includes(item.state))more.append(button('Отменить',()=>operation(()=>pulse.act(item,'cancel'))));
      more.append(button('Удалить',()=>{if(confirm('Удалить напоминание и его уведомления?'))operation(()=>pulse.remove(item.item_id));}));card.append(actions);cards.append(card);
    }
    drawInbox(data);
    const telegramToggle=settingsBox.querySelector('[data-pulse-telegram]');if(telegramToggle)telegramToggle.disabled=!data.telegram_available;
    if(!settingsDrawn&&data.settings){settingsDrawn=true;drawSettings(data);}
  }
  const timeLabel=(at,timezone)=>at?new Date(at*1000).toLocaleString('ru',{timeZone:timezone,dateStyle:'short',timeStyle:'short'}):'';
  async function readNotice(notice) {
    if(!notice||notice.status!=='unread')return;
    try{await pulse.read(notice.id);}
    catch(error){if(!signal.aborted&&error.name!=='AbortError')toast(error.message);}
  }
  function focusInbox(){
    inbox.focus({preventScroll:true});inbox.scrollIntoView?.({block:'start'});
  }
  async function openNotice(notice){
    if(signal.aborted)return;
    const item=pulse.state().items.find(p=>p.item_id===notice.item_id);
    selectedNotice=notice.id;
    await readNotice(notice);
    if(signal.aborted)return;
    if(notice.kind==='digest'||item&&weeklyDigest(item))showOverview(notice.kind==='digest'?'today':'week');
    else if(notice.resource||item?.resource)await openResource(notice.resource||item.resource);
    else if(item)focusReminder(item);
    else {
      const timestamp=timeLabel(notice.at||notice.created_at,pulse.state().settings?.timezone||pulseTimeZone());
      openedNotice.hidden=false;
      openedNotice.replaceChildren(node('h3',notice.title),node('small',timestamp),
        button('Закрыть уведомление',()=>{openedNotice.hidden=true;openedNotice.replaceChildren();focusInbox();}));
      openedNotice.tabIndex=-1;
      openedNotice.focus({preventScroll:true});
      openedNotice.scrollIntoView?.({block:'nearest'});
    }
  }
  async function markAll(){
    if(signal.aborted||markingAll)return;
    markingAll=true;drawInbox(pulse.state());
    try{
      const result=await pulse.readAll();
      if(!signal.aborted&&result.failed)toast('Не удалось отметить часть уведомлений. Они остались в непрочитанных.');
    }finally{
      markingAll=false;
      if(!signal.aborted){drawInbox(pulse.state());focusInbox();}
    }
  }
  function noticeCard(notice,data){
    const item=data.items.find(row=>row.item_id===notice.item_id);
    const card=node('article',null,'pulse-notice');
    card.dataset.noticeId=notice.id;
    card.dataset.unread=String(notice.status==='unread');
    const header=button(notice.title,()=>void openNotice(notice));
    header.className='pulse-notice-title';
    card.append(header,node('small',({unread:'Непрочитано',read:'Прочитано',done:'Дело выполнено',snoozed:'Перенесено',
      superseded:'Предыдущий срок'})[notice.status]));
    if(notice.id===selectedNotice||notice.kind==='secretary'){
      const timestamp=timeLabel(notice.at||notice.created_at,data.settings?.timezone||pulseTimeZone());
      if(timestamp)card.append(node('small',timestamp));
    }
    if(notice.kind==='task'&&['failed','unknown'].includes(notice.delivery))
      card.append(node('small','Результат сохранён. Внешняя доставка уведомления не подтверждена.'));
    else if(notice.kind!=='task'&&notice.delivery&&notice.delivery!=='off')
      card.append(node('small','Telegram · '+({pending:'В очереди',sending:'Отправляется',sent:'Отправлено',failed:'Не отправлено',
        unknown:'Доставка не подтверждена'})[notice.delivery]));
    const action=notice.kind==='check'?'Открыть результат':notice.kind==='secretary'&&notice.secretary_status==='draft'?'Проверить черновик':
      notice.kind==='secretary'&&notice.secretary_status==='needs_check'?'Проверить подключение':
      notice.kind==='task'&&notice.task_status==='completed'?'Открыть результат':
      notice.kind==='digest'||item&&weeklyDigest(item)?'Открыть сводку':
      notice.kind==='secretary'?'Открыть переписку':notice.resource||item?.resource?'Открыть связанное':null;
    const actions=node('div',null,'feature-actions');
    if(action)actions.append(button(action,()=>void openNotice(notice)));
    if(notice.status==='unread'){
      const read=button('Отметить прочитанным',async()=>{
        read.disabled=true;
        await readNotice(notice);
        if(signal.aborted)return;
        if(read.isConnected)read.disabled=markingAll;
        else inbox.focus({preventScroll:true});
      });
      read.disabled=markingAll;actions.append(read);
    }
    if(actions.children.length)card.append(actions);
    return card;
  }
  function drawInbox(data){
    const notices=data.notifications||[],unread=notices.filter(n=>n.status==='unread'),archive=notices.filter(n=>n.status!=='unread');
    const toolbar=node('div',null,'feature-actions pulse-inbox-tools');
    const all=button(markingAll?'Отмечаю…':'Прочитать все',()=>void markAll());
    all.disabled=markingAll||!unread.length;
    if(unread.length||markingAll)toolbar.append(all);
    const count=node('small',unread.length?'Непрочитанных: '+unread.length:'Новых уведомлений нет');
    count.setAttribute('role','status');toolbar.append(count);
    inbox.replaceChildren(node('h2','Уведомления'),toolbar,openedNotice);
    for(const notice of unread.slice(0,visibleLimit))inbox.append(noticeCard(notice,data));
    if(unread.length>visibleLimit)inbox.append(button('Показать ещё',()=>{visibleLimit+=30;drawInbox(pulse.state());}));
    if(archive.length){
      const history=node('details',null,'feature-advanced pulse-inbox-history');
      history.open=archiveOpen;
      history.append(node('summary','Прочитанные и прошлые уведомления'));
      function fill(){
        if(history.open&&history.childElementCount===1)
          for(const notice of archive.slice(0,30))history.append(noticeCard(notice,data));
      }
      fill();history.ontoggle=()=>{archiveOpen=history.open;fill();};
      inbox.append(history);
    }
  }
  function drawAttention(data){
    const zone=data.settings?.timezone||pulseTimeZone();
    const groups=pulseAttention(data,missions?.list()||[],{timezone:zone});
    attention.replaceChildren(node('h2','Требует внимания'));
    const names={draft:'Черновик готов к проверке',needs_check:'Проверь подключение Gmail',uncertain_draft:'Проверь черновики в Gmail'};
    const sections=node('div',null,'pulse-attention-groups');
    for(const [key,title] of [['decisions','Нужно решение'],['today','Срок сегодня'],['overdue','Просрочено']]){
      const rows=groups[key];
      if(!rows.length)continue;
      const group=node('div',null,'pulse-attention-group');
      group.append(node('h3',title+' · '+rows.length));
      for(const row of rows.slice(0,8)){
        const entry=node('article',null,'feature-card pulse-attention-card');
        const detail=[row.project,timeLabel(row.at,zone),
          names[row.state]||MISSION_LABELS[row.state]||(row.kind==='reply'?'Ожидание ответа':row.kind==='commitment'?'Обещание':'')].filter(Boolean);
        entry.append(node('strong',row.title));
        if(detail.length)entry.append(node('small',detail.join(' · ')));
        const actions=node('div',null,'feature-actions');
        const label=row.state==='draft'?'Проверить черновик':row.state==='needs_check'?'Проверить подключение':
          row.resource?.kind==='check'?'Открыть результат':row.resource?.kind==='mission'?'Открыть задачу':row.resource?.kind==='secretary'?'Открыть поручение':'Открыть напоминание';
        actions.append(button(label,async()=>{
          const notice=data.notifications.find(n=>n.id===row.notice_id)||
            data.notifications.find(n=>row.item&&n.status==='unread'&&n.item_id===row.item.item_id);
          if(notice)await openNotice(notice);
          else if(row.resource)await openResource(row.resource);
          else if(row.item)focusReminder(row.item);
        }));
        if(row.item&&row.resource?.kind!=='secretary'){
          actions.append(button('Выполнено',()=>operation(()=>pulse.act(row.item,'complete'))),
            button('Через час',()=>operation(()=>pulse.act(row.item,'snooze',{
              ...localParts(Math.ceil((Date.now()+3600000)/60000)*60000,row.item.timezone),timezone:row.item.timezone}))));
        }
        entry.append(actions);group.append(entry);
      }
      if(rows.length>8){
        const more=node('details');
        more.append(node('summary','Ещё '+(rows.length-8)));
        for(const row of rows.slice(8))more.append(button(row.title,()=>row.resource?openResource(row.resource):focusReminder(row.item)));
        group.append(more);
      }
      sections.append(group);
    }
    if(sections.children.length)attention.append(sections);
    else attention.append(node('p','Сейчас нет дел, требующих внимания.','feature-empty'));
  }
  function showOverview(next){
    period=next;drawOverview(pulse.state());overview.scrollIntoView?.({block:'start'});
  }
  const visitsToday=node('div');
  function drawOverview(data){
    const timeZone=data.settings?.timezone||pulseTimeZone(),today=localDate(Date.now(),timeZone);
    const end=new Date(today+'T12:00:00Z');end.setUTCDate(end.getUTCDate()+(period==='week'?6:0));
    const until=end.toISOString().slice(0,10),fits=at=>at&&localDate(at*1000,timeZone)<=until;
    const secretary=data.secretary_attention||[],secretaryRefs=new Set(secretary.map(row=>row.resource.id));
    const due=(data.items||[]).filter(item=>item.state==='active'&&!weeklyDigest(item)&&fits(item.action_at)
      &&!(item.resource?.kind==='secretary'&&secretaryRefs.has(item.resource.id)));
    const open=missions?.list()||[];
    const tasks=open.filter(m=>!['completed','cancelled'].includes(m.status)&&(!m.due_at||fits(m.due_at)));
    const tabs=node('div',null,'feature-actions');
    for(const [key,label] of [['today','Сегодня'],['week','Ближайшие 7 дней']]){
      const tab=button(label,()=>showOverview(key));tab.setAttribute('aria-pressed',String(period===key));tabs.append(tab);
    }
    const settings=button('Настроить сводку',()=>{settingsBox.open=true;settingsBox.scrollIntoView?.({block:'start'});});
    tabs.append(settings);
    overview.replaceChildren(node('h2','Сводка Пульса'),tabs);
    const rows=[
      ...due.map(item=>({title:item.title,at:item.action_at,id:item.item_id,state:'Напоминание',open:()=>item.resource?openResource(item.resource):focusReminder(item)})),
      ...secretary.filter(row=>fits(row.due_at)||['draft','needs_check'].includes(row.status))
        .map(row=>({title:row.title,at:row.due_at,id:row.id,state:[row.project_title,'Секретарь'].filter(Boolean).join(' · '),
          open:()=>row.notice_id?openNotice(data.notifications.find(n=>n.id===row.notice_id)||{resource:row.resource}):openResource(row.resource)})),
      ...tasks.map(m=>({title:m.title,at:m.due_at,id:m.id,state:MISSION_LABELS[m.status]||m.status,open:()=>openResource({kind:'mission',id:m.id})})),
    ].sort((a,b)=>(a.at??Infinity)-(b.at??Infinity));
    if(!rows.length)overview.append(node('p','За этот период открытых поручений и напоминаний нет.'));
    for(const row of rows.slice(0,12)){
      const entry=node('div',null,'feature-actions');
      entry.append(button(row.title,row.open),node('small',row.state+(row.at?' · '+new Date(row.at*1000).toLocaleString('ru',{timeZone,dateStyle:'short',timeStyle:'short'}):'')));
      overview.append(entry);
    }
    if(rows.length>12)overview.append(node('p','Показаны первые 12 из '+rows.length+'. Остальные доступны в задачах и напоминаниях.'));
    if(period==='today')overview.append(visitsToday);
    weeklyControl(data);
  }
  function focusReminder(item){
    filter.value=['done','cancelled'].includes(item.state)?item.state:'active';draw();
    const card=[...cards.children].find(p=>p.dataset.pulseId===item.item_id);
    if(card){card.tabIndex=-1;card.focus({preventScroll:true});card.scrollIntoView?.({block:'center'});}
  }
  const weeklyBox=node('div');
  function weeklyControl(data,force=false){
    if(!data.settings||!force&&weeklyBox.contains(document.activeElement))return;
    const weekly=(data.items||[]).filter(item=>item.state==='active'&&weeklyDigest(item));
    weeklyBox.replaceChildren(node('h3','Недельная сводка'));
    if(weekly.length){
      const item=weekly[0];
      weeklyBox.append(node('p',days[item.schedule.weekdays[0]]+' · '+item.schedule.time+' · '+item.timezone),
        button('Поставить на паузу',()=>operation(async()=>{
          for(const entry of weekly)await pulse.act(entry,'cancel');
          productEvent('digest_paused','digest');
          if(!signal.aborted)weeklyControl(pulse.state(),true);
        })));
      return;
    }
    const form=node('form',null,'feature-form'),day=node('select'),time=node('input'),save=node('button','Включить недельную сводку');
    day.setAttribute('aria-label','День недельной сводки');
    for(const [index,label] of days.entries()){const option=node('option',label);option.value=index;day.append(option);}
    time.type='time';time.required=true;time.value='09:00';time.setAttribute('aria-label','Время недельной сводки');save.type='submit';
    form.append(day,time,save);weeklyBox.append(form);
    form.onsubmit=event=>{
      event.preventDefault();save.disabled=true;
      operation(async()=>{
        await pulse.sync();
        const state=pulse.state();
        if(!state.items.some(item=>item.state==='active'&&weeklyDigest(item))){
          await pulse.create({title:weeklyDigestTitle,timezone:state.settings.timezone,
            schedule:{kind:'weekly',weekdays:[Number(day.value)],time:time.value},resource:null,followup_minutes:0,respect_quiet:true});
          productEvent('digest_configured','digest');
        }
      }).finally(()=>{save.disabled=false;if(!signal.aborted)weeklyControl(pulse.state(),true);});
    };
  }
  function drawSettings(data){const prefs=data.settings,form=node('form',null,'feature-form'),inputs={};
    for(const [key,label,type] of [['timezone','Часовой пояс','text'],['quiet','Тихие часы','checkbox'],['quiet_start','Начало тихих часов','time'],['quiet_end','Конец тихих часов','time'],['digest','Утренний обзор напоминаний','checkbox'],['digest_time','Время обзора','time'],['telegram','Уведомления в Telegram','checkbox'],['preview','Показывать содержание в уведомлениях','checkbox']]){const l=node('label',label),input=node('input');input.type=type;if(type==='checkbox')input.checked=prefs[key];else input.value=prefs[key];if(key==='telegram'){input.dataset.pulseTelegram='1';input.disabled=!data.telegram_available;}l.append(input);form.append(l);inputs[key]=input;}
    if(data.telegram_username){const link=node('a','Открыть бота Велии');link.href='https://t.me/'+encodeURIComponent(data.telegram_username);link.target='_blank';link.rel='noopener noreferrer';form.append(link);}form.append(node('p','В Велии напоминания видны в карточках. Для доставки с закрытым сайтом включи уведомления на этом устройстве или Telegram. Содержание скрыто по умолчанию.','notebook-hint'));
    const save=node('button','Сохранить настройки');save.type='submit';form.append(save);form.onsubmit=async event=>{event.preventDefault();save.disabled=true;await operation(async()=>{const wasEnabled=pulse.state().settings.digest;const saved=await pulse.settings(Object.fromEntries(Object.entries(inputs).map(([key,input])=>[key,input.type==='checkbox'?input.checked:input.value])));if(saved.digest!==wasEnabled)productEvent(saved.digest?'digest_configured':'digest_paused','digest');});save.disabled=false;};settingsBox.append(form,weeklyBox);
  }
  async function load(){try{await pulse.sync();if(signal.aborted)return;draw();}catch(error){if(!signal.aborted)cards.replaceChildren(node('p',error.message,'feature-notice'));}}
  const unsubscribe=pulse.subscribe(draw);signal.addEventListener('abort',unsubscribe,{once:true});filter.onchange=draw;await load();if(signal.aborted)return;
  if(draft.showInbox)focusInbox();
  if(draft.notification_id){
    const state=pulse.state(),legacy=state.secretary_links?.[draft.notification_id];
    const notice=state.notifications.find(n=>n.id===draft.notification_id)
      ||(legacy&&state.notifications.find(n=>n.kind==='secretary'&&n.resource?.id===legacy.id));
    if(notice)await openNotice(notice);
    else if(legacy)await openResource(legacy);
    else inbox.scrollIntoView?.({block:'start'});
  }
  if(typeof draft.itemId==='string'){
    const target=pulse.state().items.find(item=>item.item_id===draft.itemId);
    if(target)focusReminder(target);
    else toast('Это напоминание больше не найдено. Открыла список.');
  }
  if(draft.title||draft.schedule||draft.resource)edit(draft);
  try{const entries=await notebook.load();if(signal.aborted)return;const today=localDate(),visits=entries.filter(p=>p.kind==='visit'&&p.date===today&&p.status==='planned');if(visits.length)visitsToday.append(button('Выезды сегодня · '+visits.length,()=>openVisits(today)));}catch{}
}

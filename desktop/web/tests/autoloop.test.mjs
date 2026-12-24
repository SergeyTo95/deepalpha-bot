import test from 'node:test';
import assert from 'node:assert/strict';
import {parseAutoloop,setupAutoloop} from '../autoloop.mjs';

test('only explicit recurring instructions create a rule and preserve the task text',()=>{
  const rule=parseAutoloop('Повторяй каждые 2 часа: Проверь сайт и сообщи об ошибках');
  assert.equal(rule.interval_minutes,120);
  assert.equal(rule.instruction,'Проверь сайт и сообщи об ошибках');
  assert.equal(rule.max_runs_per_day,1);
  assert.equal(parseAutoloop('Repeat every 30 minutes: Check the release').interval_minutes,30);
  assert.equal(parseAutoloop('Как проверять сайт каждые 30 минут?'),null);
  assert.equal(parseAutoloop('Напиши пример: Repeat every 30 minutes: Check'),null);
  assert.equal(parseAutoloop('Объясни Agent Autoloop'),null);
  assert.throws(()=>parseAutoloop('Повторяй каждые 1 минуту: Проверь сайт'));
});

function surface(){
  class Element{
    constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.hidden=false;}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    get childElementCount(){return this.children.length;}
  }
  const panel=new Element('section');
  globalThis.document={getElementById:()=>panel,createElement:tag=>new Element(tag),addEventListener(){}};
  return panel;
}

test('a response for a signed-out account cannot render saved recurring instructions',async()=>{
  const panel=surface();let account='one',resolve;
  const controller=setupAutoloop({request:()=>new Promise(r=>resolve=r),profile:()=>account?{account,background_tasks:true}:null,
    currentId:()=> 'conversation',toast(){}});
  const pending=controller.poll();account=null;controller.reset();
  resolve({rules:[{id:'rule',conversation_id:'conversation',instruction:'PRIVATE',enabled:true}]});
  await pending;assert.equal(panel.childElementCount,0);assert.equal(panel.hidden,true);
});

test('saved rules render text safely and use owner-scoped pause and manual-event controls',async()=>{
  const panel=surface(),calls=[];
  const rule={id:'rule',conversation_id:'conversation',instruction:'<img src=x onerror=alert(1)>',enabled:true,
    interval_minutes:60,max_runs_per_day:1};
  const controller=setupAutoloop({request:async(path,data)=>{calls.push({path,data});return {rules:[rule]};},
    profile:()=>({account:'owner',background_tasks:true}),currentId:()=> 'conversation',toast(){}});
  try{
    await controller.poll();assert.equal(panel.childElementCount,1);
    const card=panel.children[0];assert.equal(card.children[1].textContent,rule.instruction);
    await card.children[3].children[0].onclick();
    assert.equal(calls[1].path,'autoloop/rules/rule/disable');assert.deepEqual(calls[1].data,{});
  }finally{controller.reset();}
});

test('personal schedules interpret natural weekly/daily requests and explicitly identify unsupported sources',async()=>{
  const {personalAutomationIntent,personalSchedulePayload}=await import('../autoloop.mjs');
  const draft=personalAutomationIntent('Каждый понедельник собирай мои задачи, проверяй почту и готовь план недели','Europe/Istanbul');
  assert.equal(draft.kind,'weekly');assert.equal(draft.weekday,0);assert.equal(draft.time,'');assert.equal(draft.tasks,true);assert.deepEqual(draft.unsupported,['mail']);
  assert.throws(()=>personalSchedulePayload(draft,{taskAvailable:true,calendarAvailable:false}));
  assert.deepEqual(personalSchedulePayload({...draft,time:'09:30'},{taskAvailable:true,calendarAvailable:false}),{instruction:'Еженедельный обзор',timezone:'Europe/Istanbul',schedule:{kind:'weekly',time:'09:30',weekdays:[0]},actions:[{tool_name:'velia.tasks.list',arguments:{limit:50}}]});
  const daily=personalAutomationIntent('Every day at 8:30 review my tasks and calendar','Australia/Sydney');
  assert.equal(daily.time,'08:30');assert.equal(daily.calendar,true);assert.equal(daily.kind,'daily');
  assert.equal(personalSchedulePayload(daily,{taskAvailable:true,calendarAvailable:true}).actions.length,2);
  assert.throws(()=>personalSchedulePayload(daily,{taskAvailable:true,calendarAvailable:false}));
  assert.equal(personalAutomationIntent('Каждый понедельник напоминай мне проверить почту','UTC'),null);
  assert.equal(personalAutomationIntent('Every Monday send my task summary to my boss','UTC'),null);
  assert.equal(personalAutomationIntent('How do I review tasks every Monday?','UTC'),null);
  assert.equal(personalAutomationIntent('Каждый день проверяй почту','UTC').tasks,false);
});


test('scheduled plan never fabricates due dates or hides unavailable sources',async()=>{
 const {scheduledReview}=await import('../autoloop.mjs');
 assert.deepEqual(scheduledReview({actions:[{tool_name:'velia.tasks.list',result:{items:[{title:'open',completed:false},{title:'done',completed:true}]}},{tool_name:'google.calendar.events.list'}]}),{tasks:[{title:'open'}],events:null,missing:['google.calendar.events.list'],limited:[]});
 assert.equal(scheduledReview({actions:[{tool_name:'velia.tasks.create_draft'}]}),null);
});

test('weekday and monthly requests build drafts without unsupported fallback',async()=>{
  const {personalAutomationIntent,personalSchedulePayload,calendarScheduleSpec,calendarScheduleLabel}=await import('../autoloop.mjs');
  const options={taskAvailable:true,calendarAvailable:true,monthly:true,calendarConstraints:true};
  const weekdays=personalAutomationIntent('По будням в 09:00 собирай мои задачи до 2027-01-31 кроме 2027-01-01','Europe/Berlin');
  assert.deepEqual(personalSchedulePayload(weekdays,options).schedule,{kind:'weekly',time:'09:00',weekdays:[0,1,2,3,4],until:'2027-01-31',exclude_dates:['2027-01-01']});
  assert.throws(()=>personalSchedulePayload(weekdays,{...options,calendarConstraints:false}));
  const monthly=personalAutomationIntent('Каждого 31 числа в 10:00 собирай мои задачи','Australia/Sydney');
  assert.deepEqual(personalSchedulePayload(monthly,options).schedule,{kind:'monthly',time:'10:00',monthday:31});
  assert.throws(()=>personalSchedulePayload(monthly,{...options,monthly:false}));
  const ordinal=personalAutomationIntent('Every last Monday of the month at 08:00 review my tasks','UTC');
  assert.deepEqual(personalSchedulePayload(ordinal,options).schedule,{kind:'monthly',time:'08:00',ordinal:-1,weekday:0});
  assert.match(calendarScheduleLabel({kind:'monthly',time:'09:00',monthday:-1}),/Последний день месяца/);
  assert.throws(()=>calendarScheduleSpec({kind:'daily',time:'09:00',until:'2027-02-30'},options));
  assert.equal(personalAutomationIntent('Каждого 10 числа отправляй мои задачи','UTC'),null);
});

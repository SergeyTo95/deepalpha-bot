import test from 'node:test';
import assert from 'node:assert/strict';
import {setupMissionClient,wantsMission,shouldRouteMission,prepareMission,missionRequest} from '../missions.mjs';
import {cloudProvider} from '../connections.mjs';
import {mountMissionCard,mountMissionList} from '../mission-ui.mjs';
const id='11111111-1111-4111-a111-111111111111';
const mission=()=>({id,title:'Velia <script>',model:'velia-flash',revision:1,status:'awaiting_approval',steps:[{id:'s1',title:'Календарь',tool:'calendar.create',status:'awaiting_approval',approval:{token:'fixture-nonce',expires_at:Date.now()/1000+600,preview:{action:'calendar.create',title:'Встреча <img>',start:'2026-11-20T15:00:00+03:00',end:'2026-11-20T15:30:00+03:00',time_zone:'Europe/Istanbul'}}}]});
const stream=value=>new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(value)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {resolve,reject,promise};};
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.attributes={};}
  append(...xs){this.children.push(...xs);}replaceChildren(...xs){this.children=[];this.append(...xs);}setAttribute(k,v){this.attributes[k]=v;}
  get childNodes(){return this.children;}set innerHTML(_){throw Error('Mission UI cannot render raw HTML');}
}
const nodes=e=>[e,...e.children.flatMap(nodes)];
const find=(e,text)=>nodes(e).find(n=>n.tag==='button'&&n.textContent===text);
async function dom(run){const previous=globalThis.document;globalThis.document={createElement:t=>new Element(t)};try{await run();}finally{globalThis.document=previous;}}

test('explicit missions and multi-action requests route without hijacking finance or miniapps',()=>{
  for(const text of ['Выполни миссию: подготовь PDF','Миссия: план проекта','Собери данные, подготовь отчёт, создай презентацию'])assert.ok(wantsMission(text),text);
  for(const text of ['Мои расходы сегодня','Создай калькулятор прибыли','Создай репозиторий отчёта на GitHub'])assert.equal(wantsMission(text),false,text);
});

test('planning calls only selected model with search off and never approves or executes',async()=>{
  for(const model of ['velia-flash','velia-quantum','velia-pro']){
    const calls=[],plan={title:'План',steps:[{id:'s1',title:'Текст',tool:'text.draft',arguments:{instruction:'План Velia'}}]};
    const result=await prepareMission({text:'Выполни миссию: план',model,catalog:{tools:[{name:'text.draft'}]},timeZone:'Europe/Istanbul',signal:new AbortController().signal,request:async(...args)=>{calls.push(args);return stream(plan);}});
    assert.equal(result.plan.title,'План');assert.equal(calls.length,1);assert.equal(calls[0][0],'missions/plan');assert.equal(calls[0][1].model,model);assert.equal(calls[0][1].web_search,false);
    assert.equal(Object.hasOwn(result,'approved'),false);
  }
});

test('planner questions retain goal and unknown or executable tools are rejected',async()=>{
  const options={text:'Выполни миссию: письмо',model:'velia-flash',catalog:{tools:[{name:'text.draft'}]},signal:new AbortController().signal,timeZone:'UTC'};
  const q=await prepareMission({...options,request:async()=>stream({question:'Какой email?'})});assert.equal(q.pending.goal,options.text);
  for(const tool of ['shell.exec','gmail.send','payment.send'])await assert.rejects(prepareMission({...options,request:async()=>stream({title:'План',steps:[{id:'s1',title:'Шаг',tool,arguments:{}}]})}),/проверить план/);
});

test('approval uses the exact displayed revision and nonce, and refresh is not approval',async t=>{
  const calls=[],m=mission(),client=setupMissionClient({profile:()=>({account:'a'}),request:async(path,options)=>{calls.push({path,options});return {ok:true,account:'a',mission:m};}});t.after(()=>client.reset());
  await client.refresh(id);await client.action(m,'approve');assert.deepEqual(calls.at(-1).options.data,{revision:1,token:'fixture-nonce',account:'a'});
  await client.action(m,'refresh-approval');assert.deepEqual(calls.at(-1).options.data,{revision:1,account:'a'});
});

test('late responses from a previous account never populate a new account',async t=>{
  let account='a';const old=deferred();const client=setupMissionClient({profile:()=>({account}),request:()=>account==='a'?old.promise:Promise.resolve({ok:true,account:'b',missions:[]})});t.after(()=>client.reset());
  const pending=client.poll();client.reset();account='b';await client.poll();old.resolve({ok:true,account:'a',missions:[mission()]});await assert.rejects(pending,{name:'AbortError'});
  assert.deepEqual(client.list(),[]);assert.equal(client.get(id),undefined);
});

test('poll failure preserves last status, shows stale notice, and clears on successful refresh',async t=>{
  let fail=false;const m=mission();const client=setupMissionClient({profile:()=>({account:'a'}),request:async()=>{if(fail)throw Error('Нет соединения');return {ok:true,account:'a',missions:[m]};}});t.after(()=>client.reset());
  await client.poll();fail=true;await assert.rejects(client.poll(),/Нет соединения/);assert.equal(client.list()[0].id,id);assert.match(client.status(),/соединения/);
  fail=false;await client.poll();assert.equal(client.status(),'');
});

test('a broken view listener cannot interrupt logout or account cleanup',async t=>{
  const client=setupMissionClient({profile:()=>({account:'a'}),request:async()=>({ok:true,account:'a',missions:[mission()]})});t.after(()=>client.reset());
  await client.poll();client.subscribe(()=>{throw Error('Detached UI');});assert.doesNotThrow(()=>client.reset());assert.deepEqual(client.list(),[]);
});

test('mission card displays plain text approval and requires explicit click',async()=>dom(async()=>{
  const m=mission(),calls=[],listeners=new Set(),controller=new AbortController(),parent=new Element('div');let watched=0;
  const client={get:()=>m,list:()=>[m],watch:()=>{watched++;return ()=>watched--;},subscribe:fn=>{listeners.add(fn);return ()=>listeners.delete(fn);},action:async(...args)=>calls.push(args),refresh:async()=>m};
  mountMissionCard(parent,{client,id,signal:controller.signal});assert.equal(calls.length,0);assert.ok(nodes(parent).some(n=>n.textContent==='Velia <script>'));
  const approve=find(parent,'Подтвердить и создать событие');assert.ok(approve);await approve.onclick();assert.equal(calls.length,1);assert.equal(calls[0][0].revision,1);assert.equal(calls[0][1],'approve');
  controller.abort();assert.equal(listeners.size,0);assert.equal(watched,0);
}));

test('expired approval only refreshes nonce and does not execute',async()=>dom(async()=>{
  const m=mission();m.steps[0].approval.expires_at=1;const calls=[],controller=new AbortController(),parent=new Element('div');
  const client={get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},action:async(_m,name)=>calls.push(name),refresh:async()=>m};
  mountMissionCard(parent,{client,id,signal:controller.signal});await find(parent,'Обновить подтверждение').onclick();assert.deepEqual(calls,['refresh-approval']);controller.abort();
}));

test('mission list cleanup detaches both list and detail subscribers',async()=>dom(async()=>{
  const m=mission(),listeners=new Set(),controller=new AbortController(),parent=new Element('div');let watched=0;
  const client={get:()=>m,list:()=>[m],watch:()=>{watched++;return ()=>watched--;},subscribe:fn=>{listeners.add(fn);return ()=>listeners.delete(fn);},poll:async()=>{},refresh:async()=>m};
  await mountMissionList(parent,{client,signal:controller.signal,toast:()=>{},prepare:()=>{},selectedId:id});assert.equal(listeners.size,2);controller.abort();assert.equal(listeners.size,0);assert.equal(watched,0);
}));

test('non-JSON errors are friendly and do not expose upstream HTML',async()=>{
  const previous=globalThis.fetch;globalThis.fetch=async()=>new Response('<!DOCTYPE secret>',{status:502});try{await assert.rejects(missionRequest(),e=>!e.message.includes('DOCTYPE')&&e.message.includes('соединение'));}finally{globalThis.fetch=previous;}
});

test('failed planning retains the goal and offers planning retry without 0 of 0 steps',async()=>dom(async()=>{
  const m={...mission(),status:'failed',needs_plan:true,planning_error:'mission_invalid_plan',steps:[]};
  const calls=[],controller=new AbortController(),parent=new Element('div');
  const client={get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},action:async(_m,name)=>calls.push(name),refresh:async()=>m};
  mountMissionCard(parent,{client,id,signal:controller.signal});
  const text=nodes(parent).map(n=>n.textContent).join(' ');
  assert.ok(text.includes('План ещё не составлен'));
  assert.ok(!text.includes('0 из 0'));
  assert.ok(!text.includes('Опиши конкретный результат'));
  await find(parent,'Повторить планирование').onclick();
  assert.deepEqual(calls,['run']);controller.abort();
}));


test('direct Google tasks bypass inferred artifact missions and stale mission clarification',()=>{
  for(const text of [
    'Создай документ в Google Docs для gmail client@example.com с названием VELIA QA Report. Напиши в нём краткий отчёт о тестировании интеграции Google.',
    'В Google Docs создай документ с названием VELIA QA Report и напиши в нём: «Интеграция Google с VELIA проходит тестирование».',
    'Создай документ в Google Docs с названием QA и напиши отчёт',
    'Создай таблицу в Google Sheets с названием VELIA QA Budget',
    'Создай черновик в Gmail для client@example.com',
    'Найди документ на Google Drive и прочитай его',
    'Создай событие в Google Calendar на завтра в 15:00',
    'Найди данные в Google Drive, подготовь отчёт и создай документ в Google Docs',
    'Create a document in Google Docs called QA'
  ]){
    const provider=cloudProvider(text);
    assert.equal(provider,'google',text);
    assert.equal(shouldRouteMission(text,{provider}),false,text);
    assert.equal(shouldRouteMission(text,{provider,pending:{goal:'previous mission'}}),false,text);
  }
});
test('explicit missions, local document exports and intentional mission context remain available',()=>{
  for(const text of ['Создай документ PDF','Подготовь презентацию','Собери данные, подготовь отчёт, создай презентацию']){
    assert.equal(shouldRouteMission(text,{provider:cloudProvider(text)}),true,text);
  }
  assert.equal(shouldRouteMission('Выполни миссию: создай документ в Google Docs',{provider:'google'}),true);
  assert.equal(shouldRouteMission('Создай документ в Google Docs',{provider:'google',projectDraft:{project_id:'test'}}),true);
  assert.equal(shouldRouteMission('Создай документ в Google Docs',{provider:'google',retry:true}),false);
  assert.equal(shouldRouteMission('Добавь данные',{pending:true}),true);
});

test('a long ordinary comparison stays in chat, but an explicit background task does not',()=>{
 const ru='Сравни поезд и автобус для поездки между Антальей и Измиром по комфорту, времени и удобству с багажом. Ответь в двух предложениях прямо здесь.';
 const en='Compare the train and bus for a weekend trip, including comfort, travel time, and how easy it is to carry luggage. Give two sentences here.';
 for(const query of [ru,en]){
  assert.ok(query.length>=120);
  assert.equal(shouldRouteMission(query),false,query);
  assert.equal(shouldRouteMission(query,{hasFiles:true}),false,query);
 }
 for(const query of ['Сравни эти два варианта в фоне и подготовь отчёт','Compare the train and bus in the background and prepare a report']){
  assert.equal(shouldRouteMission(query),true,query);
 }
});

test('supervision displays bounded real history, roles and non-semantic warnings without actions',async()=>dom(async()=>{
  const m=mission();m.status='completed';m.steps=[{id:'s1',title:'Текст',role:'writer',tool:'text.draft',status:'completed',result:{kind:'draft',data:{text:'Текст [s9]'},evidence:{supervision:{status:'review',warnings:['unknown_source','semantic_review']}}}}];
  m.supervision={roles:['writer'],model_steps:1,model_steps_done:1,search_steps:0,dispatches:1,history_available:true,history:[{step:'s1',status:'completed',at:1700000000}]};
  const controller=new AbortController(),parent=new Element('div'),calls=[];
  mountMissionCard(parent,{client:{get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},action:async(...args)=>calls.push(args),refresh:async()=>m},id,signal:controller.signal});
  const text=nodes(parent).map(n=>n.textContent).join(' ');
  for(const part of ['Команда и ход работы','Автор','Шаги с моделью: 1 из 1','не число API-запросов','неизвестный шаг','Последние события'])assert.ok(text.includes(part),part);
  assert.equal(calls.length,0);controller.abort();
}));

test('explicit flight search in Agent routes to mission; ordinary explanation remains chat',()=>{
  assert.equal(shouldRouteMission('Забронируй билет на самолёт из Антальи',{agentMode:true}),true);
  assert.equal(shouldRouteMission('Подбери авиабилеты до Стамбула',{agentMode:true}),true);
  assert.equal(shouldRouteMission('Find flights from London to Rome',{agentMode:true}),true);
  assert.equal(shouldRouteMission('Как устроены авиабилеты?',{agentMode:true}),false);
  assert.equal(shouldRouteMission('Найди авиабилеты до Рима',{agentMode:false}),false);
});

test('flight card is a safe handoff, never claims reservation or triggers payment',async()=>dom(async()=>{
  const m=mission();m.status='completed';m.steps=[{id:'s1',title:'Подбор рейса',tool:'flight.prepare',role:'travel',status:'completed',result:{kind:'data',data:{parameters:{origin:'Antalya',destination:'Istanbul',departure:'2027-01-01',return_date:null,adults:2,children:0,cabin:'economy',direct_only:true,baggage:'checked',budget:100,currency:'USD'},search_url:'https://www.google.com/travel/flights?q=example',leads:[],reserved:false,paid:false,verified_offers:false}}}];
  const controller=new AbortController(),parent=new Element('div'),calls=[];
  mountMissionCard(parent,{client:{get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},action:async(...args)=>calls.push(args),refresh:async()=>m},id,signal:controller.signal});
  const text=nodes(parent).map(n=>n.textContent).join(' ');
  assert.ok(text.includes('Бронь не создана')||text.includes('Nothing has been reserved'));
  const link=nodes(parent).find(n=>n.tag==='a'&&n.href?.startsWith('https://www.google.com/travel/flights'));
  assert.ok(link);assert.equal(link.rel,'noopener noreferrer');assert.equal(calls.length,0);controller.abort();
}));

test('strict airline card displays corroborated site, no unfiltered seller link',async()=>dom(async()=>{
  const m=mission();m.status='completed';m.steps=[{id:'s1',title:'Перевозчик',tool:'flight.prepare',role:'travel',status:'completed',result:{kind:'data',data:{parameters:{origin:'AYT',destination:'IST',departure:'2027-01-01',return_date:null,adults:1,children:0,cabin:'economy',direct_only:true,baggage:'unknown',airline:'Belavia',airline_only:true},search_url:'https://www.google.com/travel/flights?q=Belavia',fallback_url:'https://www.kayak.com/flights',airline_site:{website:'https://belavia.by/',domain:'belavia.by',source:'https://www.wikidata.org/wiki/Q815314',basis:'directory_and_search'},airline_search_url:'https://www.google.com/search?q=Belavia',leads:[],reserved:false,paid:false,verified_offers:false}}}];
  const controller=new AbortController(),parent=new Element('div');
  mountMissionCard(parent,{client:{get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},refresh:async()=>m},id,signal:controller.signal});
  const links=nodes(parent).filter(n=>n.tag==='a');
  assert.ok(links.some(n=>n.href==='https://belavia.by/'));
  assert.ok(!links.some(n=>n.href?.includes('kayak.com')));
  assert.ok(nodes(parent).some(n=>n.textContent?.includes('Belavia')));
  controller.abort();
}));

test('flight recommendation renders actual quoted candidate and honest price scope',async()=>dom(async()=>{
  const m=mission();m.status='completed';m.steps=[{id:'s1',title:'Рейс',tool:'flight.prepare',status:'completed',result:{kind:'data',data:{parameters:{origin:'AYT',destination:'IST',departure:'2027-01-15',adults:1,children:0,cabin:'economy',baggage:'checked',direct_only:true},selection:{status:'recommendation',compared:3,recommendation:{total:'180.00',currency:'USD',baggage_confirmed:true,segments:[[{from:'AYT',to:'IST',departure:'2027-01-15T09:00',arrival:'2027-01-15T11:00',carrier:'Fixture Air',code:'XX',flight_number:'12'}]]}},reserved:false,paid:false,verified_offers:false}}}];
  const c=new AbortController(),parent=new Element('div'),calls=[];
  mountMissionCard(parent,{client:{get:()=>m,watch:()=>()=>{},subscribe:()=>()=>{},action:async(...args)=>calls.push(args),refresh:async()=>m},id,signal:c.signal});
  const text=nodes(parent).map(n=>n.textContent).join(' ');
  assert.ok(text.includes('180.00 USD'));
  assert.ok(text.includes('Fixture Air'));
  assert.ok(text.includes('не подтверждённая бронь')||text.includes('not a confirmed booking'));
  assert.equal(calls.length,0);c.abort();
}));

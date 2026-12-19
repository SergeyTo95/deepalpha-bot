import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {companyClient,companyBrief,companyError,validateCompanyDraft,companyBoard,companyCalendarAnchor,companyCalendarShift,companyCalendarWeek,companyMinorAmount,companyPlanDate,companyPlanCandidate,companyPlanTitles,companyDispatchDay,companyEditorialText,companyContractDiff,companyContractReport,companyEconomicsPoints,companyEconomicsScenario,companyEconomicsSummary,companyGettingStarted,companyTemplateOptions,companyPlaybook,companyWorkday,companyManagerDigest,companyDigestNumbers,companyDecisionInbox,companyWorkAnswers} from '../company.mjs';

test('Company endpoint sends CSRF and immutable account on all writes, aborts stale response',async()=>{
 const account='0'.repeat(24);let active=account;
 const calls=[];
 const fake=async(path,opts)=>{
  calls.push({path,opts});return {ok:true,json:async()=>({ok:true,account})};
 };
 const request=companyClient(account,()=>active,fake);
 await request('companies');
 await request('companies/c/members/m',{method:'DELETE',data:{account:'spoof'}});
 assert.equal(calls[0].path,'/web-api/v1/company/companies');
 assert.equal(calls[0].opts.body,undefined);
 assert.equal(calls[1].opts.headers['X-Velia-Request'],'1');
 assert.equal(JSON.parse(calls[1].opts.body).account,account);
 const stale=companyClient(account,()=>active,async()=>{active='1'.repeat(24);return fake();});
 await assert.rejects(stale('companies'),/Аккаунт сменился/u);
 const abort=new AbortController();abort.abort();
 await assert.rejects(request('companies',{signal:abort.signal}),{name:'AbortError'});
});

test('Company local booking converts UTC and rejects DST gap and ambiguous repeat',()=>{
 const module=new URL('../company.mjs',import.meta.url).href;
 const r=spawnSync(process.execPath,['--input-type=module','-e',`
 import {companyDateFromLocal as f} from ${JSON.stringify(module)};
 const out=['2030-01-02T00:30','2030-07-02T00:30','2026-03-08T02:30','2026-11-01T01:30','2030-02-30T03:00',''].map(v=>{try{return f(v);}catch{return 'invalid';}});
 console.log(JSON.stringify(out));`],{env:{...process.env,TZ:'America/New_York'},encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);
 assert.deepEqual(JSON.parse(r.stdout),['2030-01-02T05:30:00.000Z','2030-07-02T04:30:00.000Z','invalid','invalid','invalid',null]);
});

test('Company brief lists only open records and respects company timezone',()=>{
 const date=new Date('2030-02-02T22:00:00Z'),data=[
   {id:1,kind:'project',status:'doing',assignee:'ana',due_at:'2030-02-02T21:02:00Z'},
   {id:2,kind:'booking',status:'todo',assignee:'ana',due_at:'2030-02-02T20:30:00Z'},
   {id:3,kind:'task',status:'done',due_at:'2030-02-03T07:00:00Z'},
   {id:4,kind:'task',status:'todo',assignee:null,due_at:null}];
 const r=companyBrief(data,'Europe/Istanbul',date);
 assert.deepEqual(r.today.map(x=>x.id),[1]);
 assert.deepEqual(r.decisions.map(x=>x.id),[1,2,4]);
 assert.deepEqual(r.active.map(x=>x.id),[1]);
 assert.match(companyError(409,'company_booking_conflict'),/уже есть бронь/u);
});

test('draft requires a literal title and cannot carry booking mutations, invented text or extra fields',()=>{
 const input='Клиент хочет химчистку в пятницу после обеда';
 assert.deepEqual(validateCompanyDraft('{"kind":"booking","title":"хочет химчистку"}',input),
  {kind:'booking',title:'хочет химчистку',detail:input});
 assert.deepEqual(validateCompanyDraft('{"question":"Это новая запись?"}',input),{question:'Это новая запись?'});
 for(const invalid of ['{"kind":"booking","title":"записан в 14:00"}','{"kind":"booking","title":"химчистку","assignee":"other"}',
  '{"kind":"prototype","title":"химчистку"}','{"question":"Что?","kind":"booking"}','null','{}','[]'])
  assert.throws(()=>validateCompanyDraft(invalid,input),/черновик/u);
});


test('board filters by project, client name and stage without making up unknown states',()=>{
 const records=[
  {id:'p',title:'Осень',kind:'project',status:'doing'},
  {id:'a',title:'Розы',kind:'task',status:'todo',project_id:'p',client_id:'c',due_at:'2026-12-18T10:00:00Z'},
  {id:'b',title:'Тюльпаны',kind:'task',status:'todo',project_id:'p',client_id:'c',due_at:'2026-12-17T12:00:00Z'},
  {id:'d',title:'Розы',kind:'deal',status:'done',client_id:'c'},
  {id:'x',title:'Иное',kind:'task',status:'not_real'}
 ];
 assert.deepEqual(companyBoard(records,[{id:'c',name:'Анна'}],{query:' АННА ',project:'p'}).todo.map(r=>r.id),['b','a']);
 const only=companyBoard(records,[],{kind:'deal'});
 assert.equal(only.todo.length,0);assert.deepEqual(only.done.map(r=>r.id),['d']);
 assert.equal(companyBoard(records,[]).doing[0].id,'p');
});


test('company week starts Monday and renders overnight booking once on each occupied day',()=>{
 const records=[
  {id:'overnight',title:'Поздняя запись',kind:'booking',status:'doing',assignee:'a',due_at:'2026-12-20T20:30:00Z',duration_min:85},
  {id:'midnight',title:'До полуночи',kind:'booking',status:'doing',assignee:'a',due_at:'2026-12-20T20:30:00Z',duration_min:30},
  {id:'draft',title:'Запрос',kind:'booking',status:'todo',assignee:null,due_at:'2026-12-20T21:20:00Z',duration_min:55},
  {id:'deadline',title:'Проект',kind:'project',status:'doing',assignee:'b',due_at:'2026-12-20T23:59:00Z'},
  {id:'no-date',title:'Потом',kind:'task',status:'todo',assignee:'a'}];
 const zone='Europe/Istanbul',sun=companyCalendarWeek(records,zone,'2026-12-20');
 assert.equal(sun[0].day,'2026-12-14');
 assert.deepEqual(sun[6].entries.map(e=>e.row.id).sort(),['midnight','overnight']);
 const monday=companyCalendarWeek(records,zone,'2026-12-22')[0];
 assert.equal(monday.day,'2026-12-21');
 assert.deepEqual(monday.entries.map(x=>x.row.id),['overnight','draft','deadline']);
 assert.equal(monday.entries[0].continues,true);assert.equal(monday.confirmed,1);
 const drafts=companyCalendarWeek(records,zone,'2026-12-21',{assignee:'unassigned',kind:'booking'})[0];
 assert.deepEqual(drafts.entries.map(x=>x.row.id),['draft']);assert.equal(drafts.confirmed,0);
});

test('calendar uses company day across DST and fractional offsets, not browser timezone',()=>{
 assert.equal(companyCalendarAnchor(Date.parse('2026-12-22T18:20Z'),'Asia/Kathmandu'),'2026-12-23');
 assert.equal(companyCalendarShift('2026-12-31',1),'2027-01-01');
 assert.equal(companyCalendarShift('2028-02-28',1),'2028-02-29');
 assert.throws(()=>companyCalendarShift('2026-02-30',1));
 const row={id:'x',title:'DST',kind:'booking',status:'doing',due_at:'2026-03-08T06:30Z',duration_min:120};
 const day=companyCalendarWeek([row],'America/New_York','2026-03-08')[6];
 const time=new Intl.DateTimeFormat('en-GB',{timeZone:'America/New_York',hour:'2-digit',minute:'2-digit'});
 assert.equal(time.format(day.entries[0].start),'01:30');assert.equal(time.format(day.entries[0].last),'04:30');
});


test('company payment parser converts decimal amounts exactly without mixing currencies',()=>{
 assert.equal(companyMinorAmount('99999999,99','TRY'),9999999999);
 assert.equal(companyMinorAmount('0.01','EUR'),1);
 assert.equal(companyMinorAmount('3,1','BYN'),310);
 assert.equal(companyMinorAmount('21','JPY'),21);
 for(const [value,currency] of [['0','USD'],['12.567','EUR'],['.5','TRY'],['1e3','EUR'],['1 000','USD'],
  ['-1','EUR'],['1.00','JPY'],['9','BTC'],['10000000000.01','USD']])
  assert.throws(()=>companyMinorAmount(value,currency));
});

test('Company manager plan validates model output and company civil time',()=>{
 assert.deepEqual(companyPlanTitles('{"tasks":["Купить цветы","Собрать букеты"]}'),{tasks:['Купить цветы','Собрать букеты']});
 assert.throws(()=>companyPlanTitles('{"tasks":["а","А"]}'));
 assert.throws(()=>companyPlanTitles('{"tasks":["а"],"assignee":"Борис"}'));
 assert.equal(companyPlanDate('2030-06-03T10:45','Asia/Kathmandu'),'2030-06-03T05:00:00.000Z');
 assert.equal(companyPlanDate('2030-06-03T10:45','Europe/Istanbul'),'2030-06-03T07:45:00.000Z');
 assert.throws(()=>companyPlanDate('2026-03-08T02:30','America/New_York'));
 assert.throws(()=>companyPlanDate('2026-11-01T01:30','America/New_York'));
 assert.throws(()=>companyPlanDate('2028-02-30T01:30','UTC'));
 assert.equal(companyMinorAmount('0,00','TRY',true),0);
});
test('Company manager suggests only staff on shift and counts open tasks',()=>{
 const staff=[{name:'Анна',id:'a',role:'owner'},{name:'Борис',id:'b',role:'member'},{name:'Вера',id:'v',role:'viewer'}];
 const monday={1:{start:'09:00',end:'17:00'}};
 assert.equal(companyPlanCandidate('2030-06-03T10:45',staff,{a:{days:monday},b:{days:monday},v:{days:monday}},
  [{assignee:'a',status:'todo'},{assignee:'b',status:'done'}])?.person.id,'b');
 assert.equal(companyPlanCandidate('2030-06-03T17:00',staff,{a:{days:monday}},[]),null);
});

test('Company dispatch picks civil days, preserves overnight, shows draft collisions and separate backlog',()=>{
 const zone='Europe/Istanbul',members=[{id:'a',name:'Анна',role:'owner'},{id:'b',name:'Борис',role:'member'},{id:'v',name:'Вера',role:'viewer'}];
 const r=(id,status,due_at,assignee='a',duration_min=60)=>({id,kind:'booking',title:id,status,due_at,assignee,duration_min});
 const records=[r('брони','doing','2030-06-03T07:00:00Z'),r('соседняя','todo','2030-06-03T08:00:00Z'),
  r('накладка','todo','2030-06-03T07:30:00Z'),r('ночь','doing','2030-06-03T20:30:00Z'),
  r('поздно','todo','2030-06-03T21:15:00Z'),r('без дня','todo',null,null),
  r('нет графика','doing','2030-06-03T06:00:00Z','b'),r('наблюдатель','todo','2030-06-03T06:00:00Z','v'),
  r('закрыта','done','2030-06-03T06:00:00Z'),{...r('не бронь','todo','2030-06-03T06:00:00Z'),kind:'task'}];
 const schedules={a:{days:{1:{start:'09:00',end:'18:00'}}}};
 const f=(day,filter)=>companyDispatchDay(records,members,schedules,zone,day,filter);
 const monday=f('2030-06-03');
 assert.deepEqual(monday.confirmed.map(x=>x.row.id),['нет графика','брони','ночь']);
 assert.deepEqual(monday.confirmed[0].notes,['График не задан']);
 assert.equal(monday.confirmed[2].continuesAfter,true);
 assert.match(monday.confirmed[2].notes[0],/Вне рабочих часов/);
 assert.deepEqual(monday.drafts.find(x=>x.row.id==='соседняя').notes,[]);
 assert.match(monday.drafts.find(x=>x.row.id==='накладка').notes[0],/Пересекается/);
 assert.deepEqual(monday.undated.map(x=>x.row.id),['без дня']);
 assert.equal(monday.done.length,1);
 assert.deepEqual(f('2030-06-03',{assignee:'unassigned'}).drafts.map(x=>x.row.id),['наблюдатель']);
 assert.equal(f('2030-06-04',{assignee:'a'}).confirmed[0].continues,true);
 assert.match(f('2030-06-04').drafts[0].notes.join(),/Пересекается/);
 assert.equal(f('2030-06-04',{assignee:'a'}).undated.length,0);
});

test('Company editorial accepts a plain preview or a question, never action commands',()=>{
 assert.deepEqual(companyEditorialText(JSON.stringify({title:'Новый график',body:'Открываемся раньше.\nЖдём вас!'})),
  {title:'Новый график',body:'Открываемся раньше.\nЖдём вас!'});
 assert.deepEqual(companyEditorialText('{"question":"Какие часы работы указать?"}'),{question:'Какие часы работы указать?'});
 assert.throws(()=>companyEditorialText('{"title":"Пост","body":"Текст","publish":true}'));
 assert.throws(()=>companyEditorialText(JSON.stringify({title:'Пост',body:'foo\x00bar'})));
 assert.throws(()=>companyEditorialText(JSON.stringify({title:'Пост',body:'a'.repeat(2001)})));
});

test('Company contract compares literal lines, with positions and keyword topics only',()=>{
 const old=['Договор','Оплата 1000 рублей','Раздел два','Срок 10 дней','Штраф 2%', 'Подписи'].join('\r\n');
 const newer=['Договор','Оплата 1500 рублей','Раздел два','Срок 10 дней','Подписи','Приложение'].join('\n');
 const result=companyContractDiff(old,newer);
 assert.deepEqual(result.groups.map(g=>[g.kind,g.fromBefore,g.fromAfter,g.topics]),[
  ['changed',2,2,['Оплата и стоимость']],['removed',5,5,['Штрафы и ответственность']],['added',7,6,[]]]);
 assert.equal(result.groups[0].before[0],'Оплата 1000 рублей');
 assert.equal(result.groups[0].after[0],'Оплата 1500 рублей');
 assert.match(companyContractReport(result),/Стало \(строка 2\):\nОплата 1500 рублей/u);
 assert.equal(companyContractDiff(old,old.replaceAll('\r','')).groups.length,0);
 assert.equal(companyContractDiff('a b','a  b').groups[0].onlyWhitespace,true);
 assert.equal(companyContractDiff('Account number','Account \u202enumber').unseen,true);
 assert.throws(()=>companyContractDiff(' ','abc'),/обеих редакций/u);
 assert.throws(()=>companyContractDiff('x'.repeat(60001),'abc'),/60 000/u);
 assert.throws(()=>companyContractDiff('x\n'.repeat(600)+'y','abc'),/600 строк/u);
});
test('Company contract diff reconstructs new text without joining or dropping repeated lines',()=>{
 const samples=[
  ['one\ntwo\none\n','one\none\nthree\n'],
  ['a\nb\nc','b\nc\na'],
  ['a\n\nb','a\nb'],
  ['a','z\na\nz'],
  ['a\na\nz','y'],
 ];
 for(const [before,after] of samples){
  const original=before.split('\n'),newer=after.split('\n');
  let cursor=0;const applied=[];
  for(const g of companyContractDiff(before,after).groups){
   const start=g.fromBefore-1;
   applied.push(...original.slice(cursor,start));
   assert.equal(g.fromAfter,applied.length+1);
   assert.deepEqual(g.before,original.slice(start,start+g.before.length));
   assert.deepEqual(g.after,newer.slice(g.fromAfter-1,g.fromAfter-1+g.after.length));
   applied.push(...g.after);cursor=start+g.before.length;
  }
  applied.push(...original.slice(cursor));assert.equal(applied.join('\n'),after);
 }
});

test('Company economics keeps adjustments exact and does not divide by zero',()=>{
 assert.equal(companyEconomicsPoints('−12,25'),-1225);
 assert.equal(companyEconomicsPoints('+10'),1000);
 assert.equal(companyEconomicsPoints('-0'),0);
 assert.throws(()=>companyEconomicsPoints('200,01'));
 assert.throws(()=>companyEconomicsPoints('1e2'));
 assert.throws(()=>companyEconomicsPoints('-100,01'));
 assert.deepEqual(companyEconomicsScenario(10000,6000,1000,500),{
  before:{revenue:10000,cost:6000,contribution:4000,margin:.4},
  after:{revenue:11000,cost:6300,contribution:4700,margin:4700/11000},delta:700});
 assert.equal(companyEconomicsScenario(1,0,5000,0).after.revenue,2);
 assert.equal(companyEconomicsScenario(100,120,-10000,0).after.margin,null);
 assert.equal(companyEconomicsScenario(100,120,0,0).before.contribution,-20);
 assert.throws(()=>companyEconomicsScenario(100,null,0,0));
});
test('Company economics separates currencies and never treats unknown cost as zero',()=>{
 const input={a:{currency:'TRY',expected_minor:10000,cost_minor:5000},b:{currency:'TRY',expected_minor:30000,cost_minor:10000},
  c:{currency:'TRY',expected_minor:5000},d:{currency:'EUR',expected_minor:9000},
  e:{currency:'USD',expected_minor:100,cost_minor:0}};
 const copy=structuredClone(input);
 const out=companyEconomicsSummary(input);
 assert.deepEqual(out.TRY,{known:2,missing:1,revenue:40000,cost:15000,missingRevenue:5000,contribution:25000,margin:.625});
 assert.equal(out.EUR.margin,null);
 assert.equal(out.EUR.contribution,null);
 assert.equal(out.USD.margin,1);
 assert.deepEqual(input,copy);
});

test('Company quick start points to real steps for the selected industry and role',()=>{
 const types={general:'project',florist:'booking',cleaning:'booking',carwash:'booking',venture:'deal'};
 for(const [template,kind] of Object.entries(types)){
  const list=companyGettingStarted(template,'owner');
  assert.deepEqual(list.map(s=>s.id),kind==='booking'?['record','invite','shifts']:['record','invite']);
  assert.equal(list[0].kind,kind);
 }
 assert.deepEqual(companyGettingStarted('florist','viewer'),[]);
 assert.deepEqual(companyGettingStarted('florist','member').map(s=>s.id),['record']);
 assert.deepEqual(companyGettingStarted('carwash','manager',{hasRecords:true,hasInvites:true}).map(s=>s.id),['invitePending','shifts']);
 assert.deepEqual(companyGettingStarted('cleaning','owner',{hasRecords:true,hasPeople:true,hasSchedules:true}),[]);
 assert.equal(companyGettingStarted('__proto__','owner')[0].kind,'project');
 assert.deepEqual(companyGettingStarted('venture','__proto__'),[]);
});

test('Company employee workday sorts own tasks in company time without implying draft bookings are confirmed',()=>{
 const r=(id,kind,due_at,attrs={})=>({id,title:id,kind,due_at,assignee:'m',status:'todo',...attrs});
 const now=Date.parse('2030-06-03T22:10:00Z'),zone='Europe/Istanbul';
 const list=[
  r('late','task','2030-06-03T20:00:00Z'),r('deadline today','task','2030-06-04T12:00:00Z'),
  r('overnight','booking','2030-06-03T20:30:00Z',{status:'doing',duration_min:135}),
  r('another day','task','2030-06-05T12:00:00Z'),r('stopped','task','2030-06-04T12:00:00Z',{help:{note:'Access'}}),
  r('draft','booking','2030-06-03T20:00:00Z'),r('no date','deal',null),
  r('another member','task','2030-06-04T12:00:00Z',{assignee:'a'}),
  r('done','task','2030-06-04T12:00:00Z',{status:'done'}),
 ];
 const out=companyWorkday(list,'m',zone,now);
 assert.deepEqual(out.priority.map(x=>[x.row.id,x.timing]),[['late','late'],['overnight','today'],['deadline today','today']]);
 assert.deepEqual(out.waiting.map(x=>x.row.id),['stopped']);
 assert.deepEqual(out.upcoming.map(x=>x.row.id),['another day']);
 assert.deepEqual(out.unscheduled.map(x=>[x.row.id,x.timing]),[['no date','unscheduled'],['draft','draft']]);
 assert.ok(Object.values(companyWorkday(list,null,zone,now)).every(x=>x.length===0));
});

test('Company workday shows a manager response after closing only for own work',()=>{
 const reply={note:'Проверь второй лист',by:'Руководитель'};
 const row=(id,assignee,more={})=>({id,assignee,title:id,kind:'task',status:'doing',work_reply:reply,...more});
 const result=companyWorkday([row('own','m'),row('other','a'),row('open','m',{help:{note:'Ещё жду'}}),
  row('finished','m',{status:'done'})],'m','UTC',Date.parse('2026-12-17T12:00:00Z'));
 assert.deepEqual(result.answers.map(x=>x.row.id),['own']);
 assert.deepEqual(result.waiting.map(x=>x.row.id),['open']);
});

test('Company manager digest distinguishes completion dates, open deadlines and draft bookings',()=>{
 const now=Date.parse('2030-06-03T21:30:00Z'),zone='Europe/Istanbul';
 const task=(id,due_at,attrs={})=>({id,title:id,kind:'task',assignee:'a',status:'doing',due_at,...attrs});
 const items=[
  task('сегодня','2030-06-04T11:00:00Z'),
  task('просрочено','2030-06-03T20:15:00Z',{help:{note:'private'}}),
  task('завтра','2030-06-04T21:00:00Z',{assignee:'b'}),
  task('без работника',null,{assignee:null}),
  task('черновик','2030-06-03T18:00:00Z',{kind:'booking',status:'todo'}),
  task('ночная бронь','2030-06-03T20:45:00Z',{kind:'booking',duration_min:90}),
  task('сегодня закрыли',null,{status:'done',completed_at:'2030-06-03T21:05:00Z'}),
  task('вчера закрыли',null,{status:'done',completed_at:'2030-06-03T20:59:59Z'}),
  task('старая без даты',null,{status:'done'}),
 ];
 const z=companyManagerDigest(items,zone,now);
 assert.equal(z.day,'2030-06-04');
 assert.deepEqual(z.complete.map(x=>x.id),['сегодня закрыли']);
 assert.deepEqual(z.late.map(x=>x.id),['просрочено']);
 assert.deepEqual(z.today.map(x=>x.id),['ночная бронь','сегодня']);
 assert.deepEqual(z.tomorrow.map(x=>x.id),['завтра']);
 assert.deepEqual(z.drafts.map(x=>x.id),['черновик']);
 assert.deepEqual(z.help.map(x=>x.id),['просрочено']);
 assert.equal(z.legacy,1);
 assert.equal(companyManagerDigest(items,zone,now,'b').today.length,0);
 assert.deepEqual(companyManagerDigest(items,zone,now,'unassigned').unassigned.map(x=>x.id),['без работника']);
 const summary=companyDigestNumbers(z,zone);
 assert.match(summary,/Закрыли сегодня: 1/u);
 assert.doesNotMatch(summary,/private|ночная бронь|сегодня закрыли/u);
});

test('Company decision center keeps separate requests, overdue first, and answers scoped to the assignee',()=>{
 const now=Date.parse('2030-06-10T12:00:00Z'),current='2030-06-10T10:00:00Z',yesterday='2030-06-09T10:00:00Z';
 const r=(id,extra={})=>({id,title:id,kind:'task',status:'doing',assignee:'m',...extra});
 const rows=[
  r('blocked',{due_at:'2030-06-10T09:00:00Z',help:{at:current},deadline_request:{at:yesterday}}),
  r('review',{due_at:'2030-06-11T12:00:00Z',work_review:{state:'pending',at:yesterday}}),
  r('other',{assignee:'a',work_reply:{at:current,note:'not yours'}}),
  r('feedback',{help:{at:yesterday},work_reply:{at:current,note:'Try again'}}),
  r('old',{deadline_result:{at:'2030-06-02T10:00:00Z',accepted:true,note:'old'}}),
  r('accepted',{status:'done',work_review:{state:'approved',reviewed_at:current,feedback:'Great'}}),
  r('malformed',{help:{at:'no date'}}),
 ];
 assert.deepEqual(companyDecisionInbox(rows,now).map(x=>[x.row.id,x.kind,x.late]),[
  ['blocked','deadline',true],['blocked','help',true],['review','review',false],['feedback','help',false],
 ]);
 const inbox=companyWorkAnswers(rows,'m',now);
 assert.deepEqual(inbox.answers.map(x=>x.row.id),['accepted','feedback']);
 assert(inbox.waiting.some(x=>x.row.id==='feedback'&&x.kind==='help'));
 assert.equal(companyWorkAnswers(rows,null,now).answers.length,0);
});

test('each new industry has a mapped record form and an editable, no-model starter plan',()=>{
 const types={retail:'deal',beauty:'booking',repair:'booking',logistics:'booking',agency:'project',training:'booking',software:'project'};
 const options=companyTemplateOptions();
 assert.equal(Object.keys(options).length,12);
 for(const [key,kind] of Object.entries(types)){
  const p=companyPlaybook(key);
  assert.equal(p.key,key);
  assert.equal(p.label,options[key]);
  assert.equal(p.first.kind,kind);
  assert.ok(p.labels[kind]);
  assert.equal(new Set(p.plan).size,3);
  assert.ok(p.plan.every(title=>title.length>0&&title.length<=150));
  assert.equal(companyGettingStarted(key,'owner')[0].kind,kind);
  assert.deepEqual(companyGettingStarted(key,'viewer'),[]);
  p.plan[0]='changed draft';
  assert.notEqual(companyPlaybook(key).plan[0],'changed draft');
 }
 assert.equal(companyPlaybook('__proto__').key,'general');
});

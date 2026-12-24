import test from 'node:test';
import assert from 'node:assert/strict';
import {meetingChunks,wantsMeeting,verifyMeetingChunk,prepareMeeting,meetingReport,meetingEmail,saveMeetingTask,transcribeMeeting,meetingChecklist,meetingTimeline,meetingQuoteTime,meetingTimeRange,meetingTimedIndex,subtitleTimeline} from '../meetings.mjs';

const source='Анна: Я отправлю презентацию 2026-11-20.\nБорис: Решили начать пилот.\nАнна: Сколько будет стоить поддержка?';
const plan=()=>({highlights:[],decisions:[{text:'Начать пилот',evidence:'Борис: Решили начать пилот.'}],actions:[{text:'Отправить презентацию',evidence:'Анна: Я отправлю презентацию 2026-11-20.',owner:'Анна',due_date:'2026-11-20'}],questions:[{text:'Цена поддержки',evidence:'Анна: Сколько будет стоить поддержка?'}]});
const stream=(p,finish='stop')=>new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(p)},finish_reason:finish}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
const signal=()=>new AbortController().signal;

test('meeting intents leave calendar scheduling and CRM followups on their original routes',()=>{
  for(const text of ['Подготовь протокол встречи','Выдели решения из сегодняшнего совещания','Сделай итоги созвона','Расшифруй запись','Summarize this meeting recording','Extract action items from meeting notes','Toplantıyı özetle'])assert.equal(wantsMeeting(text),true,text);
  for(const text of ['Расшифруй анализ крови','Назначь встречу с инвестором','Добавь клиента Анну','Что такое протокол встречи?','Прогноз по акциям','Schedule a meeting with John','What are meeting minutes?'])assert.equal(wantsMeeting(text),false,text);
  assert.equal(wantsMeeting('Проанализируй файл',[{type:'audio/mpeg'}]),true);
});

test('all source characters are covered by bounded chunks without silent truncation',()=>{
  const text=('0123456789'.repeat(599)+'\n').repeat(4)+'last word';
  const chunks=meetingChunks(text);assert.equal(chunks.map(c=>c.text).join(''),text);
  chunks.forEach((c,i)=>{assert.ok(c.text.length<=6000);assert.equal(c.offset,chunks.slice(0,i).reduce((n,p)=>n+p.text.length,0));});
  assert.throws(()=>meetingChunks('x'.repeat(30001)),/30 000/);assert.throws(()=>meetingChunks('  '),/расшифровку/);
});

test('unverified evidence and invented names or deadlines cannot become actionable fields',()=>{
  const input=plan();input.highlights=[{text:'Выручка миллион',evidence:'выручка миллион рублей'}];
  input.actions[0].owner='Сергей';input.actions[0].due_date='2026-11-30';
  const result=verifyMeetingChunk(JSON.stringify(input),{text:source,offset:10});
  assert.equal(result.rejected,1);assert.equal(result.actions[0].owner,'');assert.equal(result.actions[0].due_date,'');
  assert.equal(result.actions[0].offset,10);assert.equal(result.decisions[0].evidence,'Борис: Решили начать пилот.');
  const bad=plan();bad.actions[0].due_date='2026-02-30';assert.equal(verifyMeetingChunk(JSON.stringify(bad),{text:source,offset:0}).actions[0].due_date,'');
  assert.throws(()=>verifyMeetingChunk('{"tool":"send_email"}',{text:source,offset:0}));
});

for(const model of ['velia-flash','velia-quantum','velia-pro'])test('meeting extraction uses selected model without search or any writes: '+model,async()=>{
  const calls=[];const result=await prepareMeeting({source,title:'Пилот',model,signal:signal(),id:'meeting-owned',request:async(path,payload)=>{
    calls.push(path);assert.equal(path,'meetings/plan');assert.equal(payload.model,model);assert.equal(payload.web_search,false);return stream(plan());
  }});
  assert.equal(calls.length,1);assert.equal(result.actions[0].due_date,'2026-11-20');assert.deepEqual(result.taskReceipts,{});
  const report=meetingReport(result);assert.match(report,/сама по себе не создаёт/);assert.match(report,/Цитата:/);assert.match(meetingEmail(result),/не отправлен/);
});

test('partial inference failure never returns a complete-looking protocol',async()=>{
  let calls=0;
  await assert.rejects(prepareMeeting({source:'x'.repeat(6100),model:'velia-flash',signal:signal(),request:async()=>stream({highlights:[],decisions:[],actions:[],questions:[]},++calls===1?'stop':'length')}),/Полный протокол не подготовлен/);
  assert.equal(calls,2);
  const controller=new AbortController();controller.abort();
  await assert.rejects(prepareMeeting({source,model:'velia-flash',signal:controller.signal,request:()=>{throw Error('must not call');}}),{name:'AbortError'});
});

for(const approve of [true,false])test('saving meeting action in CRM requires contact selection, review and a stable receipt: '+approve,async()=>{
  const previous=globalThis.fetch,calls=[];
  try{
    const meeting={id:'meeting-owned',title:'Встреча',taskReceipts:{},actions:[{text:'Отправить презентацию',evidence:'Анна: Я отправлю презентацию 2026-11-20.',owner:'Анна',due_date:'2026-11-20'}]};
    globalThis.fetch=async(url,options)=>{const body=JSON.parse(options.body);calls.push({url,body});return Response.json(url.endsWith('/query')?{ok:true,revision:'r1',result:{contacts:[{id:'anna-exact',name:'Анна · Фонд А'}]}}:url.endsWith('/preview')?{ok:true,change:{type:'add_task',before:null,after:{title:body.edit.task.title}}}:{ok:true,revision:'r2'});};
    let persists=0;const result=await saveMeetingTask({meeting,index:0,contactId:'anna-exact',signal:signal(),persist:async()=>{persists++;},confirm:message=>{assert.match(message,/Фонд А/);return approve;}});
    assert.equal(Boolean(result),approve);assert.equal(calls.some(c=>c.url.endsWith('/mutate')),approve);
    const preview=calls.find(c=>c.url.endsWith('/preview'));assert.equal(preview.body.edit.task.contact_id,'anna-exact');assert.equal(preview.body.edit.task.due_date,'2026-11-20');
    if(approve){assert.equal(meeting.taskReceipts[0].state,'saved');assert.equal(persists,2);assert.equal(calls.at(-1).body.operation_id,'meeting-owned:task:0');await assert.rejects(saveMeetingTask({meeting,index:0,contactId:'anna-exact',signal:signal()}),/уже передавалось/);}
    else assert.deepEqual(meeting.taskReceipts,{});
  }finally{globalThis.fetch=previous;}
});

test('a lost CRM response preserves an uncertain receipt rather than retrying the write',async()=>{
  const previous=globalThis.fetch;let mutations=0;
  try{
    const meeting={id:'meeting-owned',title:'Встреча',taskReceipts:{},actions:[{text:'Проверить пилот',evidence:'Проверить пилот после встречи',owner:'',due_date:''}]};
    globalThis.fetch=async url=>{if(url.endsWith('/mutate')){mutations++;throw Error('Network lost');}return Response.json(url.endsWith('/query')?{ok:true,revision:'r1',result:{contacts:[{name:'Анна'}]}}:{ok:true,change:{type:'add_task',before:null,after:{title:'Проверить пилот'}}});};
    const args={meeting,index:0,contactId:'anna',signal:signal(),confirm:()=>true};
    await assert.rejects(saveMeetingTask(args),/Network lost/);assert.equal(meeting.taskReceipts[0].state,'attempted');
    await assert.rejects(saveMeetingTask(args),/уже передавалось/);assert.equal(mutations,1);
  }finally{globalThis.fetch=previous;}
});

test('audio transport uses raw bytes, account credentials and explicit unavailable errors',async()=>{
  const previous=globalThis.fetch;
  try{
    const file=new File(['ID3 audio'],'meeting.mp3',{type:'audio/mpeg'});
    globalThis.fetch=async(url,options)=>{assert.equal(url,'/web-api/v1/meetings/transcribe');assert.equal(options.body,file);assert.equal(options.credentials,'same-origin');assert.equal(options.headers['X-Velia-Meeting-Consent'],'1');return Response.json({ok:true,text:source,duration_seconds:15});};
    await assert.rejects(transcribeMeeting(file,{signal:signal()}),/согласия/);
    assert.equal((await transcribeMeeting(file,{signal:signal(),consent:true})).text,source);
    globalThis.fetch=async()=>Response.json({ok:false,error:'meeting_transcription_unavailable'},{status:503});
    await assert.rejects(transcribeMeeting(file,{signal:signal(),consent:true}),/текстовую расшифровку/);
  }finally{globalThis.fetch=previous;}
});

test('only reviewed selected meeting tasks become personal checklist items',()=>{
  const meeting={id:'m',title:'Planning',actions:[{text:'First',owner:'Anna',due_date:'2026-12-31'},{text:'Second',owner:'',due_date:''}]};
  assert.throws(()=>meetingChecklist(meeting,[]),/Выбери/);
  assert.throws(()=>meetingChecklist(meeting,[9]),/Выбери/);
  const list=meetingChecklist(meeting,[1,1]);
  assert.equal(list.id,'meeting-actions:m');
  assert.deepEqual(list.items,[{text:'Second',done:false}]);
  assert.match(meetingChecklist(meeting,[0]).items[0].text,/Anna.*2026-12-31/);
});

test('meeting cites approximate segment intervals without changing transcript or trusting repeated text',async()=>{
  const segments=[
    {start:100,end:104.2,text:'Анна: Я отправлю презентацию 2026-11-20.'},
    {start:106,end:108,text:'Борис: Решили начать пилот.',needs_review:true},
    {start:109,end:110,text:'this was never in source'},
    {start:111,end:1201,text:'Анна: Сколько будет стоить поддержка?'}
  ];
  const timeline=meetingTimeline(source,segments,120);
  assert.equal(timeline.length,2);
  assert.equal(timeline[1].needs_review,true);
  const result=await prepareMeeting({source,timeline,model:'velia-flash',signal:signal(),id:'timed',request:async()=>stream(plan())});
  result.audio=true;
  assert.equal(result.source,source);
  assert.match(meetingReport(result),/Цитата \[01:40–01:45\]/u);
  assert.match(meetingReport(result),/01:46–01:48 · проверь речь/u);
  assert.match(meetingTimedIndex(result),/Анна: Я отправлю презентацию/u);
  assert.equal(meetingTimeline('Повторился. Повторился.',[{start:0,end:1,text:'Повторился.'}],10).length,0);
  assert.equal(meetingQuoteTime(source+' '+source,result.actions[0],timeline),null);
  assert.equal(meetingQuoteTime(source,{...result.actions[0],offset:1},timeline),null);
  assert.equal(meetingTimeRange({start:61.8,end:62.1}),'01:01–01:03');
});

test('SRT/VTT cues keep exact offsets; ordinary text, repeated or malformed cues get no invented times',()=>{
  const srt='1\r\n00:01:02,000 --> 00:01:04,500\r\nНачать пилот.\r\n\r\n2\r\n00:01:06,000 --> 00:01:09,000\r\nПроверить отчёт.\r\n';
  const timeline=subtitleTimeline(srt);
  assert.equal(timeline.length,2);
  assert.equal(srt.slice(timeline[0].offset,timeline[0].offset+timeline[0].length),'Начать пилот.');
  assert.equal(meetingTimeRange(timeline[1]),'01:06–01:09');
  const vtt='WEBVTT\n\n00:08.000 --> 00:09.500 align:start\nCheck the report.\n';
  assert.equal(subtitleTimeline(vtt).length,1);
  assert.equal(subtitleTimeline('14:00 Send notes').length,0);
  assert.equal(subtitleTimeline('00:09.000 --> 00:08.000\nWrong interval').length,0);
  assert.equal(subtitleTimeline('NOTE\n00:08.000 --> 00:09.500\nNot a cue').length,0);
});

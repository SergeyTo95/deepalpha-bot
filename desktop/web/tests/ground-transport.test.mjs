import test from 'node:test';
import assert from 'node:assert/strict';
import {groundTransportIntent,shouldRouteMission,prepareMission} from '../missions.mjs';
import {groundTransportCard} from '../mission-ui.mjs';
test('ground modes only route in Agent',()=>{
 for(const value of ['Найди поезд из Анкары','Сравни автобус и поезд','Найди аренду авто в Анкаре','Как добраться на общественном транспорте','Find a rental car in London']){
  assert.equal(groundTransportIntent(value),true,value);
  assert.equal(shouldRouteMission(value,{agentMode:true}),true,value);
  assert.equal(shouldRouteMission(value,{agentMode:false}),false,value);
  assert.equal(shouldRouteMission(value,{agentMode:true,hasFiles:true}),false,value);
 }
 assert.equal(groundTransportIntent('Спланируй поездку'),false);
 assert.equal(groundTransportIntent('Создай приложение для автобусов'),false);
});
class El{constructor(tag){this.tag=tag;this.children=[];}append(...items){this.children.push(...items)}setAttribute(){}}
test('ground links fail closed and state unverified',()=>{
 const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
 try{
  const card=groundTransportCard({parameters:{origin:'Ankara',origin_country:'TR'},options:[{mode:'train',links:[{kind:'tcdd',url:'https://ebilet.tcddtasimacilik.gov.tr/'},{kind:'tcdd',url:'https://bad.example/'}]}]});
  const details=JSON.stringify(card);assert.match(details,/not verified/);assert.match(details,/ebilet.tcddtasimacilik.gov.tr/);assert.doesNotMatch(details,/bad.example/);
 }finally{globalThis.document=old;}
});
test('public snippets are labeled unverified and unsafe URLs omitted',()=>{
 const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
 try{
  const x=JSON.stringify(groundTransportCard({sources:[{title:'Operator',url:'https://example.com/train',snippet:'Possible timetable'}, {title:'Unsafe',url:'https://localhost/path',snippet:'bad'}]}));
  assert.match(x,/not verified schedules/);assert.match(x,/Possible timetable/);assert.doesNotMatch(x,/localhost/);
 }finally{globalThis.document=old;}
});

test('combined planner catalog selects one correct dedicated tool; no accidental shopping on local services',async()=>{
 const tools=['ground.transport','shopping.find','local.places','flight.prepare','hotel.prepare','trip.prepare','flight.flex','city.guide','text.draft'].map(name=>({name}));
 const cases=[
 ['Найди поезд и автобус из Анкары в Стамбул','ground.transport'],
 ['Найди цену автобуса из Анкары в Стамбул','ground.transport'],
 ['Найди где купить Samsung S26 Ultra в Турции и сравни цены','shopping.find'],
 ['Найди клинику в Анталии и сравни цены','local.places'],
 ['Найди рестораны и магазины в Риме','local.places'],
 ['Найди авиабилеты и отель в Риме','trip.prepare']
 ];
 for(const [text,expected] of cases){
  let payload;
  await prepareMission({text,model:'velia-flash',catalog:{tools},timeZone:'UTC',signal:new AbortController().signal,request:async(_,data)=>{
   payload=JSON.parse(data.messages[1].content);return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify({question:'Уточни параметры'})},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
  }});
  assert.deepEqual(payload.tools.map(t=>t.name),[expected],text);
 }
});

test('official static timetable displays direct times, timezone, attribution and no actual availability claim',()=>{
 const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
 try{
  const p={departure:'2026-12-28',return_date:'2026-12-29'};
  const schedule={kind:'gtfs_static',live:false,direct_only:true,source_url:'https://www.ccrta.org/knowledge/gtfs-feed',license_url:'https://creativecommons.org/licenses/by/4.0/',timezone:'America/Chicago',retrieved_at:'2026-12-24T08:00:00+00:00',sections:[{date:p.departure,direction:'outbound',departures:[{route:'27',from_stop:'Alpha',to_stop:'Beta',departure:'2026-12-28T05:12-06:00',arrival:'2026-12-28T05:55-06:00',duration_minutes:43}]}]};
  const x=JSON.stringify(groundTransportCard({parameters:p,published_schedule:schedule}));
  for(const needle of ['Scheduled times, not live','2026-12-28 05:12','2026-12-28 05:55','Return timetable not found','America/Chicago','CC BY 4.0','Nothing booked'])assert.ok(x.includes(needle),needle);
  const bad=JSON.stringify(groundTransportCard({parameters:p,published_schedule:{...schedule,source_url:'https://bad.example/'}}));
  assert.doesNotMatch(bad,/bad.example/);assert.match(bad,/not verified/);
 }finally{globalThis.document=old;}
});

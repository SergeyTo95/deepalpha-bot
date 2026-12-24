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

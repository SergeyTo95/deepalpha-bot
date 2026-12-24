import test from 'node:test';
import assert from 'node:assert/strict';
import {shouldRouteMission,tripIntent,guideIntent,flexIntent} from '../missions.mjs';
import {tripCard,guideCard,flexCard,localPlacesCard} from '../mission-ui.mjs';

test('Agent routes whole trips, explicit alternate flights, and city guide only in Agent',()=>{
  for(const text of ['Организуй мне неделю в Риме на 1000 €','Спланируй поездку в Рим','Plan my trip to Rome','Найди авиабилет и отель в Риме','Составь путеводитель по Риму','Сравни авиабилеты с гибкими датами']){
    assert.equal(shouldRouteMission(text,{agentMode:true}),true,text);
    assert.equal(shouldRouteMission(text,{}),false,text);
  }
  assert.equal(tripIntent('Подбери отель для поездки в Рим'),false);
  assert.equal(guideIntent('Что посмотреть в Риме?'),true);
  assert.equal(flexIntent('соседние аэропорты и гибкие даты'),true);
});
class El{constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.hidden=false;}append(...x){this.children.push(...x)}setAttribute(k,v){this.attrs[k]=v}}
function withDoc(fn){const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};try{return fn();}finally{globalThis.document=old;}}
test('trip card avoids claiming an unknown total, no booking; separate indicative subtotal',()=>withDoc(()=>{
  const values={parameters:{flight:{origin:'AYT',departure:'2027-01-15',return_date:'2027-01-22'},hotel:{city:'Rome'},currency:'USD'},budget:{status:'incomplete',budget:1000,total:null,rows:[{kind:'flight',amount:'250',currency:'USD'}],local_budget:null},transfer:{routes:[]}};
  const s=JSON.stringify(tripCard(values));
  assert.match(s,/Total remains unknown/);assert.match(s,/not a package or reservation/);assert.match(s,/Transfer, food, activities and extra fees not included/);
  const t=JSON.stringify(tripCard({...values,budget:{...values.budget,status:'subtotal',total:'750',currency:'USD',remaining:'250'}}));
  assert.match(t,/Flights \+ hotel: 750 USD/);assert.match(t,/Remaining budget after known costs: 250 USD/);
}));
test('flex alternative label and guide route reject arbitrary URLs',()=>withDoc(()=>{
  const x=flexCard({alternatives:[{kind:'date',parameters:{origin:'AYT',destination:'FCO',departure:'2027-01-16'},selection:{indicative:{total:'100',currency:'USD',book_url:'https://evil.example/'}}}],lowest_indicative:{difference:'50',currency:'USD'},partial:true});
  const s=JSON.stringify(x);assert.match(s,/Hotel rates must be rechecked/);assert.doesNotMatch(s,/evil.example/);
  const g=guideCard({city:'Rome',places:[{name:'Museum',category:'museum',lat:41.9,lon:12.5,distance_from_hotel_km:2,map_url:'https://www.google.com/maps/search/?api=1&query=41.9%2C12.5',source_url:'https://www.wikidata.org/wiki/Q42'}],days:[{day:1,date:'2027-01-16',place_indices:[0],route_url:'https://evil.example/'}],source:'Wikidata'});
  const text=JSON.stringify(g);assert.match(text,/straight-line from hotel/);assert.match(text,/wikidata.org/);assert.doesNotMatch(text,/evil.example/);
}));

test('localized sightseeing article and description are visible; wrong language is excluded',()=>withDoc(()=>{
  const place={name:'Museum',category:'museum',lat:41.9,lon:12.5,description:'исторический музей',description_lang:'ru',source_url:'https://www.wikidata.org/wiki/Q42',article_url:'https://ru.wikipedia.org/wiki/Музей',article_language:'ru'};
  const content={language:'ru',city:'Rome',places:[place],days:[{day:1,date:'2027-01-16',place_indices:[0]}]};
  const russian=JSON.stringify(guideCard(content));assert.match(russian,/исторический музей/);assert.match(russian,/ru.wikipedia.org/);assert.match(russian,/uselang=ru/);
  const english=JSON.stringify(guideCard({...content,language:'en'}));assert.doesNotMatch(english,/ru.wikipedia.org/);
}));

test('restaurants and stores route only in agent mode without files',()=>{
  for(const prompt of ['Найди рестораны и магазины в Риме','Find supermarkets in Rome','Подбери кафе рядом с отелем','Restoran bul Antalya']){
    assert.equal(shouldRouteMission(prompt,{agentMode:true}),true,prompt);
    assert.equal(shouldRouteMission(prompt,{agentMode:false}),false,prompt);
    assert.equal(shouldRouteMission(prompt,{agentMode:true,hasFiles:true}),false,prompt);
  }
  assert.equal(shouldRouteMission('Создай интернет-магазин',{agentMode:true}),false);
});

test('local venue cards show sources, map handoff and unverified facts only',()=>withDoc(()=>{
  const content=localPlacesCard({city:'Rome',country_code:'IT',language:'en',places:[
    {name:'Fixture cafe',category:'cafe',lat:41.9,lon:12.48,distance_km:1,source_url:'https://www.wikidata.org/wiki/Q42',map_url:'https://www.google.com/maps/search/?api=1&query=41.9%2C12.48'},
    {name:'Fixture shop',category:'shop',lat:41.9,lon:12.48,source_url:'https://bad.example/'}],
    handoff:[{category:'shop',url:'https://www.google.com/maps/search/?api=1&query=shops+Rome'}]});
  const text=JSON.stringify(content);
  assert.match(text,/Fixture cafe/);assert.match(text,/Fixture shop/);
  assert.match(text,/Map search: Shop/);assert.match(text,/not verified/);
  assert.doesNotMatch(text,/bad.example/);
  const osm=JSON.stringify(localPlacesCard({source:'OpenStreetMap (ODbL)',language:'ru',places:[{name:'Market',category:'supermarket',lat:41.9,lon:12.48,source_url:'https://www.openstreetmap.org/node/42'}]}));
  assert.match(osm,/openstreetmap.org\/node\/42/);assert.match(osm,/openstreetmap.org\/copyright/);assert.match(osm,/ODbL/);assert.doesNotMatch(osm,/uselang=/);
}));


test('local services route in Agent and show honest map cards',()=>withDoc(()=>{
  for(const goal of ['Найди сантехника в Риме','Подбери клинику в Риме','Найди сервисный центр Samsung в Риме','Find a plumber in Rome','Tamir servisi bul Antalya']){
    assert.equal(shouldRouteMission(goal,{agentMode:true}),true,goal);
    assert.equal(shouldRouteMission(goal,{}),false,goal);
    assert.equal(shouldRouteMission(goal,{agentMode:true,hasFiles:true}),false,goal);
  }
  assert.equal(shouldRouteMission('Как отремонтировать кондиционер',{agentMode:true}),false);
  const card=JSON.stringify(localPlacesCard({city:'Rome',country_code:'IT',categories:['plumber','clinic'],
    places:[{name:'Fixture plumber',category:'plumber',lat:41.9,lon:12.48,source_url:'https://www.openstreetmap.org/node/42'}],
    handoff:[{category:'clinic',url:'https://www.google.com/maps/search/?api=1&query=clinic+Rome'}],source:'OpenStreetMap (ODbL)'}));
  assert.match(card,/Local services and places/);assert.match(card,/Fixture plumber/);
  assert.match(card,/Map search: Clinic/);assert.match(card,/credentials and appointments are not verified/);
  assert.match(card,/openstreetmap.org\/copyright/);
}));

test('OSM public listed hours are venue-local, not live; dial links are strict',()=>withDoc(()=>{
  const clinic={name:'Clinic',category:'clinic',lat:41.9,lon:12.48,source_url:'https://www.openstreetmap.org/node/42'};
  const valid={...clinic,phone:'+390612345678',listed_hours:{kind:'weekly_listed',rules:[
    {days:[0,1,2,3,4],periods:[{start:'09:00',end:'17:00',next_day:false}]},
    {days:[5],periods:[{start:'22:00',end:'02:00',next_day:true}]}]}};
  const complex={...clinic,name:'Complex clinic',listed_hours:{kind:'unsupported'},phone:'javascript:alert(1)'};
  const always={...clinic,name:'Always clinic',listed_hours:{kind:'always_listed'},phone:'+1 212 555 0100'};
  const fake={...clinic,name:'Fake',source_url:'https://evil.example/',phone:'+12025550123',listed_hours:{kind:'always_listed'}};
  const badRules={...clinic,name:'Bad rules',listed_hours:{kind:'weekly_listed',rules:[{days:[8],periods:[]}]}};
  const data={source:'OpenStreetMap (ODbL)',language:'en',places:[valid,complex,always,fake,badRules],categories:['clinic']};
  const text=JSON.stringify(localPlacesCard(data));
  assert.match(text,/tel:\+390612345678/);
  assert.match(text,/Map-listed hours/);assert.match(text,/Mon, Tue, Wed, Thu, Fri/);
  assert.match(text,/09:00–17:00/);assert.match(text,/22:00–02:00 \(\+1 day\)/);
  assert.match(text,/Venue-local time/);assert.match(text,/Holidays and changes are not accounted for/);
  assert.match(text,/Special or complex schedule/);assert.match(text,/Map lists 24\/7/);
  assert.match(text,/Number listed on map, not verified/);
  assert.doesNotMatch(text,/javascript:|tel:\+1 212|tel:\+12025550123|open now/i);
  const unsupported=JSON.stringify(localPlacesCard({...data,source:'Wikidata (CC0)'}));
  assert.doesNotMatch(unsupported,/tel:|Map-listed hours|Map lists 24\/7/);
}));

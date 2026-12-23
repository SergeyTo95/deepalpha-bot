import test from 'node:test';
import assert from 'node:assert/strict';
import {shouldRouteMission,tripIntent,guideIntent,flexIntent} from '../missions.mjs';
import {tripCard,guideCard,flexCard} from '../mission-ui.mjs';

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

import test from 'node:test';
import assert from 'node:assert/strict';
import {flightCard,hotelCard,guideCard} from '../mission-ui.mjs';
class El{constructor(tag){this.tag=tag;this.children=[];this.attrs={};}append(...x){this.children.push(...x)}setAttribute(k,v){this.attrs[k]=v}}
test('travel card styling preserves actual prices, unknown price and source info',()=>{
 const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
 try{
   const flight=JSON.stringify(flightCard({parameters:{origin:'AYT',destination:'FCO',adults:2,children:0},selection:{status:'indicative',indicative:{total:250,currency:'USD',per_adult:125,route:['AYT','FCO']}}}));
   assert.match(flight,/travel-route/);assert.match(flight,/travel-price/);assert.match(flight,/250 USD/);assert.match(flight,/availability not confirmed|freshness-unverified/);assert.match(flight,/Nothing has been reserved or paid/);
   const hotel=JSON.stringify(hotelCard({parameters:{city:'Rome'},unpriced:[{name:'Hotel',total:null}]}));
   assert.match(hotel,/travel-hotel/);assert.match(hotel,/No date-specific price confirmed/);assert.doesNotMatch(hotel,/travel-price/);
   const guide=JSON.stringify(guideCard({places:[{name:'Museum',lat:41.9,lon:12.5,category:'museum',source_url:'https://www.wikidata.org/wiki/Q42'}],days:[{day:1,date:'2027-01-16',place_indices:[0]}]}));
   assert.match(guide,/travel-place-tag/);assert.match(guide,/wikidata.org/);assert.match(guide,/check travel time/);
 }finally{globalThis.document=old;}
});

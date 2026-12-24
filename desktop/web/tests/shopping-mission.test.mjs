import test from 'node:test';
import assert from 'node:assert/strict';
import {shouldRouteMission,shoppingIntent} from '../missions.mjs';
import {shoppingCard} from '../mission-ui.mjs';
test('Shopping routes exclusively through Agent without files',()=>{
  const text='Найди где купить Samsung S26 Ultra в Турции и сравни цены';
  assert.equal(shoppingIntent(text),true);
  assert.equal(shouldRouteMission(text,{agentMode:true}),true);
  assert.equal(shouldRouteMission(text,{}),false);
  assert.equal(shouldRouteMission(text,{agentMode:true,hasFiles:true}),false);
  assert.equal(shoppingIntent('Найди где купить авиабилет'),false);
  assert.equal(shoppingIntent('Найди магазины в Риме'),false);
});
class El{constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.hidden=false;this.value='';}append(...x){this.children.push(...x)}setAttribute(k,v){this.attrs[k]=v}}
test('Shopping card marks snippets unverified, hides unsafe links, and compares manual totals',()=>{
  const old=globalThis.document;globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
  try {
    const result=shoppingCard({parameters:{product:'Phone',market:'Turkey'},results:[{title:'Phone',url:'javascript:0',match:'name_in_title',snippet:'price',price_hint:{amount:'100',currency:'TRY'}},{title:'Phone 2',url:'https://example.com/',match:'name_in_title',snippet:'option'}],search_url:'https://www.google.com/search?q=test'});
    let s=JSON.stringify(result);assert.match(s,/not verified offers/);assert.doesNotMatch(s,/javascript:0/);assert.match(s,/automatic price alerts are not enabled/);
    const all=(e,tag)=>[...(e.tag===tag?[e]:[]),...e.children.flatMap(c=>all(c,tag))];
    const inputs=all(result,'input').filter(x=>x.type==='number');assert.equal(inputs.length,4);inputs[0].value='100';inputs[1].value='0';inputs[2].value='80';inputs[3].value='10';inputs[0].oninput();
    s=JSON.stringify(result);assert.match(s,/Lowest entered total: 90.00/);
  }finally{globalThis.document=old;}
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {shouldRouteMission,prepareMission} from '../missions.mjs';
import {hotelCard} from '../mission-ui.mjs';
import {letsfgAuthorizeTarget} from '../travel-plugin.mjs';

test('hotel request opens Agent mission, not ordinary chat',()=>{
  assert.equal(shouldRouteMission('Подбери отель в Берлине',{agentMode:true}),true);
  assert.equal(shouldRouteMission('Подбери отель в Берлине',{}),false);
  assert.equal(shouldRouteMission('Find hotels in Paris',{agentMode:true}),true);
});
test('hotel card shows no fake prices or unsafe links',()=>{
  const previous=globalThis.document;
  class El{constructor(tag){this.tag=tag;this.children=[];}append(...x){this.children.push(...x);}}
  globalThis.document={documentElement:{lang:'en'},createElement:t=>new El(t)};
  try{
    const card=hotelCard({parameters:{city:'Berlin',country_code:'DE',checkin:'2027-01-15',checkout:'2027-01-17',adults:2,rooms:1},unpriced:[{name:'Hotel A',url:'https://evil.example/hotels/x',total:null}],provider:'Staylist World',search_url:'https://www.google.com/travel/hotels?q=Berlin'});
    const flat=JSON.stringify(card);assert.match(flat,/No date-specific price confirmed/);assert.doesNotMatch(flat,/https:\/\/evil.example/);assert.match(flat,/Nothing booked/);
  }finally{globalThis.document=previous;}
});
test('only search scopes permitted for combined travel plugin',()=>{
  const u='https://letsfg.co/connect?'+new URLSearchParams({client_id:'lfg_client_fixture',scope:'flights:search hotels:search',response_type:'code',code_challenge_method:'S256',state:'state',code_challenge:'challenge',redirect_uri:'https://velyoncore.ai/web-api/v1/travel/letsfg/callback'});
  assert.equal(letsfgAuthorizeTarget(u,'https://velyoncore.ai'),u);
  assert.throws(()=>letsfgAuthorizeTarget(u.replace('hotels%3Asearch','hotels%3Abook'),'https://velyoncore.ai'));
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {letsfgAuthorizeTarget,mountLetsFGPlugin} from '../travel-plugin.mjs';

const origin='https://velyoncore.ai';
const url='https://letsfg.co/connect?'+new URLSearchParams({client_id:'lfg_client_fixture',scope:'flights:search',response_type:'code',code_challenge_method:'S256',state:'state',code_challenge:'challenge',redirect_uri:origin+'/web-api/v1/travel/letsfg/callback'});
test('LetsFG validates read-only authorization destination and exact callback',()=>{
  assert.equal(letsfgAuthorizeTarget(url,origin),url);
  assert.throws(()=>letsfgAuthorizeTarget(url.replace('letsfg.co','evil.example'),origin));
  assert.throws(()=>letsfgAuthorizeTarget(url.replace('flights%3Asearch','flights%3Abook'),origin));
  assert.throws(()=>letsfgAuthorizeTarget(url, 'https://other.example'));
});
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.dataset={};this.disabled=false;this.hidden=false;this.namespaceURI='http://www.w3.org/2000/svg';}
  append(...nodes){this.children.push(...nodes)}
  setAttribute(k,v){this.attrs[k]=v}
  querySelector(){return this.children[0]}
}
test('pilot hidden for nonowner; connect/disconnect use account client only after click',async()=>{
  const old=globalThis.document;globalThis.document={createElement:t=>new Element(t),createElementNS:(_,t)=>new Element(t),documentElement:{lang:'ru'}};
  try{
    const parent=new Element('div'),signal=new AbortController().signal;
    const absent=await mountLetsFGPlugin(parent,{client:{letsfg:async()=>({available:false})},signal,origin,language:'ru'});
    assert.equal(absent,null);assert.equal(parent.children.length,0);
    let connected=false,nav=null;const calls=[];
    const client={letsfg:async(action)=>{calls.push(action);if(action==='status')return {available:true,connected};if(action==='authorize')return {authorization_url:url};if(action==='disconnect'){connected=false;return {connected:false};}throw Error('bad action');}};
    const item=await mountLetsFGPlugin(parent,{client,signal,origin,language:'ru',navigate:v=>nav=v});
    assert.equal(parent.children.length,1);assert.deepEqual(calls,['status']);assert.equal(item.toggle.textContent,'Подключить');
    await item.toggle.onclick();assert.equal(nav,url);assert.deepEqual(calls,['status','status','authorize']);
    connected=true;
    await item.toggle.onclick();assert.equal(item.toggle.textContent,'Отключить');assert.equal(calls.at(-1),'status');
    await item.toggle.onclick();assert.equal(item.toggle.textContent,'Подключить');assert.equal(calls.at(-1),'disconnect');
  }finally{globalThis.document=old;}
});

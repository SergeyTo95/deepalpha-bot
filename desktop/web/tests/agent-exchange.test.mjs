import test from 'node:test';
import assert from 'node:assert/strict';
import {cleanShared,readShareHash,shareDraft,mountAgentExchange,cardDraft} from '../agent-exchange.mjs';

test('ordinary Android text share and URL-field share strip trackers and never load a link',()=>{
 const a=cleanShared({text:'Пример тарифа https://example.org/a?tracking=secret#private'});
 assert.deepEqual(a,{title:'',excerpt:'Пример тарифа',url:'https://example.org/a',image:null});
 assert.equal(cleanShared({url:'https://name:password@example.org',text:'https://name:password@example.org'}),null);
 assert.equal(cleanShared({url:'javascript:alert(1)'}),null);
 assert.equal(cleanShared({url:'https://example.org/a',image:new Blob(['x'],{type:'image/gif'})}).image,null);
 assert.ok(shareDraft(a,'Что дешевле?').includes('Что дешевле?'));
 assert.ok(!shareDraft(a).includes('secret'));
});
test('the only share argument in address bar is an opaque token and it is stripped',()=>{
 const value='acbf814b-a367-4f98-b0bd-e3eb527ccd91';
 const writes=[];
 assert.equal(readShareHash({hash:'#velia-share='+value,pathname:'/',search:'?x=1'},{state:{a:1},replaceState:(...x)=>writes.push(x)}),value);
 assert.equal(writes[0][2],'/?x=1');
 assert.equal(readShareHash({hash:'#join=x'},{}),null);
 assert.match(cardDraft({goal:'Test',excluded:'Variant A'}),/Какие варианты отмели: Variant A/);
});
function fixture(t,services={}){
 class El{
   constructor(tag){this.tag=tag;this.children=[];this.value='';this.listeners={};}
   setAttribute(){} focus(){} append(...x){this.children.push(...x);}
   replaceChildren(...x){this.children=x;}
   addEventListener(k,f){this.listeners[k]=f;}
   showModal(){this.open=true;}
   close(){this.open=false;this.listeners.close?.();}
 }
 const body=new El('body');for(const [key,value] of Object.entries({document:{body,createElement:t=>new El(t)},window:{addEventListener(){}}})){
  const descriptor=Object.getOwnPropertyDescriptor(globalThis,key);
  Object.defineProperty(globalThis,key,{configurable:true,value});
  t.after(()=>{if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];});
 }
 const result={staged:[],requests:[],pages:[],voices:[],owner:'signed-in'};
 let card=null;
 const ui=mountAgentExchange({owner:()=>result.owner,
  stageChat:x=>{result.staged.push(x);return true;},
  openVoice:x=>result.voices.push(x),openPage:x=>result.pages.push(x),toast(){},
  readWrite:services.readWrite||((data,signal)=>{result.requests.push({data,signal});
   if(data.action==='save')card={...data.card,saved_at:123};
   if(data.action==='clear')card=null;
   return Promise.resolve({card});
  })});
 const [dialog]=body.children;
 const children=()=>dialog.children;
 const btn=label=>children().at(-1).children.find(b=>b.textContent===label);
 return {ui,result,btn,dialog,preview:children()[2],form:children()[3]};
}
test('share target opens review first; screenshot remains local until a page mode is selected',t=>{
 const {ui,result,btn}=fixture(t);
 const shared=cleanShared({image:new Blob(['x'],{type:'image/png'})});
 ui.openShare(shared);
 assert.equal(result.requests.length,0);
 assert.equal(result.pages.length,0);
 assert.equal(result.voices.length,0);
 assert.equal(btn('В чат'),undefined);
 btn('Сравнить страницы').onclick();
 assert.equal(result.pages[0].mode,'compare');assert.equal(result.pages[0].shared.image,shared.image);
 assert.deepEqual(result.staged,[]);
});
test('explicit save and reopen on the same account, continue only stages a draft',async t=>{
 const {ui,btn,result,preview}=fixture(t);
 ui.openResume({goal:'Какая доставка?',found:'Тариф B включает доставку',next:'Проверить два дня',excluded:'Тариф A'});
 assert.equal(result.requests.length,0);
 await btn('Сохранить для другого устройства').onclick();
 assert.equal(result.requests[0].data.account,'signed-in');
 assert.equal(result.requests[0].data.card.excluded,'Тариф A');
 ui.close();
 ui.openResume();await Promise.resolve();
 assert.match(preview.textContent,/Тариф B включает доставку/);
 btn('Продолжить в чате').onclick();
 assert.match(result.staged[0],/Проверить два дня/);
 assert.equal(result.requests.length,2);
});
test('account change and dismiss drop pending private results',async t=>{
 let pending, signal;
 const {ui,result,preview}=fixture(t,{readWrite:(_data,s)=>{signal=s;return new Promise(r=>{pending=r;});}});
 ui.openResume();result.owner='other';ui.close();
 assert.equal(signal.aborted,true);
 pending({card:{goal:'Private draft'}});await Promise.resolve();
 assert.equal(preview.textContent,'');
});

test('share review opens checkout without sending screenshot or calling a model',t=>{
 const {ui,result,btn}=fixture(t);
 const shared=cleanShared({image:new Blob(['synthetic receipt'],{type:'image/png'})});
 ui.openShare(shared);assert.equal(result.pages.length,0);
 btn('Перед оплатой').onclick();
 assert.equal(result.pages[0].mode,'checkout');
 assert.equal(result.pages[0].shared.image,shared.image);
 assert.deepEqual(result.requests,[]);assert.deepEqual(result.staged,[]);
});

test('a fragment shared from a messaging app only opens local WhatsApp draft review',t=>{
 const {ui,result,btn}=fixture(t);
 const shared=cleanShared({text:'Как насчёт встречи вечером?'});
 ui.openShare(shared);
 btn('Ответ для WhatsApp').onclick();
 assert.equal(result.pages[0].mode,'wa_reply');assert.equal(result.pages[0].shared.excerpt,'Как насчёт встречи вечером?');
 assert.deepEqual(result.requests,[]);assert.deepEqual(result.staged,[]);
});

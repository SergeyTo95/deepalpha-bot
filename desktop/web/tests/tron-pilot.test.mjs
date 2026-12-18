import test from 'node:test';
import assert from 'node:assert/strict';
import {mountTronCheckout} from '../tron-checkout.mjs';

class Element {
  constructor(tag) { this.tagName=tag; this.childNodes=[]; this.style={}; this.isConnected=true; }
  append(...items) { this.childNodes.push(...items); }
  replaceChildren(...items) { this.childNodes=items; }
  setAttribute() {}
  addEventListener(name,fn) { this[name]=fn; }
  remove() {this.isConnected=false;}
}
const all=(e)=>[e,...e.childNodes.flatMap(all)];
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const ref='vpay_'+'a'.repeat(32);
const product={code:'credits_800',kind:'credits',name:'800 токенов',credits:800,
  discount_percent:20,usdt_price:'10.39',store_price_usd:'12.99'};
const address='T'+'a'.repeat(33);
const intent={public_reference:ref,product_code:product.code,network:'tron',asset:'USDT',
  asset_decimals:6,amount_atomic:10390137,status:'awaiting_payment',deposit_address:address,
  expires_at:new Date(Date.now()+60000).toISOString()};
async function check(ready){
  globalThis.document={createElement:tag=>new Element(tag)};
  globalThis.crypto??=(await import('node:crypto')).webcrypto;
  const root=new Element('div'),calls=[];
  const unmount=mountTronCheckout(root,{account:'account-1',request:async(path, options)=>{
    calls.push([path,options]);
    if(path==='economy/usdt/catalog')return {ok:true,checkout_enabled:ready,
      products:[product,{...product,code:'plus'}],
      networks:[{network:'tron',asset:'USDT',asset_decimals:6,configured:true,checkout_ready:ready}]};
    if(path==='economy/usdt/history')return {ok:true,items:[]};
    if(path==='economy/usdt/intents')return {ok:true,intent};
    throw Error(path);
  }});
  try{
    await tick();
    const nodes=()=>all(root);
    const contents=()=>nodes().map(n=>n.textContent||'').join(' ');
    assert.match(contents(),/800 токенов · скидка 20%/);
    assert.match(contents(),/10,39 USDT/);
    assert.doesNotMatch(contents(),new RegExp(address));
    assert.equal(calls.length,2);
    const buttons=nodes().filter(n=>n.tagName==='button');
    assert.equal(buttons.length,ready?1:0);
    if(ready){
      await buttons[0].click(); await tick();
      const post=calls.find(([,o])=>o?.method==='POST');
      assert.equal(post[0],'economy/usdt/intents');
      assert.equal(post[1].data.account,'account-1');
      assert.equal(post[1].data.product_code,'credits_800');
      assert.match(contents(),/10\.390137 USDT/);
      assert.match(contents(),new RegExp(address));
    }
  }finally{unmount();}
}
test('closed pilot shows one offer and does not create invoices or reveal the address',()=>check(false));
test('ready pilot creates one account-bound invoice only on click and shows exact amount',()=>check(true));

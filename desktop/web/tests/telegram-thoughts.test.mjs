import test from 'node:test';
import assert from 'node:assert/strict';
import {telegramThoughtDraft,pairingLink,setupTelegramThoughts} from '../telegram-thoughts.mjs';

const code='01234567',token='a'.repeat(54),link='https://t.me/VeliaNotebookBot?start=note_'+token;
test('Telegram pairing and review accept only exact safe links',()=>{
 const draft='a'.repeat(24);
 assert.equal(telegramThoughtDraft('#telegram-thoughts='+draft),draft);
 for(const value of ['#telegram-thoughts=short','#telegram-thoughts='+draft+'&extra','#velia-share='+draft,'https://t.me/#telegram-thoughts='+draft])assert.equal(telegramThoughtDraft(value),'');
 assert.equal(pairingLink(link),link);
 for(const value of [link.replace('t.me','t.me.evil.example'),link.replace('https:','http:'),link.replace('t.me','secret@t.me'),link+'&more=1',link+'#x'])assert.equal(pairingLink(value),'');
});
test('Telegram setup never confirms on code alone or after changing account',async t=>{
 class Element{
   constructor(tag){this.tag=tag;this.value='';this.children=[];this.events={};this.textContent='';}
   append(...v){this.children.push(...v);}
   prepend(...v){this.children.unshift(...v);}
   removeAttribute(n){delete this[n];}
   setAttribute(k,v){this[k]=v;}
   addEventListener(k,v){this.events[k]=v;}
   showModal(){this.open=true;}
   close(){this.open=false;this.events.close?.();}
 }
 const body=new Element('body');
 for(const [k,v] of Object.entries({document:{body,createElement:tag=>new Element(tag)},window:{addEventListener(){}}})){
  const old=Object.getOwnPropertyDescriptor(globalThis,k);
  Object.defineProperty(globalThis,k,{configurable:true,value:v});
  t.after(()=>{if(old)Object.defineProperty(globalThis,k,old);else delete globalThis[k];});
 }
 let account='owner', calls=[];
 const ui=setupTelegramThoughts({owner:()=>account,request:async d=>{calls.push(d);return d.action==='start'?{url:link,connected:false}:{ok:true};}});
 ui.open();
 await Promise.resolve();
 const dlg=body.children[0], find=value=>dlg.children.find(n=>n.textContent===value);
 const [box,tick]=dlg.children.flatMap(n=>n.children).filter(n=>n.tag==='input');
 const submit=find('Подключить'),disconnect=find('Отключить');
 box.value=code;box.oninput();
 await submit.onclick();
 assert.deepEqual(calls.map(r=>r.action),['start']);
 tick.checked=true;tick.onchange();
 account='other';await submit.onclick();
 assert.deepEqual(calls.map(r=>r.action),['start']);
 account='owner';await submit.onclick();
 assert.equal(calls.at(-1).code,code);
 assert.equal(disconnect.hidden,false);
 await disconnect.onclick();
 assert.equal(calls.at(-1).action,'disconnect');
 ui.close();assert.equal(dlg.open,false);
});

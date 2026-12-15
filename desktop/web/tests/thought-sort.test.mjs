import test from 'node:test';
import assert from 'node:assert/strict';
import {thoughtPrompt,parseThoughts,verifiedWhen,timeFields,thoughtNote,reviewedReminder,setupThoughtSort} from '../thought-sort.mjs';

const transcript='Саше написать по видео. В пятницу проверить вход. Напомни завтра в 10:30 про оплату. А идею с тарифами пока отложить.';
const cards={items:[
 {kind:'task',text:'Написать Саше по видео',when:''},
 {kind:'task',text:'Проверить вход в пятницу',when:''},
 {kind:'reminder',text:'Проверить оплату',when:'завтра в 10:30'},
 {kind:'idea',text:'Отложить идею с тарифами',when:''},
]};
const fixed=Date.parse('2026-12-15T15:00:00Z');
test('thoughts are bounded, quoted as data, and structurally checked',()=>{
 assert.ok(thoughtPrompt(transcript).endsWith(JSON.stringify(transcript)));
 assert.throws(()=>thoughtPrompt('CVV: 221'),/реквизиты/);
 assert.throws(()=>thoughtPrompt('x'.repeat(4501)));
 assert.deepEqual(parseThoughts(JSON.stringify(cards),transcript),cards.items);
 assert.deepEqual(parseThoughts(JSON.stringify({items:[...cards.items,cards.items[0]]}),transcript),cards.items);
 assert.equal(parseThoughts(JSON.stringify({items:[{kind:'task',text:'test',when:'',tool:'send'}]}),transcript),null);
 assert.equal(parseThoughts(JSON.stringify({items:[{kind:'task',text:'test',when:'',approval:true}]}),transcript),null);
 assert.deepEqual(parseThoughts('{"items":[]}',transcript),[]);
});
test('time only prefills on literal source match; partial time remains pending',()=>{
 assert.equal(verifiedWhen('завтра в 10',transcript),'');
 assert.equal(verifiedWhen('завтра в 10:30',transcript),'завтра в 10:30');
 assert.equal(verifiedWhen('завтра в 12:30',transcript),'');
 const context={now:fixed,timezone:'Europe/Istanbul'};
 assert.deepEqual(timeFields('завтра в 10:30',context),{date:'2026-12-16',time:'10:30'});
 assert.deepEqual(timeFields('в пятницу',context),{date:'2026-12-18',time:''});
 assert.deepEqual(timeFields('в 19:00',context),{date:'',time:'19:00'});
 assert.deepEqual(timeFields('потом',context),{date:'',time:''});
 assert.deepEqual(timeFields('через 50 минут',context),{date:'2026-12-15',time:'18:50'});
});
test('checked checklist and ideas combine without converting reminders into notes',()=>{
 const note=thoughtNote(cards.items.map((r,i)=>({...r,checked:i!==1})),'stable');
 assert.deepEqual(note.items,[{text:'Написать Саше по видео',done:false}]);
 assert.match(note.content,/Отложить идею/);
 assert.ok(!note.content.includes('оплату'));
 assert.equal(thoughtNote([{...cards.items[2],checked:true}],'stable'),null);
});
test('reviewed reminder carries explicit timezone, valid future date, and no action linkage',()=>{
 const r=reviewedReminder('Проверить вход','2026-12-16','10:30','Europe/Istanbul',fixed);
 assert.equal(r.resource,null);assert.equal(r.schedule.kind,'once');assert.equal(r.timezone,'Europe/Istanbul');
 assert.throws(()=>reviewedReminder('вход','2026-02-30','15:30','UTC',fixed));
 assert.throws(()=>reviewedReminder('вход','2026-12-15','18:00','Europe/Istanbul',fixed),/будущем/);
 assert.throws(()=>reviewedReminder('вход','2026-12-15','','Europe/Istanbul',fixed));
});
function mock(t){
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.value='';this.events={};}
  setAttribute(){}
  append(...children){for(const child of children)child.parentElement=this;this.children.push(...children);}
  replaceChildren(...children){this.children=[];this.append(...children);}
  addEventListener(e,fn){this.events[e]=fn;}
  showModal(){this.open=true;}
  close(){this.open=false;this.events.close?.();}
 }
 const body=new Element('body'),window={addEventListener(){}};
 for(const [k,v] of Object.entries({document:{body,hidden:false,createElement:tag=>new Element(tag)},window})){
  const prev=Object.getOwnPropertyDescriptor(globalThis,k);
  Object.defineProperty(globalThis,k,{configurable:true,value:v});
  t.after(()=>{if(prev)Object.defineProperty(globalThis,k,prev);else delete globalThis[k];});
 }
 const find=(name,root=body)=>root.textContent===name?root:root.children.map(c=>find(name,c)).find(Boolean);
 return {find};
}
test('Agent flow: second spoken fragment, reviewed inputs, and separate writes only on tap',async t=>{
 const {find}=mock(t);
 const calls=[];let callback=null;
 const ui=setupThoughtSort({owner:()=>'account-a',timezone:()=>'Europe/Istanbul',
  analyze:async prompt=>{calls.push(['parse',prompt]);return JSON.stringify(cards);},
  note:async draft=>{calls.push(['note',draft]);return draft.id;},
  remind:async (draft,id)=>{calls.push(['remind',draft,id]);if(calls.filter(x=>x[0]==='remind').length===1)throw Error('network');return {item_id:id};},
  dictate:done=>{callback=done;},
 });
 ui.open('Саше написать по видео.');
 const source=find('Твои мысли').children[0];
 find('Добавить голосом').onclick();
 assert.equal(calls.length,0);
 callback(transcript.split('по видео. ')[1]);assert.match(source.value,/тарифами/);
 await find('Разобрать текст').onclick();assert.equal(calls.length,1);
 const date=find('Дата · Europe/Istanbul',find('Из текста: «завтра в 10:30». Проверь дату и время.').parentElement).children[0];
 date.value='2099-12-16';date.oninput();
 const send=find('Из текста: «завтра в 10:30». Проверь дату и время.').parentElement.children.find(x=>x.textContent==='Сохранить в Пульс');
 await send.onclick();assert.equal(calls.length,2);assert.equal(calls[1][0],'remind');
 await send.onclick();assert.equal(calls[1][2],calls[2][2]);assert.deepEqual(calls[1][1],calls[2][1]);
 await find('Сохранить выбранные дела и идеи').onclick();assert.equal(calls.length,4);
 assert.equal(calls[3][1].items.length,2);assert.match(calls[3][1].content,/тарифами/);
 await send.onclick();assert.equal(calls.length,4);
 ui.close();assert.equal(source.value,'');
});
test('switching accounts or closing prevents late results and cannot schedule anything',async t=>{
 const {find}=mock(t);let resolve,account='one';
 const ui=setupThoughtSort({owner:()=>account,timezone:()=>'UTC',
  analyze:()=>new Promise(r=>resolve=r),note:()=>assert.fail(),remind:()=>assert.fail(),dictate:()=>assert.fail()});
 ui.open(transcript);
 const pending=find('Разобрать текст').onclick();ui.close();account='two';ui.open('Новый черновик');
 resolve(JSON.stringify(cards));await pending;
 assert.equal(find('Сохранить в Пульс'),undefined);
 assert.equal(find('Твои мысли').children[0].value,'Новый черновик');
});

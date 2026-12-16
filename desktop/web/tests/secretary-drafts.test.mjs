import {test} from 'node:test';
import assert from 'node:assert/strict';
import {wantsSecretaryDraft,parseSecretaryDraft} from '../secretary-drafts.mjs';
const source='Саша проверит Google, а мне завтра доделать отчёт';
const task1={title:'Проверить Google',assignee:'Саша',due:null,quote:'Саша проверит Google'};
const task2={title:'Доделать отчёт',assignee:'мне',due:'завтра',quote:'мне завтра доделать отчёт'};
const pass=(tasks,original=source)=>parseSecretaryDraft(JSON.stringify({tasks}),original);
test('only explicit intents and no conflict with reminders or project-specific dispatch',()=>{
 for(const t of ['Секретарь, '+source,'Велия, разложи по задачам: '+source,'Secretary: Alex will check tomorrow','Break this into tasks: notes'])assert.equal(wantsSecretaryDraft(t),true,t);
 for(const t of ['напомни завтра','секретарь, напомни завтра','секретарь по проекту Atlas','секретарь, по проекту Atlas',
  'секретарь, открой журнал','Secretary, for project Alpha','Secretary, remind me tomorrow','Саша проверит Google'])assert.equal(wantsSecretaryDraft(t),false,t);
});
test('keeps grounded owner pronoun and raw relative deadline without date inference',()=>{
 assert.deepEqual(pass([task1,task2]),{tasks:[task1,task2]});
});
test('nulls copied object, ungrounded identity and invented/other-task due',()=>{
 const result=pass([{...task1,assignee:'Google',due:'завтра'},{...task2,assignee:'Сергей',due:'2026-12-16'}]);
 assert.deepEqual(result,{tasks:[{...task1,assignee:null},{...task2,assignee:null,due:null}]});
 const example={title:'Send it',assignee:'Alex',due:'Monday',quote:'Alex will send it by Monday'};
 assert.deepEqual(pass([example],example.quote),{tasks:[example]});
});
test('rejects entire extraction for unsupported quotes, duplicate tasks or schema',()=>{
 assert.equal(pass([task1,{...task2,quote:'я завтра доделаю отчёт'}]),null);
 assert.equal(pass([task1,task1]),null);
 assert.equal(pass([{...task1,due:32}]),null);
 assert.equal(pass([{...task1,markDone:true}]),null);
 assert.equal(parseSecretaryDraft('not JSON',source),null);
 assert.equal(pass(Array(7).fill(task1)),null);
 assert.deepEqual(pass([]),{tasks:[]});
});

test('speech transcriptions without punctuation still reach the Secretary',()=>{
 assert.equal(wantsSecretaryDraft('Секретарь Саша проверит Google а мне завтра доделать отчёт'),true);
 assert.equal(wantsSecretaryDraft('Велия секретарь Саша проверит Google'),true);
 assert.equal(wantsSecretaryDraft('Секретарь по проекту тест'),false);
});

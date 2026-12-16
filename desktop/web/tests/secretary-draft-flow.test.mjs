import test from 'node:test';
import assert from 'node:assert/strict';
import {draftSecretaryTasks,secretaryDueLabel,secretaryNoteEntry} from '../secretary-draft-flow.mjs';

const text='Секретарь, Саша проверит Google, а мне завтра доделать отчёт.';
const valid={tasks:[{title:'Проверить Google',assignee:'Саша',due:null,quote:'Саша проверит Google'},
 {title:'Доделать отчёт',assignee:'мне',due:'завтра',quote:'а мне завтра доделать отчёт'}]};
const opts={text,model:'velia-flash'};
function sse(value){return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(value)}}]})+
 '\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',{headers:{'content-type':'text/event-stream'}});}

test('one private inference produces drafts; preparation never contacts the notebook',async()=>{
 const calls=[];
 const tasks=await draftSecretaryTasks({...opts,request:async(path,data)=>{calls.push([path,data]);return sse(valid);}});
 assert.equal(calls.length,1);assert.equal(calls[0][0],'missions/plan');assert.equal(calls[0][1].web_search,false);
 assert.deepEqual(tasks,valid.tasks);
});
test('a wrong quote cannot produce a selectable draft',async()=>{
 const invalid=structuredClone(valid);invalid.tasks[0].quote='Петя проверит Google завтра';
 await assert.rejects(draftSecretaryTasks({...opts,request:async()=>sse(invalid)}),/Ничего не сохранено/);
});
test('confirmed checklist has stable id, selected tasks only, and a fixed local deadline',()=>{
 const draft={id:'19343835-bad2-4d0f-a503-7d2586028699',localDay:'2026-12-16',tasks:valid.tasks};
 const note=secretaryNoteEntry(draft,[1,1]);
 assert.equal(note.id,'secretary:'+draft.id);assert.equal(note.kind,'list');
 assert.deepEqual(note.items,[{text:'Доделать отчёт · Ответственный: мне · Срок: завтра (2026-12-17)',done:false}]);
 assert.throws(()=>secretaryNoteEntry(draft,[]),/Выбери/);
 assert.throws(()=>secretaryNoteEntry(draft,[5]),/устарел/);
 assert.equal(secretaryDueLabel('к вечеру пятницы',draft.localDay),'к вечеру пятницы');
});

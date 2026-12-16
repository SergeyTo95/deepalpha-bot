import {test} from 'node:test';
import assert from 'node:assert/strict';
import {coordinatorIntent,selectProject,coordinatorRead,overviewText} from '../project-coordinator.mjs';
const a='12345678-1111-1111-1111-000000000001',b='12345678-1111-1111-1111-000000000002';
test('explicit Coordinator opt-in supports punctuation and speech',()=>{
  for(const phrase of ['Координатор, где мы остановились по проекту «VELIA»?', 'Велия координатор проект Velia', 'Координатор: статус проекта Velia','Coordinator project status project Velia']){
    assert.equal(coordinatorIntent(phrase)?.title.toLowerCase(),'velia',phrase);
  }
  assert.deepEqual(coordinatorIntent('Координатор, что дальше?'),{title:''});
  for(const phrase of ['Где остановились по проекту Velia?', 'Координатор, создай проект Велия', 'Координатор, отправь сводку', 'Координатором проект Велия', 'Координатор проект AAA\nчто-то']){
    assert.equal(coordinatorIntent(phrase),null,phrase);
  }
});
test('exact matching only; ambiguous and partial lists require selection',()=>{
  const first={id:a,title:'Velia'},second={id:b,title:'Velia Studio'};
  assert.deepEqual(selectProject([first,second],'VELIA'),{id:a});
  assert.deepEqual(selectProject([first,second],'Studio'),{projects:[first,second],more:false,missed:true});
  assert.deepEqual(selectProject([first,{id:b,title:'velia'}],'VELIA').projects.length,2);
  assert.ok(selectProject([first],'VELIA',true).more);
  assert.deepEqual(selectProject([first],'').id,a);
});
test('never display a different account response',async()=>{
  const ok={ok:true,account:'this',projects:[]};
  assert.equal(await coordinatorRead('/projects',{account:'this',request:async path=>{assert.equal(path,'/coordinator/projects');return ok;}}),ok);
  await assert.rejects(coordinatorRead('/projects',{account:'other',request:async()=>ok}),/аккаунта/);
});
test('copy text uses recorded counts and no claimed completed work',()=>{
  assert.match(overviewText({project:{title:'Test'},open_count:0,done_count:0,open:[],done:[]}),/Недавно завершено: 0/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {companyVisualData} from '../company-visual-data.mjs';
const project={id:'p',kind:'project',status:'doing',title:'Цветочный магазин',detail:'НЕ ВЫВОДИТЬ'};
const task=(id,opts={})=>({id,kind:'task',title:'Задача '+id,status:'todo',project_id:'p',...opts});
const opts={companyName:'Компания',zone:'Europe/Istanbul',now:Date.parse('2026-12-18T22:00:00Z')};
test('project graph uses only explicit membership, never guesses task dependencies',()=>{
 const data=companyVisualData({...opts,records:[project,task('a'),task('b',{project_id:'missing'}),task('c'),task('c')]});
 assert.deepEqual(data.graph.nodes.map(x=>x.id),['p','a','b','c']);
 assert.deepEqual(data.graph.edges.map(x=>[x.source,x.target]),[['p','a'],['p','c']]);
 assert.doesNotMatch(JSON.stringify(data),/НЕ ВЫВОДИТЬ/);
 const filtered=companyVisualData({...opts,project:'p',records:[project,task('a'),task('b',{project_id:'missing'})]});
 assert.deepEqual(filtered.graph.nodes.map(x=>x.id),['p','a']);
});
test('week boundaries use company timezone and undated completions are not invented',()=>{
 const x=companyVisualData({...opts,records:[project,task('one',{status:'done',completed_at:'2026-12-18T21:30:00Z'}),
  task('old',{status:'done',completed_at:'2026-12-12T20:59:59Z'}),task('legacy',{status:'done'}),
  task('late',{due_at:'2026-12-18T21:00:00Z'}),task('noDate')]});
 assert.equal(x.report.items[0].value,1);
 assert.equal(x.report.items[2].value,1);
 assert.deepEqual(x.charts[0].series[0].data,[0,0,0,0,0,0,1]);
});
test('payments are role-gated, scoped to known records and not mixed across currencies',()=>{
 const records=[project,task('a'),task('b')];
 const payments={p:{currency:'USD',expected_minor:321,received_minor:231},
  a:{currency:'JPY',expected_minor:250,received_minor:100},b:{currency:'USD',expected_minor:110,received_minor:0},
  another:{currency:'USD',expected_minor:999,received_minor:100}};
 assert.equal(companyVisualData({...opts,records,payments}).charts.length,1);
 const x=companyVisualData({...opts,records,payments,canSeePayments:true});
 assert.deepEqual(x.charts.find(c=>c.id==='amount-USD').series[0].data,[4.31,2.31]);
 assert.deepEqual(x.charts.find(c=>c.id==='amount-JPY').series[0].data,[250,100]);
});
test('chart totals remain complete if the visual graph caps individual records',()=>{
 const records=[project,...Array.from({length:60},(_,i)=>task('t'+i))];
 const x=companyVisualData({...opts,records});
 assert.equal(x.graph.nodes.length,48);
 assert.equal(x.graph.total,61);
 assert.equal(x.report.items[1].value,60);
});

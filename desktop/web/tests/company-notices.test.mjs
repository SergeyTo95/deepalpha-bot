import test from 'node:test';
import assert from 'node:assert/strict';
import {companyNoticeEntries} from '../company.mjs';

const now=Date.parse('2026-12-18T19:00:00Z');
const recent='2026-12-18T18:00:00Z';
const task=(id,extra={})=>({id,kind:'task',status:'todo',title:id,assignee:'worker',...extra});

test('personal assignment is fresh, stable on edits, and new on reassignment',()=>{
 const assigned=task('one',{assignment_notice:{at:recent,revision:3},revision:3});
 const rows=[assigned,task('old',{assignment_notice:{at:'2026-12-01T10:00:00Z',revision:1}}),
  task('foreign',{assignee:'other',assignment_notice:{at:recent,revision:3}}),
  task('done',{status:'done',assignment_notice:{at:recent,revision:1}}),task('legacy')];
 const [notice,...others]=companyNoticeEntries(rows,'worker','member',now);
 assert.equal(notice.rowId,'one');assert.equal(notice.section,'tasks');assert.deepEqual(others,[]);
 assert.equal(companyNoticeEntries([{...assigned,revision:4}],'worker','member',now)[0].id,notice.id);
 assert.notEqual(companyNoticeEntries([{...assigned,assignment_notice:{at:recent,revision:5}}],'worker','member',now)[0].id,notice.id);
 assert.deepEqual(companyNoticeEntries(rows,'worker','viewer',now),[]);
});

test('manager sees open requests and assignee sees the reply without its contents in metadata',()=>{
 const pending=task('first',{help:{at:recent,note:'private request'}});
 const answered=task('second',{help:{at:recent,note:'hidden'},work_reply:{at:recent,note:'private reply'}});
 const rows=[pending,answered,task('future',{work_review:{state:'pending',at:'2026-12-19T00:00:00Z'}})];
 const queue=companyNoticeEntries(rows,'boss','owner',now);
 assert.deepEqual(queue.map(e=>[e.rowId,e.section]),[['first','today']]);
 const replies=companyNoticeEntries(rows,'worker','member',now);
 assert.deepEqual(replies.map(e=>[e.rowId,e.section]),[['second','tasks']]);
 assert.ok(!JSON.stringify([queue,replies]).includes('private'));
});

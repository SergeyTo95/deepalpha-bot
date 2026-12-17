import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {companyClient,companyBrief,companyError,validateCompanyDraft,companyBoard} from '../company.mjs';

test('Company endpoint sends CSRF and immutable account on all writes, aborts stale response',async()=>{
 const account='0'.repeat(24);let active=account;
 const calls=[];
 const fake=async(path,opts)=>{
  calls.push({path,opts});return {ok:true,json:async()=>({ok:true,account})};
 };
 const request=companyClient(account,()=>active,fake);
 await request('companies');
 await request('companies/c/members/m',{method:'DELETE',data:{account:'spoof'}});
 assert.equal(calls[0].path,'/web-api/v1/company/companies');
 assert.equal(calls[0].opts.body,undefined);
 assert.equal(calls[1].opts.headers['X-Velia-Request'],'1');
 assert.equal(JSON.parse(calls[1].opts.body).account,account);
 const stale=companyClient(account,()=>active,async()=>{active='1'.repeat(24);return fake();});
 await assert.rejects(stale('companies'),/Аккаунт сменился/u);
 const abort=new AbortController();abort.abort();
 await assert.rejects(request('companies',{signal:abort.signal}),{name:'AbortError'});
});

test('Company local booking converts UTC and rejects DST gap and ambiguous repeat',()=>{
 const module=new URL('../company.mjs',import.meta.url).href;
 const r=spawnSync(process.execPath,['--input-type=module','-e',`
 import {companyDateFromLocal as f} from ${JSON.stringify(module)};
 const out=['2030-01-02T00:30','2030-07-02T00:30','2026-03-08T02:30','2026-11-01T01:30','2030-02-30T03:00',''].map(v=>{try{return f(v);}catch{return 'invalid';}});
 console.log(JSON.stringify(out));`],{env:{...process.env,TZ:'America/New_York'},encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);
 assert.deepEqual(JSON.parse(r.stdout),['2030-01-02T05:30:00.000Z','2030-07-02T04:30:00.000Z','invalid','invalid','invalid',null]);
});

test('Company brief lists only open records and respects company timezone',()=>{
 const date=new Date('2030-02-02T22:00:00Z'),data=[
   {id:1,kind:'project',status:'doing',assignee:'ana',due_at:'2030-02-02T21:02:00Z'},
   {id:2,kind:'booking',status:'todo',assignee:'ana',due_at:'2030-02-02T20:30:00Z'},
   {id:3,kind:'task',status:'done',due_at:'2030-02-03T07:00:00Z'},
   {id:4,kind:'task',status:'todo',assignee:null,due_at:null}];
 const r=companyBrief(data,'Europe/Istanbul',date);
 assert.deepEqual(r.today.map(x=>x.id),[1]);
 assert.deepEqual(r.decisions.map(x=>x.id),[1,2,4]);
 assert.deepEqual(r.active.map(x=>x.id),[1]);
 assert.match(companyError(409,'company_booking_conflict'),/уже есть бронь/u);
});

test('draft requires a literal title and cannot carry booking mutations, invented text or extra fields',()=>{
 const input='Клиент хочет химчистку в пятницу после обеда';
 assert.deepEqual(validateCompanyDraft('{"kind":"booking","title":"хочет химчистку"}',input),
  {kind:'booking',title:'хочет химчистку',detail:input});
 assert.deepEqual(validateCompanyDraft('{"question":"Это новая запись?"}',input),{question:'Это новая запись?'});
 for(const invalid of ['{"kind":"booking","title":"записан в 14:00"}','{"kind":"booking","title":"химчистку","assignee":"other"}',
  '{"kind":"prototype","title":"химчистку"}','{"question":"Что?","kind":"booking"}','null','{}','[]'])
  assert.throws(()=>validateCompanyDraft(invalid,input),/черновик/u);
});


test('board filters by project, client name and stage without making up unknown states',()=>{
 const records=[
  {id:'p',title:'Осень',kind:'project',status:'doing'},
  {id:'a',title:'Розы',kind:'task',status:'todo',project_id:'p',client_id:'c',due_at:'2026-12-18T10:00:00Z'},
  {id:'b',title:'Тюльпаны',kind:'task',status:'todo',project_id:'p',client_id:'c',due_at:'2026-12-17T12:00:00Z'},
  {id:'d',title:'Розы',kind:'deal',status:'done',client_id:'c'},
  {id:'x',title:'Иное',kind:'task',status:'not_real'}
 ];
 assert.deepEqual(companyBoard(records,[{id:'c',name:'Анна'}],{query:' АННА ',project:'p'}).todo.map(r=>r.id),['b','a']);
 const only=companyBoard(records,[],{kind:'deal'});
 assert.equal(only.todo.length,0);assert.deepEqual(only.done.map(r=>r.id),['d']);
 assert.equal(companyBoard(records,[]).doing[0].id,'p');
});

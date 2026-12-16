import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,webcrypto} from 'node:crypto';
import {accuracyScore,verifiedJournal,renderPublicJournal} from '../deepalpha-public.mjs';

const GENESIS='0'.repeat(64), NOW=Date.parse('2026-12-01T00:00:00Z');
const authored=(id,probability_bps)=>({kind:'forecast',id,probability_bps,created_at:'2026-10-01T00:00:00Z',
 question:'Fixture only?',criteria:'Synthetic test data only.',resolve_not_before:'2026-10-03T00:00:00Z'});
const settlement=(id,outcome)=>({kind:'settlement',id,outcome,reason:'Synthetic fixture only.',
 created_at:'2026-10-03T00:00:00Z'});
const abstain=id=>({kind:'abstention',id,created_at:'2026-10-01T00:00:00Z',question:'Fixture only?',
 criteria:'Synthetic test only.',resolve_not_before:'2026-10-03T00:00:00Z',reason:'No evidence.'});
const opts={cryptoImpl:webcrypto,now:NOW};
function manifest(payloads){
 let head=GENESIS;
 const entries=payloads.map((payload,i)=>{
  const sequence=i+1,previous_sha256=head;
  const canon=JSON.stringify({payload:Object.fromEntries(Object.entries(payload).sort()),previous_sha256,sequence});
  head=createHash('sha256').update('VELIA/DEEPALPHA/PUBLIC-JOURNAL/1\x00'+canon).digest('hex');
  return {sequence,previous_sha256,payload,receipt_sha256:head};
 });
 return {version:1,entries,head_sha256:head};
}
test('empty public ledger shows no scores or estimated counts',async()=>{
 const result=accuracyScore(await verifiedJournal(manifest([]),opts));
 assert.equal(result.brier,null);assert.equal(result.issued,0);assert.equal(result.resolved,0);
 assert.ok(result.bins.every(b=>b.n===0&&b.observed===null));
});
test('Brier consumes only verified yes/no receipts; declined and void kept separate',async()=>{
 const data=manifest([authored('one',7500),authored('two',4000),authored('three',10000),authored('four',7500),
  authored('five',10000),abstain('six'),settlement('one','yes'),settlement('two','no'),settlement('three','void'),
  settlement('five','no')]);
 const r=accuracyScore(await verifiedJournal(data,opts));
 assert.equal(r.issued,5);assert.equal(r.resolved,3);assert.equal(r.pending,1);assert.equal(r.abstentions,1);assert.equal(r.voids,1);
 assert.equal(r.brier,((.75-1)**2+.4**2+1)/3);
 assert.deepEqual(r.bins[2],{low:40,high:60,n:1,yes:0,mean:.4,observed:0});
 assert.deepEqual(r.bins[3],{low:60,high:80,n:1,yes:1,mean:.75,observed:1});
 assert.equal(r.bins[4].n,1);assert.equal(r.bins[4].observed,0);
});
test('rejects changed, future, premature, orphaned, or backdated records',async()=>{
 const d=manifest([authored('one',5000),settlement('one','yes')]);
 d.entries[0].payload.probability_bps=9999;
 await assert.rejects(verifiedJournal(d,opts),/digest/);
 for(const invalid of [
  manifest([authored('one',2000),{...settlement('one','yes'),created_at:'2026-10-02T00:00:00Z'}]),
  manifest([authored('one',2000),{...settlement('one','yes'),created_at:'2027-10-02T00:00:00Z'}]),
  manifest([settlement('orphan','yes')]),manifest([abstain('one'),settlement('one','yes')]),
  manifest([authored('one',2000),{...authored('two',1000),created_at:'2026-09-30T00:00:00Z'}]),
 ])await assert.rejects(verifiedJournal(invalid,opts));
});

test('public browser entry renders honest empty and refuses a modified receipt',async()=>{
 const priorDoc=globalThis.document,priorFetch=globalThis.fetch,priorCrypto=globalThis.crypto;
 function element(tag){return {tag,children:[],isConnected:true,textContent:'',append(...nodes){this.children.push(...nodes);},setAttribute(){}};}
 const strings=node=>[node.textContent,...node.children.flatMap(strings)].join(' ');
 try{
  globalThis.document={createElement:element};
  if(!priorCrypto)Object.defineProperty(globalThis,'crypto',{value:webcrypto,configurable:true});
  globalThis.fetch=async(url,options)=>{
   assert.equal(url,'/web/deepalpha-journal.json');assert.equal(options.credentials,'omit');return {ok:true,json:async()=>manifest([])};
  };
  const empty=element('div');
  await renderPublicJournal(empty);
  assert.match(strings(empty),/Публичных прогнозов ещё нет/);
  assert.match(strings(empty),/Данных мало/);
  assert.match(strings(empty),/нет разрешённых прогнозов/);
  const broken=manifest([authored('seed-in-test-only',5000)]);broken.entries[0].payload.question='Tampered!';
  globalThis.fetch=async()=>({ok:true,json:async()=>broken});
  const rejected=element('div');await renderPublicJournal(rejected);
  assert.match(strings(rejected),/Цифры не показаны/);
  assert.doesNotMatch(strings(rejected),/Точность и покрытие/);
 }finally{
  globalThis.document=priorDoc;globalThis.fetch=priorFetch;
  if(!priorCrypto)delete globalThis.crypto;
 }
});

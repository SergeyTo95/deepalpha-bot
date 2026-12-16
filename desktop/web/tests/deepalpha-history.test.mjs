import assert from 'node:assert/strict';
import {test} from 'node:test';
import {webcrypto} from 'node:crypto';
import {snapshotKey,readSnapshot,writeSnapshot,forgetSnapshot,comparisonDetails} from '../deepalpha-history.mjs';
const now=Date.parse('2030-05-04T08:00Z'),account='a'.repeat(24),other='b'.repeat(24),one='1'.repeat(64),two='2'.repeat(64);
const input={account,url:'https://polymarket.com/event/final/a-win',question:'  Team   A to win? ',rules:'Regulation only.',deadline:'2030-08-02T08:00'};
const result={evidence_token:one,as_of:'2030-05-04T08:00Z',forecast:{status:'estimated',yes:60,range:{low:40,high:70}},
 sources:[{revision:two,title:'private query keywords',url:'https://secret.example.org/detail'}]};
test('compares only the same contract, rules and deadline, not a similarly named market',async()=>{
 const key=await snapshotKey(input,webcrypto.subtle);
 assert.equal(await snapshotKey({...input,question:'Team A to win?',quote:90},webcrypto.subtle),key);
 for(const patch of [{url:'https://polymarket.com/event/final/a-qualify'},{rules:'Include extra time'},{deadline:'2030-08-02T09:00'}])
  assert.notEqual(await snapshotKey({...input,...patch},webcrypto.subtle),key);
});
test('private browser snapshot has no original question or links, expires and can be deleted',async()=>{
 const m=new Map(),storage={getItem:k=>m.get(k),setItem:(k,v)=>m.set(k,v)};
 const key=await snapshotKey(input,webcrypto.subtle);
 assert.ok(writeSnapshot(account,key,result,storage,now));
 const prior=readSnapshot(account,key,storage,now);
 assert.equal(prior.yes,60);assert.equal(readSnapshot(other,key,storage,now),null);
 assert.ok(![...m.values()][0].includes('secret.example.org'));assert.ok(![...m.values()][0].includes('private query'));
 assert.equal(readSnapshot(account,key,storage,now+31*86400000),null);
 assert.match(comparisonDetails(prior,{unchanged:true,evidence_token:one}).line,/60%/);
 const diff=comparisonDetails(prior,{...result,evidence_token:two,forecast:{status:'estimated',yes:50},sources:[{revision:one}]});
 assert.equal(diff.removed,1);assert.equal(diff.newSources.length,1);
 assert.ok(forgetSnapshot(account,key,storage,now));assert.equal(readSnapshot(account,key,storage,now),null);
});

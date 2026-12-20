import {test} from 'node:test';
import assert from 'node:assert/strict';
import {testEvidence,reviewEvidence,mountMergeReadiness} from '../it-merge-readiness.mjs';
const head='1'.repeat(40),base='2'.repeat(40),old='3'.repeat(40);
const pr={number:13,head_sha:head,base_sha:base,title:'Example'};
test('Only green tests with the same full SHA qualify',()=>{
 const run={status:'completed',conclusion:'success',head_sha:head};
 assert.equal(testEvidence(pr,run),'passed');
 assert.equal(testEvidence(pr,{...run,head_sha:old}),'other');
 assert.equal(testEvidence(pr,{...run,head_sha:'1'.repeat(9)}),'unknown');
 assert.equal(testEvidence(pr,{...run,status:'queued'}),'pending');
 assert.equal(testEvidence(pr,{...run,conclusion:'cancelled'}),'notPassed');
});
test('Review must match PR, head and base; coverage remains visible',()=>{
 const r={pull_number:13,head_sha:head,base_sha:base,status:'completed',report:{reviewed_files:4,findings:[{}],skipped:[{}]}};
 assert.deepEqual(reviewEvidence(pr,[r]),{state:'checked',findings:1,skipped:1});
 assert.equal(reviewEvidence(pr,[{...r,base_sha:old}]).state,'other');
 assert.equal(reviewEvidence(pr,[{...r,status:'stale'}]).state,'other');
 assert.equal(reviewEvidence(pr,[{...r,pull_number:14}]).state,'unknown');
});
test('Merge card uses only existing reads; a stale green run stays stale',async()=>{
 const element=(tag,text='')=>({tag,text,children:[],hidden:false,append(...c){this.children.push(...c);},replaceChildren(...c){this.children=c;},setAttribute(){},addEventListener(){}});
 const host=element('main'),calls=[],signal=new AbortController().signal;
 await mountMergeReadiness(host,{project:{id:'p',repository_full_name:'me/repo'},element,button:(text,click)=>({...element('button',text),click}),locale:'en',signal,reviewEnabled:false,
  request:async(path,opts)=>{
   calls.push(path);assert.deepEqual(opts,{signal});
   return path.endsWith('/pull-requests')?{pulls:[pr]}:{run:{status:'completed',conclusion:'success',head_sha:old}};
  }});
 assert.deepEqual(calls,['developer/projects/p/pull-requests','developer/projects/p/test-runs']);
 const read=n=>n.text+' '+n.children.map(read).join(' ');
 assert.match(read(host),/different commit/);assert.doesNotMatch(read(host),/Tests passed/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {mineruSupported,validRecognition} from '../mineru-ui.mjs';
test('document recognition accepts only bounded allowlisted files',()=>{
  assert.equal(mineruSupported({type:'application/pdf',size:1}),true);
  assert.equal(mineruSupported({type:'image/png',size:8*1024*1024}),true);
  for(const f of [null,{type:'text/html',size:1},{type:'application/pdf',size:0},{type:'application/pdf',size:8*1024*1024+1}])assert.equal(!!mineruSupported(f),false);
});
test('only complete explicit MinerU output is accepted',()=>{
  const r={ok:true,engine:'MinerU',tier:'basic',markdown:'# Invoice'};
  assert.equal(validRecognition(r),true);
  for(const x of [{...r,ok:false},{...r,tier:'advanced'},{...r,markdown:' '},{...r,markdown:'x'.repeat(180001)}])assert.equal(!!validRecognition(x),false);
});

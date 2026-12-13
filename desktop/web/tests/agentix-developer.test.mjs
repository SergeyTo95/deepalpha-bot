import test from 'node:test';
import assert from 'node:assert/strict';
import {releaseManifest} from '../agentix-developer.mjs';
test('manifest pins saved version and excludes arbitrary capabilities',()=>{const v={number:2,title:'A',description:'B',instruction:'C',source:null,author:null,license:null,tools:['shell']},a={entry:{id:'agentix-agent:00000000-0000-4000-8000-000000000000'},versions:[v]};assert.deepEqual(releaseManifest(a,v),{agent_id:a.entry.id,version:2,title:'A',description:'B',instruction:'C',source:null,author:null,license:null});assert.throws(()=>releaseManifest(a,{...v}));});

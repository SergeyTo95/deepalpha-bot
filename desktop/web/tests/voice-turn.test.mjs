import test from 'node:test';
import assert from 'node:assert/strict';
import {createTurnPreview} from '../voice-turn-preview.mjs';
import {createTurnEngine} from '../voice-turn-engine.mjs';
import {voiceFeatures,lastSpeechFrame,WINDOW,FRAME} from '../voice-turn-dsp.mjs';

test('silence is a finite 80 by 800 log-mel tensor',()=>{
 const features=voiceFeatures(new Float32Array(1024));
 assert.equal(features.length,64000);
 assert.ok(features.every(x=>x===-1.5));
});
test('clips are left-padded, and only the last eight seconds are used',()=>{
 const tail=Float32Array.from({length:1700},(_,i)=>.02*Math.sin(i*.2));
 const padded=new Float32Array(WINDOW);padded.set(tail,WINDOW-tail.length);
 const long=new Float32Array(WINDOW+12);long[0]=1;long.set(padded,12);
 assert.deepEqual(voiceFeatures(tail),voiceFeatures(long));
});
test('optimizing constant padding is exact at chunk and reflection boundaries',()=>{
 for(const length of [1,511,512,16000,32000,WINDOW-201,WINDOW-200,WINDOW-199]){
   const tail=Float32Array.from({length},(_,i)=>.28*Math.sin(i/25)-.11*Math.cos(i/17));
   const full=new Float32Array(WINDOW);full.set(tail,WINDOW-length);
   assert.deepEqual(voiceFeatures(tail),voiceFeatures(full),'length '+length);
 }
});
test('a single high-scoring click is not accepted as speech',()=>{
 assert.equal(lastSpeechFrame([0,.99,.1,.25]),-1);
 assert.equal(lastSpeechFrame([0,.8,.8,.8,.1,.99,.1]),3);
});
test('both inference inputs have fixed shapes and classifier runs only after confirmed speech',async()=>{
 class Tensor{constructor(type,data,dims){Object.assign(this,{type,data,dims});}}
 let frames=0, classifications=0;
 const speech={async run(feeds){
   assert.deepEqual(feeds.input.dims,[1,576]);assert.equal(feeds.sr.data[0],16000n);
   return {output:{data:[frames++<4?.9:0]},stateN:feeds.state};
 }};
 const turn={outputNames:['logits'],async run(inputs){
   classifications++;assert.deepEqual(inputs.input_features.dims,[1,80,800]);return {logits:{data:[.81]}};
 }};
 const analyze=createTurnEngine({Tensor},speech,turn);
 assert.deepEqual(await analyze(new Float32Array(FRAME*8)),{quiet_ms:128,complete_pct:81});
 assert.equal(await analyze(new Float32Array(FRAME*8)),null);
 assert.equal(classifications,1);
});
test('diagnostics only report bounded scalars and terminate on close',async()=>{
 const events=[];let transfers;
 const worker={terminate(){this.closed=true;},postMessage(...args){transfers=args;}};
 const p=createTurnPreview({makeWorker:()=>worker,decode:async()=>new Float32Array(123),report:x=>events.push(x)});
 await p.observe(new Blob(['audio']));
 assert.equal(transfers[0].buffer,transfers[1][0]);
 worker.onmessage({data:{result:{quiet_ms:200,complete_pct:80,raw:'do not forward'},inference_ms:6}});
 assert.deepEqual(events,[{event:'voice_turn_preview',quiet_ms:200,complete_pct:80,inference_ms:6}]);
 p.stop();worker.onmessage({data:{result:{quiet_ms:200,complete_pct:80},inference_ms:6}});
 assert.equal(events.length,1);assert.equal(worker.closed,true);
});
test('late decoding does not start a worker after the call closes',async()=>{
 let resolve;
 const p=createTurnPreview({makeWorker:()=>assert.fail('worker starts on a closed call'),
   decode:()=>new Promise(r=>{resolve=r;}),report:()=>assert.fail('unexpected report')});
 const pending=p.observe(new Blob());p.stop();resolve(new Float32Array(123));await pending;
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {pcm16ToFloat,createPCMPlayer} from '../speech-audio.mjs';
test('PCM little-endian decode and odd length rejection',()=>{
 assert.deepEqual([...pcm16ToFloat(new Uint8Array([0,128,0,0,0,64,255,127]))],[-1,0,.5,32767/32768]);
 assert.throws(()=>pcm16ToFloat(new Uint8Array([1])),/invalid_pcm/);
});
test('PCM player schedules consecutive chunks and drains on cancellation',async()=>{
 const scheduled=[];
 const context={currentTime:10,state:'running',destination:{},createBuffer(ch,n,rate){return {duration:n/rate,copyToChannel(){}};},createBufferSource(){return {connect(){},disconnect(){},start(t){scheduled.push(t);},stop(){}};}};
 const player=createPCMPlayer(context);
 player.push(new Uint8Array(48000));player.push(new Uint8Array(48000));
 assert.equal(scheduled.length,2);
 assert.ok(Math.abs(scheduled[1]-scheduled[0]-.5)<1e-8);
 const done=player.drain();player.cancel();await done;
 player.push(new Uint8Array(48000));assert.equal(scheduled.length,2);
});

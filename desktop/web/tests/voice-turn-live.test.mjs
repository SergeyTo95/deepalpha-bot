import test from 'node:test';
import assert from 'node:assert/strict';
import {createEndpointPolicy} from '../voice-turn-live.mjs';
import {pcmWindow} from '../voice-turn-engine.mjs';
import {FRAME,WINDOW} from '../voice-turn-dsp.mjs';
test('silence, clicks and an uncertain mid-sentence pause never submit early',()=>{
 const p=createEndpointPolicy();
 for(let i=0;i<100;i++)assert.equal(p.push(0),'wait');
 p.push(.9);p.push(.7);for(let i=0;i<60;i++)assert.equal(p.push(.01),'wait');
 p.push(.83);p.push(.84);p.push(.86);
 for(let i=1;i<12;i++)assert.equal(p.push(.02),'wait');
 assert.equal(p.push(.02),'score');p.score(.2);
 for(let i=13;i<22;i++)assert.equal(p.push(.02),'wait');
 assert.equal(p.push(.4),'wait');assert.equal(p.quietMs,0);
});
test('confirmed pauses still require stable silence and uncertain ones use a bounded timeout',()=>{
 const p=createEndpointPolicy();[1,1,1].forEach(x=>p.push(x));
 for(let i=0;i<11;i++)p.push(0);
 assert.equal(p.push(0),'score');p.score(.91);
 assert.equal(p.push(0),'wait');assert.equal(p.push(0),'wait');assert.equal(p.push(0),'end');
 assert.equal(p.quietMs,480);assert.equal(p.push(.9),'wait');assert.equal(p.quietMs,0);
 for(let i=1;i<46;i++){const d=p.push(0);assert.notEqual(d,'end');if(d==='score')p.score(.01);}
 assert.equal(p.push(0),'end');
});
test('ring keeps the last eight seconds in time order',()=>{
 const r=pcmWindow(),frames=WINDOW/FRAME;
 for(let i=0;i<frames+2;i++)r.push(new Float32Array(FRAME).fill(i));
 const x=r.read();assert.equal(x.length,WINDOW);assert.equal(x[0],2);
 assert.equal(x[FRAME],3);assert.equal(x.at(-1),frames+1);
});

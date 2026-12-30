import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const script=readFileSync(new URL('../media-editor-owner.js',import.meta.url),'utf8');
const ctx=vm.createContext({});
new vm.Script(script).runInContext(ctx);
const editor=ctx.VeliaMediaEditor;
test('montage preserves scene order and bounds total duration',()=>{
  const p=editor.plan([{duration:10,start:2,end:7,caption:'Example'},{duration:15,start:0,end:6}],{transition:'fade',videoVolume:2,musicVolume:.3,fade:3});
  assert.equal(p.total,11);
  assert.equal(p.timeline[1].offset,5);
  assert.equal(p.timeline[0].caption,'Example');
  assert.equal(p.videoVolume,1);
  assert.equal(p.musicVolume,.3);
  assert.equal(p.fade,3);
  assert.throws(()=>editor.plan([{duration:121,start:0,end:121}]),/двумя минутами/);
  assert.throws(()=>editor.plan([]));
  assert.throws(()=>editor.plan(Array.from({length:9},()=>({duration:1}))));
});
test('actual scene edge fade and framing',()=>{
  const p=editor.plan([{duration:3},{duration:3}],{transition:'fade'});
  const [a,b]=p.timeline;
  assert.equal(editor.alphaAt(a,0),1);assert.equal(editor.alphaAt(a,3),0);
  assert.equal(editor.alphaAt(b,0),0);assert.equal(editor.alphaAt(b,3),1);
  assert.equal(editor.alphaAt(b,.35),1);
  const f=editor.fit(720,1280,1280,720);
  assert.equal(f.h,720);assert.equal(f.x,(1280-f.w)/2);
});
test('export MIME is accurate, no unsupported format fallback claim',()=>{
  assert.equal(editor.mimeChoice({isTypeSupported:x=>x==='video/mp4'}),'video/mp4');
  assert.equal(editor.mimeChoice({isTypeSupported:()=>false}),'');
  assert.match(editor.outputName('video/mp4'),/mp4$/);
  assert.match(editor.outputName('video/webm;codecs=vp8'),/webm$/);
});
test('editor invokes browser local recorder and audio mix rather than inference',()=>{
  assert.match(script,/canvas.captureStream\(25\)/);
  assert.match(script,/createMediaStreamDestination\(\)/);
  assert.match(script,/new MediaRecorder\(/);
  assert.doesNotMatch(script,/fetch\(|XMLHttpRequest|https?:\/\//);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {pcmWav} from '../cinema-voice.mjs';

test('dialogue WAV is mono signed PCM16 at 16kHz',()=>{
  const data=pcmWav(new Float32Array([-1,0,1]));
  const view=new DataView(data.buffer);
  assert.equal(new TextDecoder().decode(data.slice(0,4)),'RIFF');
  assert.equal(view.getUint16(22,true),1);
  assert.equal(view.getUint32(24,true),16000);
  assert.equal(view.getUint16(34,true),16);
  assert.equal(view.getUint32(40,true),6);
  assert.equal(view.getInt16(44,true),-32768);
  assert.equal(view.getInt16(48,true),32767);
});
test('dialogue does not silently truncate a line',()=>{
  assert.throws(()=>pcmWav(new Float32Array(80001)));
  assert.throws(()=>pcmWav(new Float32Array(0)));
  assert.equal(pcmWav(new Float32Array(80000)).length,160044);
});

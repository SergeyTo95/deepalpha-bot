import {test} from 'node:test';
import assert from 'node:assert/strict';
import {wantsSpeakerSplit,labelSpeakerSegments,diarizeRecording} from '../voice-speakers.mjs';

test('speaker labels require explicit intent and a single audio record',()=>{
  assert.ok(wantsSpeakerSplit('Раздели говорящих в этой записи',[{type:'audio/wav'}]));
  assert.equal(wantsSpeakerSplit('Раздели говорящих',[]),false);
  assert.equal(wantsSpeakerSplit('Сделай протокол',[{type:'audio/wav'}]),false);
  assert.equal(wantsSpeakerSplit('Konuşmacıları ayır',[{type:'audio/wav'}]),true);
  assert.equal(wantsSpeakerSplit('Не разделяй говорящих',[{type:'audio/wav'}]),false);
});
test('labels map timestamps, overlapping speech stays unknown, and raw text stays available',()=>{
  const source={text:'Оригинальный текст.',duration_seconds:12,segments:[
    {start:1,end:2,text:'Первая реплика'},{start:3,end:4,text:'Вторая реплика'},{start:9,end:11,text:'Говорят одновременно'}]};
  const detected=[{start:0,end:2.5,speaker:4},{start:2.75,end:5,speaker:1},{start:9,end:11,speaker:4},{start:9,end:11,speaker:1}];
  const result=labelSpeakerSegments(source,detected);
  assert.match(result,/Говорящий 1: Первая реплика/u);
  assert.match(result,/Говорящий 2: Вторая реплика/u);
  assert.match(result,/Говорящий неясен: Говорят одновременно/u);
  assert.ok(result.endsWith(source.text));
  assert.equal(labelSpeakerSegments(source,[detected[0]]),null);
  assert.equal(labelSpeakerSegments({...source,duration_seconds:76},detected),null);
});
test('abort terminates the local worker; no audio or embeddings come back',async()=>{
  const controller=new AbortController();
  let stopped=0,posted=0;
  const worker={terminate(){stopped++;},postMessage(audio,transfer){assert.equal(audio.length,32000);assert.equal(transfer[0],audio.buffer);posted++;}};
  const file={size:1,arrayBuffer:async()=>new ArrayBuffer(1)};
  const ctx={decodeAudioData:async()=>({length:32000,sampleRate:16000,numberOfChannels:1,getChannelData:()=>new Float32Array(32000)})};
  const promise=diarizeRecording(file,2,controller.signal,{createWorker:()=>worker,makeContext:()=>ctx});
  await new Promise(r=>setTimeout(r,0));
  controller.abort();
  await assert.rejects(promise,{name:'AbortError'});assert.equal(posted,1);assert.equal(stopped,1);
});

test('overlapping windows cannot manufacture speaker coverage; unclear ASR stays unlabeled',()=>{
  const source={duration_seconds:15,text:'Complete transcript',segments:[
    {start:0,end:2,text:'First clear statement'},
    {start:3,end:5,text:'Second clear statement'},
    {start:8,end:10,text:'Duplicated diarizer windows'},
    {start:12,end:14,text:'ASR uncertain',needs_review:true}
  ]};
  const detected=[{start:0,end:2,speaker:1},{start:3,end:5,speaker:2},
    {start:8,end:8.8,speaker:1},{start:8,end:8.8,speaker:1},{start:12,end:14,speaker:1}];
  const result=labelSpeakerSegments(source,detected);
  assert.match(result,/Говорящий неясен: Duplicated diarizer windows/u);
  assert.match(result,/Говорящий неясен \(проверь речь\): ASR uncertain/u);
  assert.ok(result.endsWith(source.text));
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {tinyLanguage,getTinyAsrPack,tinyAsrPreferred,setTinyAsrPreferred,tinyAsrSupported,transcribeTinyAudio,TINYASR_MEETING_CONSENT} from '../tinyasr-local.mjs';
import {meetingAudioConsent,transcribeMeeting} from '../meetings.mjs';
test('known locale tags map only to the four pinned packs',()=>{
 assert.equal(getTinyAsrPack('ru-RU'),'en-ru-uk');
 assert.equal(getTinyAsrPack('tr-TR'),'tr-az');
 assert.equal(getTinyAsrPack('de-DE'),'fr-de');
 assert.equal(getTinyAsrPack('es-MX'),'en-es-it-pt');
 assert.equal(tinyLanguage('ja-JP'),'');assert.equal(tinyLanguage('__proto__'),'');assert.equal(getTinyAsrPack('constructor'),'');
});
test('local processing opt-in is off by default and stored per browser',t=>{
 const values=new Map();
 const prev=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:key=>values.get(key),setItem:(key,value)=>values.set(key,value)}});
 t.after(()=>{if(prev)Object.defineProperty(globalThis,'localStorage',prev);else delete globalThis.localStorage;});
 assert.equal(tinyAsrPreferred(),false);setTinyAsrPreferred(true);assert.equal(tinyAsrPreferred(),true);setTinyAsrPreferred(false);assert.equal(tinyAsrPreferred(),false);
});
test('meeting local consent differs from cloud and unavailable local processing never uploads',async t=>{
 assert.equal(meetingAudioConsent(true),TINYASR_MEETING_CONSENT);
 assert.match(meetingAudioConsent(false),/отправлена/);
 t.mock.method(globalThis,'fetch',()=>{throw Error('unexpected network call');});
 assert.equal(tinyAsrSupported(),false);
 await assert.rejects(transcribeMeeting(new Blob(['audio'],{type:'audio/wav'}),{consent:true,local:true}),/Локальное распознавание недоступно/);
 await assert.rejects(transcribeMeeting(new Blob(['audio'],{type:'audio/wav'}),{local:true}),/согласия/);
});

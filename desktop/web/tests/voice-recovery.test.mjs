import test from 'node:test';
import assert from 'node:assert/strict';
import {setupVoice} from '../voice.mjs';
import {readCompletion} from '../core.mjs';
const flush=()=>new Promise(resolve=>setImmediate(resolve));

function fixture(t,{responder,speech=false,remote=false,signature=false,remoteProblem=()=>null,recognition='standard',recording=false,smart=false,smartPreference=null,model='VELIA FLASH',contextualHints=false,delayMicReady=false,interrupt=()=>{},busy=()=>false,local=false,localManual=false,localFailure=false,draftOnly=false}={}) {
 t.mock.timers.enable({apis:['setTimeout']});
 const drafts=[],localCalls=[],recognizers=[],sent=[],events=[],spoken=[],preparations=[],media=[],sockets=[],httpSpeech=[],recorders=[],tracks=[],transcriptions=[],turnWorkers=[],worklets=[],signatureRequests=[];let completion;
 class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.listeners={};this.isConnected=true;}
  append(...nodes){this.children.push(...nodes);}
  setAttribute(){}
  replaceChildren(...nodes){this.children=nodes;}
  addEventListener(name,fn){this.listeners[name]=fn;}
  showModal(){this.open=true;}
  close(){this.open=false;this.listeners.close?.();}
 }
 class Recognition {
  constructor(){if(contextualHints)this.phrases=[];recognizers.push(this);}
  start(){this.started=true;if(!delayMicReady)this.onaudiostart?.();}
  abort(){this.onend?.();}
  stop(){this.onend?.();}
 }
 class Recorder {
  static isTypeSupported(type){return type==='audio/mp4';}
  constructor(stream,options){this.mimeType=options.mimeType;recorders.push(this);}
  start(){this.state='recording';}
  stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['fixture'],{type:this.mimeType})});this.onstop?.();}
 }
 const body=new Element('body'), doc={body,hidden:false,documentElement:{lang:'ru'},
  createElement:tag=>new Element(tag),addEventListener(){}};
 const synth={getVoices:()=>[{voiceURI:'local-ru',name:'Local',lang:'ru-RU',localService:true}],
  addEventListener(){},cancel(){},resume(){},speak(u){if(u.volume===0)return;spoken.push(u);u.onstart?.();}};
 class Audio {
  constructor(){this.currentTime=0;this.paused=true;}
  pause(){this.paused=true;this.onpause?.();}
  removeAttribute(){this.src='';}
  load(){this.currentTime=0;}
  play(){
   if(this.src.startsWith('data:'))return Promise.resolve();
   this.paused=false;media.push({player:this,ended:this.onended});this.onplaying?.();
   this.currentTime=.1;this.ontimeupdate?.();return Promise.resolve();
  }
 }
 class Socket {
  constructor(){this.readyState=0;this.sent=[];sockets.push(this);queueMicrotask(()=>{if(this.readyState===3)return;this.readyState=1;this.onopen();});}
  send(value){
   const data=JSON.parse(value);this.sent.push(data);if(data.type!=='speak')return;
   queueMicrotask(()=>{
    if(this.readyState!==1)return;
    const problem=remoteProblem(data);
    if(problem==='stall')return;
    if(problem==='error'){this.onmessage({data:JSON.stringify({type:'error',id:data.id})});return;}
    this.onmessage({data:JSON.stringify({type:'start',id:data.id})});
    const audio=new Uint8Array(7);new DataView(audio.buffer).setUint32(0,data.id);audio.set([1,2,3],4);
    this.onmessage({data:audio.buffer});this.onmessage({data:JSON.stringify({type:'end',id:data.id})});
   });
  }
  close(){this.readyState=3;this.onclose?.();}
 }
 class TurnWorker {
  constructor(){turnWorkers.push(this);this.sent=[];}
  postMessage(data){this.sent.push(data);if(data.type==='warm')queueMicrotask(()=>this.onmessage({data:{type:'ready'}}));}
  terminate(){this.closed=true;}
 }
 class Worklet {
  constructor(){worklets.push(this);this.port={close(){}};}
  connect(){} disconnect(){}
 }
 class Context {
  constructor(){this.audioWorklet={addModule:async()=>{}};this.destination={};}
  resume(){return Promise.resolve();}
  createMediaStreamSource(){return {connect(){},disconnect(){}};}
  close(){return Promise.resolve();}
 }
 const globals={window:{...(recognition==='webkit'?{webkitSpeechRecognition:Recognition}:recognition==='standard'?{SpeechRecognition:Recognition}:{}),...(speech?{speechSynthesis:synth}:{})},document:doc,
  ...(recording?{MediaRecorder:Recorder}:{}),...(smart?{Worker:TurnWorker,AudioWorkletNode:Worklet,AudioContext:Context,OfflineAudioContext:Context}:{}),
  ...(remote?{Audio,WebSocket:Socket,location:{href:'https://velia.example/'}}:{}),
  SpeechSynthesisUtterance:class {constructor(text){this.text=text;}},
  navigator:{language:'ru-RU',...(recording?{mediaDevices:{getUserMedia:async()=>{const track={stopped:false,stop(){this.stopped=true;}};tracks.push(track);return {getTracks:()=>[track]};}}}:{})},localStorage:{getItem:key=>local&&key==='velia-tinyasr-local-v1'?'1':localManual&&key==='velia-tinyasr-manual-v1'?'1':smart&&key==='velia-smart-pauses'?smartPreference:signature?({'velia-voice-mode':'manual','velia-voice-uri':'voxcpm2:velia-signature-01'}[key]||null):remote&&speech?({'velia-voice-mode':'manual','velia-voice-uri':'edge:ru-RU-SvetlanaNeural'}[key]||null):null},
  fetch:async(url,options)=>{if(signature&&url.endsWith('/voice-lab/preview')){signatureRequests.push(JSON.parse(options.body));return {ok:true,json:async()=>({id:String(signatureRequests.length),state:'done',stream_pcm:false})};}if(signature&&url.includes('/voice-lab/audio?'))return {ok:true,blob:async()=>new Blob(['audio'],{type:'audio/wav'})};if(url.includes('/transcribe?')){transcriptions.push(options);return {ok:true,json:async()=>({text:'Не отправляй 125 рублей'})};}if(url.endsWith('/events'))events.push(JSON.parse(options.body));if(url.endsWith('/prepare'))preparations.push(JSON.parse(options.body));if(url.includes('/speech')){httpSpeech.push(url);throw Error('unexpected HTTP speech');}return {ok:true,json:async()=>remote?{voices:[{voiceURI:signature?'voxcpm2:velia-signature-01':'edge:ru-RU-SvetlanaNeural',lang:'ru-RU',name:'Светлана'}],channel:true}:{voices:[],transcription:recording,turn_preview:smart}};}};
 if(contextualHints)globals.window.SpeechRecognitionPhrase=class{constructor(phrase,boost){this.phrase=phrase;this.boost=boost;}};
 const previous=new Map();
 for(const [key,value] of Object.entries(globals)){previous.set(key,Object.getOwnPropertyDescriptor(globalThis,key));Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});}
 const voice=setupVoice({send:text=>{sent.push(text);return completion=responder?responder(voice):Promise.resolve(voice.complete(''));},busy,interrupt,toast(){},accountLanguage:()=> 'ru',modelName:()=>model,
  localPilot:()=>local,insertDraft:text=>drafts.push(text),
  localTranscribe:async(blob,options)=>{localCalls.push({blob,options});if(localFailure)throw Error('local_unavailable');return {text:'Локальная реплика'};}});

 t.after(()=>{voice.stop();for(const [key,descriptor] of previous){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}});
 voice.open({draftOnly});
 const action=className=>body.children[0].children.find(n=>n.className==='voice-call-actions').children.find(n=>n.className===className);
 return {voice,drafts,localCalls,recognizers,sent,events,spoken,preparations,media,sockets,httpSpeech,recorders,tracks,transcriptions,turnWorkers,worklets,signatureRequests,
  transcript:()=>body.children[0].children.find(n=>n.className==='voice-transcript'),
  record:()=>action('voice-record'),
  settings:()=>body.children[0].children.find(n=>n.className==='voice-call-settings'),
  settingsButton:()=>body.children[0].children.find(n=>n.className==='voice-call-settings-toggle'),
  notice:()=>body.children[0].children.find(n=>n.className==='voice-first-notice'),
  native:()=>body.children[0].children.find(n=>n.className==='voice-call-settings').children.find(n=>n.className==='voice-native'),
  interrupt:()=>action('voice-interrupt'),
  mute:()=>action('voice-mute'),get completion(){return completion;},tick:ms=>t.mock.timers.tick(ms),status:()=>body.children[0].children.find(n=>n.tag==='p'&&n.className==='voice-status')?.textContent};
}

test('Safari prefixed recognition displays revisions but sends only the final complete phrase once',t=>{
 const s=fixture(t,{recognition:'webkit'}),r=s.recognizers[0];
 r.onresult({results:[Object.assign([{transcript:'Не от',confidence:0}],{isFinal:false})]});
 assert.equal(s.transcript().textContent,'Не от');assert.deepEqual(s.sent,[]);
 r.onresult({results:[Object.assign([{transcript:'Не отправляй 125 рублей'}],{isFinal:true})]});r.onend();r.onend();
 assert.deepEqual(s.sent,['Не отправляй 125 рублей']);
});

test('confirmed speech end lowers the final-text grace to 450 ms and preserves a resumed phrase',t=>{
 const s=fixture(t,{speech:true}),r=s.recognizers[0];let now=0;
 t.mock.method(performance,'now',()=>now);
 const tick=ms=>{now+=ms;s.tick(ms);};
 const result=(text,isFinal)=>r.onresult({results:[Object.assign([{transcript:text}],{isFinal})]});
 r.onspeechstart();result('Не отправляй',true);r.onspeechend();tick(400);
 r.onspeechstart();result('Не отправляй 125',false);tick(1000);
 assert.deepEqual(s.sent,[]);
 r.onspeechend();result('Не отправляй 125 рублей',true);tick(449);
 assert.deepEqual(s.sent,[]);
 tick(1);assert.deepEqual(s.sent,['Не отправляй 125 рублей']);
});

test('recognition without an end-of-speech signal keeps the one-second grace',t=>{
 const s=fixture(t),r=s.recognizers[0];
 r.onresult({results:[Object.assign([{transcript:'Да'}],{isFinal:true})]});s.tick(999);
 assert.deepEqual(s.sent,[]);
 s.tick(1);assert.deepEqual(s.sent,['Да']);
});

test('contextual phrase hints fall back on unsupported recognition without rewriting the transcript',t=>{
 const s=fixture(t,{contextualHints:true}),old=s.recognizers[0];
 assert.ok(old.phrases.some(p=>p.phrase==='Велия'&&p.boost===3));
 assert.ok(old.phrases.some(p=>p.phrase==='Creem'));
 old.onerror({error:'phrases-not-supported'});s.tick(1);
 assert.equal(s.recognizers.length,2);
 const current=s.recognizers[1];
 assert.deepEqual(current.phrases,[]);
 current.onresult({results:[Object.assign([{transcript:'Не трогай Creem'}],{isFinal:true})]});current.onend();
 assert.deepEqual(s.sent,['Не трогай Creem']);
});

test('without native recognition the Safari recording fallback waits for a gesture and returns to manual listening after an answer',async t=>{
 const s=fixture(t,{recognition:'none',recording:true,speech:true,responder:async voice=>{voice.update('Хорошо, не отправляю.');voice.complete('Хорошо, не отправляю.');}});
 await flush();assert.equal(s.record().hidden,false);assert.equal(s.recorders.length,0);
 s.record().onclick();await flush();assert.equal(s.recorders.length,1);assert.equal(s.recorders[0].mimeType,'audio/mp4');
 s.record().onclick();await flush();await s.completion;
 assert.deepEqual(s.sent,['Не отправляй 125 рублей']);assert.equal(s.transcriptions.length,1);assert.equal(s.tracks[0].stopped,true);
 assert.equal(s.transcript().textContent,'Не отправляй 125 рублей');assert.deepEqual(s.spoken.map(u=>u.text),['Хорошо, не отправляю.']);
 s.spoken[0].onend();s.tick(400);assert.equal(s.recorders.length,1);assert.match(s.status(),/Записать реплику/);
});

test('muting during a fallback recording discards captured audio and late recorder events',async t=>{
 const s=fixture(t,{recognition:'none',recording:true});await flush();s.record().onclick();await flush();s.mute().onclick();await flush();
 assert.deepEqual(s.sent,[]);assert.deepEqual(s.transcriptions,[]);assert.ok(s.tracks.every(track=>track.stopped));
 assert.equal(s.transcript().hidden,true);
});

test('switching from manual recording back to native recognition cancels captured audio',async t=>{
 const s=fixture(t,{recognition:'webkit',recording:true});await flush();
 const old=s.recognizers[0];assert.equal(s.record().hidden,true);assert.equal(s.native().hidden,true);
 old.onerror({error:'language-not-supported'});
 assert.equal(s.record().hidden,false);assert.equal(s.native().hidden,false);
 s.record().onclick();await flush();
 s.native().onclick();await flush();assert.equal(s.recognizers.length,2);assert.equal(s.native().hidden,true);
 old.onresult({results:[Object.assign([{transcript:'Старая реплика'}],{isFinal:true})]});old.onend();
 assert.deepEqual(s.sent,[]);assert.deepEqual(s.transcriptions,[]);assert.ok(s.tracks.every(track=>track.stopped));
});

test('temporary recognition failure reconnects without submitting an unfinished phrase',t=>{
 const s=fixture(t),old=s.recognizers[0];
 old.onresult({results:[Object.assign([{transcript:'Не отправляй'}],{isFinal:false})]});
 old.onerror({error:'network'});old.onend();
 assert.deepEqual(s.sent,[]);assert.equal(s.recognizers.length,1);
 s.tick(750);assert.equal(s.recognizers.length,2);assert.equal(s.recognizers[1].started,true);
 old.onresult({results:[Object.assign([{transcript:'старое сообщение'}],{isFinal:true})]});old.onend();
 assert.deepEqual(s.sent,[]);
 const current=s.recognizers[1];current.onresult({results:[Object.assign([{transcript:'Повторная фраза'}],{isFinal:true})]});current.onend();
 assert.deepEqual(s.sent,['Повторная фраза']);
 assert.deepEqual(s.events,[{event:'recognition_error',code:'network',attempt:1}]);
});

test('network recovery is bounded and never launches two microphones at once',t=>{
 const s=fixture(t);
 for(let attempt=1;attempt<=3;attempt++){
  s.recognizers.at(-1).onerror({error:'network'});s.tick(attempt*750);
  assert.equal(s.recognizers.length,Math.min(attempt+1,3));
 }
 s.tick(10000);assert.equal(s.recognizers.length,3);assert.deepEqual(s.sent,[]);
 assert.deepEqual(s.events.map(e=>e.attempt),[1,2,3]);
});

test('muting invalidates captured speech and late recognition callbacks until explicitly resumed',t=>{
 const s=fixture(t),old=s.recognizers[0];
 old.onresult({results:[Object.assign([{transcript:'Фоновая реплика'}],{isFinal:true})]});
 s.mute().onclick();old.onend();old.onerror({error:'network'});s.tick(10000);
 assert.deepEqual(s.sent,[]);assert.deepEqual(s.events,[]);assert.equal(s.recognizers.length,1);
 assert.equal(s.mute().textContent,'Включить микрофон');assert.match(s.status(),/Микрофон выключен/);
 s.mute().onclick();assert.equal(s.recognizers.length,2);assert.equal(s.recognizers[1].started,true);
 old.onresult({results:[Object.assign([{transcript:'Поздняя реплика'}],{isFinal:true})]});old.onend();
 assert.deepEqual(s.sent,[]);
});

test('muting during an answer preserves playback and does not automatically reopen the microphone',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{voice.update('Продолжаю ответ.');voice.complete('Продолжаю ответ.');}});
 submit(s);await s.completion;s.mute().onclick();
 assert.deepEqual(s.spoken.map(u=>u.text),['Продолжаю ответ.']);
 s.spoken[0].onend();s.tick(400);assert.equal(s.recognizers.length,1);assert.match(s.status(),/Микрофон выключен/);
 s.mute().onclick();assert.equal(s.recognizers.length,2);assert.equal(s.status(),'Слушаю тебя…');
});

test('muting cancels pending network recovery and a new conversation starts with microphone enabled',t=>{
 const s=fixture(t);s.recognizers[0].onerror({error:'network'});s.mute().onclick();s.tick(10000);
 assert.equal(s.recognizers.length,1);s.voice.stop();s.voice.open();
 assert.equal(s.recognizers.length,2);assert.equal(s.mute().textContent,'Выключить микрофон');
});

test('non-speech result markers never send a model request or end the conversation',t=>{
 const s=fixture(t);
 for(const text of ['…','[noise]','[музыка]','[silence] [noise]']){
  const r=s.recognizers.at(-1);r.onresult({results:[Object.assign([{transcript:text}],{isFinal:true})]});r.onend();s.tick(800);
  assert.deepEqual(s.sent,[]);assert.equal(s.recognizers.at(-1).started,true);
 }
 const r=s.recognizers.at(-1);r.onresult({results:[Object.assign([{transcript:'Нет',confidence:0}],{isFinal:true})]});r.onend();
 assert.deepEqual(s.sent,['Нет']);
});

test('permission denial never retries and stopping cancels a scheduled recovery',t=>{
 const s=fixture(t);s.recognizers[0].onerror({error:'not-allowed'});s.tick(10000);
 assert.equal(s.recognizers.length,1);
 s.voice.open();assert.equal(s.recognizers.length,2);
 s.recognizers[1].onerror({error:'aborted'});s.voice.stop();s.tick(10000);
 assert.equal(s.recognizers.length,2);assert.deepEqual(s.sent,[]);
});

function submit(s){const r=s.recognizers.at(-1);r.onresult({results:[Object.assign([{transcript:'Привет'}],{isFinal:true})]});r.onend();}

test('interruption cancels a pending reply, ignores stale speech and reopens the microphone',async t=>{
 let busy=false,release,interrupted,interruptions=0;
 const s=fixture(t,{speech:true,busy:()=>busy,interrupt:()=>{interruptions++;interrupted.failure();},responder:voice=>{
  busy=true;interrupted=voice;voice.update('Первый ответ.');
  return new Promise(resolve=>{release=()=>{voice.update('Первый ответ. Запоздалый фрагмент.');voice.complete('Первый ответ. Запоздалый финал.');resolve();};});
 }});
 submit(s);assert.equal(s.interrupt().hidden,false);
 const old=s.spoken[0];s.interrupt().onclick();old.onend();
 assert.equal(s.recognizers.length,1);assert.equal(s.interrupt().hidden,true);
 release();await s.completion;busy=false;s.tick(400);
 assert.equal(interruptions,1);assert.equal(s.interrupt().hidden,true);assert.equal(s.recognizers.length,2);
 assert.deepEqual(s.spoken.map(u=>u.text),['Первый ответ.']);assert.equal(s.status(),'Слушаю тебя…');
});

test('interruption of finished playback respects a muted microphone and does not cancel an already finished request',async t=>{
 let interruptions=0;
 const s=fixture(t,{speech:true,interrupt:()=>interruptions++,responder:async voice=>voice.complete('Ответ готов. Ещё предложение.')});
 submit(s);await s.completion;s.mute().onclick();
 assert.equal(s.interrupt().hidden,false);
 s.interrupt().onclick();s.spoken[0].onend();s.tick(1000);
 assert.equal(interruptions,0);assert.equal(s.recognizers.length,1);assert.equal(s.spoken.length,1);
 assert.match(s.status(),/Микрофон выключен/);
});

test('split canonical reset keeps speech running and returns to the microphone',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  const frames=[{choices:[{delta:{content:'Привет!'}}]}, {reset:true},
   {choices:[{delta:{content:'Привет!'},finish_reason:'stop'}]}];
  const body=new ReadableStream({start(c){for(const event of frames)c.enqueue(new TextEncoder().encode('data: '+JSON.stringify(event)+'\n\n'));c.enqueue(new TextEncoder().encode('data: [DONE]\n\n'));c.close();}});
  const result=await readCompletion(new Response(body,{headers:{'content-type':'text/event-stream'}}),text=>voice.update(text));
  voice.complete(result.text);
 }});
 submit(s);await s.completion;
 assert.deepEqual(s.spoken.map(u=>u.text),['Привет!']);
 s.spoken[0].onend();s.tick(400);assert.equal(s.recognizers.length,2);
 assert.equal(s.status(),'Слушаю тебя…');
});

test('a genuinely corrected final answer is spoken once without ending the call',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Черновой ответ.');voice.update('Уточнение.');voice.complete('Уточнение.');
 }});
 submit(s);await s.completion;
 assert.deepEqual(s.spoken.map(u=>u.text),['Черновой ответ.','Уточнение.']);
 const stale=s.spoken[0].onend;stale();s.tick(400);assert.equal(s.recognizers.length,1);
 s.spoken[1].onend();s.tick(400);assert.equal(s.recognizers.length,2);
 assert.equal(s.status(),'Слушаю тебя…');
});

test('a correction arriving only at completion is delivered and does not leave the call stuck',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{voice.update('Первый ответ.');voice.complete('Итоговый ответ.');}});
 submit(s);await s.completion;
 assert.deepEqual(s.spoken.map(u=>u.text),['Первый ответ.','Итоговый ответ.']);
 s.spoken[1].onend();s.tick(400);assert.equal(s.status(),'Слушаю тебя…');
});

test('canonical tail correction keeps an unchanged greeting in flight instead of greeting twice',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Привет! Черновое продолжение.');
  voice.complete('Привет! Система работает нормально.');
 }});
 submit(s);await s.completion;
 assert.deepEqual(s.spoken.map(u=>u.text),['Привет!']);
 s.spoken[0].onend();s.spoken[0].onend();assert.deepEqual(s.spoken.map(u=>u.text),['Привет!','Система работает нормально.']);
 s.spoken[1].onend();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('a split canonical SSE replacement preserves the shared greeting through update and completion',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  const frames=[{choices:[{delta:{content:'Привет! Черновой факт.'}}]}, {reset:true},
   {choices:[{delta:{content:'Привет! Окончательный факт.'},finish_reason:'stop'}]}];
  const stream=new ReadableStream({start(c){for(const event of frames)c.enqueue(new TextEncoder().encode('data: '+JSON.stringify(event)+'\n\n'));c.enqueue(new TextEncoder().encode('data: [DONE]\n\n'));c.close();}});
  const result=await readCompletion(new Response(stream,{headers:{'content-type':'text/event-stream'}}),text=>voice.update(text));
  voice.complete(result.text);
 }});
 submit(s);await s.completion;assert.deepEqual(s.spoken.map(u=>u.text),['Привет!']);
 s.spoken[0].onend();assert.deepEqual(s.spoken.map(u=>u.text),['Привет!','Окончательный факт.']);
 s.spoken[1].onend();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('an incomplete replacement prefix does not interrupt an unchanged current phrase',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Привет! Старый факт.');voice.update('При');
  voice.update('Привет! Новый факт.');voice.complete('Привет! Новый факт.');
 }});
 submit(s);await s.completion;assert.deepEqual(s.spoken.map(u=>u.text),['Привет!']);
 s.spoken[0].onend();assert.deepEqual(s.spoken.map(u=>u.text),['Привет!','Новый факт.']);
 s.spoken[1].onend();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('completed common phrases stay spoken once when the canonical tail changes later',async t=>{
 let release;const waiting=new Promise(resolve=>{release=resolve;});
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Привет! Продолжаю. Старый факт.');await waiting;
  voice.complete('Привет! Продолжаю. Новый факт.');
 }});
 submit(s);s.spoken[0].onend();s.spoken[1].onend();release();await s.completion;
 assert.deepEqual(s.spoken.map(u=>u.text),['Привет!','Продолжаю.','Старый факт.','Новый факт.']);
 const stale=s.spoken[2].onend;stale();s.tick(400);assert.equal(s.recognizers.length,1);
 s.spoken[3].onend();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('a remote canonical correction keeps the current player and socket while replacing prefetched tail',async t=>{
 let release;const waiting=new Promise(resolve=>{release=resolve;});
 const s=fixture(t,{remote:true,responder:async voice=>{
  voice.update('Привет! Черновой факт.');await waiting;
  voice.complete('Привет! Окончательный факт.');
 }});
 const flush=()=>new Promise(resolve=>setImmediate(resolve));await flush();submit(s);await flush();
 assert.equal(s.media.length,1);const player=s.media[0].player;
 release();await s.completion;await flush();
 assert.equal(s.media.length,1);assert.equal(s.sockets.length,1);assert.equal(s.sockets[0].readyState,1);
 s.media[0].ended();await flush();assert.equal(s.media.length,2);assert.equal(s.media[1].player,player);
 s.media[1].ended();s.tick(400);assert.equal(s.recognizers.length,2);
 assert.equal(s.sockets[0].sent.filter(x=>x.type==='speak'&&x.text==='Привет!').length,1);
 assert.deepEqual(s.httpSpeech,[]);
});

test('identical greetings in separate voice turns are both spoken and are never globally deduplicated',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{voice.update('Привет!');voice.complete('Привет!');}});
 for(let turn=0;turn<2;turn++){
  submit(s);await s.completion;s.spoken[turn].onend();s.tick(400);
 }
 assert.deepEqual(s.spoken.map(u=>u.text),['Привет!','Привет!']);assert.equal(s.recognizers.length,3);
});

for(const finished of [false,true])test('formatting a calculated number in the final answer does not replay '+(finished?'completed':'playing')+' speech',async t=>{
 let release;const waiting=new Promise(resolve=>{release=resolve;});
 const calculation='625 умножить на 344 равно 215000.';
 const canonical='625 умножить на 344 равно 215 000.\n\nА вот историческая история: в 79 году н.э. произошло извержение Везувия.';
 const s=fixture(t,{speech:true,responder:async voice=>{voice.update(calculation+'\n\n');await waiting;voice.update(canonical);voice.complete(canonical);}});
 submit(s);assert.deepEqual(s.spoken.map(u=>u.text),[calculation]);
 if(finished)s.spoken[0].onend();release();await s.completion;
 if(!finished)s.spoken[0].onend();
 assert.equal(s.spoken.filter(u=>u.text.includes('625')).length,1);
 for(let i=1;i<s.spoken.length;i++)s.spoken[i].onend();
 s.tick(400);assert.equal(s.recognizers.length,2);
 assert.ok(s.spoken.slice(1).map(u=>u.text).join(' ').includes('произошло извержение Везувия.'));
});

test('remote speech retains the same channel after a completed calculation is reformatted',async t=>{
 let release;const waiting=new Promise(resolve=>{release=resolve;});
 const s=fixture(t,{remote:true,responder:async voice=>{
  voice.update('Ответ 215000.\n');await waiting;
  const text='Ответ 215 000. Дальше история.';voice.update(text);voice.complete(text);
 }});
 await flush();submit(s);await flush();s.media[0].ended();
 release();await s.completion;await flush();
 assert.equal(s.sockets.length,1);assert.equal(s.media.length,2);
 assert.deepEqual(s.sockets[0].sent.filter(x=>x.type==='speak').map(x=>x.text),['Ответ 215000.','Дальше история.']);
 s.media[1].ended();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('a decimal split across network reads is never spoken as an already finished integer',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Ответ 215.');assert.equal(s.spoken.length,0);
  voice.update('Ответ 215.5. Дальше.');voice.complete('Ответ 215.5. Дальше.');
 }});
 submit(s);await s.completion;assert.equal(s.spoken[0].text,'Ответ 215.5.');
 s.spoken[0].onend();s.spoken[1].onend();s.tick(400);assert.equal(s.recognizers.length,2);
});

test('completed voice flow reports the maximum audible gap once without speech content',async t=>{
 let now=0,release;t.mock.method(performance,'now',()=>now);
 const waiting=new Promise(resolve=>{release=resolve;});
 const s=fixture(t,{speech:true,responder:async voice=>{
  voice.update('Считаю.');await waiting;voice.complete('Считаю. Продолжаю рассказ.');
 }});
 submit(s);now=1000;s.spoken[0].onend();now=1800;release();await s.completion;
 now=2300;s.spoken[1].onend();s.spoken[1].onend();
 const flows=s.events.filter(e=>e.event==='voice_flow');assert.equal(flows.length,1);
 assert.deepEqual(flows[0],{event:'voice_flow',model:'flash',outcome:'complete',segments:2,corrections:0,interruptions:0,pauses:0,max_gap_ms:800,max_synthesis_ms:0});
 s.voice.stop();assert.equal(s.events.filter(e=>e.event==='voice_flow').length,1);
});

test('opening voice prepares transport without speech text or blocking the microphone',t=>{
 const s=fixture(t);assert.deepEqual(s.preparations,[{}]);
 assert.equal(s.recognizers.length,1);assert.equal(s.recognizers[0].started,true);assert.deepEqual(s.sent,[]);
 s.voice.open();assert.equal(s.recognizers.length,1);assert.equal(s.preparations.length,1);
});

test('one playback timing per turn contains only model, clock and relative durations',async t=>{
 const s=fixture(t,{speech:true,responder:async voice=>{voice.update('Привет!');voice.complete('Привет!');}});
 submit(s);await s.completion;
 const events=s.events.filter(event=>event.event==='voice_latency_v2');assert.equal(events.length,1);
 assert.deepEqual(Object.keys(events[0]).sort(),['event','model','clock','start_kind','recognition_ms','first_text_ms','speech_request_ms','first_audio_ms'].sort());
 assert.equal(events[0].model,'flash');assert.equal(events[0].clock,'device');
 assert.equal(events[0].start_kind,'final_result');
 assert.ok(events[0].recognition_ms<=events[0].first_text_ms&&events[0].first_text_ms<=events[0].speech_request_ms&&events[0].speech_request_ms<=events[0].first_audio_ms);
 s.spoken[0].onstart();assert.equal(s.events.filter(event=>event.event==='voice_latency_v2').length,1);
});

test('three remote phrases use one answer channel, preserve order and resume the microphone once',async t=>{
 const text='Первая фраза. Вторая фраза. Третья фраза.';
 const s=fixture(t,{remote:true,responder:async voice=>{voice.update(text);voice.complete(text);}});
 const flush=()=>new Promise(resolve=>setImmediate(resolve));await flush();
 submit(s);await s.completion;await flush();
 assert.equal(s.media.length,1);assert.equal(s.sockets.length,1);
 s.media[0].ended();await flush();assert.equal(s.media.length,2);
 s.media[0].ended();await flush();assert.equal(s.media.length,2);
 s.media[1].ended();await flush();assert.equal(s.media.length,3);
 s.media[2].ended();s.tick(400);
 assert.deepEqual(s.sockets[0].sent.filter(x=>x.type==='speak').map(x=>x.text),['Первая фраза.','Вторая фраза.','Третья фраза.']);
 assert.equal(s.sockets[0].readyState,3);assert.deepEqual(s.httpSpeech,[]);
 assert.equal(s.recognizers.length,2);assert.equal(s.status(),'Слушаю тебя…');
 assert.equal(s.events.filter(x=>x.event==='voice_latency_v2'&&x.clock==='media').length,1);
});

test('PRO falls back to local speech on a cloud error and starts the next turn with its selected voice',async t=>{
 let unavailable=true;
 const text='Первая фраза. Вторая фраза.';
 const s=fixture(t,{remote:true,speech:true,model:'VELIA PRO',
  remoteProblem:()=>unavailable?'error':null,responder:async voice=>{voice.update(text);voice.complete(text);}});
 await flush();submit(s);await s.completion;await flush();
 assert.deepEqual(s.spoken.map(voice=>voice.text),['Первая фраза.']);
 assert.equal(s.spoken[0].voice.voiceURI,'local-ru');
 s.spoken[0].onend();
 assert.deepEqual(s.spoken.map(voice=>voice.text),['Первая фраза.','Вторая фраза.']);
 s.spoken[1].onend();s.tick(400);
 assert.equal(s.recognizers.length,2);
 assert.equal(s.sockets.length,1);
 assert.deepEqual(s.sent,['Привет']);
 assert.equal(s.events.find(event=>event.event==='voice_latency_v2').clock,'device');
 unavailable=false;submit(s);await s.completion;await flush();
 assert.equal(s.sockets.length,2);assert.equal(s.media.length,1);assert.equal(s.spoken.length,2);
});

test('Flash switches only the unheard tail when the cloud stalls between phrases',async t=>{
 const text='Первая фраза. Вторая фраза. Третья фраза.';
 const s=fixture(t,{remote:true,speech:true,remoteProblem:data=>data.text.startsWith('Вторая')?'stall':null,
  responder:async voice=>{voice.update(text);voice.complete(text);}});
 await flush();submit(s);await s.completion;await flush();
 assert.equal(s.media.length,1);s.media[0].ended();await flush();
 s.tick(4499);assert.equal(s.spoken.length,0);
 s.tick(1);assert.deepEqual(s.spoken.map(voice=>voice.text),['Вторая фраза.']);
 s.media[0].ended();s.spoken[0].onend();
 assert.deepEqual(s.spoken.map(voice=>voice.text),['Вторая фраза.','Третья фраза.']);
 s.spoken[1].onend();s.tick(400);
 assert.deepEqual(s.sent,['Привет']);
 assert.equal(s.recognizers.length,2);
 assert.equal(s.media.length,1);
});

test('cloud playback that already started is never replayed automatically on a device voice',async t=>{
 const s=fixture(t,{remote:true,speech:true,responder:async voice=>{voice.complete('Первая фраза.');}});
 await flush();submit(s);await s.completion;await flush();
 assert.equal(s.media.length,1);
 s.tick(4500);assert.equal(s.spoken.length,0);
 s.media[0].player.onerror();
 assert.equal(s.spoken.length,0);
 assert.match(s.status(),/Продолжить озвучку/);
 assert.deepEqual(s.sent,['Привет']);
});

test('smart pauses default on in the regular call, with one stream and no send during playback',async t=>{
 const s=fixture(t,{smart:true,recording:true,speech:true,responder:async voice=>{voice.update('Привет!');voice.complete('Привет!');}});
 await flush();
 assert.equal(s.recognizers.length,0);assert.equal(s.recorders.length,1);assert.equal(s.tracks.length,1);
 assert.deepEqual(s.sent,[]);assert.equal(s.transcriptions.length,0);
 const worker=s.turnWorkers[0], port=s.worklets[0].port;
 const turn=worker.sent.find(x=>x.type==='start').turn;
 port.onmessage({data:new Float32Array(512)});
 port.onmessage({data:new Float32Array(512)});
 worker.onmessage({data:{type:'endpoint',turn,seq:1,quiet_ms:800}});
 assert.equal(s.transcriptions.length,0);
 worker.onmessage({data:{type:'endpoint',turn,seq:2,quiet_ms:800}});
 worker.onmessage({data:{type:'endpoint',turn,seq:2,quiet_ms:800}});
 await flush();
 assert.equal(s.transcriptions.length,1);
 assert.deepEqual(s.sent,['Не отправляй 125 рублей']);
 assert.equal(s.tracks[0].stopped,false);assert.equal(s.tracks[0].enabled,false);assert.equal(s.recorders.length,1);
 s.spoken[0].onend();s.tick(1);await flush();
 assert.equal(s.recorders.length,2);assert.equal(s.tracks.length,1);assert.equal(s.tracks[0].enabled,true);
 s.mute().onclick();
 assert.equal(s.tracks[0].stopped,true);
 assert.equal(s.transcriptions.length,1);
});

test('smart mode failure releases the recording and returns to browser recognition',async t=>{
 const s=fixture(t,{smart:true,recording:true});
 await flush();assert.equal(s.recorders.length,1);
 s.turnWorkers[0].onerror();await flush();
 assert.equal(s.tracks[0].stopped,true);assert.equal(s.turnWorkers[0].closed,true);
 assert.equal(s.transcriptions.length,0);assert.equal(s.recognizers.length,1);
 assert.equal(s.recognizers[0].started,true);
});

test('a saved opt-out keeps regular recognition on a compatible device',async t=>{
 const s=fixture(t,{smart:true,smartPreference:'0',recording:true});
 await flush();
 assert.equal(s.recognizers.length,1);
 assert.equal(s.recognizers[0].started,true);
 assert.equal(s.turnWorkers.length,0);
 assert.equal(s.tracks.length,0);
 assert.equal(s.transcriptions.length,0);
});

test('listening status waits for actual microphone capture and silence rearms without a long gap',t=>{
 const s=fixture(t,{delayMicReady:true});const first=s.recognizers[0];
 assert.equal(s.status(),'Подключаю микрофон…');
 first.onaudiostart();assert.equal(s.status(),'Слушаю тебя…');
 first.onerror({error:'no-speech'});assert.equal(s.status(),'Подключаю микрофон…');
 s.tick(50);assert.equal(s.recognizers.length,2);assert.equal(s.status(),'Подключаю микрофон…');
 first.onaudiostart();assert.equal(s.status(),'Подключаю микрофон…');
 const next=s.recognizers[1];next.onaudiostart();assert.equal(s.status(),'Слушаю тебя…');
 next.onresult({results:[Object.assign([{transcript:'Привет'}],{isFinal:true})]});next.onend();
 assert.deepEqual(s.sent,['Привет']);
});


test('signature prefetch starts next canonical fragment before current playback ends, without duplicate jobs',async t=>{
 const first='Началась длинная история. '.repeat(8).trim();
 const second='Потом герои добрались до леса. '.repeat(6).trim();
 const text=first+' '+second;
 const s=fixture(t,{remote:true,signature:true,responder:async voice=>{voice.update(text);voice.complete(text);}});
 await flush();submit(s);await s.completion;await flush();await flush();
 assert.equal(s.media.length,1);
 assert.equal(s.signatureRequests.length,2);
 assert.ok(s.signatureRequests.every(r=>r.quality===true));
 s.media[0].ended();await flush();await flush();
 assert.equal(s.media.length,2);
 assert.ok(s.signatureRequests.length<=3);
 assert.equal(new Set(s.signatureRequests.map(r=>r.text)).size,s.signatureRequests.length);
});

test('settings stay folded and first cloud disclosure is conditional on the active input path',async t=>{
 const s=fixture(t,{smart:true,recording:true});await flush();
 assert.equal(s.settings().hidden,true);
 assert.equal(s.record().hidden,true);
 assert.equal(s.notice().hidden,false);
 s.settingsButton().onclick();assert.equal(s.settings().hidden,false);
 s.settingsButton().onclick();assert.equal(s.settings().hidden,true);
 const worker=s.turnWorkers[0];worker.onerror();await flush();
 assert.equal(s.notice().hidden,true);
 assert.equal(s.record().hidden,true);
 assert.equal(s.recognizers.length,1);
});

test('TinyASR automatic mode uses local endpoint without record button or browser/ cloud ASR',async t=>{
 const s=fixture(t,{smart:true,recording:true,local:true,speech:true,responder:async voice=>{voice.complete('Ответ.');}});
 await flush();assert.equal(s.recognizers.length,0);assert.equal(s.recorders.length,1);assert.equal(s.record().hidden,true);assert.equal(s.notice().hidden,true);
 const worker=s.turnWorkers[0],turn=worker.sent.find(x=>x.type==='start').turn;
 s.worklets[0].port.onmessage({data:new Float32Array(512)});
 worker.onmessage({data:{type:'endpoint',turn,seq:1,quiet_ms:800}});
 await flush();assert.equal(s.localCalls.length,1);assert.deepEqual(s.sent,['Локальная реплика']);assert.equal(s.transcriptions.length,0);
 assert.equal(s.record().hidden,true);assert.equal(s.tracks[0].enabled,false);
 s.spoken[0].onend();s.tick(1);await flush();assert.equal(s.recorders.length,2);assert.equal(s.record().hidden,true);
});
test('TinyASR automatic agent dictation inserts draft without sending',async t=>{
 const s=fixture(t,{smart:true,recording:true,local:true,draftOnly:true});
 await flush();assert.equal(s.record().hidden,true);
 const worker=s.turnWorkers[0],turn=worker.sent.find(x=>x.type==='start').turn;
 s.worklets[0].port.onmessage({data:new Float32Array(512)});
 worker.onmessage({data:{type:'endpoint',turn,seq:1,quiet_ms:800}});
 await flush();assert.deepEqual(s.drafts,['Локальная реплика']);assert.deepEqual(s.sent,[]);assert.equal(s.transcriptions.length,0);assert.equal(s.tracks[0].stopped,true);
});
test('TinyASR endpoint failure requires explicit manual or reconnect, never silently cloud',async t=>{
 const s=fixture(t,{smart:true,recording:true,local:true});
 await flush();assert.equal(s.recorders.length,1);
 s.turnWorkers[0].onerror();await flush();
 assert.equal(s.record().hidden,true);assert.equal(s.recognizers.length,0);assert.equal(s.transcriptions.length,0);assert.equal(s.localCalls.length,0);assert.equal(s.tracks[0].stopped,true);
 assert.match(s.status(),/Автопаузы недоступны/);
});
test('TinyASR recognition failure does not expose manual buttons or start cloud recognition',async t=>{
 const s=fixture(t,{smart:true,recording:true,local:true,localFailure:true});
 await flush();
 const worker=s.turnWorkers[0],turn=worker.sent.find(x=>x.type==='start').turn;
 s.worklets[0].port.onmessage({data:new Float32Array(512)});
 worker.onmessage({data:{type:'endpoint',turn,seq:1,quiet_ms:800}});
 await flush();assert.equal(s.localCalls.length,1);assert.equal(s.record().hidden,true);assert.equal(s.recognizers.length,0);assert.equal(s.transcriptions.length,0);
 assert.match(s.status(),/Локальное распознавание недоступно/);
});
test('explicit TinyASR manual reserve keeps record available and stays local',async t=>{
 const s=fixture(t,{smart:true,recording:true,local:true,localManual:true,draftOnly:true});
 await flush();assert.equal(s.record().hidden,false);assert.equal(s.recorders.length,0);assert.equal(s.turnWorkers.length,0);
 s.record().onclick();await flush();s.record().onclick();await flush();assert.deepEqual(s.drafts,['Локальная реплика']);assert.equal(s.transcriptions.length,0);
});

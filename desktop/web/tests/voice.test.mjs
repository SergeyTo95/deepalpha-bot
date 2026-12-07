import test from 'node:test';
import assert from 'node:assert/strict';
import {speechChunks,signatureSpeechChunks,signatureWarmAllowed,availableVoices,voiceChoice,speechReady,isRemoteVoice,recognitionLanguage,isVoiceEndCommand,conversationLanguages,fastDeviceVoice,automaticVoice,reconcileSpeech,bindRecognitionTurn,voiceLatencyEvent} from '../voice.mjs';

test('the owner preview voice is available only as a manual online voice choice',()=>{
 const irina={voiceURI:'piper:irina',name:'Ирина',lang:'ru-RU',localService:false};
 const svetlana={voiceURI:'edge:ru-RU-SvetlanaNeural',name:'Светлана',lang:'ru-RU',localService:false};
 assert.ok(isRemoteVoice(irina.voiceURI));
 assert.deepEqual(availableVoices([irina],'ru-RU'),[irina]);
 assert.equal(automaticVoice([irina],'ru-RU'),null);
 assert.equal(automaticVoice([irina,svetlana],'ru-RU'),svetlana);
 assert.deepEqual(availableVoices([irina],'en-US'),[]);
});

test('the first spoken clause can start earlier without splitting money amounts',()=>{
 const phrase='Проверю настройку голосового режима, и ';
 assert.equal(speechReady(phrase,false,true),phrase.indexOf(',')+1);
 assert.equal(speechReady(phrase,false,false),0);
 assert.equal(speechReady('Получилась итоговая сумма 125, ',false,true),0);
});

test('canonical speech reconciliation keeps full matching phrases and preserves changed numbers and negation',()=>{
 for(const greeting of ['Привет!','Merhaba!','مرحبا!','こんにちは！']){
  const plan=reconcileSpeech(greeting+' Новый факт.',[],greeting);
  assert.equal(plan.keepCurrent,true);assert.equal(plan.remaining,'Новый факт.');
 }
 assert.equal(reconcileSpeech('125 рублей',[], '12').keepCurrent,false);
 assert.equal(reconcileSpeech('Не отправляй 125 рублей.',['Отправляй 125 рублей.']).remaining,'Не отправляй 125 рублей.');
 const plan=reconcileSpeech('**Привет!**  🎵\nНе отправляй 125 рублей.',['Привет!'],'Отправляй 125 рублей.');
 assert.deepEqual(plan.completed,['Привет!']);assert.equal(plan.keepCurrent,false);assert.equal(plan.remaining,'Не отправляй 125 рублей.');
 assert.equal(reconcileSpeech('Привет!',['Привет!']).remaining,'');
});

test('thousands grouping is speech-equivalent while signs, decimals, words and every digit remain significant',()=>{
 for(const [before,after] of [['215000','215 000'],['215\u00a0000','215000'],['215\u202f000','215000'],['-1234567,50','-1 234 567,50']]){
  const phrase='Результат '+before+'.',canonical='Результат '+after+'. Дальше история.';
  const plan=reconcileSpeech(canonical,[phrase]);assert.deepEqual(plan.completed,[phrase]);assert.equal(plan.remaining,'Дальше история.');
  assert.equal(reconcileSpeech(canonical,[],phrase).keepCurrent,true);
 }
 for(const [before,after] of [['215000','215001'],['-215000','215000'],['1,25','125'],['12','125'],['12 34','1234'],['1 234.5','1234,5']]){
  const phrase='Результат '+before+'.',canonical='Результат '+after+'. Дальше.';
  assert.equal(reconcileSpeech(canonical,[],phrase).keepCurrent,false,before+' -> '+after);
  assert.equal(reconcileSpeech(canonical,[phrase]).remaining,canonical);
 }
 assert.equal(speechReady('Получилось 215.'),0);
 const decimal='Получилось 215.5. Продолжение';assert.equal(decimal.slice(0,speechReady(decimal)),'Получилось 215.5.');
 assert.equal(speechReady('Получилось 215.',true),15);
});

test('fast voice uses only an actually reported local voice in the selected language',()=>{
 const voices=[{name:'Ава',voiceURI:'edge:en-US-AvaMultilingualNeural',lang:'ru-RU',localService:false},
  {name:'Cloud',voiceURI:'cloud',lang:'ru-RU',localService:false},
  {name:'English local',voiceURI:'en-local',lang:'en-US',localService:true},
  {name:'Russian local',voiceURI:'ru-local',lang:'ru-RU',localService:true}];
 assert.equal(fastDeviceVoice(voices,'ru-RU').voiceURI,'ru-local');
 assert.equal(fastDeviceVoice(voices,'tr-TR'),null);assert.equal(fastDeviceVoice([],'ru-RU'),null);
});
test('recognition follows saved choice then device language independently of Russian UI',()=>{
 assert.equal(recognitionLanguage('', 'ru', 'en-US'),'en-US');
 assert.equal(recognitionLanguage('tr-TR', 'ru', 'en-US'),'tr-TR');
 assert.equal(recognitionLanguage('', '', 'de-DE'),'de-DE');
 assert.equal(recognitionLanguage('', '', ''),'ru-RU');
 assert.equal(recognitionLanguage('', 'ru', 'ja-JP'),'ja-JP');
 assert.equal(recognitionLanguage('ar-EG', 'ru', 'ja-JP'),'ar-EG');
 assert.equal(recognitionLanguage('not_a_locale!', 'ru', 'hi-IN'),'hi-IN');
 assert.equal(recognitionLanguage('', 'ru', ''),'ru-RU');
});
test('language selection includes ISO languages and additional device or voice locales',()=>{
 const choices=conversationLanguages('yue-Hant-HK',['uk-UA','ar-EG'],[{lang:'hi-IN'},{lang:'ja-JP',languages:['zh-CN','ko-KR']}]);
 const ids=choices.map(([id])=>id);
 assert.ok(ids.length>150);
 for(const id of ['ar','he','hi','bn','ta','th','zh','ja','ko','sw','am','ka','uk','pt','id','yue-Hant-HK','uk-UA','ar-EG','hi-IN','ja-JP','zh-CN','ko-KR'])assert.ok(ids.includes(id),id);
 assert.equal(new Set(ids).size,ids.length);
 assert.ok(choices.every(([id,name])=>Intl.getCanonicalLocales(id)[0]===id&&name));
});
test('only an explicit whole utterance ends the call',()=>{
 for(const text of ['Велия, закончи разговор!','Заверши разговор, пожалуйста.','Пока!','Velia, end the call.','Görüşmeyi bitir.'])assert.equal(isVoiceEndCommand(text),true,text);
 for(const text of ['Не завершай разговор','Как завершить разговор?','Она сказала пока','Объясни слово пока','Привет','Закончи рассказ','Велия, расскажи как отключиться'])assert.equal(isVoiceEndCommand(text),false,text);
});
test('long speech is bounded and preserves all plain words',()=>{
  const text=Array.from({length:200},(_,i)=>`слово${i}`).join(' ');
  const chunks=speechChunks(text);
  assert.ok(chunks.length>1);assert.ok(chunks.every(x=>x.length<=240));assert.equal(chunks.join(' '),text);
});
test('speech removes code and URLs while retaining link captions',()=>{
  const result=speechChunks('**Привет** [источник](https://example.com). ```js\nsecret();\n``` https://example.com').join(' ');
  assert.ok(result.includes('Привет источник'));assert.ok(result.includes('Код сохранён в диалоге.'));assert.ok(!result.includes('secret'));assert.ok(!result.includes('https://'));
});
test('empty reply and unclosed code are handled safely',()=>{
  assert.deepEqual(speechChunks('  '),[]);assert.deepEqual(speechChunks('```js\nprivate()'),['Код сохранён в диалоге.']);
  assert.ok(speechChunks('x'.repeat(900)).every(x=>x.length<=240));
});
test('punctuation-only streamed tails never trigger speech synthesis',()=>{
 for(const text of ['...', ' — ', ',;:', '😊!', '   .'])assert.deepEqual(speechChunks(text),[]);
 assert.deepEqual(speechChunks('125 рублей.'),['125 рублей.']);
 assert.deepEqual(speechChunks('Привет.'),['Привет.']);
});

test('voice inventory is language scoped, deduplicated and represents real voices',()=>{
 const voices=[{name:'English',lang:'en-US',voiceURI:'en'}, {name:'Russian',lang:'ru-RU',voiceURI:'ru',localService:true}, {name:'Same',lang:'ru-RU',voiceURI:'ru'}];
 assert.equal(availableVoices(voices,'ru-RU').length,1);
 assert.equal(voiceChoice(voices,'ru-RU','').voiceURI,'ru');
 assert.equal(voiceChoice(voices,'ru-RU','en').voiceURI,'en');
 assert.equal(voiceChoice(voices,'tr-TR',''),null);
 voices.push({name:'Second Russian',lang:'ru-RU',voiceURI:'ru-second'});
 assert.equal(availableVoices(voices,'ru-RU').length,2);
 assert.notEqual(voiceChoice(voices,'ru-RU','ru').voiceURI,voiceChoice(voices,'ru-RU','ru-second').voiceURI);
});
test('emoji sequences are silent while punctuation and numbers remain',()=>{
 const text='Привет! 😊 ❤️ 👩🏽‍💻 🇹🇷 1️⃣ Цена 125 рублей.';
 assert.equal(speechChunks(text).join(' '),'Привет! Цена 125 рублей.');
 assert.deepEqual(speechChunks('😊'),[]);
});
test('streaming releases complete phrases and holds code and unfinished words',()=>{
 assert.equal(speechReady('Привет! Ещё'),7);
 assert.equal(speechReady('Думаю над ответом'),0);
 assert.equal(speechReady('```js\ncode();'),0);
 assert.equal(speechReady('Хвост',true),5);
});
test('long streamed sentences start at a complete word or clause',()=>{
 const text='Могу рассказать небольшую выдуманную историю, в которой героиня нашла необычное письмо';
 assert.equal(text.slice(0,speechReady(text)),'Могу рассказать небольшую выдуманную историю,');
 const long='Это длинный ответ без точки '+('содержательное слово '.repeat(8));
 const cut=speechReady(long);assert.ok(cut>40&&cut<=121);assert.equal(long[cut-1],' ');
 assert.equal(speechReady('Незаконченное сло'),0);
});
test('real female neural speakers are distinct and multilingual without replacing a fast device default',()=>{
 const voices=[{voiceURI:'device',name:'Device',lang:'ru-RU',localService:true},
  {voiceURI:'edge:ru-RU-SvetlanaNeural',name:'Светлана',lang:'ru-RU',gender:'female',recommended:true},
  {voiceURI:'edge:en-US-EmmaMultilingualNeural',name:'Эмма',lang:'en-US',languages:['ru-RU','tr-TR'],gender:'female'},
  {voiceURI:'edge:en-US-AvaMultilingualNeural',name:'Ава',lang:'en-US',languages:['ru-RU','tr-TR'],gender:'female'}];
 assert.equal(voiceChoice(voices,'ru-RU','').voiceURI,'device');
 assert.equal(availableVoices(voices,'ru-RU').length,4);
 assert.equal(availableVoices(voices,'tr-TR').length,2);
 assert.equal(voiceChoice(voices,'ru-RU',voices[2].voiceURI).name,'Эмма');
 assert.ok(isRemoteVoice(voices[1].voiceURI));assert.equal(isRemoteVoice('edge:ru-RU-DmitryNeural'),false);
});

test('account language overrides legacy browser choice across locales',()=>{
 assert.equal(recognitionLanguage('en-US','ru','de-DE','ru'),'ru-RU');
 assert.equal(recognitionLanguage('ru-RU','ru','en-US','tr'),'tr-TR');
 assert.equal(recognitionLanguage('ru-RU','ru','en-US','ja-JP'),'ja-JP');
 assert.equal(recognitionLanguage('ru-RU','ru','en-US','zh-Hant-TW'),'zh-Hant-TW');
 assert.equal(recognitionLanguage('ar-EG','ru','en-US','bad!'),'ar-EG');
});
test('automatic voice prefers a local language match then a real available voice',()=>{
 const voices=[{voiceURI:'cloud',name:'Cloud',lang:'ja-JP',recommended:true,localService:false},
  {voiceURI:'local',name:'Local',lang:'ja-JP',localService:true},
  {voiceURI:'english-local',name:'English local',lang:'en-US',localService:true}];
 assert.equal(automaticVoice(voices,'ja-JP').voiceURI,'local');
 assert.equal(automaticVoice(voices.filter(v=>v.voiceURI!=='local'),'ja-JP').voiceURI,'cloud');
 assert.equal(automaticVoice(voices,'ar-EG'),null);
});
function mockVoiceTurn() {
 let time=0, next=0;
 const timers=new Map(), result=[], recognizer={continuous:false,stops:0,
   stop(){this.stops++;},abort(){}};
 bindRecognitionTurn(recognizer,{valid:()=>true,finish:(text,start)=>result.push({text,start}),
   incomplete:()=>result.push('incomplete'),now:()=>time,
   setTimer:(callback,delay)=>{const id=++next;timers.set(id,{callback,at:time+delay});return id;},
   clearTimer:id=>timers.delete(id)});
 function tick(target){
   for(;;){
     const task=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
     if(!task||task[1].at>target)break;
     timers.delete(task[0]);time=task[1].at;task[1].callback();
   }
   time=target;
 }
 const emit=(words)=>recognizer.onresult({results:words.map(([transcript,isFinal])=>
   Object.assign([{transcript,confidence:.95}],{isFinal}))});
 return {recognizer,tick,emit,result};
}
test('late final result does not pay the speech-end silence window twice',()=>{
 const {recognizer:r,tick,emit,result}=mockVoiceTurn();
 r.onspeechstart();tick(100);r.onspeechend();tick(400);emit([['Первый ответ',true]]);
 tick(549);assert.equal(r.stops,0);
 tick(550);assert.equal(r.stops,1);
 r.onend();r.onend();
 assert.deepEqual(result,[{text:'Первый ответ',start:{kind:'speech_end',at:100}}]);
});
test('resumed speech cancels the old deadline and the new stable final settles',()=>{
 const {recognizer:r,tick,emit,result}=mockVoiceTurn();
 tick(100);r.onspeechend();emit([['На пятницу',true]]);
 tick(400);r.onspeechstart();emit([['На пятницу',true],['нет',false]]);
 tick(630);r.onspeechend();tick(1150);assert.equal(r.stops,0);
 emit([['На пятницу',true],['нет, на субботу',true]]);
 tick(1249);assert.equal(r.stops,0);tick(1250);assert.equal(r.stops,1);r.onend();
 assert.deepEqual(result,[{text:'На пятницу нет, на субботу',start:{kind:'speech_end',at:630}}]);
});
test('no speech-end event keeps the safer timer and records final-result timing',()=>{
 const {recognizer:r,tick,emit,result}=mockVoiceTurn();
 tick(200);emit([['да',true],['да',true]]);tick(1199);assert.equal(r.stops,0);
 tick(1200);assert.equal(r.stops,1);r.onend();
 assert.deepEqual(result,[{text:'да да',start:{kind:'final_result',at:200}}]);
});
test('voice telemetry separates recognition, text buffering, and playback without conversation data',()=>{
 const timing={start:{kind:'final_result',at:100},recognized:250,firstText:500,model:'quantum',text:'private speech'};
 assert.deepEqual(voiceLatencyEvent(timing,{now:830,requested:625,clock:'media'}),{
   event:'voice_latency_v2',model:'quantum',clock:'media',start_kind:'final_result',
   recognition_ms:150,first_text_ms:400,speech_request_ms:525,first_audio_ms:730});
 assert.equal(voiceLatencyEvent({...timing,start:null},{now:830,requested:625,clock:'media'}),null);
 assert.equal(voiceLatencyEvent(timing,{now:830,requested:490,clock:'media'}),null);
});

test('a resumed turn cannot submit stale final words without a new final event',()=>{
 const {recognizer:r,tick,emit,result}=mockVoiceTurn();
 tick(100);r.onspeechend();emit([['На пятницу',true]]);
 tick(300);r.onspeechstart();tick(600);r.onspeechend();
 tick(1150);assert.equal(r.stops,0);r.onend();
 assert.deepEqual(result,['incomplete']);
});


test('Signature keeps a short multi-sentence reply in one continuous WAV job',()=>{
 const text='Привет, Сергей! Система работает. Всё готово.';
 assert.deepEqual(signatureSpeechChunks(text),[text]);
 const long=Array(20).fill('Это полноценное предложение.').join(' ');
 const chunks=signatureSpeechChunks(long);
 assert.ok(chunks.length>1);
 assert.ok(chunks.every(s=>s.length<=240));
 assert.equal(chunks.join(' '),long);
});

test('Signature keeps engines warm only in an active visible recent call',()=>{
 const call={active:true,visible:true,open:true,selected:'voxcpm2:velia-signature-01',lastActivity:1000,now:46000};
 assert.equal(signatureWarmAllowed(call),true);
 for(const change of [{active:false},{visible:false},{open:false},{selected:'edge:ru-RU-SvetlanaNeural'},{now:181000}])
   assert.equal(signatureWarmAllowed({...call,...change}),false);
 assert.equal(signatureWarmAllowed({...call,now:181000,lastActivity:180000}),true);
});

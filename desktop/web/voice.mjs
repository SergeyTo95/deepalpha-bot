import {tinyAsrSupported,tinyAsrPreferred,setTinyAsrPreferred,tinyAsrError,TINYASR_NOTICE,transcribeTinyAudio,tinyLanguage} from './tinyasr-local.mjs';
import {signaturePCMChannel} from './signature-pcm-channel.mjs';
import {canStreamAudio,attachAudioStream,trackPlaybackStatus,createPreparedAudioPlayer,createAdaptivePCMPlayer,createSignatureContext,signatureContextRunning} from './speech-audio.mjs';
import {createSpeechChannel,prefetchDepth} from './voice-channel.mjs';
import {canRecord,createVoiceCapture} from './voice-capture.mjs';
import {createLiveTurnCapture,liveTurnSupported} from './voice-turn-live.mjs';
import {polishVoiceReply,preferVoiceTranscript,pronounceSpeech,sentenceBoundary,speechIdentity} from './voice-text.mjs';
// Every choice represents an actual engine voice, never a renamed pitch alias.
const REMOTE_FIRST_AUDIO_MS = 4500;
const RECOGNITION_FINAL_GRACE_MS = 450;
const RECOGNITION_FINAL_SETTLE_MS = 100;
const RECOGNITION_IDLE_MS = 1000;
const IRINA_VOICE = 'piper:irina';
const SIGNATURE_VOICE = 'voxcpm2:velia-signature-01';
const SIGNATURE_TIMEOUT_MS = 420000;
// MOSS PCM playback uses adaptive prebuffering; the gateway supports old WAV workers.
const SIGNATURE_STREAMING_ENABLED = true;
const SIGNATURE_WARM_INTERVAL_MS = 45000;
const SIGNATURE_WARM_IDLE_MS = 180000;
export function signatureWarmAllowed({active,visible,open,selected,lastActivity,now}) {
  return active&&visible&&open&&selected===SIGNATURE_VOICE&&now-lastActivity<SIGNATURE_WARM_IDLE_MS;
}
const REMOTE_VOICES = new Set([IRINA_VOICE,SIGNATURE_VOICE,'speechkit:jane','speechkit:omazh','speechkit:marina',
 'edge:ru-RU-SvetlanaNeural','edge:en-US-EmmaMultilingualNeural','edge:en-US-AvaMultilingualNeural']);
export const isRemoteVoice = uri => REMOTE_VOICES.has(uri);
const LANGUAGES=[['ru-RU','Русский'],['en-US','English'],['tr-TR','Türkçe'],['de-DE','Deutsch'],['fr-FR','Français'],['es-ES','Español']];
// ISO 639-1 language choices plus every locale advertised by the device/voices.
// An entry is a selection, not a promise that the browser can recognize it.
const LANGUAGE_CODES='aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu'.split(' ');
function canonicalLanguage(value) {
 try {return Intl.getCanonicalLocales(String(value||'').trim().replace(/_/g,'-'))[0]||'';}catch{return '';}
}
export function conversationLanguages(current='',devices=[],voices=[]) {
 const choices=new Map(LANGUAGES), names=typeof Intl.DisplayNames==='function'?new Intl.DisplayNames(['ru'],{type:'language'}):null;
 for(const tag of [...LANGUAGE_CODES,...devices,current,...voices.flatMap(v=>[v.lang,...(v.languages||[])])]){
  const id=canonicalLanguage(tag);if(id&&!choices.has(id))choices.set(id,names?.of(id)||id);
 }
 return [...choices].sort((a,b)=>a[1].localeCompare(b[1],'ru'));
}
export function recognitionLanguage(saved, page, device, account='') {
  const language=canonicalLanguage(account)||canonicalLanguage(saved)||canonicalLanguage(page)||canonicalLanguage(device)||'ru-RU';
  return LANGUAGES.find(([id])=>id.toLowerCase()===language.toLowerCase())?.[0]
    || LANGUAGES.find(([id])=>id.split('-')[0]===language.toLowerCase())?.[0] || language;
}
// Drop only empty recognition output or explicit non-speech markers. Ordinary
// short words, numbers and low-confidence results can be valid user replies.
export function hasRecognizedSpeech(text) {
 const value=String(text||'').trim();
 if(!/[\p{L}\p{N}]/u.test(value))return false;
 return !/^(?:\[(?:noise|music|silence|background noise|inaudible|unintelligible|шум|музыка|тишина|неразборчиво)\]\s*)+$/iu.test(value);
}
// Keep accepting final results after stop(): the browser may finalize captured
// audio asynchronously. Never submit an interim hypothesis or a truncated turn.
export function bindRecognitionTurn(r,{valid,finish,incomplete,speechEnded=()=>{},transcript=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,now=()=>performance.now()}) {
  let final='',interim='',idleTimer=null,endTimer=null,stopping=false,closed=false,speaking=false,speechEndAt=null,finalAt=null;
  const alive=()=>!closed&&valid();
  function cancel(){closed=true;clearTimer(idleTimer);clearTimer(endTimer);}
  function scheduleStop(){
    clearTimer(idleTimer);
    if(!alive()||stopping||speaking||!final.trim()||finalAt===null||interim.trim())return;
    // Older recognizers may return final text before signalling the end of speech.
    // Keep the original silence floor, without waiting another full grace
    // period when a final result arrives late after the browser ended speech.
    const current=now();
    const delay=speechEndAt===null?RECOGNITION_IDLE_MS:Math.ceil(Math.max(
      0,speechEndAt+RECOGNITION_FINAL_GRACE_MS-current,
      finalAt+RECOGNITION_FINAL_SETTLE_MS-current));
    idleTimer=setTimer(()=>{
      if(!alive())return;
      stopping=true;
      endTimer=setTimer(()=>{if(!alive())return;cancel();incomplete();r.abort?.();},2000);
      try{r.stop();}catch{cancel();incomplete();r.abort?.();}
    },delay);
  }
  r.onresult=e=>{
    if(!alive())return;
    clearTimer(idleTimer);const priorFinal=final,hadInterim=!!interim.trim();final='';interim='';
    // One-shot engines can still return several independent result slots.
    // Keep them all; collapse only a demonstrably cumulative revision.
    const results=Array.from(e.results);
    for(const [index,result] of results.entries()){
      const text=preferVoiceTranscript(result);
      if(!text)continue;
      if(result.isFinal){
        const previous=final.trim();
        const expandedLater=text===previous&&results.slice(index+1).some(next=>next.isFinal&&preferVoiceTranscript(next).startsWith(previous+' '));
        if(r.continuous===false&&previous&&(expandedLater||text.startsWith(previous+' ')))final=text+' ';
        else final+=text+' ';
      }else interim+=text+' ';
    }
    if(!final.trim()||interim.trim())finalAt=null;
    else if(finalAt===null||priorFinal!==final||hadInterim)finalAt=now();
    transcript({final:final.trim(),interim:interim.trim()});
    scheduleStop();
  };
  r.onspeechstart=()=>{if(alive()){speaking=true;speechEndAt=null;finalAt=null;clearTimer(idleTimer);}};
  r.onspeechend=()=>{if(alive()){speaking=false;speechEndAt??=now();speechEnded();scheduleStop();}};
  r.onend=()=>{
    if(!alive())return;
    cancel();
    if(interim.trim()||(final.trim()&&finalAt===null)){incomplete();return;}
    const start=speechEndAt!==null?{kind:'speech_end',at:speechEndAt}:
      finalAt!==null?{kind:'final_result',at:finalAt}:null;
    finish(final.trim(),start);
  };
  return cancel;
}
function addRecognitionHints(recognizer, language) {
  if (!('phrases' in recognizer) || typeof window.SpeechRecognitionPhrase !== 'function') return;
  const assistant = language.split('-')[0] === 'ru' ? 'Велия' : 'Velia';
  try {
    recognizer.phrases = [assistant, 'Velyon Core', 'Agentix', 'Railway', 'Creem', 'GitHub']
      .map(phrase => new window.SpeechRecognitionPhrase(phrase, 3));
  } catch {
    // Browser recognition remains available without contextual biasing.
  }
}
export function isVoiceEndCommand(text) {
  const phrase=String(text||'').toLowerCase().replace(/ё/g,'е').replace(/[^\p{L}\p{N}\s]/gu,' ').replace(/\s+/g,' ').trim()
    .replace(/^(?:велия|веля|velia)\s+/,'').replace(/^(?:пожалуйста|please)\s+/,'').replace(/\s+(?:пожалуйста|please)$/,'');
  return /^(?:заверши(?:ть)? (?:разговор|звонок)|законч(?:и|им) (?:разговор|звонок)|давай закончим(?: разговор)?|давай завершим(?: разговор)?|отключи(?:сь| разговор)|выключи голосовой (?:режим|разговор)|пока|спасибо пока|end (?:the )?(?:call|conversation)|hang up|goodbye|görüşmeyi bitir|aramayı bitir|auf wiedersehen|beende das gespräch|termine la conversation|au revoir|termina la conversación|adiós)$/.test(phrase);
}
export function availableVoices(voices, language) {
 const code=language.toLowerCase().split('-')[0], seen=new Set();
 return voices.filter(v=>[v.lang,...(v.languages||[])].some(lang=>lang?.toLowerCase().split('-')[0]===code) && v.voiceURI && !seen.has(v.voiceURI) && seen.add(v.voiceURI))
   .sort((a,b)=>Number(isRemoteVoice(a.voiceURI))-Number(isRemoteVoice(b.voiceURI))||Number(!!b.recommended)-Number(!!a.recommended)||Number(b.gender==='female')-Number(a.gender==='female')||Number(!!b.localService)-Number(!!a.localService)||a.name.localeCompare(b.name));
}
export function fastDeviceVoice(voices,language) {
 return availableVoices(voices,language).find(v=>!isRemoteVoice(v.voiceURI)&&v.localService===true)||null;
}
export function automaticVoice(voices, language) {
 return fastDeviceVoice(voices,language)||availableVoices(voices,language).find(v=>v.voiceURI!==IRINA_VOICE&&v.voiceURI!==SIGNATURE_VOICE)||null;
}
export function voiceChoice(voices, language, uri) {
 return voices.find(v=>v.voiceURI===uri)||availableVoices(voices,language)[0]||null;
}
export function speechReady(text, final=false, first=false) {
 if(final)return text.length;
 if(text.includes('```'))return 0;
 const boundary=sentenceBoundary(text);
 if(boundary)return boundary;
 // Start at a complete clause/word rather than wait for a long sentence.
 const clause=/[,;:](?=\s)/g;let next;
 while((next=clause.exec(text))){
  if(first&&next.index>=28&&next[0]===','&&!/\d$/u.test(text.slice(0,next.index)))return next.index+1;
  if(next.index>=40)return next.index+1;
 }
 if(text.length>=120){const cut=text.lastIndexOf(' ',120);if(cut>=40)return cut+1;}
 return 0;
}
// Keep spoken replies short enough for device speech engines without changing chat text.
export function speechChunks(text, limit = 240) {
  const clean = String(text || '').replace(/```[\s\S]*?(?:```|$)/g, ' Код сохранён в диалоге. ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' Изображение в диалоге. ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/https?:\/\/\S+/g, 'ссылка в диалоге')
    .replace(/[0-9#*]\uFE0F?\u20E3/g, '').replace(/[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}\u200D\uFE0F\u20E3]/gu,'')
    .replace(/^[ \t]*[>#*]+[ \t]*/gm, '').replace(/[*`_]/g, '').replace(/\s+/g, ' ').trim();
  const chunks = []; let rest = clean;
  while (rest.length > limit) {
    const slice = rest.slice(0, limit + 1);
    let cut = Math.max(slice.lastIndexOf('. '), slice.lastIndexOf('! '), slice.lastIndexOf('? '), slice.lastIndexOf('; '));
    cut = cut >= limit / 3 ? cut + 1 : slice.lastIndexOf(' ');
    if (cut < 1) cut = limit;
    chunks.push(rest.slice(0, cut).trim()); rest = rest.slice(cut).trim();
  }
  if (rest) chunks.push(rest);
  return chunks.filter(part=>/[\p{L}\p{N}]/u.test(part));
}

// Compare the speech the listener actually received/receives, rather than the
// raw cursor that also includes unsaid, prefetched draft paragraphs.
export function signatureSpeechChunks(text) { return speechChunks(text, 240); }

export function reconcileSpeech(text, completed=[], current='') {
 const canonical=speechChunks(text).join(' '),identity=speechIdentity(canonical),retained=[];let cursor=0;
 const take=part=>{
  const phrase=speechIdentity(speechChunks(part).join(' ')).key,rest=identity.key.slice(cursor);
  if(!phrase||!rest.startsWith(phrase)||rest.length>phrase.length&&rest[phrase.length]!==' ')return false;
  cursor+=phrase.length;if(identity.key[cursor]===' ')cursor++;return true;
 };
 for(const part of completed){if(!take(part))break;retained.push(part);}
 const keepCurrent=retained.length===completed.length&&!!current&&take(current);
 return {canonical,completed:retained,keepCurrent,remaining:canonical.slice(cursor?identity.ends[cursor-1]:0).trim()};
}

export function voiceLatencyEvent(latency,{now,requested,clock}) {
  if(!latency||latency.firstText===null||!latency.start)return null;
  const {recognized,firstText,start,model}=latency;
  if(![start.at,recognized,firstText,requested,now].every(Number.isFinite)
      ||start.at>recognized||recognized>firstText||firstText>requested||requested>now
      ||now-start.at>180000)return null;
  return {event:'voice_latency_v2',model,clock,start_kind:start.kind,
    recognition_ms:Math.round(recognized-start.at),
    first_text_ms:Math.round(firstText-start.at),
    speech_request_ms:Math.round(requested-start.at),
    first_audio_ms:Math.round(now-start.at)};
}

// The existing voice status also says 'listening' while a manual recorder
// awaits a button press. The portrait must never claim the mic is on then.
export function voiceMascotPhase(phase,{dialogOpen=false,active=false,muted=false,capturing=false,nativeOpen=false,working=false}={}){
  if(phase==='speaking')return phase;
  if(!dialogOpen)return 'idle';
  if(phase==='listening')return active&&!muted&&(capturing||nativeOpen)?'listening':'idle';
  if(phase==='thinking')return working?'thinking':'connecting';
  return phase==='paused'||phase==='error'?phase:'idle';
}

export function setupVoice({send, busy, toast, onPresentation=()=>{}, mountPortrait=()=>{}, interrupt = () => {}, modelName = () => 'VELIA FLASH', accountLanguage = () => '', voiceReplyPrice = () => null, insertDraft=()=>{}, localPilot=()=>false, localTranscribe=transcribeTinyAudio}) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  const localInput=()=>localPilot()&&tinyAsrPreferred();
  let draftOnly=false,localManual=false;
  try{localManual=localStorage.getItem('velia-tinyasr-manual-v1')==='1';}catch{}
  const localAuto=()=>localInput()&&!localManual;
  const automaticUnavailable='Автопаузы недоступны. Попробуй снова или включи ручное завершение в настройках. Аудио не отправлялось в облако.';
  let recognition = null, active = false, pending = false, epoch = 0, timer = null, speechEpoch = 0, recognitionFailures = 0, micMuted=false;
  let speechTimer = null, currentUtterance = null, deferredAnswer = null, waitingTimer = null, cancelRecognitionTurn=()=>{}, speechPaused = false, resumeWhenVisible=false;
  let catalogLoaded=false,catalogRequest=null,signatureOnly=false,signatureReady=false,remoteVoices=[],remoteAudio=null,remoteAbort=null,remoteURL=null,remoteStream=null,releasePlaybackStatus=null;
  const audioJobs=new Set();
  let portraitLevelTimer=null;
  const showPortrait=(phase,level=0)=>{try{onPresentation(phase,level);}catch{}};
  const stopPortraitLevel=()=>{clearInterval(portraitLevelTimer);portraitLevelTimer=null;};

  const preparedPlayer=createPreparedAudioPlayer();let playbackSerial=0,channelEnabled=false,answerChannel=null,readyMs=1000,playingPart=null;
  let recordingStopAt=null,latency=null,speechFlow=null,deviceFallback=null,recordingMode=!Recognition,recordingEnabled=false,captureBusy=false;
  let recognitionHintsEnabled=true, smartAllowed=false, smartPreferred=true, smart=null, smartStarting=false;
  try {smartPreferred=localStorage.getItem('velia-smart-pauses')!=='0';} catch {}
  const smartSettings=new Set();
  function refreshSmartSettings(){
    for(const control of smartSettings){
      if(!control.panel.isConnected){smartSettings.delete(control);continue;}
      control.panel.hidden=!smartAllowed;
      control.checkbox.checked=smartPreferred;
    }
  }
  function closeSmart(){
    const old=smart;smart=null;old?.close();
    if(old)recordingMode=!Recognition;
  }
  function fallBackSmart(){
    if(!smart)return;
    closeSmart();capture.cancel();captureBusy=false;
    if(!active||document.hidden)return;
    if(localInput()){
      recordingMode=true;active=false;status(automaticUnavailable,'error');return;
    }
    toast(Recognition?'Умные паузы недоступны. Повтори фразу: включено обычное распознавание.':'Умные паузы недоступны. Можно записать реплику вручную.');
    listen();
  }
  function reportFlow(outcome){
    if(!speechFlow||speechFlow.reported)return;
    speechFlow.reported=true;
    if(!speechFlow.segments&&!speechFlow.pauses&&!speechFlow.corrections&&!speechFlow.interruptions)return;
    const count=value=>Math.min(500,Math.max(0,Math.round(value))),ms=value=>Math.min(600000,Math.max(0,Math.round(value)));
    const event={event:'voice_flow',model:speechFlow.model,outcome,
      segments:count(speechFlow.segments),corrections:count(speechFlow.corrections),interruptions:count(speechFlow.interruptions),pauses:count(speechFlow.pauses),
      max_gap_ms:ms(speechFlow.maxGap),max_synthesis_ms:ms(speechFlow.maxSynthesis)};
    fetch('/web-api/v1/voice/events',{method:'POST',credentials:'same-origin',keepalive:true,
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(event)}).catch(()=>{});
  }
  function recordPlayback(uri,requested,now){
    if(latency?.reported)return;
    const event=voiceLatencyEvent(latency,{now,requested,clock:isRemoteVoice(uri)?'media':'device'});
    if(!event)return;
    latency.reported=true;
    fetch('/web-api/v1/voice/events',{method:'POST',credentials:'same-origin',keepalive:true,
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(event)}).catch(()=>{});
  }
  let voiceLanguage='';try{voiceLanguage=canonicalLanguage(localStorage.getItem('velia-voice-language'));}catch{}
  const chosenLanguage=()=>voiceLanguage||recognitionLanguage('',document.documentElement.lang,navigator.language,accountLanguage());
  let language=chosenLanguage(), voiceURI='', rate=1;
  try {voiceURI = localStorage.getItem('velia-voice-mode')==='manual'?(localStorage.getItem('velia-voice-uri')||''):''; rate = Number(localStorage.getItem('velia-voice-rate')) || 1;} catch {}
  rate = Math.max(.7, Math.min(1.4, rate));
  const node = (tag, text, cls) => {const n = document.createElement(tag); if(text)n.textContent=text;if(cls)n.className=cls;return n;};
  const dialog = node('dialog', '', 'voice-dialog'); dialog.setAttribute('aria-labelledby','voice-title');
  const title = node('h2', 'Разговор с Велией'); title.id='voice-title';
  const modelLabel = node('p', '', 'voice-model');
  const show = (options={}) => { draftOnly=options.draftOnly===true;syncLanguage(); if(!(draftOnly&&localInput())){if(effectiveURI()===SIGNATURE_VOICE){preparedPlayer.warm();warmSignature();} unlockSignature();} const fee=voiceReplyPrice();modelLabel.textContent = modelName()+((fee==='0.10'||fee==='0.20')?(document.documentElement.lang.startsWith('ru')?' · '+fee+' токена за ответ':' · '+fee+' credits / reply'):''); loadCatalog(); if(!dialog.open){setCallSettings(false);dialog.showModal();}if(!active)begin(); };
  const state = node('p', 'Подключаю микрофон…', 'voice-status'); state.setAttribute('role','status');
  let cloudNoticeSeen=false;
  try{cloudNoticeSeen=localStorage.getItem('velia-call-cloud-notice')==='1';}catch{}
  const cloudDisclosure='В облачном режиме умные паузы и ручная запись отправляют готовую реплику для распознавания.';
  const callNotice=node('div','','voice-first-notice');callNotice.hidden=true;
  const dismissNotice=node('button','Понятно');
  function markNoticeSeen(){cloudNoticeSeen=true;callNotice.hidden=true;try{localStorage.setItem('velia-call-cloud-notice','1');}catch{}}
  dismissNotice.onclick=()=>{markNoticeSeen();callSettingsButton.focus();};
  callNotice.append(node('p',cloudDisclosure),dismissNotice);
  const transcript=node('p','','voice-transcript');transcript.hidden=true;transcript.setAttribute('aria-label','Распознанная реплика');
  const showTranscript=({final='',interim=''})=>{transcript.textContent=[final,interim].filter(Boolean).join(' ');transcript.hidden=!transcript.textContent;transcript.dataset.interim=String(!!interim);};
  const orb = node('div', 'V', 'voice-orb'); orb.setAttribute('aria-hidden','true');
  try{mountPortrait(orb);}catch{}
  const close=node('button','Завершить разговор','voice-end');close.setAttribute('aria-label','Завершить разговор');close.title='Завершить разговор';
  const callSettingsButton=node('button','⚙','voice-call-settings-toggle');
  callSettingsButton.setAttribute('aria-label','Настройки разговора');
  callSettingsButton.setAttribute('aria-controls','voice-call-settings');
  const callSettings=node('div','','voice-call-settings');callSettings.id='voice-call-settings';
  function setCallSettings(open){callSettings.hidden=!open;callSettingsButton.setAttribute('aria-expanded',String(open));}
  setCallSettings(false);
  callSettingsButton.onclick=()=>setCallSettings(callSettings.hidden);
  const reconnect=node('button','Повторить подключение','voice-reconnect');reconnect.hidden=true;reconnect.onclick=()=>begin();
  const mute=node('button','Выключить микрофон','voice-mute');mute.hidden=true;
  function syncMute(){mute.textContent=micMuted?'Включить микрофон':'Выключить микрофон';mute.setAttribute('aria-label',mute.textContent);mute.setAttribute('aria-pressed',String(micMuted));mute.title=mute.textContent;mute.dataset.muted=String(micMuted);}
  mute.onclick=()=>{
    if(!active)return;
    micMuted=!micMuted;syncMute();
    if(micMuted){
      clearTimeout(timer);smart?.detach();capture.cancel();captureBusy=false;showTranscript({});cancelRecognitionTurn();const old=recognition;recognition=null;old?.abort();
      if(!pending&&!currentUtterance)status('Микрофон выключен. Нажми «Включить микрофон», чтобы продолжить.','paused');
    }else if(!pending&&!currentUtterance)listen();
  };
  const record=node('button','Записать реплику','voice-record');record.hidden=true;
  const nativeInput=node('button','Автоматическое распознавание','voice-native');nativeInput.hidden=true;
  nativeInput.onclick=()=>{if(pending||currentUtterance)return;const muted=micMuted;stop();recordingMode=false;if(dialog.open)begin(true,muted);};
  const capture=createVoiceCapture({
    localTranscribe:(blob,{language,signal})=>localTranscribe(blob,{language,signal,onProgress:(stage)=>{if(active&&!micMuted&&captureBusy)status(stage==='loading'?'Загружаю локальную модель…':'Распознаю на устройстве…','thinking');}}),
    streamOpened:stream=>smart?.attach(stream),
    streamClosed:()=>smart?.detach(),
    changed:recording=>{syncInputControls();if(recording&&active&&!micMuted)status(smart?'Слушаю тебя…':localInput()&&draftOnly?'Говори. Нажми «Вставить в сообщение», когда закончишь.':'Говори. Нажми «Отправить реплику», когда закончишь.','listening');},
    ready:text=>{
      captureBusy=false;const at=recordingStopAt;recordingStopAt=null;
      if(!active||micMuted)return;
      if(!hasRecognizedSpeech(text)){
        showTranscript({});
        status('Не разобрала речь. Повтори реплику.','listening');
        if(smart)later(epoch,350);
        return;
      }
      showTranscript({final:text});
      if(draftOnly&&localInput()){endCall();dialog.close();insertDraft(text);return;}
      acceptTurn(text,epoch,at===null?null:{kind:'record_stop',at});
    },
    error:code=>{captureBusy=false;if(!active)return;if(smart){
      if(localInput()){
        if(['local_empty','empty','too_long','too_large'].includes(code)){
          status(code==='too_long'||code==='too_large'?'Реплика слишком длинная, не отправлена. Попробуй короче.':'Не разобрала речь. Повтори реплику.','listening');
          later(epoch,400);return;
        }
        closeSmart();capture.cancel();recordingMode=true;active=false;
        status(code==='permission'?'Разреши микрофон в настройках сайта.':tinyAsrError(code),'error');return;
      }else{fallBackSmart();return;}
    }if(localInput()&&String(code).startsWith('local_')){status(tinyAsrError(code),'listening');return;}status(({permission:'Разреши микрофон в настройках сайта.',too_long:'Запись длиннее 45 секунд. Повтори реплику короче.',too_large:'Запись слишком большая. Повтори реплику короче.',limit:'Лимит распознавания исчерпан. Попробуй позже.',empty:'Запись пуста. Повтори реплику.',timeout:'Распознавание задержалось. Повтори запись.',unavailable:'Сервис распознавания сейчас недоступен.'})[code]||'Не удалось распознать запись. Повтори реплику.','listening');}
  });
  function finishCapturedTurn(){
    if(!active||micMuted||!capture.recording)return;
    recordingStopAt=performance.now();status('Распознаю запись…','thinking');capture.finish();
  }
  record.onclick=()=>{
    if(pending||currentUtterance||micMuted)return;
    if(capture.recording){finishCapturedTurn();return;}
    if(captureBusy)return;
    recordingMode=true;if(!active)begin();if(!active)return;
    clearTimeout(timer);cancelRecognitionTurn();const old=recognition;recognition=null;old?.abort();
    showTranscript({});recordingStopAt=null;captureBusy=true;status('Подключаю микрофон…','thinking');void capture.start(language,{reuse:!!smart,local:localInput()});
  };
  const resumeSpeech=node('button','Продолжить озвучку','voice-resume');resumeSpeech.hidden=true;
  resumeSpeech.onclick=()=>{if(!active||!speechPaused)return;speechPaused=false;resumeSpeech.hidden=true;unlockSignature();speechEpoch++;pumpStream();};
  const interruptButton=node('button','Перебить','voice-interrupt');interruptButton.hidden=true;
  interruptButton.onclick=()=>{
    if(!active||interruptButton.hidden)return;
    const requestPending=pending;
    pending=false;
    epoch++;
    speechEpoch++;
    if(speechFlow)speechFlow.interruptions++;
    reportFlow('cancelled');
    speechFlow=null;
    latency=null;
    deferredAnswer=null;
    streamQueue=[];
    streamDone=false;
    streamBlocked=false;
    speechPaused=false;
    resumeSpeech.hidden=true;
    currentSpeech='';
    currentUtterance=null;
    clearTimeout(waitingTimer);
    clearTimeout(speechTimer);
    cancelAudio();
    synth?.cancel();
    showPortrait('idle');
    if(requestPending)interrupt();
    if(busy())status('Завершаю текущий ответ…','thinking');
    listen();
  };
  const voiceSelectors=new Set(), speechTests=new Set();
  const choices = () => signatureOnly?remoteVoices.filter(v=>v.voiceURI===SIGNATURE_VOICE):availableVoices([...remoteVoices,...(synth?.getVoices()||[])],language);
  const effectiveURI = () => signatureOnly?SIGNATURE_VOICE:voiceURI || automaticVoice([...remoteVoices,...(synth?.getVoices()||[])],language)?.voiceURI || '';
  function syncLanguage(){const next=chosenLanguage();if(next!==language){const reopen=dialog.open,muted=micMuted;stop();language=next;refreshVoices();if(reopen)begin(false,muted);}else refreshVoices();}
  const canSpeak = () => signatureOnly?signatureReady:!!synth || isRemoteVoice(effectiveURI());
  function refreshVoices(){
    const list=choices();
    if(signatureOnly){voiceURI=SIGNATURE_VOICE;rate=1;}else if(voiceURI&&!list.some(v=>v.voiceURI===voiceURI)&&(!isRemoteVoice(voiceURI)||catalogLoaded))voiceURI='';
    for(const select of voiceSelectors){if(!select.isConnected&&select.dataset.mounted){voiceSelectors.delete(select);continue;}select.replaceChildren();if(!signatureOnly){const def=node('option','Автоматически'+(automaticVoice(list,language)?' — '+automaticVoice(list,language).name:''));def.value='';select.append(def);}for(const v of list){const o=node('option',v.name+' · '+(v.languages?'Мультиязычный':v.lang)+(isRemoteVoice(v.voiceURI)?' · Онлайн':'')+(v.gender==='female'?' · Женский':''));o.value=v.voiceURI;select.append(o);}select.value=voiceURI;select.dataset.mounted='true';}
    for(const b of speechTests) b.disabled=!canSpeak();
  }
  async function loadCatalog(){if(catalogRequest)return catalogRequest;catalogRequest=(async()=>{try{const response=await fetch('/web-api/v1/voice/voices',{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(5000)});if(!response.ok)return;const data=await response.json();catalogLoaded=true;signatureOnly=data.signature_only===true;signatureReady=data.signature_ready===true;if(signatureOnly){voiceURI=SIGNATURE_VOICE;rate=1;deviceFallback=null;}smartAllowed=data.turn_preview===true&&canRecord()&&liveTurnSupported();channelEnabled=data.channel===true;recordingEnabled=data.transcription===true&&canRecord();refreshSmartSettings();syncInputControls();remoteVoices=Array.isArray(data.voices)?data.voices.filter(v=>isRemoteVoice(v.voiceURI)):[];refreshVoices();}catch{}finally{catalogRequest=null;}})();return catalogRequest;}
  function releasePlayback(){stopPortraitLevel();playbackSerial++;playingPart=null;releasePlaybackStatus?.();releasePlaybackStatus=null;remoteStream?.cancel();remoteStream=null;preparedPlayer.release();remoteAudio=null;if(remoteURL){URL.revokeObjectURL(remoteURL);remoteURL=null;}}
  let signatureContext=null;
  const signatureChannel=signaturePCMChannel();
  let signatureWorkletReady=false;
  function unlockSignature(){
    if(!SIGNATURE_STREAMING_ENABLED)return;
    const AudioContextClass=globalThis.AudioContext||globalThis.webkitAudioContext;
    if(!AudioContextClass)return;
    try{
      if(!signatureContext||signatureContext.state==='closed'){
        signatureWorkletReady=false;signatureContext=createSignatureContext(AudioContextClass);
        if(!signatureContext)return;
        const context=signatureContext;
        if(context.sampleRate===48000&&context.audioWorklet&&globalThis.AudioWorkletNode){
          context.audioWorklet.addModule('/web/signature-pcm-worklet.mjs').then(()=>{if(signatureContext===context)signatureWorkletReady=true;}).catch(()=>{});
        }
      }
      // Calling resume now, not after the catalog promise, preserves activation.
      void signatureContext.resume().catch(()=>{});
    }catch{}
  }
  let warmInterval=null,lastWarmRequest=-Infinity,lastVoiceActivity=0;
  function warmSignature(){
    if(document.hidden)return;
    const now=performance.now();if(now-lastWarmRequest<30000)return;lastWarmRequest=now;
    if(!/quantum|pro/i.test(modelName()))fetch('/web-api/v1/voice-lab/warm-flash',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:'{}',signal:AbortSignal.timeout(5000)}).catch(()=>{});
    fetch('/web-api/v1/voice-lab/warm',{method:'POST',credentials:'same-origin',cache:'no-store',
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:'{}',
      signal:AbortSignal.timeout(5000)}).catch(()=>{});
  }
  function stopSignatureKeepWarm(){clearInterval(warmInterval);warmInterval=null;}
  function refreshSignatureActivity(){lastVoiceActivity=performance.now();}
  function signatureKeepWarmTick(){
    if(signatureWarmAllowed({active,visible:!document.hidden,open:dialog.open,selected:effectiveURI(),lastActivity:lastVoiceActivity,now:performance.now()}))warmSignature();
  }
  function startSignatureKeepWarm(){
    stopSignatureKeepWarm();
    if(effectiveURI()!==SIGNATURE_VOICE)return;
    refreshSignatureActivity();signatureKeepWarmTick();
    warmInterval=setInterval(signatureKeepWarmTick,SIGNATURE_WARM_INTERVAL_MS);
  }
  function prepareMedia(){
    preparedPlayer.warm();
    unlockSignature();
    if(effectiveURI()===SIGNATURE_VOICE){signatureChannel.prepare();warmSignature();return;}
    if(effectiveURI()===IRINA_VOICE)return;
    // Starts only after a user opens voice mode; no speech text or synthesis.
    fetch('/web-api/v1/voice/prepare',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:'{}',
      signal:AbortSignal.timeout(5000)}).catch(()=>{});
  }
  function closeChannel(){answerChannel?.close();answerChannel=null;}
  function cancelPrefetch(){for(const job of [...audioJobs])if(job.controller!==remoteAbort){job.controller.abort();audioJobs.delete(job);}}
  function prepareAnswerChannel(){const uri=effectiveURI();if(channelEnabled&&globalThis.WebSocket&&isRemoteVoice(uri)&&uri!==IRINA_VOICE&&uri!==SIGNATURE_VOICE){answerChannel??=createSpeechChannel({fallback:fetchAudio});answerChannel.prepare();}}
  function cancelAudio(){for(const job of audioJobs)job.controller.abort();audioJobs.clear();remoteAbort?.abort();remoteAbort=null;closeChannel();releasePlayback();}
  async function fetchSignature(fields,signal){
    const headers={'Content-Type':'application/json','X-Velia-Request':'1'};
    const base='/web-api/v1/voice-lab/';
    const request=async(path,options={})=>{
      const response=await fetch(base+path,{credentials:'same-origin',cache:'no-store',signal,...options});
      if(!response.ok)throw Error('signature_unavailable');
      return response;
    };
    // The voice lab route checks the account allowlist and uses the stored WAV.
    // Never automatically retry POST or substitute another voice.
    const text=fields.text.normalize('NFC');
    const pcm=SIGNATURE_STREAMING_ENABLED&&await signatureContextRunning(signatureContext);
    if(signal.aborted)throw new DOMException('Aborted','AbortError');
    const contextState=['running','suspended','interrupted','closed'].includes(signatureContext?.state)?signatureContext.state:'unavailable';
    const baseLanguage=language.split('-')[0].toLowerCase();const languageHint=({en:'en_us',fr:'fr_fr',pt:'pt_br',zh:'cmn',nb:'no',fil:'tl'})[baseLanguage]||baseLanguage;
    const body={name:'VELIA VELVET',description:'Fixed reference voice',text,seed:42,cfg_value:2,inference_timesteps:8,temperature:1,use_signature:true,live_voice:true,language:'auto',language_hint:languageHint,quality:true,stream_pcm:pcm,context_state:contextState,worklet_ready:signatureWorkletReady};
    if(text.length>400)throw Error('signature_text_too_long');
    const job=await(await request('preview',{method:'POST',headers,body:JSON.stringify(body)})).json();
    if(!job.id)throw Error('signature_unavailable');
    const suffix='?id='+encodeURIComponent(job.id),deadline=Date.now()+SIGNATURE_TIMEOUT_MS;
    if(job.stream_pcm===true){
      let finished=false;
      const cancel=()=>{if(finished)return;finished=true;fetch(base+'cancel-stream'+suffix,{method:'POST',credentials:'same-origin',headers,body:'{}',keepalive:true}).catch(()=>{});};
      signal.addEventListener('abort',cancel,{once:true});
      if(signal.aborted){cancel();throw new DOMException('Aborted','AbortError');}
      return {pcm:true,cancel,async consume(player){
        let offset=0,retries=0;
        try{
          try{await signatureChannel.consume(job.id,offset,bytes=>{player.push(bytes);offset+=bytes.length;},signal);if(!offset)throw Error('empty_pcm');finished=true;return;}catch{if(signal.aborted)throw new DOMException('Aborted','AbortError');}
          while(Date.now()<deadline&&!signal.aborted){
            let response,bytes;
            try{response=await request('pcm'+suffix+'&offset='+offset);bytes=new Uint8Array(await response.arrayBuffer());retries=0;}
            catch(error){if(signal.aborted||error.message==='signature_unavailable'||++retries>3)throw error;await new Promise(r=>setTimeout(r,500));continue;}
            const next=Number(response.headers.get('X-PCM-Next'));
            if(response.headers.get('X-PCM-Sample-Rate')!=='48000'||next!==offset+bytes.length||next>4*1024*1024||bytes.length%2)throw Error('invalid_pcm');
            if(bytes.length)player.push(bytes);
            offset=next;
            if(response.headers.get('X-PCM-Final')==='1'){
              if(!offset)throw Error('invalid_pcm');
              finished=true;return;
            }
            if(!bytes.length)await new Promise(r=>setTimeout(r,250));
          }
          throw Error('signature_timeout');
        }finally{signal.removeEventListener('abort',cancel);if(!finished)cancel();}
      }};
    }
    let state=job;
    while(Date.now()<deadline){
      if(signal.aborted)throw new DOMException('Aborted','AbortError');
      if(state.state==='error')throw Error(state.error||'signature_unavailable');
      if(state.state==='done'){
        const blob=await(await request('audio'+suffix)).blob();
        if(!blob.size||blob.size>4*1024*1024)throw Error('signature_unavailable');
        return {blob};
      }
      state=await(await request('job'+suffix+'&wait=1')).json();
      if(state.state==='running')await new Promise(resolve=>setTimeout(resolve,150));
    }
    throw Error('signature_timeout');
  }
  async function fetchAudio(fields,signal){if(fields.voice===SIGNATURE_VOICE)return fetchSignature(fields,signal);const response=await fetch('/web-api/v1/voice/speech'+(canStreamAudio()?'?stream=1':''),{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Velia-Request':'1','X-Velia-Voice-Client':'playback-clock-v1'},body:JSON.stringify(fields),signal});if(!response.ok)throw Error('tts_unavailable');if(canStreamAudio()&&response.headers?.get('X-Velia-Audio-Stream')==='1'&&response.body?.getReader)return {response};const blob=await response.blob();if(blob.size>2*1024*1024)throw Error('tts_unavailable');return {blob};}
  function downloadPart(part,uri){
    const existing=[...audioJobs].find(job=>job.part===part&&job.uri===uri&&job.rate===rate&&job.epoch===speechEpoch);
    if(existing)return existing;
    const job={part,uri,rate,epoch:speechEpoch,controller:new AbortController()};audioJobs.add(job);
    job.ready=(async()=>{try{
      const fields={text:pronounceSpeech(part,language),voice:uri,rate:job.rate},started=performance.now();let audio;
      if(channelEnabled&&globalThis.WebSocket&&uri!==IRINA_VOICE&&uri!==SIGNATURE_VOICE){answerChannel??=createSpeechChannel({fallback:fetchAudio});audio=await answerChannel.request(fields,{signal:job.controller.signal,streaming:canStreamAudio()});}
      else audio=await fetchAudio(fields,job.controller.signal);
      if(audio)readyMs=.7*readyMs+.3*(performance.now()-started);
      return audio;
    }catch{return null;}})();
    return job;
  }
  function primeSignature(part){
    if(!part||audioJobs.size||document.hidden||speechPaused||streamBlocked)return;
    const job=downloadPart(part,SIGNATURE_VOICE);
    // A rejected background job must not poison the next foreground request.
    void job.ready.then(audio=>{if(!audio)audioJobs.delete(job);});
  }
  function primeNext(){
    const uri=effectiveURI();
    if(uri===SIGNATURE_VOICE){
      // The native worker allows one generation at a time. Its current PCM
      // must be complete before starting exactly one subsequent fragment.
      if(active&&currentUtterance&&playingPart?.generated&&!speechPaused&&!streamBlocked)primeSignature(streamQueue[0]);
      return;
    }
    if(uri!==SIGNATURE_VOICE&&active&&!deviceFallback&&!speechPaused&&!streamBlocked&&!document.hidden&&currentUtterance&&streamQueue.length&&isRemoteVoice(uri)){
      const remaining=playingPart?.started?(playingPart.chars/(14*rate)-(performance.now()-playingPart.started)/1000):0;
      for(const part of streamQueue.slice(0,prefetchDepth(remaining,readyMs))){if(audioJobs.size>=2)break;downloadPart(part,uri);}
    }
  }
  async function playPart(part,done,fail,onGenerated=()=>{}){
    const uri=effectiveURI(),token=speechEpoch,requested=performance.now();
    let audible=false, settled=false, startTimer;
    const speaking=playedURI=>{
      const first=!audible;
      audible=true;
      clearTimeout(startTimer);
      if(token!==speechEpoch||document.hidden||speechPaused)return;
      showPortrait('speaking',.18);
      if(!active)return;
      const now=performance.now();
      if(first&&speechFlow){
        speechFlow.segments++;
        speechFlow.maxSynthesis=Math.max(speechFlow.maxSynthesis,now-requested);
        if(speechFlow.lastEnd!==null)speechFlow.maxGap=Math.max(speechFlow.maxGap,now-speechFlow.lastEnd);
        speechFlow.lastEnd=null;
      }
      if(playingPart&&!playingPart.started)playingPart.started=now;
      recordPlayback(playedURI,requested,now);status('Велия говорит…','speaking');primeNext();
    };
    const playDevice=voice=>{
      if(!synth){fail();return;}
      const utterance=new SpeechSynthesisUtterance(pronounceSpeech(part,language));
      const delivery=++playbackSerial;
      const valid=()=>token===speechEpoch&&currentUtterance===utterance&&delivery===playbackSerial;
      utterance.lang=language;utterance.rate=rate;utterance.pitch=1;utterance.volume=1;utterance.voice=voice;
      utterance.onstart=()=>{if(valid())speaking(voice?.voiceURI||'');};
      utterance.onboundary=()=>{if(valid()&&!document.hidden&&!speechPaused)showPortrait('speaking',.38);};
      utterance.onresume=()=>{if(valid()&&!document.hidden&&!speechPaused)speaking(voice?.voiceURI||'');};
      utterance.onend=()=>{if(valid())done();};
      utterance.onerror=()=>{if(valid())fail();};
      currentUtterance=utterance;
      try{synth.speak(utterance);}catch{if(valid())fail();}
    };
    if(!signatureOnly&&(deviceFallback||!isRemoteVoice(uri))){
      playDevice(deviceFallback||voiceChoice(synth?.getVoices()||[],language,uri));
      return;
    }
    const localVoice=signatureOnly?null:fastDeviceVoice(synth?.getVoices()||[],language);
    if(uri===SIGNATURE_VOICE)status('Велия готовит ответ…','thinking');
    const job=downloadPart(part,uri);
    remoteAbort=job.controller;currentUtterance={};playingPart={chars:part.length,started:null,generated:false};
    const live=()=>!settled&&token===speechEpoch&&!job.controller.signal.aborted;
    const remoteFailed=()=>{
      if(!live())return;
      settled=true;clearTimeout(startTimer);
      cancelAudio();
      // A phrase already heard cannot be replayed automatically in another voice.
      if(uri!==SIGNATURE_VOICE&&!audible&&localVoice){
        deviceFallback=localVoice;
        playDevice(localVoice);
      }else fail();
    };
    if(localVoice&&uri!==SIGNATURE_VOICE){
      startTimer=setTimeout(()=>{if(!audible)remoteFailed();},REMOTE_FIRST_AUDIO_MS);
      job.controller.signal.addEventListener('abort',()=>clearTimeout(startTimer),{once:true});
    }
    try{
      const audio=await job.ready;
      audioJobs.delete(job);
      if(!live())return;
      if(!audio)throw Error('tts_unavailable');
      if(audio.pcm){
        if(!await signatureContextRunning(signatureContext)){audio.cancel();throw Error('audio_context_unavailable');}
        // Sample only the already-playing Velvet output, never microphone audio.
        // A parallel, unconnected analyser cannot delay, monitor or change the audible path.
        let meter=null,samples=null;
        try{meter=signatureContext.createAnalyser();meter.fftSize=512;samples=new Float32Array(meter.fftSize);}catch{meter=null;}
        let isAudible=false;
        const sample=()=>{
          if(!meter||!live()||!isAudible||document.hidden||speechPaused||signatureContext.state!=='running')return;
          try{
            meter.getFloatTimeDomainData(samples);let sum=0;
            for(const x of samples)sum+=x*x;
            showPortrait('speaking',Math.min(1,5*Math.sqrt(sum/samples.length)));
          }catch{}
        };
        const startMeter=()=>{stopPortraitLevel();if(meter&&!document.hidden)portraitLevelTimer=setInterval(sample,50);};
        const player=createAdaptivePCMPlayer(signatureContext,{worklet:signatureWorkletReady,tap:meter,
          onPlaying:()=>{if(live()){isAudible=true;speaking(uri);startMeter();}},
          onBuffering:()=>{if(live()){isAudible=false;stopPortraitLevel();if(active)status('Велия готовит ответ…','thinking');else showPortrait('idle');}}});
        remoteStream={cancel:()=>{stopPortraitLevel();player.cancel();audio.cancel();},pause:()=>{stopPortraitLevel();void signatureContext.suspend().catch(()=>{});},resume:()=>{void signatureContext.resume().then(()=>{if(live()&&isAudible){speaking(uri);startMeter();}}).catch(()=>{});}};
        await audio.consume(player);
        player.finish();
        if(live()&&playingPart){playingPart.generated=true;onGenerated();primeNext();}
        await player.drain();
        if(!live())return;
        settled=true;releasePlayback();done();return;
      }
      remoteAudio=preparedPlayer.take();
      if(!remoteAudio)throw Error('tts_unavailable');
      const delivery=++playbackSerial;
      if(audio.response){
        remoteStream=attachAudioStream(audio.response,{signal:job.controller.signal,onFailure:remoteFailed});
        remoteURL=remoteStream.url;
      }else remoteURL=URL.createObjectURL(audio.blob);
      const player=remoteAudio;
      const valid=()=>live()&&remoteAudio===player&&delivery===playbackSerial;
      releasePlaybackStatus=trackPlaybackStatus(player,{valid,speaking:()=>speaking(uri),buffering:()=>{
        if(!document.hidden&&!speechPaused){
          if(active)status('Велия готовит ответ…','thinking');else showPortrait('idle');
        }
      }});
      player.onended=()=>{
        if(!valid())return;
        settled=true;clearTimeout(startTimer);releasePlayback();done();
      };
      player.onerror=()=>{if(valid())remoteFailed();};
      player.src=remoteURL;
      if(uri===SIGNATURE_VOICE&&audio.blob&&live()&&playingPart){playingPart.generated=true;onGenerated();primeNext();}
      await player.play();
    }catch(error){if(error.name!=='AbortError')remoteFailed();}
  }
  function voiceControl(){const label=node('label','Голос Велии','voice-profile'), select=node('select');select.setAttribute('aria-label','Голос');voiceSelectors.add(select);select.onchange=()=>{const reopen=dialog.open;stop();voiceURI=select.value;save();refreshVoices();if(voiceURI===SIGNATURE_VOICE){unlockSignature();preparedPlayer.warm();warmSignature();}if(reopen)begin();};label.append(select);return label;}
  const languageLabel=node('label','Язык разговора','voice-profile'),languageSelect=node('select');languageSelect.setAttribute('aria-label','Язык разговора');
  const autoOption=node('option','Автоматически (язык аккаунта)');autoOption.value='';languageSelect.append(autoOption);
  for(const [id,name] of conversationLanguages(language,[navigator.language])){const option=node('option',name);option.value=id;languageSelect.append(option);}
  languageSelect.value=voiceLanguage;languageSelect.onchange=()=>{voiceLanguage=canonicalLanguage(languageSelect.value);try{localStorage.setItem('velia-voice-language',voiceLanguage);}catch{}syncLanguage();};languageLabel.append(languageSelect);
  const callActions=node('div','','voice-call-actions');
  callActions.append(mute,close,interruptButton,record,resumeSpeech,reconnect);
  const localControls=new Set();
  function localControl(){
    const panel=node('div','','feature-form'),label=node('label','Локальное распознавание (TinyASR, бета)'),checkbox=node('input');
    checkbox.type='checkbox';checkbox.checked=localInput();label.append(checkbox);
    panel.hidden=!localPilot();checkbox.disabled=!localInput()&&(!tinyAsrSupported()||!canRecord());
    const manualLabel=node('label','Ручное завершение реплики (резерв)'),manual=node('input');manual.type='checkbox';manual.checked=localManual;manualLabel.append(manual);manualLabel.hidden=!localInput();
    panel.append(label,manualLabel,node('p',TINYASR_NOTICE+' Велия сама определяет конец фразы. Ручной режим только как явный резерв; при ошибке запись не отправляется в облако автоматически.','feature-notice'));
    manual.onchange=()=>{const reopen=dialog.open,selected=manual.checked;stop();localManual=selected;try{localStorage.setItem('velia-tinyasr-manual-v1',selected?'1':'0');}catch{}for(const c of localControls)c.manual.checked=localManual;if(reopen)begin();};
    checkbox.onchange=()=>{const reopen=dialog.open;const selected=checkbox.checked;stop();setTinyAsrPreferred(selected);recordingMode=!Recognition;for(const c of localControls){c.checkbox.checked=localInput();c.manualLabel.hidden=!localInput();}if(reopen)begin();};
    localControls.add({panel,checkbox,manual,manualLabel});return panel;
  }
  callSettings.append(languageLabel,localControl(),nativeInput,node('p',cloudDisclosure,'feature-notice'));
  dialog.append(callSettingsButton,title,modelLabel,orb,state,transcript,callActions,callNotice,callSettings);
  document.body.append(dialog);refreshVoices();synth?.addEventListener('voiceschanged',refreshVoices);
  function syncInputControls(){
    for(const c of localControls){if(c.panel.isConnected===false){localControls.delete(c);continue;}c.panel.hidden=!localPilot();c.checkbox.checked=localInput();c.checkbox.disabled=!localInput()&&(!tinyAsrSupported()||!canRecord());c.manualLabel.hidden=!localInput();c.manual.checked=localManual;}
    const local=localInput(),canInput=recordingEnabled||local&&tinyAsrSupported()&&canRecord();
    callNotice.hidden=local||cloudNoticeSeen||!active||!recordingEnabled||!recordingMode;
    record.textContent=capture.recording?(local&&draftOnly?'Вставить в сообщение':'Отправить реплику'):(local&&draftOnly?'Диктовать сообщение':'Записать реплику');
    record.hidden=!active||!canInput||!recordingMode||!!smart||micMuted||localAuto();
    record.setAttribute('aria-label',record.textContent);record.title=record.textContent;record.dataset.recording=String(capture.recording);
    record.disabled=micMuted||pending||!!currentUtterance||captureBusy&&!capture.recording;
    nativeInput.textContent=smart?'Обычное распознавание':'Автоматическое распознавание';
    nativeInput.hidden=local||!Recognition||!recordingMode;
    nativeInput.disabled=pending||!!currentUtterance||captureBusy&&!capture.recording;
  }
  const status = (text, phase='idle') => {if(active&&micMuted&&phase==='listening'){text='Микрофон выключен. Нажми «Включить микрофон», чтобы продолжить.';phase='paused';}state.textContent=text;dialog.dataset.phase=phase;reconnect.hidden=active||phase!=='error';mute.hidden=!active;interruptButton.hidden=!active||!(pending||currentSpeech||currentUtterance||speechPaused);syncInputControls();
    const presentation=voiceMascotPhase(phase,{dialogOpen:dialog.open,active,muted:micMuted,capturing:capture.recording,
      nativeOpen:!recordingMode&&!!recognition,working:pending||!!currentSpeech||!!currentUtterance||captureBusy});
    if(presentation!=='speaking')showPortrait(presentation);
  };
  const save=()=>{try {localStorage.setItem('velia-voice-mode',voiceURI?'manual':'auto');localStorage.setItem('velia-voice-uri',voiceURI);localStorage.setItem('velia-voice-rate',String(rate));}catch{}};
  let streamText='',streamCursor=0,streamQueue=[],streamDone=false,streamBlocked=false,completedSpeech=[],currentSpeech='';
  function stop(){signatureChannel.close();stopSignatureKeepWarm();smartStarting=false;closeSmart();reportFlow('cancelled');speechFlow=null;deviceFallback=null;capture.cancel();captureBusy=false;showTranscript({});resumeWhenVisible=false;micMuted=false;syncMute();speechPaused=false;resumeSpeech.hidden=true;recognitionFailures=0;recordingStopAt=null;latency=null;cancelAudio();streamText='';streamCursor=0;streamQueue=[];streamDone=false;streamBlocked=false;completedSpeech=[];currentSpeech='';clearTimeout(waitingTimer);cancelRecognitionTurn();deferredAnswer=null;active=false;pending=false;epoch++;speechEpoch++;clearTimeout(timer);clearTimeout(speechTimer);currentUtterance=null;const old=recognition;recognition=null;old?.abort();synth?.cancel();status('Разговор завершён.');}
  function endCall(){if(!callNotice.hidden)markNoticeSeen();stop();setCallSettings(false);}
  close.onclick=()=>{endCall();dialog.close();showPortrait('idle');};dialog.addEventListener('cancel',endCall);dialog.addEventListener('close',endCall);
  function later(token, delay=0){clearTimeout(timer);timer=setTimeout(()=>{if(active&&token===epoch)listen();},delay);}
  function listen(){
    if(!active||pending||recognition||currentUtterance||speechPaused||captureBusy||document.hidden)return;
    clearTimeout(timer);
    if(micMuted){status('Микрофон выключен. Нажми «Включить микрофон», чтобы продолжить.','paused');return;}
    if(busy()){status('Подключаю микрофон…','thinking');later(epoch,50);return;}
    if(smart){
      if(!smart.ready){status('Подключаю микрофон…','thinking');return;}
      showTranscript({});recordingStopAt=null;captureBusy=true;status('Подключаю микрофон…','thinking');void capture.start(language,{reuse:true,local:localInput()});return;
    }
    if(recordingMode){status(localInput()?(draftOnly?'Диктовка на устройстве. Нажми «Диктовать сообщение».':'Локальное распознавание. Нажми «Записать реплику».'):'Нажми «Записать реплику», чтобы продолжить.','listening');return;}
    if(!Recognition)return;
    showTranscript({});
    const token=epoch, r=new Recognition();recognition=r;r.lang=language;r.interimResults=true;r.continuous=false;r.maxAlternatives=3;
    if(recognitionHintsEnabled)addRecognitionHints(r,language);
    status('Подключаю микрофон…','thinking');
    const valid=()=>active&&!micMuted&&token===epoch&&recognition===r;
    const listening=()=>{if(valid())status('Слушаю тебя…','listening');};
    r.onaudiostart=listening;
    const incomplete=()=>{if(!valid())return;recognition=null;status('Подключаю микрофон…','thinking');later(token,50);};
    cancelRecognitionTurn=bindRecognitionTurn(r,{valid,finish:finishTurn,incomplete,transcript:parts=>{listening();showTranscript(parts);}});
    r.onerror=e=>{
      if(!valid())return;
      if(e.error==='no-speech'){cancelRecognitionTurn();recognition=null;r.abort();status('Подключаю микрофон…','thinking');later(token,50);return;}
      cancelRecognitionTurn();recognition=null;r.abort();
      if(e.error==='phrases-not-supported'&&recognitionHintsEnabled){
        recognitionHintsEnabled=false;
        later(token,0);
        return;
      }
      const recoverable=['network','aborted'].includes(e.error), attempt=++recognitionFailures;
      // Report only a bounded error code; never send speech or audio diagnostics.
      const code=['network','aborted','not-allowed','service-not-allowed','audio-capture','language-not-supported'].includes(e.error)?e.error:'unknown';
      fetch('/web-api/v1/voice/events',{method:'POST',credentials:'same-origin',keepalive:true,
        headers:{'Content-Type':'application/json','X-Velia-Request':'1'},
        body:JSON.stringify({event:'recognition_error',code,attempt:Math.min(attempt,3)})}).catch(()=>{});
      if(recoverable&&attempt<=2){status('Восстанавливаю распознавание. Повтори фразу после подключения…','thinking');later(token,attempt*750);return;}
      if(recordingEnabled&&(recoverable||['language-not-supported','service-not-allowed'].includes(e.error))){
        recordingMode=true;
        listen();
        return;
      }
      active=false;status(({ 'not-allowed':'Разреши микрофон в настройках сайта и повтори подключение.', 'service-not-allowed':'Браузер запретил распознавание речи.', 'audio-capture':'Микрофон не найден или занят другим приложением.', network:'Сервис распознавания недоступен. Проверь соединение и повтори подключение.', 'language-not-supported':'Браузер не поддерживает распознавание языка аккаунта. Напиши сообщение текстом.' })[e.error]||'Не удалось распознать речь. Повтори подключение.','error');
    };
    function finishTurn(text,start){if(!valid())return;recognition=null;acceptTurn(text,token,start);}
    try{r.start();}catch{cancelRecognitionTurn();recognition=null;active=false;status('Микрофон недоступен. Проверь разрешение и повтори.','error');}
  }
  async function acceptTurn(text,token,start){if(!active||pending||micMuted||token!==epoch)return;if(!hasRecognizedSpeech(text)){status('Подключаю микрофон…','thinking');later(token,50);return;}recognitionFailures=0;if(isVoiceEndCommand(text)){close.click();return;}refreshSignatureActivity();signatureKeepWarmTick();const now=performance.now();deviceFallback=null;latency={start,recognized:now,firstText:null,reported:false,model:/quantum/i.test(modelName())?'quantum':/pro/i.test(modelName())?'pro':'flash'};speechFlow={model:latency.model,segments:0,corrections:0,interruptions:0,pauses:0,maxGap:0,maxSynthesis:0,lastEnd:null,reported:false};pending=true;streamText='';streamCursor=0;streamQueue=[];streamDone=false;streamBlocked=false;completedSpeech=[];currentSpeech='';status('Велия готовит ответ…','thinking');waitingTimer=setTimeout(()=>{if(pending&&active&&!speechPaused)status('Ответ задерживается. Запрос ещё выполняется…','thinking');},20000);try{const sending=send(text);prepareAnswerChannel();await sending;if(pending&&deferredAnswer===null&&active&&token===epoch)failure();}catch{if(token===epoch)failure();}}
  function begin(forceNative=false,startMuted=false){
    if(active||smartStarting)return;
    stop();
    micMuted=startMuted;syncMute();
    unlockSignature();
    if(synth){const unlock=new SpeechSynthesisUtterance('.');unlock.volume=0;unlock.lang=language;synth.speak(unlock);synth.resume?.();}
    const token=epoch;
    const enter=()=>{
      if(token!==epoch)return;
      smartStarting=false;
      if(document.hidden){resumeWhenVisible=dialog.open;return;}
      if(localInput()&&(!tinyAsrSupported()||!canRecord()||!tinyLanguage(language))){status(tinyAsrError(tinyLanguage(language)?'local_unavailable':'local_language'),'error');return;}
      if(!localInput()&&!Recognition&&!recordingEnabled){
        status(canRecord()?'Запись недоступна. Воспользуйся диктовкой клавиатуры.':'В этом браузере голосовой ввод недоступен.','error');
        return;
      }
      active=true;if(!draftOnly||!localInput()){prepareMedia();startSignatureKeepWarm();}
      if(localInput()){
        recordingMode=true;
        if(localManual){listen();return;}
        if(!liveTurnSupported()){active=false;status(automaticUnavailable,'error');return;}
        // The existing endpoint worker is local. It only decides when to stop
        // recording; the complete audio is passed to TinyASR, never cloud ASR.
        smart=createLiveTurnCapture({onReady:listen,onEnd:finishCapturedTurn,onFailure:fallBackSmart});
        status('Подключаю микрофон…','thinking');smart.warm();return;
      }
      if(!forceNative&&smartPreferred&&smartAllowed&&recordingEnabled){
        recordingMode=true;
        smart=createLiveTurnCapture({onReady:listen,onEnd:finishCapturedTurn,onFailure:fallBackSmart});
        status('Подключаю микрофон…','thinking');
        smart.warm();
      }else listen();
    };
    if(!localInput()&&!catalogLoaded&&canRecord()&&(!Recognition||!forceNative&&smartPreferred&&liveTurnSupported())){
      smartStarting=true;status('Подключаю голосовой разговор…','thinking');
      void loadCatalog().then(enter);
    }else enter();
  }
  function speak(text, resume=false){
    if(!resume)stop();
    prepareMedia();
    if(!canSpeak()){if(resume){active=false;status('Озвучивание недоступно. Ответ сохранён в диалоге.','error');}else toast('Озвучивание недоступно в этом браузере.');return;}
    const token=++speechEpoch, conversation=epoch, chunks=speechChunks(text);let index=0;synth?.cancel();
    const next=()=>{if(token!==speechEpoch)return;clearTimeout(speechTimer);currentUtterance=null;if(index>=chunks.length){if(resume&&active&&conversation===epoch){status('Подключаю микрофон…','thinking');later(conversation);}else showPortrait('idle');return;}
      const part=chunks[index++];
      if(resume)status('Велия готовит ответ…','thinking');
      const fail=()=>{if(token!==speechEpoch)return;clearTimeout(speechTimer);speechEpoch++;cancelAudio();currentUtterance=null;active=false;synth?.cancel();status('Озвучивание прервалось. Полный ответ сохранён в диалоге.','error');};
      speechTimer=setTimeout(fail,effectiveURI()===SIGNATURE_VOICE?SIGNATURE_TIMEOUT_MS+60000:45000);playPart(part,next,fail,()=>{if(token===speechEpoch&&effectiveURI()===SIGNATURE_VOICE)primeSignature(chunks[index]);});
    };next();
  }
  function pumpStream(){
    if(!active||speechPaused||streamBlocked||document.hidden)return;
    if(currentUtterance){primeNext();return;}
    if(!streamQueue.length){if(streamDone){reportFlow('complete');closeChannel();status('Подключаю микрофон…','thinking');later(epoch);}else status('Велия готовит ответ…','thinking');return;}
    const part=streamQueue.shift(),token=speechEpoch;currentSpeech=part;
    status('Велия готовит ответ…','thinking');
    const done=()=>{if(token!==speechEpoch)return;refreshSignatureActivity();if(speechFlow)speechFlow.lastEnd=performance.now();clearTimeout(speechTimer);completedSpeech.push(part);currentSpeech='';currentUtterance=null;pumpStream();};
    const fail=()=>{
      if(token!==speechEpoch)return;
      if(speechFlow)speechFlow.pauses++;
      // Keep the failed phrase and incoming answer tail. A user gesture can
      // resume the same voice without another model request or replaying the start.
      speechEpoch++;speechPaused=true;streamQueue.unshift(part);cancelAudio();
      clearTimeout(speechTimer);clearTimeout(waitingTimer);clearTimeout(timer);currentSpeech='';currentUtterance=null;synth?.cancel();
      resumeSpeech.hidden=false;status('Озвучка остановилась. Нажми «Продолжить озвучку».','error');
    };
    speechTimer=setTimeout(fail,effectiveURI()===SIGNATURE_VOICE?SIGNATURE_TIMEOUT_MS+60000:45000);playPart(part,done,fail);
    primeNext();
  }
  function update(text,final=false){
    if(!active||(!pending&&!final)||streamBlocked)return;
    text=polishVoiceReply(text);
    if(text.trim()&&latency&&latency.firstText===null)latency.firstText=performance.now();
    // Signature synthesis is expensive; do not launch it for provisional text that may be corrected.
    if(effectiveURI()===SIGNATURE_VOICE&&!final){
      // Prepare transport while Qwen streams; do not speak or synthesize a
      // provisional answer that might be corrected by the final event.
      signatureChannel.prepare();return;
    }
    if(streamCursor&&text.slice(0,streamCursor)!==streamText.slice(0,streamCursor)){
      // A replacement may only change unsaid text. Keep the matching phrase
      // playing while the canonical result arrives; discard stale prefetch only.
      const plan=reconcileSpeech(text,completedSpeech,currentSpeech);
      if(speechFlow)speechFlow.corrections++;
      const committed=[...completedSpeech,currentSpeech].filter(Boolean).join(' ');
      streamBlocked=true;streamQueue=[];
      if(plan.keepCurrent||!currentSpeech&&plan.completed.length===completedSpeech.length||currentSpeech&&speechIdentity(committed).key.startsWith(speechIdentity(plan.canonical).key))cancelPrefetch();
      else {if(currentUtterance&&speechFlow)speechFlow.interruptions++;speechEpoch++;cancelAudio();clearTimeout(speechTimer);currentSpeech='';currentUtterance=null;synth?.cancel();}
      status('Уточняю ответ…','thinking');return;
    }
    streamText=text;if(document.hidden)return;
    if(effectiveURI()===SIGNATURE_VOICE&&final&&streamCursor===0){
      // Generate a whole short answer, not one independent job per clause.
      streamQueue=signatureSpeechChunks(text);streamCursor=text.length;streamDone=true;
      clearTimeout(waitingTimer);pumpStream();return;
    }
    let cut;while((cut=speechReady(streamText.slice(streamCursor),final,streamCursor===0))>0){
      const raw=streamText.slice(streamCursor,streamCursor+cut);streamCursor+=cut;
      streamQueue.push(...speechChunks(raw));
    }
    if(final)streamDone=true;
    if(streamQueue.length)clearTimeout(waitingTimer);
    pumpStream();
  }
  function complete(text){
    clearTimeout(waitingTimer);if(!pending||!active)return;
    text=polishVoiceReply(text);
    if(document.hidden){deferredAnswer=text;status('Ответ готов','thinking');return;}
    if(streamBlocked||streamCursor&&String(text||'').slice(0,streamCursor)!==streamText.slice(0,streamCursor)){
      const plan=reconcileSpeech(text,completedSpeech,currentSpeech);
      if(!streamBlocked&&speechFlow)speechFlow.corrections++;
      if(plan.keepCurrent||!currentSpeech&&plan.completed.length===completedSpeech.length)cancelPrefetch();
      else {if(currentUtterance&&speechFlow)speechFlow.interruptions++;speechEpoch++;cancelAudio();clearTimeout(speechTimer);currentSpeech='';currentUtterance=null;synth?.cancel();}
      completedSpeech=plan.completed;streamBlocked=false;
      streamText=String(text||'');streamCursor=streamText.length;
      streamQueue=speechChunks(plan.remaining);streamDone=true;pending=false;
      clearTimeout(timer);
      if(!plan.canonical){failure(true);return;}
      pumpStream();return;
    }
    if(!speechChunks(text).length){if(!String(text||'').trim())failure(true);else {streamDone=true;pending=false;pumpStream();}return;}
    update(text,true);pending=false;
  }
  function backgroundAccepted(text=''){
    modelLabel.textContent=modelName();
    if(!pending||!active)return;
    if(text){complete(text);return;}
    clearTimeout(waitingTimer);pending=false;streamDone=true;if(active)pumpStream();
  }
  function failure(force=false,detail=''){clearTimeout(waitingTimer);if(pending||force){reportFlow('error');pending=false;deferredAnswer=null;speechPaused=false;resumeSpeech.hidden=true;active=false;closeSmart();speechEpoch++;cancelAudio();clearTimeout(speechTimer);currentUtterance=null;synth?.cancel();status(typeof detail==='string'&&detail.trim()?detail.slice(0,500):'Ответ не получен. Проверь диалог и повтори подключение.','error');}}
  function settings(parent){
    syncLanguage();loadCatalog();
    parent.append(localControl());
    parent.append(node('p','В облачном режиме автоматическое распознавание работает через браузер, а ручная запись до 45 секунд отправляется в сервис распознавания. Онлайн-озвучивание передаёт текст ответа сервису речи.','feature-notice'));
    parent.append(node('p','Язык разговора можно выбрать в настройках окна голосового общения. Чтобы получить ответ на другом языке, попроси об этом в разговоре.','feature-notice'));
    const panel=node('div','','feature-form');parent.append(panel);panel.append(voiceControl());refreshVoices();
    const smartPanel=node('div','','feature-form');smartPanel.hidden=!smartAllowed;
    const smartLabel=node('label','Умные паузы (бета)');
    const smartCheckbox=node('input');smartCheckbox.type='checkbox';smartCheckbox.checked=smartPreferred;
    smartCheckbox.onchange=()=>{
      smartPreferred=smartCheckbox.checked;
      if(!smartPreferred&&smart){closeSmart();capture.cancel();captureBusy=false;if(active)listen();}
      try{localStorage.setItem('velia-smart-pauses',smartPreferred?'1':'0');}catch{}
      refreshSmartSettings();
    };
    smartLabel.append(smartCheckbox);
    smartPanel.append(smartLabel,node('p','В облачном режиме включены по умолчанию. Паузы определяются на устройстве, а готовая запись отправляется в облако. Локальный пилот TinyASR использует автоматические паузы на устройстве.','feature-notice'));
    parent.append(smartPanel);smartSettings.add({panel:smartPanel,checkbox:smartCheckbox});
    const speed=node('label','Скорость речи'), select=node('select');select.setAttribute('aria-label','Скорость речи');for(const [value,name] of [[.8,'Медленнее'],[1,'Обычная'],[1.2,'Быстрее']]){const o=node('option',name);o.value=value;select.append(o);}select.value=String(rate);select.onchange=()=>{const reopen=dialog.open;stop();rate=Number(select.value);save();if(reopen)begin();};speed.append(select);if(!signatureOnly&&!catalogLoaded){void loadCatalog().then(()=>{if(!signatureOnly)panel.append(speed);});}else if(!signatureOnly)panel.append(speed);
    const test=node('button','Послушать голос');speechTests.add(test);test.disabled=!canSpeak();test.onclick=()=>speak('Привет! Я Велия. Давай обсудим твою идею.');panel.append(test);
    const open=node('button','Открыть голосовой разговор','feature-primary');open.onclick=show;open.disabled=!Recognition&&!canRecord();panel.append(open);
    if(!Recognition)panel.append(node('p','Если встроенное распознавание недоступно, используй запись реплики или диктовку клавиатуры. Озвучивание ответов доступно отдельно.','feature-notice'));
  }
  document.addEventListener('visibilitychange',()=>{
    if(!document.hidden&&resumeWhenVisible&&dialog.open){resumeWhenVisible=false;begin();return;}
    if(document.hidden){stopPortraitLevel();showPortrait('idle');}
    if(!active)return;
    if(document.hidden){if(pending){synth?.pause?.();remoteAudio?.pause();remoteStream?.pause?.();return;}stop();resumeWhenVisible=dialog.open;status('Разговор приостановлен: страница была свёрнута.');}
    else {signatureKeepWarmTick();remoteStream?.resume?.();synth?.resume?.();remoteAudio?.play().catch(()=>failure(true));if(deferredAnswer!==null){const answer=deferredAnswer;deferredAnswer=null;complete(answer);}else if(pending)update(streamText);pumpStream();}
  });
  return {settings,update,complete,failure,speak,open:show,stop,syncLanguage,backgroundAccepted};
}

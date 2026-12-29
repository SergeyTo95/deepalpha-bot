// TinyASR local Web pilot. No audio or transcript is sent by this module.
// Assets: pinned upstream ded454fb, Apache-2.0. A single bounded worker, lazy
// language packs, explicit local opt-in and no silent cloud fallback.
const VERSION='ded454fb';
const KEY='velia-tinyasr-local-v1';
const PACKS=Object.freeze({en:'en-ru-uk',ru:'en-ru-uk',uk:'en-ru-uk',tr:'tr-az',az:'tr-az',fr:'fr-de',de:'fr-de',es:'en-es-it-pt',it:'en-es-it-pt',pt:'en-es-it-pt'});
export function tinyLanguage(value){const lang=String(value||'').toLowerCase().split(/[-_]/)[0];return Object.hasOwn(PACKS,lang)?lang:'';}
export function tinyAsrSupported(){return typeof Worker==='function'&&typeof WebAssembly==='object'&&typeof DecompressionStream==='function'&&!!(globalThis.AudioContext||globalThis.webkitAudioContext)&&typeof OfflineAudioContext==='function';}
export function tinyAsrPreferred(){try{return localStorage.getItem(KEY)==='1';}catch{return false;}}
export function setTinyAsrPreferred(value){try{localStorage.setItem(KEY,value?'1':'0');}catch{}}
export function getTinyAsrPack(value){return PACKS[tinyLanguage(value)]||'';}
export const TINYASR_NOTICE='Локально на устройстве (TinyASR, бета). Первый запуск загружает пакет ~35–40 МБ. Аудио не отправляется на сервер распознавания; текст сообщения или протокола может обрабатываться Велией как обычно. Русский, английский, украинский, турецкий, азербайджанский, французский, немецкий, испанский, итальянский и португальский. Облачный режим можно включить отдельно в настройках.';
export const TINYASR_MEETING_CONSENT='Подтверди согласие участников на запись и локальное распознавание. Аудио останется на устройстве; текст может быть передан Велии для подготовки протокола. Автоматическую расшифровку нужно проверить. Продолжить?';
let worker=null,active=null,idle=null;
function drop(){clearTimeout(idle);idle=null;worker?.terminate();worker=null;}
export function cancelTinyAsr(){if(active)active.fail(new DOMException('Cancelled','AbortError'));else drop();}
function run(pcm,language,signal,onProgress,timeout){
 if(active)throw Error('local_busy');
 signal?.throwIfAborted();clearTimeout(idle);
 if(!worker)worker=new Worker('/web/tinyasr-worker.mjs?v='+VERSION,{type:'module'});
 return new Promise((resolve,reject)=>{
  const current=worker;
  const finish=(fn,value,keep=false)=>{
   if(active?.worker!==current)return;
   active=null;clearTimeout(timer);signal?.removeEventListener('abort',abort);
   current.onmessage=current.onerror=current.onmessageerror=null;
   if(keep)idle=setTimeout(drop,90000);else drop();
   fn(value);
  };
  const fail=e=>finish(reject,e);
  const abort=()=>fail(new DOMException('Cancelled','AbortError'));
  const timer=setTimeout(()=>fail(Error('local_timeout')),timeout);
  active={worker:current,fail};signal?.addEventListener('abort',abort,{once:true});
  current.onerror=current.onmessageerror=()=>fail(Error('local_unavailable'));
  current.onmessage=({data})=>{
   if(data?.type==='progress'){try{onProgress?.(data.stage,data.percent);}catch{}}
   else if(data?.type==='result')finish(resolve,data.result,true);
   else if(data?.type==='error')fail(Error(data.code||'local_unavailable'));
  };
  try{current.postMessage({pcm,language},[pcm.buffer]);}catch(e){fail(e);}
 });
}
export async function decodeTinyAudio(blob,{signal,maxSeconds=45,Audio=globalThis.AudioContext||globalThis.webkitAudioContext,Offline=globalThis.OfflineAudioContext}={}){
 if(!(blob instanceof Blob)||!blob.size||blob.size>15*1024*1024)throw Error('local_invalid_audio');
 signal?.throwIfAborted();
 const ctx=new Audio();
 try{
  const decoded=await ctx.decodeAudioData(await blob.arrayBuffer());signal?.throwIfAborted();
  if(!Number.isFinite(decoded.duration)||decoded.duration<0.1||decoded.duration>maxSeconds)throw Error('local_duration');
  const off=new Offline(1,Math.ceil(decoded.duration*16000),16000);
  const source=off.createBufferSource();source.buffer=decoded;source.connect(off.destination);source.start();
  const data=(await off.startRendering()).getChannelData(0).slice();signal?.throwIfAborted();
  return data;
 }finally{await ctx.close().catch(()=>{});}
}
export async function transcribeTinyAudio(blob,{language='',signal,maxSeconds=45,onProgress}={}){
 if(!tinyAsrSupported())throw Error('local_unavailable');
 if(language&&!tinyLanguage(language))throw Error('local_language');
 if(active)throw Error('local_busy');
 const pcm=await decodeTinyAudio(blob,{signal,maxSeconds});
 signal?.throwIfAborted();
 const result=await run(pcm,tinyLanguage(language),signal,onProgress,maxSeconds>45?180000:60000);
 if(!result?.text?.trim())throw Error('local_empty');
 return result;
}
const errors={local_busy:'Локальное распознавание уже работает.',local_unavailable:'Локальное распознавание недоступно. Проверь браузер или выбери облачный режим в настройках.',local_language:'Язык пока не поддерживается в локальном пилоте. Выбери поддерживаемый язык или облачный режим.',local_language_unclear:'Не удалось уверенно определить язык записи. Выбери язык разговора в настройках и повтори.',local_timeout:'Локальное распознавание задержалось. Попробуй запись короче.',local_duration:'Локальная запись слишком короткая или длинная (пилот: до 5 минут, реплика до 45 секунд).',local_empty:'Не удалось разобрать речь. Проверь звук и повтори.',local_invalid_audio:'Не удалось прочитать аудио. Проверь формат и размер.'};
export function tinyAsrError(code){return errors[code]||'Не удалось распознать запись локально. Запись не отправлялась в облако.';}

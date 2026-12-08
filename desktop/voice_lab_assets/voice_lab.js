"use strict";
const $=id=>document.getElementById(id);
const keys=["name","description","text","seed","cfg_value","inference_timesteps","temperature"];
const numeric=new Set(keys.slice(3));let objectUrl=null,lastAudio=null,signatureUrl=null,signatureSaved=false;
const traits=["age","timbre","pitch","emotion"];let designReady=false,mossReady=false,mossUrl=null,presetsReady=false;const variants=[];
function get(){const p=Object.fromEntries(keys.map(k=>[k,numeric.has(k)?Number($(k).value):$(k).value]));const extra=traits.map(k=>$(k).value).filter(Boolean).join(", ");if(extra)p.description+=", "+extra;if(p.description.length>600)throw Error("Описание вместе с настройками должно быть не длиннее 600 символов");return p}
function buttons(){const ready=$("useSignature").checked?mossReady:designReady;$("preview").disabled=!ready;$("newVariant").disabled=!designReady;$("loadMossPresets").disabled=!mossReady;$("mossPresetPreview").disabled=!presetsReady||previewBusy;$("mossPresetVariant").disabled=!presetsReady||previewBusy;}
function showVariants(){const box=$("variants");box.replaceChildren();for(const item of variants){const a=document.createElement("article"),title=document.createElement("strong"),audio=document.createElement("audio"),test=document.createElement("button"),save=document.createElement("button");title.textContent=item.name;audio.controls=true;audio.src=item.url;test.textContent="Проверить через MOSS";test.disabled=!mossReady;test.onclick=()=>run(()=>preview(false,item.id));save.textContent="Установить как основной";save.onclick=()=>run(()=>saveReference(item.blob));a.append(title,audio,test,save);box.append(a)}}
function fill(p){for(const k of keys)if(Object.hasOwn(p,k))$(k).value=p[k];for(const k of traits)$(k).value=""}
function msg(s){$("result").textContent=s}
async function api(action,body){const options={credentials:"same-origin",cache:"no-store"};if(body!==undefined){options.method="POST";options.headers={"Content-Type":"application/json","X-Velia-Request":"1"};options.body=JSON.stringify(body)}const r=await fetch("/web-api/v1/voice-lab/"+action,options);if(!r.ok){let e=await r.json().catch(()=>({}));throw Error(e.error||"HTTP "+r.status)}return r}
async function run(fn){try{await fn()}catch(e){const errors={moss_presets_unavailable:"Встроенные голоса ещё недоступны. Проверь запуск новой версии MOSS.",design_not_configured:"Движок создания голосов не подключён.",candidate_not_found:"Проба больше недоступна. Создай её заново.",engine_not_ready:"Движок не ответил за 120 секунд. Повтори попытку.",engine_connection_failed:"Нет соединения с голосовым движком.",engine_timeout:"Генерация превысила лимит времени. Попробуй короткий текст.",engine_error:"Движок отклонил запрос.",generation_busy:"Генерация уже выполняется или действует короткая пауза."};msg("Ошибка: "+(errors[e.message]||e.message))}}
async function refresh(){const data=await (await api("profiles")).json();$("profiles").replaceChildren();for(const p of data.profiles){const a=document.createElement("article"),h=document.createElement("strong"),d=document.createElement("p");h.textContent=p.name;d.textContent=p.description+" · seed "+p.seed+" · CFG "+p.cfg_value+" · steps "+p.inference_timesteps+" · temp "+p.temperature;a.append(h,d);for(const [title,action] of [["Открыть",()=>fill(p)],["Поделиться",()=>share(p)],["Удалить",async()=>{if(confirm("Удалить профиль?")){await api("delete",{id:p.id});await refresh()}}]]){const b=document.createElement("button");b.textContent=title;b.onclick=()=>run(action);a.append(b)}$("profiles").append(a)}}
async function share(p){const profile=Object.fromEntries(keys.map(k=>[k,p[k]]));const value=JSON.stringify(profile,null,2);try{await navigator.clipboard.writeText(value);msg("Параметры скопированы.")}catch{$("import").value=value;msg("Параметры доступны в поле импорта — скопируй вручную.")}}
$("export").onclick=()=>run(()=>share(get()));
$("save").onclick=()=>run(async()=>{await api("profiles",get());await refresh();msg("Профиль сохранён.")});
$("importButton").onclick=()=>run(async()=>{const p=JSON.parse($("import").value);if(!p||typeof p!=="object"||!keys.every(k=>Object.hasOwn(p,k)))throw Error("Неверный профиль");fill(p);msg("Параметры загружены. Нажми «Сохранить профиль».")});
async function refreshSignature(){const s=await(await api("signature")).json();signatureSaved=s.saved===true;$("referenceStatus").textContent=signatureSaved?"Эталон сохранён · "+s.duration+" с":"Эталон ещё не сохранён";$("referenceListen").hidden=!signatureSaved;$("useSignature").disabled=!signatureSaved;if(!signatureSaved)$("useSignature").checked=false;buttons()}
async function saveReference(blob){if(!blob)throw Error("Выбери WAV-файл");if(blob.size>4*1024*1024)throw Error("WAV больше 4 МБ");if(signatureSaved&&!confirm("Заменить сохранённый голос Велии?"))return;const r=await fetch("/web-api/v1/voice-lab/signature",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"audio/wav","X-Velia-Request":"1"},body:blob});if(!r.ok){const e=await r.json().catch(()=>({}));throw Error(e.error||"HTTP "+r.status)}await refreshSignature();$("useSignature").checked=true;buttons();msg("Голос Велии сохранён. Введи новый текст и создай аудиопробу.")}
$("referenceUpload").onclick=()=>run(()=>saveReference($("referenceFile").files[0]));
$("referenceLast").onclick=()=>run(()=>saveReference(lastAudio));
$("restoreOriginal").onclick=()=>run(async()=>{if(!confirm("Вернуть исходный эталон Велии?"))return;await api("restore-original",{});await refreshSignature();$("useSignature").checked=true;buttons();msg("Исходный эталон восстановлен.")});
$("useSignature").onchange=buttons;
$("referenceListen").onclick=()=>run(async()=>{const blob=await(await api("signature-audio")).blob();if(signatureUrl)URL.revokeObjectURL(signatureUrl);signatureUrl=URL.createObjectURL(blob);$("referenceAudio").src=signatureUrl;$("referenceAudio").hidden=false;});
const jobKey="velia-voice-lab-pending";
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function storedJob(){try{return sessionStorage.getItem(jobKey)}catch{return null}}
function rememberJob(id){try{if(id)sessionStorage.setItem(jobKey,id);else sessionStorage.removeItem(jobKey)}catch{}}
async function playResult(r,id,kind,preset){const blob=await r.blob();if(kind==="design"||preset){lastAudio=blob;$("referenceLast").disabled=false;variants.unshift({id,blob,url:URL.createObjectURL(blob),name:(preset?"MOSS · "+preset:"VoxCPM2")+" · "+id.slice(0,6)});while(variants.length>3)URL.revokeObjectURL(variants.pop().url);showVariants()}else{if(mossUrl)URL.revokeObjectURL(mossUrl);mossUrl=URL.createObjectURL(blob);$("mossAudio").src=mossUrl;$("mossAudio").hidden=false;}if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=URL.createObjectURL(blob);$("audio").src=objectUrl;$("audio").hidden=false;$("download").href=objectUrl;$("download").hidden=false;const ms=Number(r.headers.get("X-Generation-Ms")),sec=Number(r.headers.get("X-Audio-Seconds"));msg("Генерация: "+(ms/1000).toFixed(2)+" с · аудио "+sec.toFixed(2)+" с · RTF "+(ms/1000/sec).toFixed(2))}
async function collectJob(id){rememberJob(id);const started=Date.now();while(Date.now()-started<420000){let state;try{state=await(await api("job?id="+encodeURIComponent(id))).json()}catch(e){if(e.message==="job_not_found"){rememberJob(null);throw e}msg("Соединение прервалось. Восстанавливаем получение результата…");await pause(3000);continue}if(state.state==="error"){rememberJob(null);throw Error(state.error)}if(state.state==="done"){try{await playResult(await api("audio?id="+encodeURIComponent(id)),id,state.kind,state.preset);rememberJob(null);return}catch(e){if(e.message==="job_not_found"){rememberJob(null);throw e}await pause(3000);continue}}msg("Подготовка движка / генерация · "+Math.round((Date.now()-started)/1000)+" сек.");await pause(2000)}throw Error("Результат ещё не получен. Нажми кнопку для восстановления, не создавая новую задачу.")}
let previewBusy=false;
async function preview(resumeOnly=false,candidate=null,presetBody=null){if(previewBusy)return;previewBusy=true;$("preview").disabled=true;$("newVariant").disabled=true;$("mossPresetPreview").disabled=true;$("mossPresetVariant").disabled=true;try{let id=storedJob();if(!id){if(resumeOnly)return;msg("Запускаем движок…");const body=presetBody||{...get(),use_signature:candidate?false:$("useSignature").checked};if(candidate)body.candidate_id=candidate;const job=await(await api("preview",body)).json();id=job.id}await collectJob(id)}finally{previewBusy=false;buttons()}}
$("preview").onclick=()=>run(()=>preview());
$("loadMossPresets").onclick=()=>run(async()=>{
  $("loadMossPresets").disabled=true;
  $("mossPresetStatus").textContent="Загрузка голосов MOSS…";
  try{
    const data=await(await api("moss-presets")).json();
    const voices=data.voices||[];
    $("mossPreset").replaceChildren(...voices.map(v=>{const o=document.createElement("option");o.value=v;o.textContent=v;return o}));
    presetsReady=voices.length>0;$("mossPreset").disabled=!presetsReady;
    $("mossPresetStatus").textContent=presetsReady?"Доступно голосов: "+voices.length:"Встроенных голосов нет.";
  }catch(e){$("mossPresetStatus").textContent="Не удалось загрузить список голосов.";throw e}
  finally{buttons()}
});
function directMoss(random=false){
  if(previewBusy||!presetsReady)return;
  if(random)$("mossPresetSeed").value=crypto.getRandomValues(new Uint32Array(1))[0]&0x7fffffff;
  const v=$("mossPreset").value,t=$("mossPresetText").value,seed=Number($("mossPresetSeed").value);
  if(!v||!t.trim()||!Number.isInteger(seed)||seed<0||seed>2147483647)throw Error("Проверь голос, текст и seed.");
  $("text").value=t;
  return preview(false,null,{name:"MOSS preset",description:"Native MOSS preset",text:t,seed,moss_preset:v,use_signature:false});
}
$("mossPresetPreview").onclick=()=>run(()=>directMoss());
$("mossPresetVariant").onclick=()=>run(()=>directMoss(true));
$("newVariant").onclick=()=>run(()=>{if(previewBusy)return;$("useSignature").checked=false;$("seed").value=crypto.getRandomValues(new Uint32Array(1))[0]&0x7fffffff;return preview()});

run(async()=>{const s=await(await api("status")).json();designReady=s.design_configured===true;mossReady=s.engine_configured===true;$("status").textContent="VoxCPM2: "+(designReady?"настроен":"не подключён")+" · MOSS: "+(mossReady?"настроен":"не подключён");$("restoreOriginal").hidden=!s.original_available;await refresh();await refreshSignature();if(!designReady&&mossReady&&signatureSaved)$("useSignature").checked=true;buttons();if(storedJob())await preview(true)});

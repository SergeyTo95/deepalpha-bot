"use strict";
const $=id=>document.getElementById(id);
const keys=["name","description","text","seed","cfg_value","inference_timesteps","temperature"];
const numeric=new Set(keys.slice(3));let objectUrl=null;
const get=()=>Object.fromEntries(keys.map(k=>[k,numeric.has(k)?Number($(k).value):$(k).value]));
function fill(p){for(const k of keys)if(Object.hasOwn(p,k))$(k).value=p[k]}
function msg(s){$("result").textContent=s}
async function api(action,body){const options={credentials:"same-origin",cache:"no-store"};if(body!==undefined){options.method="POST";options.headers={"Content-Type":"application/json","X-Velia-Request":"1"};options.body=JSON.stringify(body)}const r=await fetch("/web-api/v1/voice-lab/"+action,options);if(!r.ok){let e=await r.json().catch(()=>({}));throw Error(e.error||"HTTP "+r.status)}return r}
async function run(fn){try{await fn()}catch(e){msg("Ошибка: "+e.message)}}
async function refresh(){const data=await (await api("profiles")).json();$("profiles").replaceChildren();for(const p of data.profiles){const a=document.createElement("article"),h=document.createElement("strong"),d=document.createElement("p");h.textContent=p.name;d.textContent=p.description+" · seed "+p.seed+" · CFG "+p.cfg_value+" · steps "+p.inference_timesteps+" · temp "+p.temperature;a.append(h,d);for(const [title,action] of [["Открыть",()=>fill(p)],["Поделиться",()=>share(p)],["Удалить",async()=>{if(confirm("Удалить профиль?")){await api("delete",{id:p.id});await refresh()}}]]){const b=document.createElement("button");b.textContent=title;b.onclick=()=>run(action);a.append(b)}$("profiles").append(a)}}
async function share(p){const profile=Object.fromEntries(keys.map(k=>[k,p[k]]));const value=JSON.stringify(profile,null,2);try{await navigator.clipboard.writeText(value);msg("Параметры скопированы.")}catch{$("import").value=value;msg("Параметры доступны в поле импорта — скопируй вручную.")}}
$("export").onclick=()=>run(()=>share(get()));
$("save").onclick=()=>run(async()=>{await api("profiles",get());await refresh();msg("Профиль сохранён.")});
$("importButton").onclick=()=>run(async()=>{const p=JSON.parse($("import").value);if(!p||typeof p!=="object"||!keys.every(k=>Object.hasOwn(p,k)))throw Error("Неверный профиль");fill(p);msg("Параметры загружены. Нажми «Сохранить профиль».")});
$("preview").onclick=()=>run(async()=>{const b=$("preview");b.disabled=true;msg("Генерируем пробу…");try{const r=await api("preview",get());const blob=await r.blob();if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=URL.createObjectURL(blob);$("audio").src=objectUrl;$("audio").hidden=false;$("download").href=objectUrl;$("download").hidden=false;const ms=Number(r.headers.get("X-Generation-Ms")),sec=Number(r.headers.get("X-Audio-Seconds"));msg("Генерация: "+(ms/1000).toFixed(2)+" с · аудио "+sec.toFixed(2)+" с · RTF "+(ms/1000/sec).toFixed(2));}finally{b.disabled=false}});
run(async()=>{const s=await(await api("status")).json();$("status").textContent=s.engine_configured?"Адрес движка настроен; проверь аудиопробой.":"Движок ещё не подключён. Сохранять и обменивать профили можно.";$("preview").disabled=!s.engine_configured;await refresh()});

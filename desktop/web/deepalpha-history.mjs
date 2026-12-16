const digestPattern=/^[0-9a-f]{64}$/u;
const accountPattern=/^[0-9a-f]{24}$/u;
const DAY=86400000;
const allowed=['estimated','resolved','conflicting_evidence','insufficient_evidence'];
const pct=x=>Number.isInteger(x)?x+'%':'Нет процента';
const normalize=s=>String(s||'').trim().replace(/\s+/gu,' ');
export async function snapshotKey(data,subtle=globalThis.crypto?.subtle){
 if(!subtle||!accountPattern.test(data?.account))return null;
 const hash=await subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(
  [data.url,normalize(data.question),normalize(data.rules),data.deadline].map(normalize))));
 return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('');
}
export function cleanSnapshot(result){
 if(!digestPattern.test(result?.evidence_token)||!allowed.includes(result.forecast?.status)||
   !Number.isFinite(Date.parse(result.as_of)))return null;
 const f=result.forecast;
 if(f.status==='estimated'&&(!Number.isInteger(f.yes)||f.yes<0||f.yes>100))return null;
 const references=(Array.isArray(result.sources)?result.sources:[]).slice(0,6).map(s=>s?.revision).filter(s=>digestPattern.test(s));
 const prob=f.status==='estimated'?f.yes:null;
 const r=f.range;
 const range=prob!==null&&Number.isInteger(r?.low)&&Number.isInteger(r?.high)&&
   r.low>=0&&r.low<=prob&&prob<=r.high&&r.high<=100?{low:r.low,high:r.high}:null;
 return {evidence_token:result.evidence_token,as_of:result.as_of,status:f.status,yes:prob,range,references};
}
function slot(account){return accountPattern.test(account)?'velia-deepalpha-snapshot-v1:'+account:null}
function get(account,storage,now){
 const prefix=slot(account);if(!prefix)return [];
 try{
  const raw=JSON.parse(storage.getItem(prefix)||'[]');if(!Array.isArray(raw)||raw.length>30)return [];
  return raw.filter(x=>x&&digestPattern.test(x.key)&&digestPattern.test(x.evidence_token)&&allowed.includes(x.status)&&
   Date.parse(x.as_of)<=now+60000&&Date.parse(x.as_of)>now-30*DAY&&Array.isArray(x.references)&&x.references.length<=6&&
   x.references.every(s=>digestPattern.test(s))&&
   (x.status==='estimated'?Number.isInteger(x.yes)&&x.yes>=0&&x.yes<=100:x.yes===null));
 }catch{return [];}
}
export function readSnapshot(account,key,storage,now=Date.now()){
 return digestPattern.test(key)?get(account,storage,now).find(x=>x.key===key)||null:null;
}
export function writeSnapshot(account,key,result,storage,now=Date.now()){
 const prefix=slot(account),newValue=cleanSnapshot(result);
 if(!prefix||!digestPattern.test(key)||!newValue||Date.parse(newValue.as_of)<=now-30*DAY||Date.parse(newValue.as_of)>now+60000)return false;
 try{
  storage.setItem(prefix,JSON.stringify([{...newValue,key},...get(account,storage,now).filter(x=>x.key!==key)].slice(0,25)));
  return true;
 }catch{return false;}
}
export function forgetSnapshot(account,key,storage,now=Date.now()){
 const prefix=slot(account);if(!prefix||!digestPattern.test(key))return false;
 try{
  storage.setItem(prefix,JSON.stringify(get(account,storage,now).filter(x=>x.key!==key)));
  return true;
 }catch{return false;}
}
export function comparisonDetails(prior,result){
 if(!prior)return null;
 if(result?.unchanged&&result.evidence_token===prior.evidence_token)
  return {heading:'Что изменилось?',line:'Новых материалов не найдено. Сохранённая оценка: '+pct(prior.yes)+'.',newSources:[],removed:0};
 if(result?.primary_unavailable)return null;
 const current=cleanSnapshot(result);if(!current)return null;
 const old=new Set(prior.references),currentIds=new Set(current.references);
 const newSources=(Array.isArray(result.sources)?result.sources:[]).filter(s=>currentIds.has(s?.revision)&&!old.has(s.revision));
 return {heading:'Что изменилось?',line:'Было: '+pct(prior.yes)+' · Сейчас: '+pct(current.yes),
  newSources,removed:[...old].filter(x=>!currentIds.has(x)).length};
}

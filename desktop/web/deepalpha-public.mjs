const GENESIS='0'.repeat(64), hex=/^[0-9a-f]{64}$/u;
const domain='VELIA/DEEPALPHA/PUBLIC-JOURNAL/1\x00';
const fields={
 forecast:'kind id created_at question criteria resolve_not_before probability_bps',
 abstention:'kind id created_at question criteria resolve_not_before reason',
 settlement:'kind id created_at outcome reason',
};
function exact(obj,keys){
 if(!obj||typeof obj!=='object'||Array.isArray(obj))return false;
 const names=keys.split(' ');
 return Object.keys(obj).length===names.length&&names.every(k=>Object.hasOwn(obj,k));
}
const stamp=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/u.test(value)&&
 Number.isFinite(Date.parse(value))&&new Date(value).toISOString()===value.replace('Z','.000Z');
const publicText=(v,m)=>typeof v==='string'&&v.trim()===v&&[...v].length>=1&&[...v].length<=m&&
 !/[\p{C}\p{Z}]/u.test(v.replaceAll(' ',''));
function canonical(v){
 if(v&&typeof v==='object'){
  if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
  return '{'+Object.keys(v).sort().map(k=>canonical(k)+':'+canonical(v[k])).join(',')+'}';
 }
 return JSON.stringify(v).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
}
export async function verifiedJournal(data,{cryptoImpl=globalThis.crypto,now=Date.now()}={}){
 if(!exact(data,'version head_sha256 entries')||data.version!==1||!Array.isArray(data.entries)
    ||data.entries.length>2000||typeof data.head_sha256!=='string'||!hex.test(data.head_sha256))throw Error('journal');
 const entries=[],decisions=new Map();let previous=GENESIS,last='';
 for(const [index,entry] of data.entries.entries()){
  if(!exact(entry,'sequence previous_sha256 receipt_sha256 payload')||entry.sequence!==index+1||
   entry.previous_sha256!==previous||typeof entry.receipt_sha256!=='string'||!hex.test(entry.receipt_sha256))throw Error('journal_receipt');
  const p=entry.payload;
  if(!p||!Object.hasOwn(fields,p.kind)||!exact(p,fields[p.kind])||typeof p.id!=='string'||
   !/^[a-z0-9][a-z0-9-]{0,63}$/u.test(p.id)||!stamp(p.created_at)||p.created_at<last||
   !Number.isFinite(now)||Date.parse(p.created_at)>now)throw Error('journal_payload');
  if(p.kind==='settlement'){
   const d=decisions.get(p.id);
   if(!d||d.forecast.kind!=='forecast'||d.outcome||p.created_at<d.forecast.resolve_not_before||
    !['yes','no','void'].includes(p.outcome)||!publicText(p.reason,400))throw Error('journal_settlement');
   d.outcome=p.outcome;
  }else{
   if(decisions.has(p.id)||!stamp(p.resolve_not_before)||p.resolve_not_before<=p.created_at||
    !publicText(p.question,250)||!publicText(p.criteria,800))throw Error('journal_forecast');
   if(p.kind==='forecast'&&(!Number.isInteger(p.probability_bps)||p.probability_bps<0||p.probability_bps>10000))throw Error('journal_probability');
   if(p.kind==='abstention'&&!publicText(p.reason,400))throw Error('journal_abstention');
   const d={forecast:p,outcome:null};decisions.set(p.id,d);entries.push(d);
  }
  let calculated;
  try{
   const bytes=await cryptoImpl.subtle.digest('SHA-256',new TextEncoder().encode(domain+
    canonical({sequence:entry.sequence,previous_sha256:previous,payload:p})));
   calculated=Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
  }catch{throw Error('journal_verification_unavailable');}
  if(calculated!==entry.receipt_sha256)throw Error('journal_digest');
  previous=calculated;last=p.created_at;
 }
 if(previous!==data.head_sha256)throw Error('journal_head');
 return entries;
}
export function accuracyScore(entries){
 const bins=Array.from({length:5},(_,i)=>({low:i*20,high:(i+1)*20,n:0,yes:0,sum:0}));
 let issued=0,resolved=0,pending=0,voids=0,abstentions=0,loss=0;
 for(const {forecast:p,outcome} of entries){
  if(p.kind==='abstention'){abstentions++;continue;}
  issued++;
  if(outcome==='void'){voids++;continue;}
  if(outcome===null){pending++;continue;}
  const prob=p.probability_bps/10000,yes=Number(outcome==='yes'),b=bins[Math.min(4,Math.floor(p.probability_bps/2000))];
  loss+=(prob-yes)**2;resolved++;b.n++;b.yes+=yes;b.sum+=prob;
 }
 return {issued,resolved,pending,voids,abstentions,brier:resolved?loss/resolved:null,
  bins:bins.map(({low,high,n,yes,sum})=>({low,high,n,yes,mean:n?sum/n:null,observed:n?yes/n:null}))};
}
function appendScore(root,score,el){
 const {issued,resolved,pending,voids,abstentions,brier,bins}=score;
 const intFmt=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0});
 const pctFmt=new Intl.NumberFormat('ru-RU',{style:'percent',maximumFractionDigits:1});
 const n=num=>intFmt.format(num),pct=value=>value===null?'—':pctFmt.format(value);
 const section=el('section');section.setAttribute('aria-label','Точность опубликованных прогнозов');
 const counts=el('dl');counts.className='deepalpha-journal-counts';
 for(const [name,value] of [['Опубликовано',issued],['Подтверждён исход',resolved],['Ожидают исхода',pending],['Аннулированы',voids],['Без прогноза',abstentions]]){
  const item=el('div');item.append(el('dt',name),el('dd',n(value)));counts.append(item);
 }
 section.append(el('h3','Точность и покрытие'),counts,
  el('p','Включены все записи проверенного журнала. Оценка, если есть, считается только по исходам «Да» и «Нет».'),
  el('p',issued+abstentions?'Число дали в '+n(issued)+' из '+n(issued+abstentions)+
    ' зафиксированных случаев. Оценено '+n(resolved)+' из '+n(issued)+' прогнозов.':'Покрытие пока не рассчитывается: запись ещё не опубликована.'),
  el('p','Оценка Брайера: '+(brier===null?'нет разрешённых прогнозов':
    new Intl.NumberFormat('ru-RU',{minimumFractionDigits:3,maximumFractionDigits:3}).format(brier)+' (меньше — лучше)')+'.'),
  el('p','Время фиксации прогноза и границу, раньше которой исход нельзя подтвердить, редакция указывает в записи. Хеш сверяет содержимое, но не доказывает время публикации.'));
 if(resolved<30)section.append(el('p','Данных мало: меньше 30 исходов. По этой выборке нельзя судить о точности.'));
 if(!resolved){root.append(section);return;}
 const table=el('table');table.className='deepalpha-journal-table';
 const caption=el('caption','Прогнозы «Да» и фактическая доля «Да»'),head=el('thead'),header=el('tr'),body=el('tbody');
 for(const title of ['Диапазон','Прогнозов','Средний прогноз','Фактически «Да»']){const cell=el('th',title);cell.scope='col';header.append(cell);}
 head.append(header);table.append(caption,head,body);
 for(const b of bins){
  const row=el('tr');for(const cell of [b.low+'–'+b.high+'%'+(b.high<100?' (без верхней границы)':''),
    n(b.n),pct(b.mean),b.n?pct(b.observed)+' ('+n(b.yes)+' из '+n(b.n)+')':'—'])row.append(el('td',cell));
  body.append(row);
 }
 const scroller=el('div');scroller.style.maxWidth='100%';scroller.style.overflowX='auto';scroller.tabIndex=0;
 scroller.setAttribute('role','region');scroller.setAttribute('aria-label','Таблица по диапазонам вероятности');
 scroller.append(table);
 section.append(scroller,el('p','Ячейки с малым числом исходов описывают только эти записи, а не будущую точность.'));root.append(section);
}
export async function renderPublicJournal(root,{signal,isCurrent=()=>true}={}){
 const el=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
 const state=el('p','Загружаю публичный журнал…');state.setAttribute('role','status');root.append(state);
 const active=()=>root.isConnected&&!signal?.aborted&&isCurrent();
 try{
  const res=await fetch('/web/deepalpha-journal.json',{credentials:'omit',cache:'no-cache',signal});
  if(!res.ok)throw Error('journal');
  const data=await res.json();if(!active())return;
  const entries=await verifiedJournal(data);if(!active())return;
  state.textContent=entries.length?'Последние записи публичного журнала.':'Публичных прогнозов ещё нет.';
  appendScore(root,accuracyScore(entries),el);
  const list=el('ol');
  const outcomeText={yes:'Исход: Да',no:'Исход: Нет',void:'Прогноз аннулирован'};
  for(const {forecast:p,outcome} of entries.slice(-12).reverse()){
   const row=el('li');row.append(el('strong',p.question),el('p',p.criteria),el('p','Исход не ранее: '+p.resolve_not_before));
   if(p.kind==='abstention')row.append(el('p','Без прогноза · '+p.created_at),el('p',p.reason));
   else row.append(el('p',new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(p.probability_bps/100)+'% на «Да» · '+p.created_at),
    el('p',outcomeText[outcome]||'Итог не опубликован'));
   list.append(row);
  }
  if(entries.length)root.append(list,el('p','Контрольная сумма журнала: '),el('code',data.head_sha256.slice(0,16)+'…'));
 }catch{if(active())state.textContent='Не удалось проверить публичный журнал. Цифры не показаны.';}
}
const standalone=typeof document==='undefined'?null:document.getElementById('deepalpha-public-journal');
if(standalone)renderPublicJournal(standalone);

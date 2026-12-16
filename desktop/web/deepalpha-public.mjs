export async function renderPublicJournal(root,{signal,isCurrent=()=>true}={}){
 const el=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
 const state=el('p','Загружаю публичный журнал…');state.setAttribute('role','status');root.append(state);
 const active=()=>root.isConnected&&!signal?.aborted&&isCurrent();
 try{
  const res=await fetch('/web/deepalpha-journal.json',{credentials:'omit',cache:'no-cache',signal});
  if(!res.ok)throw Error('journal');
  const data=await res.json();if(!active())return;
  if(data.version!==1||!Array.isArray(data.entries)||data.entries.length>500||!/^[0-9a-f]{64}$/u.test(data.head_sha256))throw Error('journal');
  const entries=data.entries.filter(e=>{const p=e?.payload;return p?.kind==='forecast'&&typeof p.question==='string'&&
    Number.isInteger(p.probability_bps)&&p.probability_bps>=0&&p.probability_bps<=10000;});
  const outcomes=new Map(data.entries.filter(e=>e?.payload?.kind==='settlement').map(e=>[e.payload.id,e.payload.outcome]));
  state.textContent=entries.length?'Последние опубликованные прогнозы. Это не доказательство точности.':'Публичных прогнозов ещё нет.';
  const list=el('ol');
  for(const {payload:p} of entries.slice(-12).reverse()){
   const row=el('li'),outcome=outcomes.get(p.id);
   row.append(el('strong',p.question),el('p',new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(p.probability_bps/100)+'% на «Да» · '+p.created_at),
    el('p',p.criteria),el('p',outcome===1||outcome==='yes'?'Исход: Да':outcome===0||outcome==='no'?'Исход: Нет':'Итог не опубликован'));
   list.append(row);
  }
  if(entries.length)root.append(list,el('p','Контрольная сумма журнала: '),el('code',data.head_sha256.slice(0,16)+'…'));
 }catch{if(active())state.textContent='Публичный журнал сейчас недоступен.';}
}
const standalone=typeof document==='undefined'?null:document.getElementById('deepalpha-public-journal');
if(standalone)renderPublicJournal(standalone);

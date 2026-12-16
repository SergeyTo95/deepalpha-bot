/** Local, read-only reading aid for user-pasted settlement terms. No outcome evaluation. */
const TERMS=/(greater than or equal to|less than or equal to|is at least|is at most|no less than|no more than|at least|at most|greater than|less than|more than|fewer than|strictly above|strictly below|above|below|equal to|не менее|не более|больше либо равно|меньше либо равно|как минимум|как максимум|выше|ниже|больше|меньше|равно|>=|<=|≥|≤|>|<|=)\s*((?:[-−]\s*)?(?:\d{1,3}(?:,\d{3})+|\d{1,12})(?:[.,]\d{1,6})?)(?!\d|[.,]\d)\s*(%|percent\b|percentage points?\b|процент(?:а|ов)?\b)?/giu;
const OPS=new Map([
 ['greater than or equal to','≥'],['is at least','≥'],['no less than','≥'],['at least','≥'],['не менее','≥'],['больше либо равно','≥'],['как минимум','≥'],['>=','≥'],['≥','≥'],
 ['less than or equal to','≤'],['is at most','≤'],['no more than','≤'],['at most','≤'],['не более','≤'],['меньше либо равно','≤'],['как максимум','≤'],['<=','≤'],['≤','≤'],
 ['greater than','>'],['more than','>'],['strictly above','>'],['above','>'],['выше','>'],['больше','>'],['>','>'],
 ['less than','<'],['fewer than','<'],['strictly below','<'],['below','<'],['ниже','<'],['меньше','<'],['<','<'],
 ['equal to','='],['равно','='],['=','='],
]);
const CLOCK=/(?:\b(?:by|before|no later than|until|through)\s+|(?:^|\s)(?:до|не позднее)\s+)(?:(?:\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2}|\s+(?:UTC|GMT|ET|EST|EDT|MSK))\b)|(?:[a-z]{3,9}\.?\s+\d{1,2}(?:,\s*|\s+)\d{4}(?:\s+at)?\s+\d{1,2}:\d{2}(?:\s*[ap]m)?\s+(?:UTC|GMT|ET|EST|EDT|MSK)\b))/giu;
const NINETY=/(?:\b(?:regulation time|90 minutes(?: plus stoppage time)?)\s+(?:only|(?:not including|excluding) extra time(?: and penalties)?)\b|\bexcluding\s+(?:extra time(?:\s+and\s+penalt(?:ies|y shootouts?))?|penalty shootouts?)\b|(?:основное время(?: матча)?|90 минут)\s+без\s+(?:дополнительного времени(?: и пенальти)?|овертайма(?: и пенальти)?))/iu;
const QUALIFY=/(?:\b(?:to\s+qualify|qualifies?|to\s+advance|advances?)\s+(?:for|to)\s+(?:the\s+)?(?:next|final|semi(?:-)?final|knockout|group|quarter(?:-)?final)|(?:выходит|выйдет|проходит|пройдёт)\s+в\s+(?:следующ\p{L}+\s+раунд|финал|полуфинал|плей-офф))/iu;
const MARKED_RANGE=/(?:\b(?:between|from)\s+\d+(?:[.,]\d+)?\s*(?:%|percent)?\s+(?:and|to)\s+\d|(?:^|\s)от\s+\d+(?:[.,]\d+)?\s*%?\s+до\s+\d|\d+(?:[.,]\d+)?\s+[-–—]\s+\d)/iu;
const NEGATIVE=/(?:\b(?:not(?:\s+be)?|never|unless|neither)\b|(?:^|\s)(?:кроме|не))\s*$/iu;
const WORD=/[\p{L}\p{N}_]/u;

function distinct(rows){return [...new Map(rows.map(row=>[row[0].toLowerCase(),row])).values()];}
export function readSettlementRule(input){
 const result={threshold:null,deadline:null,football:null};
 if(typeof input!=='string'||input.length>1600||input.trim().length<25)return result;
 const text=input.replace(/\s+/gu,' ').trim();
 const raw=[...text.matchAll(TERMS)].filter(row=>{
   const char=row.index?text[row.index-1]:'';
   if(char&&WORD.test(char)&&/^[\p{L}]/u.test(row[1]))return false;
   const end=row.index+row[0].length;
   // Don't silently turn a scaled value, date, or complex unit into a scalar.
   return !/^\s*(?:[kmb]\b|billion\b|million\b|thousand\b|млн\b|млрд\b|тыс\b|[-–—]\s*\d)/iu.test(text.slice(end));
 });
 const all=distinct(raw);
 if(all.length===1&&!MARKED_RANGE.test(text)&&!/(?:\b(?:unless|except|either)\b|(?:^|\s)(?:кроме|за исключением|либо))/iu.test(text)){
   const [clause,term,amount,unit]=all[0];
   const before=text.slice(Math.max(0,all[0].index-35),all[0].index);
   if(!NEGATIVE.test(before)){
     const operator=OPS.get(term.toLowerCase());
     const included=operator==='≥'||operator==='≤'||operator==='=';
     const units=unit&&(/percentage points?/iu.test(unit)?' п. п.':'%');
     result.threshold={operator,amount:amount.replace(/\s/gu,''),unit:units||'',included,clause:clause.trim()};
   }
 }
 const clock=distinct([...text.matchAll(CLOCK)]);
 if(clock.length===1){
   const value=clock[0][0].trim();
   const zone=value.match(/(UTC|GMT|EST|EDT|ET|MSK|Z|[+-]\d{2}:\d{2})$/iu)?.[0].toUpperCase();
   if(zone)result.deadline={clause:value,zone};
 }
 const ninety=NINETY.exec(text), advancing=QUALIFY.exec(text);
 if(Boolean(ninety)!==Boolean(advancing)){
   const source=ninety||advancing;
   const before=text.slice(Math.max(0,source.index-28),source.index);
   if(!NEGATIVE.test(before))result.football={kind:ninety?'regulation':'qualification',clause:source[0]};
 }
 return result;
}

export function mountSettlementRuleCard(target,input){
 const local=readSettlementRule(input);
 const doc=target.ownerDocument;
 const el=(tag,copy)=>{const node=doc.createElement(tag);if(copy!==undefined)node.textContent=copy;return node;};
 const panel=el('details');
 panel.className='feature-card';
 panel.append(el('summary','Чтение условий исхода'),
    el('p','Разбор введённого текста. Он не подтверждает официальные правила и не определяет исход события.'));
 const list=el('ul');
 const threshold=local.threshold,deadline=local.deadline,football=local.football;
 const rows=[
  ['Граница',threshold?threshold.operator+' '+threshold.amount+threshold.unit+
    (threshold.included?' (равенство включено)':' (равенство не включено)'):null,threshold?.clause],
  ['Срок и часовой пояс',deadline?deadline.clause:null,null],
  ['Правило футбольного исхода',football?(football.kind==='regulation'?'Ограничение основным временем':'Выход в следующий этап'):null,football?.clause],
 ];
 for(const [label,value,quote] of rows){
   const item=el('li');
   item.append(el('strong',label+': '),el('span',value||'не распознано однозначно'));
   if(quote)item.append(el('p','«'+quote+'»'));
   list.append(item);
 }
 panel.append(list);
 target.append(panel);
 return panel;
}

/** Read-only task drafts: checked source quotes, literal metadata, no persistence. */
export const SECRETARY_DRAFT_LIMITS=Object.freeze({inputChars:6000,answerChars:12000,tasks:6,title:170,assignee:60,due:70,quote:400});
const L=SECRETARY_DRAFT_LIMITS;
const exact=(o,keys)=>o!==null&&typeof o==='object'&&!Array.isArray(o)&&
 Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
const control=/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const unsafeQuote=/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const textValue=(s,max)=>typeof s==='string'&&s.length>0&&s.length<=max&&s.trim()===s&&!control.test(s);
export function wantsSecretaryDraft(text){
 if(typeof text!=='string'||text.length>L.inputChars)return false;
 const s=text.trim().replace(/^(?:велия|velia)(?:\s*[,:\u2013-]\s*|\s+)/iu,'');
 const named=s.match(/^(?:секретарь|secretary)(?:\s*[,:\u2013-]\s*|\s+)(\S[\s\S]*)$/iu);
 if(named)return !/^(?:по\s+проекту|проект(?:у|а)?(?:\s|$)|напомни(?:\s|$)|открой(?:\s|$)|для\s+проекта|for\s+(?:the\s+)?project\b|on\s+(?:the\s+)?project\b|project\b|remind\b|open\b)/iu.test(named[1]);
 return /^(?:разложи\s+по\s+задачам|разбей(?:\s+это)?\s+на\s+задачи|выдели\s+задачи\s+из|break\s+(?:this|it)\s+(?:up\s+)?into\s+tasks|split\s+(?:this|it)\s+into\s+tasks|extract\s+(?:the\s+)?tasks\s+from)(?:\s|[:,;])/iu.test(s);
}
const affected=/[\p{L}\p{N}\p{M}_]/u;
function inQuote(value,quote){
 const sentence=quote.toLocaleLowerCase('ru'), target=value.toLocaleLowerCase('ru');
 let offset=0;
 for(let at=sentence.indexOf(target,offset);at>=0;at=sentence.indexOf(target,offset)){
  const before=at===0?'':sentence[at-1],after=sentence[at+target.length]||'';
  if(!affected.test(before)&&!affected.test(after))return true;
  offset=at+Math.max(1,target.length);
 }
 return false;
}

const temporal=/(?:^|[^\p{L}\p{N}])(?:сегодня|завтра|послезавтра|вчера|понедельник(?:а|у)?|вторник(?:а|у)?|сред(?:а|у|ы|е)|четверг(?:а|у)?|пятниц(?:а|у|ы|е)|суббот(?:а|у|ы|е)|воскресень(?:е|я|ю)|недел(?:ю|и|е)|месяц(?:а|у)?|today|tomorrow|yesterday|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)(?=$|[^\p{L}\p{N}])|(?:^|[^\p{N}])(?:[01]?\d|2[0-3]):[0-5]\d(?:$|[^\p{N}])|(?:\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?|\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря))(?:$|[^\p{L}\p{N}])/iu;
const escaped=s=>s.replace(/[\^$.*+?()[\]{}|\\]/g,c=>'\\'+c);
function assignmentExplicit(v,quote){
 const who=escaped(v);
 const direct=new RegExp('(?:^|[,.!?;\\n]\\s*|(?:^|\\s)(?:а|и|and|but)\\s+)'+who+
  '(?:[:\\s]+)(?:(?:сегодня|завтра|послезавтра|today|tomorrow|tonight)\\s+)?(?:'+
  '(?:будет|долж[её]н|должна|надо|нужно|will|should|must|has to|needs to)(?:\\s|$)|'+
  '[а-яё]{3,}(?:ет|ит|ут|ют|ат|ят|ать|ить|еть|уть|атьcя|ться|ил|ила|ает|яет)(?:\\s|[,.!?;:]|$))','iu');
 const label=new RegExp('(?:^|[^\\p{L}\\p{N}])(?:ответственн(?:ый|ая)|исполнитель|assignee|owner|assigned to)\\s*[:=\\-]?\\s*'+who+
  '(?=$|[^\\p{L}\\p{N}])','iu');
 return direct.test(quote)||label.test(quote);
}
const nonAssignee=/^(?:ответственный|исполнитель|assignee|owner|не указан|нет|unknown|никто|nobody|любой|someone)$/iu;
function ground(v,quote,max,kind){
 if(v===null)return null;
 if(!textValue(v,max)||!inQuote(v,quote))return null;
 if(kind==='due')return temporal.test(v)?v:null;
 if(nonAssignee.test(v)||!/\p{L}/u.test(v)||temporal.test(v)||!assignmentExplicit(v,quote))return null;
 return v;
}

/** Returns null on malformed extraction. A literal quote is support, not proof of the model's interpretation. */
export function parseSecretaryDraft(raw,original){
 if(typeof raw!=='string'||raw.length>L.answerChars||typeof original!=='string'||original.length>L.inputChars)return null;
 let o;try{o=JSON.parse(raw);}catch{return null;}
 if(!exact(o,['tasks'])||!Array.isArray(o.tasks)||o.tasks.length>L.tasks)return null;
 const tasks=[],seen=new Set();
 for(const t of o.tasks){
  if(!exact(t,['title','assignee','due','quote'])||!textValue(t.title,L.title)||
    typeof t.quote!=='string'||[...t.quote].length<8||t.quote.length>L.quote||t.quote.trim()!==t.quote||
    unsafeQuote.test(t.quote)||!original.includes(t.quote)||
    (t.assignee!==null&&typeof t.assignee!=='string')||(t.due!==null&&typeof t.due!=='string'))return null;
  const key=JSON.stringify([t.title.toLowerCase(),t.quote]);
  if(seen.has(key))return null;
  seen.add(key);
  tasks.push({title:t.title,assignee:ground(t.assignee,t.quote,L.assignee,'assignee'),
    due:ground(t.due,t.quote,L.due,'due'),quote:t.quote});
 }
 return {tasks};
}

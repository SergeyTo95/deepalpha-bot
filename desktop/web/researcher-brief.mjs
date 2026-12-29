import {mountResearchVisuals,briefResearchFigures,textOnlyResearch} from './research-visuals.mjs';
const labels=Object.freeze({supported:'Несколько источников',reported:'Сообщает один источник',disputed:'Источники расходятся'});
const errors=Object.freeze({
 researcher_public_topic_required:'Перефразируй как открытый вопрос без личных данных, ссылок и вложений.',
 researcher_answer_unavailable:'Не удалось сверить ответ по источникам. Непроверенный разбор не показан.',
 researcher_search_unavailable:'Поиск сейчас недоступен. Это не значит, что источников нет.',
 deepalpha_busy:'Лимит поиска на сейчас исчерпан. Попробуй позже.',
 deepalpha_unavailable:'Исследователь временно недоступен для этого аккаунта.',
 account_changed:'Аккаунт сменился. Начни запрос заново.',
});
function cleanURL(value){
 try{const url=new URL(value);return /^https?:$/.test(url.protocol)&&!url.username&&!url.password?url.href:null;}
 catch{return null;}
}
export async function requestResearchBrief({topic,account,language,request,signal}){
 const response=await request('researcher/brief',{topic,account,language,public_query:true},signal);
 const data=await response.json().catch(()=>({}));
 if(!response.ok||!data.ok)throw Error(Object.hasOwn(errors,data.error)?errors[data.error]:'Не удалось получить разбор открытых источников.');
 return data;
}
export function readResearchBrief(value){
 const sources=new Map();
 for(const source of (Array.isArray(value?.sources)?value.sources.slice(0,6):[])){
  const url=cleanURL(source?.url);
  if(!url||!Number.isInteger(source?.id)||source.id<1||source.id>6||typeof source.title!=='string'||!source.title.trim())continue;
  sources.set(source.id,{url,title:source.title.slice(0,160),date:/^\d{4}-\d{2}-\d{2}$/.test(source.published_at||'')?source.published_at:'',basis:source.date_basis});
 }
 const claims=[];
 for(const claim of (Array.isArray(value?.research?.claims)?value.research.claims.slice(0,6):[])){
  if(!Object.hasOwn(labels,claim?.kind)||typeof claim.text!=='string'||!claim.text.trim()||!Array.isArray(claim.citations))continue;
  const refs=new Map();
  for(const c of claim.citations.slice(0,4)){
   if(sources.has(c?.source)&&typeof c.evidence==='string'&&c.evidence.length>=12&&c.evidence.length<=150)refs.set(c.source,{...sources.get(c.source),quote:c.evidence});
  }
  if(!refs.size||claim.kind==='disputed'&&refs.size<2)continue;
  claims.push({kind:claim.kind==='supported'&&refs.size<2?'reported':claim.kind,text:claim.text.slice(0,380),refs:[...refs.values()]});
 }
 const questions=(Array.isArray(value?.research?.questions)?value.research.questions:[]).filter(q=>typeof q==='string'&&q.endsWith('?')).slice(0,4).map(q=>q.slice(0,220));
 return {sources:[...sources.values()],claims,questions};
}
const summary='Исследователь сверил цитаты с выдержками из поиска. Это не проверка полных статей или истинности каждого вывода.';
const empty='Не нашлось выдержек, по которым можно дать обоснованный ответ.';
export function exportResearchBrief(value){
 const {claims,questions,sources}=readResearchBrief(value);
 const text=claims.length?claims.map(c=>labels[c.kind]+': '+c.text+'\n'+c.refs.map(r=>r.title+' · '+r.url+'\n«'+r.quote+'»').join('\n')).join('\n\n'):
  [empty,...sources.map(r=>r.title+' · '+r.url)].join('\n');
 return text+(questions.length?'\n\nОткрытые вопросы:\n'+questions.join('\n'):'')+'\n\n'+summary;
}

export function mountResearchBrief(root,value,{prompt='',language='ru'}={}){
 const {claims,questions,sources}=readResearchBrief(value),doc=root.ownerDocument;
 const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 const block=el('section',undefined,'researcher-brief');
 const link=source=>{
  const a=el('a',source.title);a.href=source.url;a.target='_blank';a.rel='noopener noreferrer';return a;
 };
 if(claims.length){
  for(const claim of claims){
   const row=el('section',undefined,'researcher-claim');
   row.append(el('h4',labels[claim.kind]),el('p',claim.text));
   const disclosure=el('details');disclosure.append(el('summary','Цитаты и источники'));
   for(const ref of claim.refs){
    const q=el('blockquote',ref.quote),meta=el('p');meta.append(link(ref));
    if(ref.date)meta.append(doc.createTextNode((ref.basis==='url'?' · дата в ссылке: ':' · дата публикации: ')+ref.date));
    disclosure.append(q,meta);
   }
   row.append(disclosure);block.append(row);
  }
  if(questions.length){const list=el('ul');for(const q of questions)list.append(el('li',q));block.append(el('h4','Что осталось неясным'),list);}
 }else{
  block.append(el('p',empty));
  if(sources.length){const list=el('ul');for(const source of sources){const li=el('li');li.append(link(source));list.append(li);}block.append(el('h4','Найденные ссылки, не подтверждение'),list);}
 }
 if(!textOnlyResearch(prompt))mountResearchVisuals(block,briefResearchFigures({sources,claims}),{language});
 block.append(el('p',summary,'field-hint'));root.append(block);
}

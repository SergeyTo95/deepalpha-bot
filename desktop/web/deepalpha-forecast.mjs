import {marketReference,marketReferenceKind} from './deepalpha-link.mjs';
export {marketReference,marketReferenceKind} from './deepalpha-link.mjs';
import {renderPublicJournal} from './deepalpha-public.mjs';
import {mountSettlementPaste,mountSettlementRuleCard} from './deepalpha-settlement.mjs';
import {snapshotKey,readSnapshot,writeSnapshot,forgetSnapshot,comparisonDetails} from './deepalpha-history.mjs';
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const label=(title,input)=>{const n=el('label',undefined,'feature-input');n.append(el('span',title),input);return n;};
const anchor=(url,title)=>{try{const u=new URL(url);
 if(!['https:','http:'].includes(u.protocol)||u.username||u.password)return el('span',title);
 const a=el('a',title);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a;
 }catch{return el('span',title);}};
const stepTitle=(number,title,optional=false)=>{
 const heading=el('h3',undefined,'deepalpha-step-title'), badge=el('span',number,'deepalpha-step-number');
 badge.setAttribute('aria-hidden','true');heading.append(badge,el('span',title));
 if(optional)heading.append(el('small','Необязательно','field-hint'));
 return heading;
};
const pct=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n)+'%';
const localMinute=d=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
export function deadlineToUtc(v){
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/u.test(v))return '';
 const d=new Date(v);if(!Number.isFinite(d.getTime())||localMinute(d)!==v)return '';
 // A repeated clock hour has two valid UTC instants. Never pick one silently.
 const shift=new Date(d.getTime()+86400000).getTimezoneOffset()-d.getTimezoneOffset();
 if(shift>0&&localMinute(new Date(d.getTime()+shift*60000))===v)return '';
 return d.toISOString().slice(0,16);
}
// The lower scenario bound, not just the point estimate, must clear the all-in price.
// These ceilings don't use user-entered chart quotes and never imply an executable price.
export function forecastPriceLimits(forecast){
 const {yes,range,status}=forecast||{};
 if(status!=='estimated'||![yes,range?.low,range?.high].every(Number.isInteger)||
    !(0<=range.low&&range.low<yes&&yes<range.high&&range.high<=100))return null;
 return {yes:range.low,no:100-range.high};
}
const states={resolved:'По источникам, исход уже определился.',
 conflicting_evidence:'Источники расходятся по ключевым фактам. Пока не показываем число.',
 insufficient_evidence:'Недостаточно подтверждений для численного прогноза.'};
export function forecastComparison(forecast,quote){
 const {yes,status,range}=forecast||{};
 const use=(status===undefined||status==='estimated')&&Number.isInteger(yes)&&yes>=0&&yes<=100;
 const hasRange=use&&Number.isInteger(range?.low)&&Number.isInteger(range?.high)&&range.low>=0&&range.high<=100&&range.low<=yes&&yes<=range.high;
 return {estimate:use?pct(yes):null,range:hasRange?pct(range.low)+' – '+pct(range.high):null,
  market:Number.isFinite(quote)&&quote>=0&&quote<=100?pct(quote):null,
  state:use?null:Object.hasOwn(states,status)?states[status]:states.insufficient_evidence};
}
function sourceCaption(source){
 let host='';try{host=new URL(source.url).hostname.replace(/^www\./u,'');}catch{}
 const date=typeof source.published_at==='string'?source.published_at.match(/^\d{4}-\d{2}-\d{2}(?=T|$)/u)?.[0]:null;
 const d=date?new Date(date+'T00:00:00Z'):null;
 const shown=d&&Number.isFinite(d.getTime())&&d.toISOString().startsWith(date)?d.toLocaleDateString('ru-RU',{timeZone:'UTC'}):null;
 return [source.official_source===true?'Официальный сайт':null,host,shown?(source.date_basis==='url'?'дата в ссылке: ':'')+shown:'дата не указана'].filter(Boolean).join(' · ');
}
function appendDiscovery(output,result){
 if(result.primary_unavailable)output.append(el('p','Основной поиск временно недоступен. Источники не проверены.','feature-notice'));
 let link;
 try{const url=new URL(result.news_discovery_url);if(url.origin==='https://api.gdeltproject.org'&&
  url.pathname==='/api/v2/doc/doc'&&!url.username&&!url.password)link=url.href;}catch{}
 if(!link)return;
 const block=el('details');block.open=true;
 block.append(el('summary','Проверить дополнительные публикации'),
  el('p','Это ссылки для самостоятельной проверки, не подтверждения исхода. Они не влияют на прогноз.','field-hint'));
 const leads=Array.isArray(result.news_leads)?result.news_leads.slice(0,4):[];
 if(leads.length){
  const list=el('ul');
  for(const lead of leads){if(typeof lead?.title!=='string'||typeof lead.url!=='string')continue;
   const li=el('li');li.append(anchor(lead.url,lead.title));list.append(li);}
  block.append(list);
 }
 const attribution=el('p');attribution.append(anchor(link,'Открыть поиск публикаций'),document.createTextNode(' · Источник: '),
  anchor('https://www.gdeltproject.org/','The GDELT Project'));block.append(attribution);output.append(block);
}
const messages={
 deepalpha_deadline:'Укажи будущие дату и время, к которым должен определиться исход.',
 deepalpha_invalid_event:'Проверь вопрос, условия и ссылку. Подойдут ссылки на событие или рынок на polymarket.com.',
 deepalpha_busy:'Достигнут лимит прогнозов. Попробуй позже.',
 deepalpha_sources_unavailable:'Поиск источников временно недоступен. Прогноз не сформирован.',
 deepalpha_model_unavailable:'ИИ не вернул проверяемый прогноз. Попробуй позже.',
 deepalpha_unavailable:'Прогнозы временно недоступны.',
 account_changed:'Аккаунт сменился. Открой DeepAlpha заново.',
};
export async function requestDeepAlpha(data,{signal,fetcher=fetch}={}){
 const response=await fetcher('/web-api/v1/deepalpha/forecast',{method:'POST',credentials:'same-origin',cache:'no-store',
  headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data),signal});
 const result=await response.json().catch(()=>({}));
 if(!response.ok||!result.ok)throw Object.assign(new Error(messages[result.error]||
  (response.status===401?'Войди в Велию, чтобы получить прогноз.':'Не удалось сформировать прогноз.')), {status:response.status});
 return result;
}
function appendSnapshot(output,{account,key,prior,result,rerun,announce}){
 if(!key)return;
 let storage;try{storage=localStorage;}catch{return;}
 const controls=el('div',undefined,'feature-actions');
 const compare=el('button','Что изменилось?');compare.type='button';compare.onclick=rerun;
 const details=comparisonDetails(prior,result);
 if(details){
  const card=el('section',undefined,'feature-card'),list=el('ul');
  card.append(el('h4',details.heading),el('p',details.line));
  for(const source of details.newSources){const li=el('li');li.append(anchor(source.url,source.title));list.append(li);}
  if(details.newSources.length)card.append(el('p','Новые или обновлённые материалы в выдаче:'),list);
  if(details.removed)card.append(el('p','В новой выдаче отсутствует материалов: '+details.removed+'.','field-hint'));
  if(details.newSources.length||details.removed)card.append(el('p','Изменение списка источников само по себе не доказывает причину изменения процента.','field-hint'));
  output.append(card);
 }
 if(!result.unchanged&&result.evidence_token&&result.forecast){
  const save=el('button',prior?'Сохранить новую точку сравнения':'Сохранить для сравнения');save.type='button';
  save.onclick=()=>{
   if(writeSnapshot(account,key,result,storage)){
    save.disabled=true;forget.hidden=false;compare.hidden=false;
    announce('Сохранено только в этом браузере.');
   }else announce('Не удалось сохранить в этом браузере.');
  };
  controls.append(save);
 }
 const forget=el('button','Удалить сохранённую точку');forget.type='button';forget.hidden=!prior;
 forget.onclick=()=>{if(forgetSnapshot(account,key,storage)){forget.hidden=true;compare.hidden=true;announce('Сохранённая точка удалена.');}};
 compare.hidden=!prior;controls.append(compare,forget);output.append(controls,
   el('p','Точка доступна для сравнения 30 дней только в этом браузере. Текст запроса не сохраняется; в публичный журнал она не попадает.','field-hint'));
}
function appendOfficial(root,{signal,isCurrent}){
 const block=el('details'),content=el('div'),actions=el('div',undefined,'feature-actions');
 block.append(el('summary','Официальные публикации'),el('p','Обновления по кнопке. Эти ссылки не меняют прогноз автоматически.','field-hint'),actions,content);
 content.setAttribute('role','status');let serial=0;
 for(const [feed,name] of [['ecb','Европейский центробанк'],['fed','Федеральная резервная система']]){
  const button=el('button',name);button.type='button';actions.append(button);
  button.onclick=async()=>{
   const turn=++serial;content.textContent='Запрашиваю официальную ленту…';
   const current=()=>!signal.aborted&&isCurrent()&&root.isConnected&&turn===serial;
   try{
    const res=await fetch('/web-api/v1/deepalpha/official-feed/'+feed,{method:'POST',headers:{'X-Velia-Request':'1'},credentials:'same-origin',cache:'no-store',signal});
    const value=await res.json();if(!current())return;
    const leads=Array.isArray(value.leads)?value.leads.slice(0,6):[];
    if(!res.ok||!leads.length){content.textContent='Лента пока не вернула публикации.';return;}
    const list=el('ul');for(const lead of leads){const row=el('li');row.append(anchor(lead.url,lead.title));list.append(row);}
    content.replaceChildren(el('p',name+' · последние публикации, не проверенные для этого события.','field-hint'),list);
   }catch{if(current())content.textContent='Официальная лента временно недоступна.';}
  };
 }
 root.append(block);
}
function mountPublicJournal(root,opts){
 const card=el('section',undefined,'feature-card');
 card.append(el('h3','Публичный журнал прогнозов Велии'),
  el('p','Личные запросы и сохранённые сравнения сюда не попадают.'));
 const link=el('a','Открыть общедоступную страницу');link.href='/web/deepalpha-journal.html';card.append(link);
 root.append(card);renderPublicJournal(card,opts);
}
function mountMarketFinder(root,{signal,isCurrent,account,draft,onSelect}){
 const card=el('section',undefined,'feature-card deepalpha-step'),form=el('form',undefined,'feature-form deepalpha-find-form');
 const query=el('input');query.required=true;query.minLength=5;query.maxLength=520;
 query.placeholder='Например: сегодня Арсенал против Ливерпуля';
 query.value=typeof draft==='string'?draft.slice(0,240):'';
 const search=el('button','Найти рынок');search.type='submit';
 const status=el('p',undefined,'deepalpha-find-status');status.setAttribute('role','status');
 const choices=el('div',undefined,'deepalpha-choices');
 form.append(label('Название события или ссылка Polymarket',query),search);
 card.append(stepTitle('1','Найди рынок',true),
  el('p','Если знаешь вопрос и правила, переходи к шагу 2. Поиск рынка подбирает ссылки, но не ищет новости.','field-hint'),form,status,choices);
 root.append(card);
 const active=()=>!signal.aborted&&isCurrent()&&root.isConnected;
 function manualHint(){choices.append(el('p','Можно уточнить запрос: добавь дату, команды или турнир. Если ссылка уже есть, вставь её ниже.','field-hint'));}
 form.onsubmit=async e=>{
  e.preventDefault();if(!active()||search.disabled)return;
  const request=query.value.trim();if(request.length<5)return;
  if(marketReference(request)){
   if(onSelect(marketReference(request),{load:true})){choices.replaceChildren();status.textContent='Ссылка добавлена. Проверь результат загрузки в форме.';}
   return;
  }
  choices.replaceChildren();status.textContent='Ищу ссылки на рынки…';search.disabled=query.disabled=true;
  try{
   const response=await fetch('/web-api/v1/deepalpha/find-market',{method:'POST',credentials:'same-origin',cache:'no-store',signal,
    headers:{'Content-Type':'application/json','X-Velia-Request':'1'},
    body:JSON.stringify({query:request,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC',account})});
   const data=await response.json();if(!active())return;
   if(!response.ok||!data.ok){
    status.textContent=response.status===429?'Подожди немного перед новым поиском.':response.status===422?
     'Укажи публичное событие и однозначную дату. Не добавляй личные данные.':'Автопоиск пока недоступен.';
    manualHint();return;
   }
   const seen=new Set(),links=(Array.isArray(data.candidates)?data.candidates:[]).slice(0,6).flatMap(v=>{
    const link=marketReference(v?.url||'');
    if(!link||seen.has(link)||typeof v.label!=='string')return [];
    seen.add(link);return [{...v,url:link}];
   });
   status.textContent=links.length?(links.length===1?'Найдена одна ссылка.':'Выбери подходящий вариант.'):'Подходящих ссылок не нашлось.';
   if(!links.length){manualHint();return;}
   if(/^\d{4}-\d{2}-\d{2}$/u.test(data.target_date||''))choices.append(el('p','Дата поиска: '+data.target_date+' по времени устройства.','field-hint'));
   choices.append(el('p','Подсказки из поискового индекса. Статус, дата и правила рынка не подтверждены.','field-hint'));
   const list=el('ul',undefined,'deepalpha-market-list');for(const link of links){
    const row=el('li'),use=el('button','Выбрать ссылку');use.type='button';
    use.onclick=()=>{
     if(!onSelect(link.url,{load:true}))return;
     status.textContent='Рынок выбран. Проверь результат загрузки в форме.';
    };
    const key=link.label.toLowerCase();
    const caption=/(?:^| )(?:regulation|regular time|90 min)(?: |$)/u.test(key)?'Основное время (по адресу)':
     /(?:^| )(?:qualify|qualification|advance|progress)(?: |$)/u.test(key)?'Проход дальше (по адресу)':
     /(?:^| )(?:total|totals|over under)(?: |$)/u.test(key)?'Тотал (по адресу)':
     link.kind==='outcome'?'Вариант исхода':link.kind==='market'?'Ссылка на рынок':'Страница события';
    const actions=el('div',undefined,'feature-actions');
    actions.append(use,anchor(link.url,'Открыть на Polymarket'));
    row.append(el('strong',caption),el('p',link.label.slice(0,160)),actions);list.append(row);
   }
   choices.append(list);
   if(links.length===1&&onSelect(links[0].url,{onlyIfBlank:true}))status.textContent='Единственная найденная ссылка добавлена в форму. Сверь правила перед прогнозом.';
  }catch(err){if(active()&&err.name!=='AbortError'){status.textContent='Связь с поиском прервалась.';manualHint();}}
  finally{if(active())search.disabled=query.disabled=false;}
 };
 // The explicit DeepAlpha command is itself search consent. Opening the tab never requests anything.
 if(query.value.length>=5)queueMicrotask(()=>{if(active())form.requestSubmit();});
}
export function namedChoices(value){
 const names=value.split(/\r?\n/u).map(v=>v.trim().replace(/\s+/gu,' ')).filter(Boolean);
 const keys=names.map(v=>v.normalize('NFKC').toLowerCase());
 if(names.length<2||names.length>12||names.some(v=>v.length>80||/[\p{Cc}\p{Cf}]/u.test(v))||
    new Set(keys).size!==names.length||keys.some(v=>['yes','no','да','нет'].includes(v)))return null;
 return names;
}
const choiceStates={
 too_close:'Есть несколько близких вариантов. Уверенного фаворита нет.',
 insufficient_evidence:'Пока нет достаточных оснований назвать один вариант.',
 conflicting_evidence:'Источники расходятся. Фаворит не определён.',
 resolved:'Велия не строит прогноз: исход может быть уже известен.'
};
const choiceGaps={
 direct_comparison:'Не хватает факта, по которому можно напрямую сравнить два ближайших варианта.',
 current_evidence:'Нужны свежие источники об этом событии и ближайших вариантах.',
 settlement:'Нужно уточнить, при каком условии один из вариантов считается победившим.',
 source_conflict:'Нужен первоисточник, который прояснит, почему сообщения расходятся.'
};
function appendNamedForecast(output,result,entered){
 const forecast=result.named_forecast||{},choice=forecast.choice,comparison=forecast.comparison;
 const name=forecast.status==='leading'&&Number.isInteger(choice?.id)&&
   entered[choice.id-1]===choice.label?choice.label:null;
 const rival=comparison?.alternative;
 const rivalName=Number.isInteger(rival?.id)&&rival.id!==choice?.id&&entered[rival.id-1]===rival.label?rival.label:null;
 const sources=Array.isArray(result.sources)?result.sources:[];
 const argumentsList=Array.isArray(forecast.arguments)?forecast.arguments:[];
 const leadArg=argumentsList.find(x=>x.source===comparison?.lead_source);
 const rivalArg=argumentsList.find(x=>x.source===comparison?.alternative_source);
 const refs=[leadArg,rivalArg].map(arg=>sources.find(s=>s.id===arg?.source));
 function citedArgument(arg,ref,heading){
  const row=el('div',undefined,'deepalpha-argument');
  if(heading)row.append(el('strong',heading));
  row.append(el('p',arg.text),el('blockquote',arg.evidence),anchor(ref.url,ref.title),el('p',sourceCaption(ref),'field-hint'));
  return row;
 }
 if(name&&rivalName&&leadArg&&rivalArg&&leadArg!==rivalArg&&refs.every(Boolean)&&comparison.difference){
  output.append(el('h4','Наиболее вероятный исход'),el('p',name,'feature-notice'),
   el('h4','Почему не '+rivalName+'?'),el('p',comparison.difference));
  const grid=el('div',undefined,'deepalpha-arguments');
  grid.append(citedArgument(leadArg,refs[0],name),citedArgument(rivalArg,refs[1],rivalName));output.append(grid);
  const more=argumentsList.filter(arg=>arg!==leadArg&&arg!==rivalArg).flatMap(arg=>{
   const ref=sources.find(s=>s.id===arg.source);return ref?[citedArgument(arg,ref)]:[];
  });
  if(more.length){const detail=el('details');detail.append(el('summary','Другие аргументы и источники'),...more);output.append(detail);}
  if(forecast.uncertainty)output.append(el('h4','Что может изменить прогноз'),el('p',forecast.uncertainty));
 }else{
  output.append(el('p',Object.hasOwn(choiceStates,forecast.status)?choiceStates[forecast.status]:choiceStates.insufficient_evidence));
  if(Object.hasOwn(choiceGaps,forecast.missing))output.append(el('p',choiceGaps[forecast.missing],'field-hint'));
 }
 const variants=el('details'), list=el('ul');
 variants.append(el('summary','Варианты события ('+entered.length+')'));
 for(const name of entered)list.append(el('li',name));
 variants.append(list);output.append(variants);
}
function mountForecast(root,{signal,account,isCurrent,draft={}}){
 const valid=()=>!signal.aborted&&isCurrent()&&root.isConnected;
 const card=el('section',undefined,'feature-card deepalpha-step'),f=el('form',undefined,'feature-form deepalpha-forecast-form');
 const url=el('input'),question=el('input'),rules=el('textarea'),deadline=el('input'),quote=el('input');
 url.type='url';url.maxLength=480;url.placeholder='https://polymarket.com/event/…';url.value=marketReference(draft.url||'');
 question.required=true;question.minLength=12;question.maxLength=280;question.placeholder='Вставь точный вопрос рынка';
 rules.required=true;rules.minLength=25;rules.maxLength=1600;rules.rows=3;rules.placeholder='При каких условиях исход будет «Да»? Кто подтверждает результат?';
 deadline.type='datetime-local';deadline.required=true;deadline.min=localMinute(new Date(Date.now()+60000));
 quote.type='number';quote.min='0';quote.max='100';quote.step='any';quote.inputMode='decimal';
 const market=el('details'),linkBox=el('p',undefined,'field-hint');market.open=Boolean(url.value);
 const importButton=el('button','Загрузить по ссылке');importButton.type='button';
 const importStatus=el('p',undefined,'field-hint');importStatus.setAttribute('role','status');
 const importChoices=el('div',undefined,'deepalpha-choices');
 market.append(el('summary','Добавить ссылку Polymarket'),label('Ссылка на Polymarket (необязательно)',url),
  importButton,linkBox,importStatus,importChoices);
 const mode=el('select'),yesNo=el('option','Да / Нет'),named=el('option','Несколько вариантов');
 yesNo.value='binary';named.value='named';mode.append(yesNo,named);
 const options=el('textarea');options.rows=5;options.maxLength=1800;
 options.placeholder='Например:\nКоманда A\nКоманда B\nНичья';
 const choicesField=label('Названия исходов (по одному на строку)',options);
 choicesField.append(el('small','Добавь все исходы одной группы, включая «Другой», если он есть. Они не должны сбываться одновременно.','field-hint'));
 choicesField.hidden=true;options.disabled=true;
 const optional=el('details');optional.append(el('summary','Сравнить с котировкой Polymarket'),label('Котировка «Да», % (необязательно)',quote),
   el('p','Это ориентир, а не подтверждённая цена покупки с комиссиями. На сам прогноз не влияет.','field-hint'));
 const localHint='Время устройства · '+(Intl.DateTimeFormat().resolvedOptions().timeZone||'местное время');
 const dateHint=el('p',localHint,'field-hint');dateHint.id='deepalpha-deadline-hint';deadline.setAttribute('aria-describedby',dateHint.id);
 const dateField=label('Крайний срок исхода',deadline);dateField.append(dateHint);
 const status=el('p',undefined,'feature-notice');status.setAttribute('role','status');status.hidden=true;
 const announce=text=>{status.textContent=text;status.hidden=!text;};
 const verified=el('input');verified.type='checkbox';verified.required=true;
 const confirmation=el('label',undefined,'feature-check'),confirmText=document.createTextNode(' Вопрос, правила и срок относятся к одному и тому же рынку');
 confirmation.append(verified,confirmText);
 const send=el('button','Получить ИИ-прогноз','feature-primary');send.type='submit';
 const output=el('section',undefined,'feature-card deepalpha-report');output.hidden=true;
 const showLink=()=>{const ref=marketReference(url.value);linkBox.replaceChildren();
   if(ref){
    const event=marketReferenceKind(ref)==='event';
    linkBox.append(anchor(ref,event?'Открыть страницу события':'Открыть ссылку на рынок'),document.createTextNode(event
      ?' · Если рынков несколько, Велия предложит выбрать.'
      :' · Можно загрузить вопрос и правила по ссылке.'));
   }
   else if(url.value.trim())linkBox.textContent='Нужна ссылка на событие или рынок на polymarket.com.';
   linkBox.hidden=!url.value.trim();importButton.hidden=!ref;url.setCustomValidity(url.value.trim()&&!ref?'Проверь ссылку на событие Polymarket.':'');
 };
 url.addEventListener('input',showLink);showLink();
 deadline.addEventListener('input',()=>{const utc=deadlineToUtc(deadline.value);
   dateHint.textContent=utc?localHint+' · '+utc.replace('T',' ')+' UTC':deadline.value
      ?'Это время не существует или повторяется в часовом поясе устройства. Сверь срок с правилами рынка.':localHint;
 });
 f.addEventListener('invalid',e=>{if(e.target===quote)optional.open=true;if(e.target===url)market.open=true;},true);
 for(const input of [question,rules,deadline])input.addEventListener('input',()=>input.setCustomValidity(''));
 const fields=el('div',undefined,'deepalpha-fields');
 fields.append(label('Вопрос рынка',question));
 const pasted=mountSettlementPaste(fields,{onUse:original=>{
  if(!valid()||rules.disabled)return false;
  rules.value=original;rules.dispatchEvent(new Event('input'));rules.focus();return true;
 }});
 let currentRef=marketReference(url.value);
 let applying=false, importedRef='', revision=0;
 const ruleField=label('Условие исхода «Да»',rules);
 fields.append(label('Тип исхода',mode),choicesField,ruleField,dateField);
 const isNamed=()=>mode.value==='named';
 function syncMode(){
   const multi=isNamed();rules.maxLength=multi?6000:1600;choicesField.hidden=!multi;options.disabled=!multi;options.required=multi;
   optional.hidden=multi;quote.disabled=multi;
   ruleField.firstChild.textContent=multi?'Правила определения победившего исхода':'Условие исхода «Да»';
   rules.placeholder=multi?'Вставь точные правила: что считается победой одного из вариантов?':'При каких условиях исход будет «Да»? Кто подтверждает результат?';
   confirmText.nodeValue=multi?' Варианты относятся к одному событию, перечислены все и только один может сбыться':' Вопрос, правила и срок относятся к одному и тому же рынку';
 }
 mode.addEventListener('input',()=>{verified.checked=false;options.setCustomValidity('');syncMode();});
 options.addEventListener('input',()=>{options.setCustomValidity('');verified.checked=false;});
 const submitArea=el('div',undefined,'deepalpha-submit');
 submitArea.append(confirmation,send,
  el('p','Новости ищутся только после нажатия. В поиск отправляется вопрос рынка; ставок и списаний нет.','field-hint'),status);
 f.append(market,fields,optional,submitArea);
 card.append(stepTitle('2','Сверь условия перед прогнозом'),
  el('p','Вопрос, правила и срок бери с одной страницы. Победа за 90 минут и проход дальше могут быть разными рынками.','field-hint'),f);
 function clearFields(){
  question.value=rules.value=deadline.value=quote.value=options.value='';
  for(const input of [question,rules,deadline,options])input.dispatchEvent(new Event('input'));
  mode.value='binary';syncMode();
 }
 url.addEventListener('input',()=>{
  const next=marketReference(url.value);
  if(next===currentRef)return;
  currentRef=next;pasted.reset();
  if(applying)return;
  importStatus.textContent='';importChoices.replaceChildren();
  if(importedRef){importedRef='';clearFields();}
 });
 function applyImport(item){
  if(!valid()||send.disabled)return;
  applying=true;
  try{
   url.value=item.url;url.dispatchEvent(new Event('input'));
   importedRef=marketReference(url.value);
   mode.value=item.choices?'named':'binary';syncMode();
   question.value=item.question;rules.value=item.rules;options.value=item.choices?.join('\n')||'';quote.value='';
   const stamp=item.deadline && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$/u.test(item.deadline)?new Date(item.deadline):null;
   const local=stamp&&stamp.getTime()>Date.now()?localMinute(stamp):'';
   deadline.value=local&&deadlineToUtc(local)+'Z'===item.deadline?local:'';
   for(const input of [question,rules,deadline,options])input.dispatchEvent(new Event('input'));
  }finally{applying=false;}
  importChoices.replaceChildren();
  importStatus.textContent=deadline.value
   ?'Вопрос и правила загружены с Polymarket. Сверь дату с правилами (это дата из карточки рынка) и подтверди перед прогнозом.'
   :'Вопрос и правила загружены. Срок нужно сверить на Polymarket и указать вручную.';
 }
 function validImport(row){
  const ref=marketReference(row?.url||'');
  return Boolean(ref&&typeof row.question==='string'&&row.question.length>=12&&row.question.length<=280&&
    typeof row.rules==='string'&&row.rules.length>=25&&row.rules.length<=(row.choices?6000:1600)&&
    (row.choices===null||(Array.isArray(row.choices)&&row.choices.every(x=>typeof x==='string'&&!/[\r\n]/u.test(x))&&namedChoices(row.choices.join('\n')))));
 }
 let importing=false;
 async function loadImport({replace=false}={}){
  const ref=marketReference(url.value);
  if(!valid()||!ref||send.disabled||importing)return;
  const original=revision;
  importing=true;importButton.disabled=true;market.open=true;
  importChoices.replaceChildren();importStatus.textContent='Загружаю правила Polymarket…';
  try{
   const response=await fetch('/web-api/v1/deepalpha/import-market',{method:'POST',credentials:'same-origin',cache:'no-store',signal,
    headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify({url:ref,account})});
   const data=await response.json();
   if(!valid())return;
   if(original!==revision||ref!==marketReference(url.value)||send.disabled){
    if(importStatus.textContent==='Загружаю правила Polymarket…')importStatus.textContent='Поля изменились. Загрузить заново можно кнопкой выше.';
    return;
   }
   if(!response.ok||!data.ok){
    importStatus.textContent=response.status===429?'Подожди несколько секунд и попробуй снова.':data.error==='market_import_disabled'
      ?'Автозагрузка пока недоступна. Вопрос и правила можно вставить вручную.'
      :'Не удалось подтвердить условия по ссылке. Открой Polymarket и сверь их вручную.';
    return;
   }
   const list=Array.isArray(data.markets)?data.markets.slice(0,80).filter(validImport):[];
   if(!list.length){importStatus.textContent='Не удалось подтвердить условия. Проверь страницу рынка.';return;}
   if(list.length===1&&data.selection_required===false&&(replace||!(question.value||rules.value||deadline.value||options.value||quote.value))){
    applyImport(list[0]);return;
   }
   importStatus.textContent=data.selection_required?'Выбери конкретный рынок. Это разные условия прогноза.':'Выбери рынок, чтобы заменить введённые условия.';
   const use=item=>{
    if(!item)return;
    if(original!==revision||ref!==marketReference(url.value)){importChoices.replaceChildren();importStatus.textContent='Поля изменились. Загрузи условия заново.';return;}
    applyImport(item);
   };
   if(list.length>8){
    const selector=el('select'),choose=el('button','Загрузить выбранный рынок');choose.type='button';
    const empty=el('option','Выбери рынок');empty.value='';selector.append(empty);choose.disabled=true;
    list.forEach((item,i)=>{const candidate=el('option',item.question);candidate.value=String(i);selector.append(candidate);});
    selector.addEventListener('change',()=>{choose.disabled=selector.value==='';});
    choose.onclick=()=>{if(selector.value!=='')use(list[Number(selector.value)]);};
    importChoices.append(label('Рынок Polymarket',selector),choose);
   }else{
    const optionsList=el('ul',undefined,'deepalpha-market-list');
    for(const item of list){
     const li=el('li'),choose=el('button',item.question);choose.type='button';choose.onclick=()=>use(item);
     li.append(choose);optionsList.append(li);
    }
    importChoices.append(optionsList);
   }
  }catch(err){if(valid()&&err.name!=='AbortError')importStatus.textContent='Автозагрузка не ответила. Попробуй снова или вставь правила вручную.';}
  finally{importing=false;if(valid())importButton.disabled=false;}
 }
 importButton.onclick=()=>loadImport({replace:true});
 mountMarketFinder(root,{signal,isCurrent,account,draft:draft.marketQuery,onSelect:(candidate,{load=false,onlyIfBlank=false}={})=>{
  if(send.disabled||importing)return false;
  if(onlyIfBlank&&(url.value||question.value||rules.value||deadline.value||quote.value))return false;
  if(candidate!==marketReference(url.value)){
   clearFields();url.value=candidate;url.dispatchEvent(new Event('input'));
  }
  market.open=true;
  if(load)void loadImport();
  return true;
 }});
 root.append(card,output);
 appendOfficial(root,{signal,isCurrent});
 const controls=[url,question,rules,deadline,quote,verified,mode,options];
 for(const input of [url,question,rules,deadline])input.addEventListener('input',()=>{verified.checked=false;});
 for(const input of controls)input.addEventListener('input',()=>{revision++;if(!output.hidden){
  output.hidden=true;output.replaceChildren();announce('Поля изменились. Запусти новый прогноз.');
 }});
 f.onsubmit=async e=>{
   e.preventDefault();if(send.disabled||importing||!valid()||!verified.checked)return;
   const utc=deadlineToUtc(deadline.value);
   if(!utc||new Date(utc+'Z').getTime()<=Date.now()){
    deadline.setCustomValidity('Выбери однозначное будущее время по правилам рынка.');deadline.reportValidity();return;
   }
   if(question.value.trim().length<12||rules.value.trim().length<25){
    const input=question.value.trim().length<12?question:rules;
    input.setCustomValidity('Укажи условия подробнее.');input.reportValidity();return;
   }
   const variants=isNamed()?namedChoices(options.value):null;
   if(isNamed()&&!variants){
    options.setCustomValidity('Введи от 2 до 12 разных исходов, по одному на строку (до 80 символов каждый).');
    options.reportValidity();return;
   }
   const data={url:marketReference(url.value),question:question.value.trim(),rules:rules.value.trim(),deadline:utc,
    quote:variants||quote.value===''?null:Number(quote.value),account,language:(document.documentElement.lang||'ru').slice(0,2)};
   if(variants)data.choices=variants;
   output.hidden=true;output.replaceChildren();announce('Ищу источники и готовлю прогноз…');
   send.disabled=true;f.setAttribute('aria-busy','true');for(const input of controls)input.disabled=true;pasted.setBusy(true);
   try{
    let key=null,prior=null;
    try{if(!variants){key=await snapshotKey(data);if(key)prior=readSnapshot(account,key,localStorage);}}catch{}
    if(!valid())return;
    const result=await requestDeepAlpha(prior?.status==='estimated'?{...data,previous_evidence:prior.evidence_token}:data,{signal});if(!valid())return;
    const forecast=result.forecast||(result.unchanged&&prior?.evidence_token===result.evidence_token?prior:{}),sources=Array.isArray(result.sources)?result.sources:[];
    const read=forecastComparison(forecast,result.market_quote);
    const title=el('h3',data.question);title.tabIndex=-1;output.append(title);
    if(variants){
     appendNamedForecast(output,result,variants);
     appendDiscovery(output,result);
     const ref=marketReference(result.market_url||'');if(ref)output.append(anchor(ref,'Открыть событие на Polymarket'));
     announce('Разбор готов.');output.hidden=false;title.focus({preventScroll:true});title.scrollIntoView({block:'start'});return;
    }
    const comparison=el('div',undefined,'deepalpha-metrics');
    const metric=(name,value,note)=>{const box=el('div',undefined,'feature-card deepalpha-metric');
      box.append(el('h4',name),el('strong',value));if(note)box.append(el('p',note,'field-hint'));return box;};
    comparison.append(metric('Оценка DeepAlpha: «Да»',read.estimate||'Нет численного прогноза',
      read.range?'Сценарный диапазон: '+read.range+'. Точность на истории пока не подтверждена.':null));
    if(read.market)comparison.append(metric('Котировка Polymarket: «Да»',read.market,'Указано тобой · не оценка ИИ'));
    output.append(comparison);
    const scope=el('details');scope.append(el('summary','Какой исход оценён'),el('p',data.rules),
      el('p','Срок из формы: '+data.deadline.replace('T',' ')+' UTC.','field-hint'));
    mountSettlementRuleCard(scope,data.rules);
    const decision=el('details'),limits=forecastPriceLimits(forecast);
    decision.append(el('summary','Решение по цене: пока пропустить'),
      el('p',limits?'Нет подтверждённой цены покупки и комиссий. Ручная котировка не заменяет их.'
        :'Нет достаточно обоснованного диапазона для сравнения с ценой.'));
    if(limits){
      if(limits.yes>0)decision.append(el('p','«Да»: сравнивать только с полной ценой ниже '+pct(limits.yes)+' от выплаты.'));
      if(limits.no>0)decision.append(el('p','«Нет»: сравнивать только с полной ценой ниже '+pct(limits.no)+' от выплаты.'));
      decision.append(el('p','Это пороги по сценарному диапазону, а не вероятность выигрыша или гарантия преимущества.','field-hint'));
    }
    if(read.state)output.append(el('p',read.state));
    if(read.estimate&&forecast.summary)output.append(el('p',forecast.summary));
    if(forecast.uncertainty)output.append(el('h4','Что может изменить оценку'),el('p',forecast.uncertainty));
    const stress=forecast.countercheck,stressSource=sources.find(s=>s.id===stress?.source);
    if(read.estimate&&stressSource&&[stress?.text,stress?.evidence,stress?.trigger].every(x=>typeof x==='string'&&x.trim())){
      const check=el('section',undefined,'feature-card');
      const citation=el('p','Источник: ');citation.append(anchor(stressSource.url,'['+stressSource.id+'] '+stressSource.title));
      check.append(el('h4','А если Велия ошибается?'),el('p',stress.text),
        el('blockquote',stress.evidence),citation,
        el('p','Повод пересмотреть прогноз: '+stress.trigger));
      output.append(check);
    }
    const args=Array.isArray(forecast.arguments)?forecast.arguments:[];
    const argumentGrid=el('div',undefined,'deepalpha-arguments');
    for(const [side,heading] of [['yes','За «Да»'],['no','За «Нет»'],['unclear','Что остаётся неясным']]){
      const items=args.filter(i=>i?.side===side);if(!items.length)continue;
      const list=el('ul');for(const item of items){const source=sources.find(s=>s.id===item.source);
        const row=el('li',item.text+' ');if(source)row.append(anchor(source.url,'['+source.id+'] '+sourceCaption(source)));list.append(row);}
      const sideCard=el('section',undefined,'deepalpha-argument');sideCard.append(el('h4',heading),list);argumentGrid.append(sideCard);
    }
    if(argumentGrid.childElementCount)output.append(argumentGrid);
    if(sources.length){
      const list=el('ul');for(const source of sources){const li=el('li');
        li.append(anchor(source.url,'['+source.id+'] '+source.title),el('p',sourceCaption(source),'field-hint'));list.append(li);}
      const details=el('details');details.append(el('summary','Источники ('+sources.length+')'),list);output.append(details);
    }
    output.append(scope,decision);
    appendDiscovery(output,result);
    appendSnapshot(output,{account,key,prior,result,rerun:()=>f.requestSubmit(),announce});
    const ref=marketReference(result.market_url||'');if(ref){const line=el('p');line.append(anchor(ref,'Ссылка, которую ты указал'));output.append(line);}
    const stamp=new Date(result.unchanged&&prior?prior.as_of:result.as_of);if(Number.isFinite(stamp.getTime()))
      output.append(el('p','На '+stamp.toLocaleString('ru-RU',{timeZone:'UTC'})+' UTC. Оценка может измениться с новыми данными.','field-hint'));
    const edit=el('button','Изменить событие');edit.type='button';edit.onclick=()=>question.focus();output.append(edit);
    announce('Разбор готов.');output.hidden=false;title.focus({preventScroll:true});title.scrollIntoView({block:'start'});
   }catch(err){if(valid()&&err.name!=='AbortError')announce(err.message);}
   finally{if(valid()){f.removeAttribute('aria-busy');send.disabled=false;for(const input of controls)input.disabled=false;syncMode();pasted.setBusy(false);}}
 };
 if(url.value)queueMicrotask(()=>{if(valid())void loadImport();});
}

const newsStates={
 insufficient:'Пока не нашлось достаточно публикаций по этому событию.',
 developing:'Картина ещё складывается. Часть сообщений не подтверждена независимо.',
 conflicting:'Есть противоречия между сообщениями.',
 covered:'Найдены факты с подтверждением из нескольких источников.',
};
function mountNews(root,{account,signal,isCurrent,draft}){
 const form=el('form',undefined,'feature-form'), card=el('section',undefined,'feature-card');
 const query=el('input');query.required=true;query.minLength=8;query.maxLength=280;
 query.placeholder='Например: что известно о последнем решении ЕЦБ?';query.value=draft?.topic||'';
 const submit=el('button','Разобрать новости','feature-primary');submit.type='submit';
 const status=el('p',undefined,'feature-notice');status.setAttribute('role','status');status.hidden=true;
 const output=el('section',undefined,'feature-card');output.hidden=true;
 const valid=()=>!signal.aborted&&isCurrent()&&root.isConnected;
 const say=value=>{status.textContent=value;status.hidden=!value;};
 form.append(label('Какое событие разобрать?',query),submit);
 card.append(el('h3','Разбор события по новостям'),
  el('p','Можно без ссылки на Polymarket. Отделю подтверждённое от сообщений и спорных деталей.'),form,status,
  el('p','Тема отправляется в поиск. Не добавляй личные данные.','field-hint'));
 root.append(card,output);
 appendOfficial(root,{signal,isCurrent});
 query.addEventListener('input',()=>{query.setCustomValidity('');if(!output.hidden){output.hidden=true;output.replaceChildren();say('Тема изменилась. Запусти новый разбор.');}});
 form.onsubmit=async e=>{
  e.preventDefault();if(!valid()||submit.disabled)return;
  const topic=query.value.trim();
  if(topic.length<8){query.setCustomValidity('Укажи событие подробнее.');query.reportValidity();return;}
  output.hidden=true;output.replaceChildren();query.disabled=submit.disabled=true;form.setAttribute('aria-busy','true');say('Ищу публикации и сверяю сообщения…');
  try{
    const result=await requestDeepAlpha({mode:'news',topic,account,language:(document.documentElement.lang||'ru').slice(0,2)},{signal});
    if(!valid())return;
    const news=result.news||{},sources=Array.isArray(result.sources)?result.sources:[];
    const title=el('h3',topic);title.tabIndex=-1;
    const claims=Array.isArray(news.claims)?news.claims:[];
    output.append(title,el('p',Object.hasOwn(newsStates,news.status)?newsStates[news.status]:newsStates.insufficient));
    for(const [kind,heading] of [['confirmed','Что подтверждено'],['reported','Что сообщают'],['disputed','Что спорно']]){
      const selected=claims.filter(c=>c?.kind===kind);
      if(!selected.length)continue;
      const list=el('ul');
      for(const c of selected){const item=el('li',c.text);
        for(const id of c.sources||[]){const ref=sources.find(s=>s.id===id);
          if(ref)item.append(document.createTextNode(' '),anchor(ref.url,'['+ref.id+'] '+sourceCaption(ref)));}
        list.append(item);
      }
      output.append(el('h4',heading),list);
    }
    if(news.unknowns?.length){
      const list=el('ul');for(const u of news.unknowns)list.append(el('li',u));
      output.append(el('h4','Что ещё неизвестно'),list);
    }
    if(sources.length){
      const list=el('ul');for(const s of sources){const row=el('li');row.append(anchor(s.url,'['+s.id+'] '+s.title),el('p',sourceCaption(s),'field-hint'));list.append(row);}
      const details=el('details');details.append(el('summary','Источники ('+sources.length+')'),list);output.append(details);
    }
    appendDiscovery(output,result);
    const stamp=new Date(result.as_of);
    if(Number.isFinite(stamp.getTime()))output.append(el('p','Проверено '+stamp.toLocaleString('ru-RU',{timeZone:'UTC'})+' UTC','field-hint'));
    say('Разбор готов.');output.hidden=false;title.focus({preventScroll:true});title.scrollIntoView({block:'start'});
  }catch(err){if(valid()&&err.name!=='AbortError')say(err.message);}
  finally{if(valid()){query.disabled=submit.disabled=false;form.removeAttribute('aria-busy');}}
 };
}
export function mountDeepAlphaForecast(root,opts){
 const layout=el('div',undefined,'deepalpha-layout'), nav=el('div',undefined,'feature-actions deepalpha-navigation'),host=el('div',undefined,'deepalpha-content');
 const news=el('button','Разбор новостей'), forecast=el('button','Прогноз по Polymarket'),journal=el('button','Табло точности');
 nav.setAttribute('role','group');nav.setAttribute('aria-label','Режим DeepAlpha');
 news.type=forecast.type=journal.type='button';nav.append(forecast,news,journal);
 layout.append(nav,host);root.append(layout);
 let active=null,mode=null;
 const clear=()=>active?.abort();opts.signal.addEventListener('abort',clear,{once:true});
 function pick(next){
  if(opts.signal.aborted||mode===next)return;
  clear();mode=next;active=new AbortController();host.replaceChildren();
  news.setAttribute('aria-pressed',String(mode==='news'));forecast.setAttribute('aria-pressed',String(mode==='forecast'));
  journal.setAttribute('aria-pressed',String(mode==='journal'));
  (mode==='forecast'?mountForecast:mode==='journal'?mountPublicJournal:mountNews)(host,{...opts,signal:active.signal});
 }
 news.onclick=()=>pick('news');forecast.onclick=()=>pick('forecast');journal.onclick=()=>pick('journal');pick(opts.draft?.topic?'news':'forecast');
}

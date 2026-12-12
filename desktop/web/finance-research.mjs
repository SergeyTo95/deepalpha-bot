// Public company research; no private financial data is sent to external sources.
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const field=(title,type='text',value='')=>{const l=el('label',title),i=el('input');i.type=type;i.value=value;l.append(i);return [l,i];};
const names={revenue:'Выручка',gross_profit:'Валовая прибыль',operating_income:'Операционная прибыль',net_income:'Чистая прибыль',operating_cash_flow:'Операционный денежный поток',capex:'Капитальные затраты',assets:'Активы',liabilities:'Обязательства',equity:'Капитал',cash:'Денежные средства'};
export function mountFinanceResearch(root,{request,signal,toast}){
 const section=el('section');section.className='feature-card';section.append(el('h3','Financial Research'),el('p','Исследование публичных компаний и экономики. Не индивидуальная инвестиционная рекомендация. Внешние источники требуют активации администратором.'));
 const guard=()=>{signal?.throwIfAborted();if(!section.isConnected)throw new DOMException('Cancelled','AbortError');};
 const run=async(b,fn)=>{b.disabled=true;try{await fn();}catch(e){if(!signal?.aborted&&e.name!=='AbortError')toast(e.message);}finally{if(!signal?.aborted)b.disabled=false;}};
 const annual=el('details'),annualResult=el('div');annual.className='fin-fold';
 const inputs={};
 for(const [key,label,type] of [['cik','CIK компании','text'],['accession','Номер годового отчёта (accession)','text'],['start','Начало финансового года','date'],['end','Конец финансового года','date'],['as_of','Дата доступности отчёта','date']]){
   const [l,i]=field(label,type);inputs[key]=i;annual.append(l);
 }
 annual.prepend(el('summary','Годовая отчётность SEC — US GAAP / USD'),el('p','Номер отчёта возьми из списка SEC выше. Указывай точный финансовый год, а не календарный по умолчанию.'));
 const fetchAnnual=btn('Извлечь показатели',()=>run(fetchAnnual,async()=>{
   const data=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value.trim()]));
   const r=await request('research-annual',data,signal);guard();annualResult.replaceChildren(el('h4',r.name+' · '+r.period_end));
   const source=el('a','Открыть первичный отчёт SEC');source.href=r.source_url;source.target='_blank';source.rel='noopener noreferrer';annualResult.append(source);
   for(const [k,m] of Object.entries(r.metrics))annualResult.append(el('p',(names[k]||k)+': '+(m.value===null?(m.status==='conflict'?'противоречивые данные':'нет данных'):m.value+' USD · '+m.tag+' · опубликовано '+m.filed)));
 }));
 annual.append(fetchAnnual,annualResult);section.append(annual);
 const peers=el('details'),peerInput=el('textarea'),peerResult=el('pre');peerInput.rows=10;peerInput.maxLength=30000;peerResult.style.whiteSpace='pre-wrap';
 const sample={currency:'USD',period_start:'2020-01-01',period_end:'2020-12-31',market_date:'2021-03-01',source:'Пример: замените на источник',market_source:'Пример: замените на источник',revenue:'1000',net_income:'100',operating_income:'150',equity:'500',market_cap:'2000',debt:'100',cash:'200',ebitda:'180'};
 peerInput.value=JSON.stringify({companies:[{name:'Пример A',...sample},{name:'Пример B',...sample,market_cap:'2500'}]},null,2);
 const compare=btn('Сравнить компании',()=>run(compare,async()=>{
   const r=await request('research-peers',JSON.parse(peerInput.value),signal);guard();peerResult.textContent=JSON.stringify(r,null,2);
 }));
 peers.className='fin-fold';peers.append(el('summary','Сравнение компаний и мультипликаторы'),el('p','Демонстрационный JSON. Замени значения на проверенные показатели за одинаковый год и рыночную дату. Неизвестное указывай null. Автоматической рыночной оценки пока нет.'),peerInput,compare,peerResult);section.append(peers);
 const macro=el('details'),country=el('select'),indicator=el('select'),macroResult=el('div');
 const countrySearch=el('input'),catalogStatus=el('p','Загрузи официальный каталог стран и территорий.');
 countrySearch.placeholder='Поиск страны или кода';country.disabled=true;
 let countries=[];
 function renderCountries(){
   const old=country.value,term=countrySearch.value.trim().toLocaleLowerCase();
   country.replaceChildren();
   for(const item of countries){
     const label=item.name+' ('+item.code+')';
     if(term&&!label.toLocaleLowerCase().includes(term))continue;
     const o=el('option',label);o.value=item.code;country.append(o);
   }
   if(Array.from(country.options).some(o=>o.value===old))country.value=old;
   country.disabled=!country.options.length;
 }
 countrySearch.addEventListener('input',renderCountries);
 const loadCountries=btn('Загрузить все страны и территории',()=>run(loadCountries,async()=>{
   const r=await request('research-countries',{},signal);guard();
   countries=r.countries;renderCountries();catalogStatus.textContent='Доступно в каталоге: '+r.count+' стран и территорий. Не все показатели есть для каждой экономики.';
 }));
 for(const [v,l] of [['gdp_growth','Рост реального ВВП'],['inflation','Инфляция CPI'],['unemployment','Безработица'],['public_debt','Долг центрального правительства / ВВП'],['gdp_per_capita_growth','Рост реального ВВП на душу'],['current_account','Текущий счёт / ВВП'],['investment','Валовое накопление / ВВП'],['exports','Экспорт / ВВП'],['imports','Импорт / ВВП'],['real_interest_rate','Реальная процентная ставка']]){const o=el('option',l);o.value=v;indicator.append(o);}
 const loadMacro=btn('Получить годовую историю',()=>run(loadMacro,async()=>{
   if(!country.value)throw Error('Сначала загрузи каталог и выбери страну.');
   const r=await request('research-macro',{country:country.value,indicator:indicator.value},signal);guard();
   macroResult.replaceChildren(el('p',r.country+' · '+r.indicator_code+' · годовые показатели, %'));
   const a=el('a','Источник: World Bank WDI');a.href=r.source_url;a.target='_blank';a.rel='noopener noreferrer';macroResult.append(a);
   for(const p of r.observations)macroResult.append(el('p',p.year+': '+(p.value===null?'нет данных':p.value+'%')));
 }));
 macro.className='fin-fold';macro.open=true;macro.append(el('summary','Макроэкономика — все экономики Всемирного банка'),loadCountries,catalogStatus,countrySearch,country,indicator,loadMacro,macroResult,el('p','Годовые данные могут запаздывать и пересматриваться. Это не текущие ставки или оперативные новости.'));section.append(macro);root.append(section);
}

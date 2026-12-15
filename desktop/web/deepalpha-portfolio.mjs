import {renderCsvPair} from './deepalpha-risk.mjs';
/** Strict, non-executable CSV for same-currency, closed daily portfolio history. */
const CAP=98304, NUM=/^\d{1,12}(?:\.\d{1,12})?$/u, ISO=/^\d{4}-\d{2}-\d{2}$/u;
const tag=(name,txt,cls)=>{const n=document.createElement(name);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
const fmt=v=>v===null?'недоступно':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(v);
export function parsePortfolioCsv(text){
 if(typeof text!=='string'||text.length>CAP)throw Error('CSV больше 96 КБ.');
 const lines=text.replace(/^\ufeff/u,'').trim().split(/\r?\n/u),head=lines.shift()?.split(',').map(x=>x.trim())||[];
 const assets=head.slice(1);
 if(head[0]?.toLowerCase()!=='date'||assets.length<2||assets.length>8||new Set(assets).size!==assets.length||
    assets.some(x=>!/^[A-Z][A-Z0-9]{0,15}$/u.test(x)))throw Error('Первая строка: date и 2–8 разных тикеров, например date,BTC,ETH,SOL.');
 const minimum=assets.length===2?31:121;
 if(lines.length<minimum||lines.length>731)throw Error('Нужно от '+minimum+' до 731 закрытых дневных строк.');
 const dates=[],prices=[];
 const midnight=new Date().toISOString().slice(0,10);
 let previous=null;
 for(const line of lines){
   const [stamp,...cells]=line.split(',').map(s=>s.trim()),ms=Date.parse(stamp+'T00:00:00Z');
   if(!ISO.test(stamp)||!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==stamp||
      stamp>=midnight||(previous!==null&&ms-previous!==86400000))throw Error('Нужны последовательные завершённые даты UTC, без пропусков.');
   if(cells.length!==assets.length||cells.some(x=>!NUM.test(x)||Number(x)<=0||Number(x)>1e12))
     throw Error('Укажи положительные цены с точкой и без разделителя тысяч.');
   previous=ms;dates.push(stamp);prices.push(cells.map(Number));
 }
 return {assets,dates,prices};
}
export function portfolioWeights(text,count){
 if(typeof text!=='string'||text.length>180)throw Error('Укажи веса в процентах.');
 if(!text.trim())return Array.from({length:count},()=>1/count);
 const vals=text.split(/[;\s]+/u).map(x=>x.replace(',', '.'));
 if(vals.length!==count||vals.some(x=>!NUM.test(x)||Number(x)>100))throw Error('Веса перечисляются через пробел в порядке столбцов.');
 const fractions=vals.map(x=>Number(x)/100);
 if(Math.abs(fractions.reduce((a,b)=>a+b,0)-1)>1e-9)throw Error('Веса должны складываться ровно в 100%.');
 return fractions;
}
export function mountDeepAlphaPortfolio(root,{request,signal,account,isCurrent,draft={}}){
 const alive=()=>isCurrent()&&!signal.aborted&&root.isConnected;
 const card=tag('section',undefined,'feature-card'),out=tag('section',undefined,'feature-card'),f=tag('form',undefined,'feature-form');
 out.hidden=true;
 const title=tag('h3','Сравнение активов и риск портфеля');
 const sample=tag('button','Загрузить пример с условными ценами');sample.type='button';
 const quoteNote=tag('p','Автоматическую загрузку котировок пока не включали. CSV не сохраняется. Списаний нет.','field-hint');
 const file=tag('input');file.type='file';file.accept='.csv,text/csv';
 const weights=tag('input');weights.placeholder='50 30 20';weights.maxLength=180;
 const fee=tag('input');fee.type='number';fee.min='0';fee.max='200';fee.step='1';fee.value='10';
 const currency=tag('input');currency.type='checkbox';currency.required=true;
 const field=(text,control,cls)=>{const node=tag('label',text,cls);node.append(control);return node;};
 const run=tag('button','Рассчитать по CSV','feature-primary');run.type='submit';run.disabled=true;
 const status=tag('p','CSV не выбран.','feature-notice');status.setAttribute('role','status');
 card.append(title,tag('p','Загрузи дневные цены закрытия в одной валюте. Два тикера для сравнения и стресс-теста, от трёх для расчёта риска портфеля. Пример заголовка: date,BTC,ETH,SOL.'),quoteNote,
   f,status,sample);
 const weightsField=field('Веса через пробел, в %. Пусто = равные веса',weights);
 const feeField=field('Расходы на ребалансировку, б.п. (10 = 0,1%)',fee);
 f.append(field('CSV с дневными ценами',file),weightsField,feeField,
   field('Все столбцы в одной валюте котировки',currency,'feature-check'),run);
 root.append(card,out);
 let parsed=null,reading=0,busy=false,isSample=false,rendered=null;
 const endReport=()=>rendered?.abort();
 signal.addEventListener('abort',endReport,{once:true});
 function update(){
   run.disabled=!parsed||busy||!currency.checked;sample.disabled=file.disabled=currency.disabled=busy;
   const pair=parsed?.assets.length===2;
   weightsField.hidden=feeField.hidden=pair;
   weights.disabled=fee.disabled=pair||busy;
 }
 update();
 sample.onclick=()=>{
   if(!alive()||busy)return;
   reading++;file.value='';isSample=true;currency.checked=true;
   const pair=draft?.assets?.length===2?draft.assets:['BTC','ETH'];
   const start=Date.UTC(2024,0,1), n=366;
   parsed={assets:pair,dates:Array.from({length:n},(_,i)=>new Date(start+i*86400000).toISOString().slice(0,10)),
     prices:Array.from({length:n},(_,i)=>[100+i*.16+24*Math.sin(i/5),100+i*.09+16*Math.sin(i/6)+8*Math.cos(i/4)])};
   status.textContent='Загружен условный пример. Это не биржевые данные.';
   update();
 };
 currency.onchange=update;
 file.onchange=async()=>{
   const seq=++reading;parsed=null;isSample=false;currency.checked=false;update();status.textContent='Проверяем формат…';
   try{
     const selected=file.files?.[0];
     if(!selected){status.textContent='CSV не выбран.';return;}
     if(selected.size>CAP)throw Error('CSV больше 96 КБ.');
     const data=parsePortfolioCsv(await selected.text());
     if(!alive()||seq!==reading)return;
     parsed=data;status.textContent=data.assets.join(', ')+' · '+data.dates.length+' закрытых дней.';
   }catch(e){if(alive()&&seq===reading)status.textContent=e.message;}
   finally{if(alive()&&seq===reading)update();}
 };
 f.onsubmit=async e=>{
   e.preventDefault();if(!alive()||run.disabled)return;
   const pair=parsed.assets.length===2,d=Number(draft?.days);
   let mode;
   try{
     mode=pair?{mode:'pair',days:Number.isInteger(d)&&d>=30&&d<=365?d:Math.min(365,parsed.dates.length-1)}
       :{mode:'portfolio',weights:portfolioWeights(weights.value,parsed.assets.length),fee_bps:Number(fee.value)};
     if(pair&&mode.days>=parsed.dates.length)throw Error('Для '+mode.days+' дней расчёта нужно минимум '+(mode.days+1)+' цен закрытия.');
   }catch(err){status.textContent=err.message;return;}
   const demo=isSample;
   busy=true;update();status.textContent='Считаем риск…';
   try{
     const {analysis}=await request('deepalpha/csv/analyze',{
       method:'POST',signal,data:{...parsed,...mode,same_quote:true,account}
     });
     if(!alive())return;
     endReport();
     if(pair){
       rendered=new AbortController();
       out.hidden=false;
       const head=renderCsvPair(out,analysis,rendered.signal);
       out.insertBefore(tag('p',demo?'Условный пример. Это не биржевые цены.':'Источник: твой CSV. Данные не сверялись с биржами.','feature-notice'),head);
       head.focus({preventScroll:true});out.scrollIntoView({block:'start'});status.textContent='Анализ готов.';
       return;
     }
     const h=tag('h3','Вклад активов в риск');h.tabIndex=-1;
     const rows=tag('ul');
     for(const row of analysis.risk_contributions)rows.append(tag('li',
       row.asset+': вес '+fmt(row.weight*100)+'%, вклад в риск '+(row.risk_share_pct===null?'не определяется':fmt(row.risk_share_pct)+'%')));
     out.replaceChildren(h,tag('p','Годовая волатильность: '+fmt(analysis.annualized_volatility_pct)+'%. Суммарная доля риска может включать отрицательный вклад.'),rows,
       tag('h4','Проверка на последующем отрезке: '+analysis.holdout_days+' дней'),
       tag('p','Твои веса: доходность '+fmt(analysis.holdout.return_pct)+'%, просадка '+fmt(analysis.holdout.max_drawdown_pct)+'%.'),
       tag('p','Равные веса: доходность '+fmt(analysis.baseline.return_pct)+'%, просадка '+fmt(analysis.baseline.max_drawdown_pct)+'%.'),
       tag('p','Это расчёт на исторических данных, не рекомендация по составу портфеля.','field-hint'));
     out.hidden=false;h.focus({preventScroll:true});out.scrollIntoView({block:'start'});status.textContent='Анализ готов.';
   }catch(error){if(alive())status.textContent=error.status===422?'Проверь даты и цены в CSV: анализ не может использовать неполные или некорректные данные.':error.message;}
   finally{busy=false;if(alive())update();}
 };
}

import {STRATEGIES,POLICY,parseCandlesCsv,backtest,compareStrategies,committeePlan} from './finance-trading-engine.mjs';
const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
const btn=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n;};
function field(label,input){const l=el('label',label);l.append(input);return l;}
function select(entries){const s=el('select');for(const [id,title] of entries){const o=el('option',title);o.value=id;s.append(o);}return s;}
const num=(value,min,max)=>{const i=el('input');i.type='number';i.value=String(value);i.min=String(min);i.max=String(max);i.step='any';return i;};
const format=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n);
function curveChart(result){
 const ns='http://www.w3.org/2000/svg',node=(tag,attrs)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);return n;};
 const a=result.test.curve,b=result.benchmark.curve,all=[result.initialCapital,...a.map(x=>x.equity),...b.map(x=>x.equity)],lo=Math.min(...all),hi=Math.max(...all),range=hi-lo||1;
 const svg=node('svg',{viewBox:'0 0 600 170',width:'100%',role:'img','aria-label':'Капитал в контрольном периоде: стратегия и базовый сценарий'});
 for(const [rows,color] of [[a,'#26977a'],[b,'#87919d']])svg.append(node('polyline',{points:rows.map((r,i)=>(10+580*i/Math.max(1,rows.length-1))+','+(160-150*(r.equity-lo)/range)).join(' '),fill:'none',stroke:color,'stroke-width':'2'}));
 return svg;
}
export function mountTradingLab(root,{signal,toast,open,missionClient}){
 const section=el('section');section.className='feature-card';section.append(el('h3','Trading Lab'),el('p','Проверь стратегию и виртуальный капитал на истории. Без реальных денег, без биржевых ключей.'));
 const details=el('details');details.className='fin-fold';details.append(el('summary','Проверить торговую стратегию'));
 const dataLabel=el('p','Загрузи CSV или передай историю из Financial Terminal.'),file=el('input');file.type='file';file.accept='.csv,text/csv';
 const strategy=select(Object.entries(STRATEGIES)),interval=select([['15','15 минут'],['60','1 час'],['240','4 часа'],['1440','1 день']]);interval.value='60';
 const capital=num(10000,100,1e9),entry=num(20,1,20),stop=num(10,1,10),fee=num(10,0,200),slip=num(10,0,200);
 const options=el('div');options.className='fin-fields';options.append(field('Стратегия',strategy),field('Интервал свечей',interval),field('Виртуальный капитал (валюта котировки)',capital));
 const advanced=el('details');advanced.className='fin-fold';advanced.append(el('summary','Риск и торговые расходы'));
 const fields=el('div');fields.className='fin-fields';fields.append(field('Доля при входе, % (до 20)',entry),field('Порог просадки, % (до 10)',stop),field('Комиссия, б.п.',fee),field('Проскальзывание, б.п.',slip));advanced.append(fields);
 let data=null,source='',last=null,version=0;const output=el('div');output.setAttribute('aria-live','polite');
 const valid=()=>!signal?.aborted&&section.isConnected;
 function setData(rows,label,minutes){
   version++;data=rows;source=label;last=null;if(minutes)interval.value=String(minutes);
   dataLabel.textContent=label+' · '+rows.length+' свечей';output.replaceChildren();
 }
 file.onchange=async()=>{const ticket=++version;data=null;last=null;output.replaceChildren();try{const f=file.files?.[0];if(!f)return;if(f.size>262144)throw Error('Файл слишком большой.');const csv=await f.text();if(!valid()||ticket!==version)return;setData(parseCandlesCsv(csv),'CSV пользователя');}catch(e){if(valid()&&ticket===version){dataLabel.textContent='CSV не загружен.';toast(e.message);}}};
 const demo=btn('Попробовать на учебных данных',()=>{
   file.value='';const minutes=Number(interval.value),step=minutes*60,end=Math.floor(Date.now()/1000/step)*step;
   const rows=Array.from({length:240},(_,i)=>{const close=100+Math.sin(i/9)*7+i*.035,open=100+Math.sin((i-1)/9)*7+(i-1)*.035;return {time:end-(240-i)*step,open,high:Math.max(open,close)+1,low:Math.min(open,close)-1,close,volume:100};});
   setData(rows,'Искусственный учебный ряд — не рыночные данные',minutes);
 });
 const run=btn('Запустить симуляцию',()=>{try{
   if(!data)throw Error('Сначала выбери данные.');
   const r=backtest({candles:data,interval:Number(interval.value),strategy:strategy.value,capital:capital.value,entryPercent:entry.value,stopPercent:stop.value,feeBps:fee.value,slippageBps:slip.value});
   last={r,source};output.replaceChildren(el('h4','Результат на последних 30% истории'),el('p',source+' · '+r.testBars+' свечей · '+new Date(r.splitTime*1000).toISOString()));
   const kpis=el('div');kpis.className='fin-kpis';
   for(const [label,value] of [['Виртуальный капитал',format(r.test.endingCapital)],['Доходность',format(r.test.returnPercent)+'%'],['Просадка',format(r.test.maxDrawdownPercent)+'%'],['Исполнения',String(r.test.trades.length)]]){
     const k=el('div');k.className='fin-kpi';const v=el('div',value);v.className='fin-kpi-value';k.append(el('span',label),v);kpis.append(k);}
   output.append(kpis,curveChart(r),el('p','Зелёная: стратегия; серая: вход с той же долей капитала и тем же ограничителем риска, без сигнала.'),el('p','Предыдущий период: '+format(r.history.returnPercent)+'%; базовый сценарий на контрольном: '+format(r.benchmark.returnPercent)+'%.'));
   if(r.test.riskStopTriggered)output.append(el('p','Сработал порог риска. Фактическая модельная просадка может быть выше установленного порога.'));
   const audit=el('details');audit.className='fin-fold';audit.append(el('summary','Исполнения и условия расчёта'));
   for(const t of r.test.trades)audit.append(el('p',new Date(t.time*1000).toISOString()+' · '+(t.side==='buy'?'Покупка':'Продажа')+' · цена '+format(t.price)+' · комиссия '+format(t.fee)));
   for(const text of r.limitations)audit.append(el('p',text));output.append(audit);
 }catch(e){last=null;output.replaceChildren(el('p',e.message));}});
 run.className='feature-primary';
 const compare=btn('Сравнить все стратегии',()=>{try{
   if(!data)throw Error('Сначала выбери данные.');
   const results=compareStrategies({candles:data,interval:Number(interval.value),capital:capital.value,entryPercent:entry.value,stopPercent:stop.value,feeBps:fee.value,slippageBps:slip.value});
   last=null;output.replaceChildren(el('h4','Сравнение '+results.length+' стратегий'),el('p',source+' · одинаковые исходные данные, риск и комиссии. Последние 30%: '+results[0].testBars+' свечей.'));
   const wrap=el('div');wrap.className='fin-table-wrap';const table=el('table'),head=el('thead'),header=el('tr'),body=el('tbody');
   for(const name of ['Стратегия','Первые 70%*','Последние 30%','Просадка','Исполнения','Риск-стоп'])header.append(el('th',name));
   head.append(header);table.append(head);
   for(const r of results){const row=el('tr');for(const v of [r.label,format(r.historyReturn)+'%',format(r.testReturn)+'%',format(r.drawdown)+'%',String(r.executions),r.halted?'Да':'Нет'])row.append(el('td',v));body.append(row);}
   table.append(body);wrap.append(table);output.append(wrap,el('p','* После 30 свечей прогрева. Базовый сценарий: '+format(results[0].benchmark)+'%. Сравнение исследовательское: выбор лидера по этому же контрольному периоду требует нового независимого теста.'));
   const download=btn('Скачать сравнение CSV',()=>{const csv=['strategy,history_return_percent,test_return_percent,drawdown_percent,executions,fees,risk_stop,benchmark_return_percent,test_bars,split_time',...results.map(r=>[r.strategy,r.historyReturn,r.testReturn,r.drawdown,r.executions,r.fees,r.halted,r.benchmark,r.testBars,r.splitTime].join(','))].join('\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));const a=el('a');a.href=url;a.download='velia-strategy-comparison.csv';section.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});output.append(download);
 }catch(e){last=null;output.replaceChildren(el('p',e.message));}});
 for(const input of [interval,strategy,capital,entry,stop,fee,slip])input.addEventListener('change',()=>{last=null;output.replaceChildren();});
 const help=el('details');help.className='fin-fold';help.append(el('summary','Формат CSV и библиотека стратегий'),el('p','120–720 последовательных закрытых свечей 24/7. Заголовок: time,open,high,low,close,volume. time — Unix в секундах. CSV остаётся в браузере. Для рынков с торговыми сессиями нужен отдельный календарь.'));
 const link=el('a','Открыть исходную библиотеку 44 стратегий');link.href='https://github.com/51bodila/awesome-chatgpt-trading/tree/main/strategies';link.target='_blank';link.rel='noopener noreferrer';help.append(link,el('p','Встроены двенадцать собственных упрощённых алгоритмов; библиотека не установлена целиком.'));
 details.append(options,dataLabel,field('История CSV',file),demo,advanced,run,compare,output,help);section.append(details);
 if(missionClient){
   const ai=el('details');ai.className='fin-fold';ai.append(el('summary','ИИ-команда: исследование рынка'));
   const goal=el('textarea');goal.maxLength=3000;goal.placeholder='Актив, вопрос и проверенные исходные данные';const model=select([['velia-flash','Flash'],['velia-quantum','Quantum'],['velia-pro','PRO']]);
   const attach=el('input');attach.type='checkbox';
   const create=btn('Создать исследовательское поручение',async()=>{create.disabled=true;try{
     const question=goal.value.trim();if(!question)throw Error('Укажи вопрос исследования.');
     let task=question;
     if(attach.checked){if(!last)throw Error('Сначала выполни симуляцию.');const {r,source}=last;task+='\nПользователь разрешил передать сводку симуляции: '+JSON.stringify({source,strategy:r.strategy,interval:r.interval,capital:r.initialCapital,holdoutBars:r.testBars,splitTime:r.splitTime,returnPercent:r.test.returnPercent,drawdownPercent:r.test.maxDrawdownPercent,fees:r.feeBps,slippage:r.slippageBps,riskStop:r.test.riskStopTriggered,entryPercent:r.entryPercent,stopPercent:r.stopPercent});}
     const m=await missionClient.create(committeePlan({goal:task,model:model.value,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC',requestId:crypto.randomUUID()}),signal);if(valid()){toast('Черновик создан. Проверь план и запусти вручную.');open('autopilot',{tab:'missions',missionId:m.id});}
   }catch(e){if(valid())toast(e.message);}finally{if(valid())create.disabled=false;}});
   ai.append(el('p','Два последовательных вызова выбранной модели: аргументы за/против и проверка рисков. Используются обычные лимиты и токены. Не подключены независимые рыночные агенты или автоматический поиск котировок.'),field('Задача',goal),field('Модель',model),field('Передать модели сводку последней симуляции',attach),create);section.append(ai);
 }
 section.append(el('p','Реальная торговля: закрыта. Нет API-ключей, отправки ордеров или фонового исполнения. Исторический тест не сохраняется; отдельный виртуальный портфель доступен ниже.'));
 root.append(section);
 return {acceptHistory:r=>{if(!valid()||!r?.candles)return;file.value='';setData(r.candles,(r.pair||'Собственный ряд')+' · '+r.source,r.interval_minutes);details.open=true;}};
}

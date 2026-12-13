// Independent educational simulator. No network, broker, credentials, model or persistence.
export const STRATEGIES=Object.freeze({
 trend:'Тренд: цена выше SMA 20',
 crossover:'Пересечение SMA 10 / 30',
 momentum:'Импульс за 20 свечей',
 reversal:'Возврат к среднему за 5 свечей',
 breakout:'Пробой диапазона 20 / 10',
 bollinger:'Возврат в полосы Боллинджера',
 rsi:'RSI 14 (простое среднее): возврат',
 volume:'Тренд с подтверждением объёмом',
 ema:'EMA 9 / 21',
 roc:'Темп изменения цены 12 свечей',
 stochastic:'Стохастик 14: возврат',
 channel:'Положение в диапазоне 20 свечей'
});
export const POLICY=Object.freeze({maxEntryPercent:20,drawdownStopPercent:10,maxBars:720,minBars:120,holdout:0.30});
const finite=(v,min,max)=>{if(typeof v==='string'&&!/^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/.test(v))throw Error('Некорректное число.');if(typeof v!=='number'&&typeof v!=='string')throw Error('Некорректное число.');const n=Number(v);if(!Number.isFinite(n)||n<min||n>max)throw Error('Число вне допустимого диапазона.');return n;};
const avg=(x,end,n)=>{let sum=0;for(let k=end-n+1;k<=end;k++)sum+=x[k];return sum/n;};
export function parseCandlesCsv(text){
 if(typeof text!=='string'||text.length>262144)throw Error('CSV должен быть меньше 256 КБ.');
 const lines=text.replace(/^\uFEFF/,'').trim().split(/\r?\n/);
 if(lines.shift()?.trim()!=='time,open,high,low,close,volume'||lines.length>POLICY.maxBars)throw Error('Колонки CSV: time,open,high,low,close,volume; максимум 720 строк.');
 return lines.map(line=>{const c=line.trim().split(',');if(c.length!==6)throw Error('Некорректная строка CSV.');const [time,open,high,low,close,volume]=c;return {time:finite(time,0,4102444800),open,high,low,close,volume};});
}
export function validateSeries(rows,interval,now=Math.floor(Date.now()/1000)){
 if(![15,60,240,1440].includes(interval)||!Array.isArray(rows)||rows.length<POLICY.minBars||rows.length>POLICY.maxBars)throw Error('Нужно 120–720 закрытых свечей одного интервала.');
 const step=interval*60;let previous=null;
 return rows.map(r=>{
   if(!r||typeof r!=='object'||Array.isArray(r))throw Error('Некорректная свеча.');
   const t=r.time;if(!Number.isSafeInteger(t)||t<0||t%step||t+step>now||(previous!==null&&t!==previous+step))throw Error('Свечи должны быть закрытыми, последовательными, без пропусков.');
   previous=t;const o=finite(r.open,1e-12,1e12),h=finite(r.high,1e-12,1e12),l=finite(r.low,1e-12,1e12),c=finite(r.close,1e-12,1e12),v=finite(r.volume,0,1e18);
   if(l>Math.min(o,c)||h<Math.max(o,c)||l>h)throw Error('Неверные OHLC.');
   return {time:t,open:o,high:h,low:l,close:c,volume:v};
 });
}
function emaAt(x,i,n){let v=avg(x,n-1,n);const alpha=2/(n+1);for(let k=n;k<=i;k++)v+=alpha*(x[k]-v);return v;}
function desired(strategy,x,i,held,rows){
 if(i<29)return false;
 if(strategy==='trend')return x[i]>avg(x,i,20);
 if(strategy==='crossover')return avg(x,i,10)>avg(x,i,30);
 if(strategy==='momentum')return x[i]>x[i-20];
 if(strategy==='breakout')return held?x[i]>=Math.min(...x.slice(i-10,i)):x[i]>Math.max(...x.slice(i-20,i));
 if(strategy==='bollinger'){const mean=avg(x,i,20),sd=Math.sqrt(x.slice(i-19,i+1).reduce((a,v)=>a+(v-mean)**2,0)/20);return held?x[i]<mean:x[i]<mean-2*sd;}
 if(strategy==='rsi'){let gain=0,loss=0;for(let k=i-13;k<=i;k++){const delta=x[k]-x[k-1];gain+=Math.max(0,delta);loss+=Math.max(0,-delta);}const rsi=!gain&&!loss?50:!loss?100:100-100/(1+gain/loss);return held?rsi<50:rsi<30;}
 if(strategy==='ema')return emaAt(x,i,9)>emaAt(x,i,21);
 if(strategy==='roc'){const roc=x[i]/x[i-12]-1;return held?roc>0:roc>0.025;}
 if(strategy==='stochastic'){const w=rows.slice(i-13,i+1),lo=Math.min(...w.map(r=>r.low)),hi=Math.max(...w.map(r=>r.high)),k=hi===lo?50:100*(x[i]-lo)/(hi-lo);return held?k<80:k<20;}
 if(strategy==='channel'){const w=rows.slice(i-19,i+1),lo=Math.min(...w.map(r=>r.low)),hi=Math.max(...w.map(r=>r.high)),v=hi===lo?0.5:(x[i]-lo)/(hi-lo);return held?v>0.4:v>0.8;}
 if(strategy==='volume'){const v=rows.slice(i-20,i).reduce((a,r)=>a+r.volume,0)/20;return held?x[i]>avg(x,i,20):x[i]>avg(x,i,20)&&v>0&&rows[i].volume>1.5*v;}
 const mean=avg(x,i,5);return held?x[i]<mean:x[i]<mean*.98;
}
function simulate(rows,strategy,start,end,capital,entry,stop,fee,slip,baseline=false){
 const x=rows.map(r=>r.close),curve=[],trades=[];let cash=capital,qty=0,peak=capital,dd=0,fees=0,halted=false,breached=false,signal=false,entryExposure=0;
 const mark=p=>cash+qty*p*(1-slip)*(1-fee);
 const observe=p=>{const equity=mark(p);peak=Math.max(peak,equity);dd=Math.max(dd,(peak-equity)/peak);if(dd>=stop){halted=true;breached=true;}return equity;};
 for(let i=start;i<end;i++){
   const r=rows[i];
   // At the opening price, only previous closed-bar information is available.
   // A gap can cross the risk limit before an exit is possible.
   observe(r.open);
   const want=!halted&&(baseline||signal);
   if(qty>0&&!want){
     const price=r.open*(1-slip),gross=qty*price,charge=gross*fee;
     cash+=gross-charge;fees+=charge;trades.push({time:r.time,side:'sell',price,qty,fee:charge,reason:halted?'risk_stop':'signal'});qty=0;
   }
   if(!qty&&want){
     const price=r.open*(1+slip),budget=Math.min(cash,cash*entry),gross=budget/(1+fee),charge=gross*fee;
     qty=gross/price;cash-=gross+charge;fees+=charge;
     entryExposure=Math.max(entryExposure,gross/(cash+gross+charge));
     trades.push({time:r.time,side:'buy',price,qty,fee:charge,reason:baseline?'benchmark':'signal'});
   }
   const equity=observe(r.close);
   curve.push({time:r.time,equity});
   signal=!halted&&desired(strategy,x,i,qty>0,rows);
 }
 // Final value is marked net of hypothetical exit costs; no fabricated terminal fill.
 return {endingCapital:curve.at(-1).equity,returnPercent:(curve.at(-1).equity/capital-1)*100,maxDrawdownPercent:dd*100,
   trades,curve,feesPaid:fees,positionOpen:qty>0,riskStopTriggered:breached,halted,maxEntryExposurePercent:entryExposure*100};
}
export function backtest({candles,interval,strategy,capital,entryPercent=20,stopPercent=10,feeBps=10,slippageBps=10},now){
 if(!Object.hasOwn(STRATEGIES,strategy))throw Error('Неизвестная стратегия.');
 const rows=validateSeries(candles,interval,now),initial=finite(capital,100,1e9),entry=finite(entryPercent,1,POLICY.maxEntryPercent)/100,stop=finite(stopPercent,1,POLICY.drawdownStopPercent)/100;
 const fee=finite(feeBps,0,200)/10000,slip=finite(slippageBps,0,200)/10000,split=Math.floor(rows.length*(1-POLICY.holdout));
 // Both periods start flat. The test is not used to tune parameters.
 const history=simulate(rows,strategy,30,split,initial,entry,stop,fee,slip);
 const test=simulate(rows,strategy,split,rows.length,initial,entry,stop,fee,slip);
 const benchmark=simulate(rows,strategy,split,rows.length,initial,entry,stop,fee,slip,true);
 return {mode:'historical_simulation',liveTrading:false,strategy,initialCapital:initial,interval,splitTime:rows[split].time,
   historicalBars:split-30,testBars:rows.length-split,entryPercent:entry*100,stopPercent:stop*100,feeBps:fee*10000,slippageBps:slip*10000,
   history,test,benchmark,limitations:['Fixed parameters; last 30% is chronological comparison, not proof of out-of-sample validity after repeated runs.',
    'Long only, no leverage, one asset, fractional quantity, next open execution, fixed fees and slippage. Entry allocation capped; later market exposure can drift.',
    'Risk stop checks open and close only, exits on next available open after close trigger; losses may exceed threshold. No intrabar or liquidity guarantee.',
    'Final equity marked after estimated liquidation costs. No dividends, taxes, market impact or funding. Floating point simulation only.']};
}
export function compareStrategies(input,now=Math.floor(Date.now()/1000)){
 // Independent replay for each rule: same data, expenses and risk policy.
 // No selection or tuning against the holdout. Results stay in catalog order.
 return Object.entries(STRATEGIES).map(([strategy,label])=>{
   const r=backtest({...input,strategy},now);
   return {strategy,label,historyReturn:r.history.returnPercent,testReturn:r.test.returnPercent,
     drawdown:r.test.maxDrawdownPercent,executions:r.test.trades.length,fees:r.test.feesPaid,
     halted:r.test.riskStopTriggered,benchmark:r.benchmark.returnPercent,testBars:r.testBars,splitTime:r.splitTime};
 });
}
export function committeePlan({goal,model,timeZone,requestId}){
 if(typeof goal!=='string'||!goal.trim()||goal.length>4500||!['velia-flash','velia-quantum','velia-pro'].includes(model)||!timeZone||!requestId)throw Error('Проверь задачу и модель.');
 const title='Trading Lab — исследование';
 return {goal:goal.trim(),model,time_zone:timeZone,request_id:requestId,plan:{title,steps:[
 {id:'s1',title:'Аргументы за и против',tool:'text.draft',arguments:{instruction:'Исследовательская симуляция. Раздели технические, фундаментальные, новостные и количественные аргументы на Bull и Bear. Только предоставленные факты; неизвестное явно обозначь. Не выдумывай цены, новости, статистику и ссылки. Не давай распоряжений на сделки.'}},
 {id:'s2',title:'Проверка рисков',tool:'text.draft',arguments:{instruction:'Критически проверь оба набора аргументов, исходные данные, тестовую методологию, комиссии, пропуски, возможную переоптимизацию и сценарий убытка. Составь полный исследовательский отчёт с условиями, при которых гипотеза опровергается. Не выдавай мнение за независимый аудит или гарантированную доходность. Никаких приказов или реальных сделок.'}},
 {id:'s3',title:'Проверка пользователем',tool:'review',arguments:{source_step:'s2'}},
 {id:'s4',title:'Исследовательский отчёт',tool:'document.export',arguments:{source_step:'s2',format:'pdf',title}}
 ]}};
}

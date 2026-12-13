// Native SVG closed-candle chart; no third-party frontend package.
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const pairs=['BTC/USD','ETH/USD','SOL/USD','BTC/EUR','ETH/EUR'];
const intervals=[15,60,240,1440];
const svgNode=(tag,attrs)=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n;};
export function candleChart(rows){
 const svg=svgNode('svg',{viewBox:'0 0 640 280',width:'100%',role:'img','aria-label':'Исторический свечной график'});
 const values=rows.slice(-120).map(r=>({...r,open:Number(r.open),high:Number(r.high),low:Number(r.low),close:Number(r.close)}));
 if(!values.length||values.some(r=>![r.open,r.high,r.low,r.close].every(Number.isFinite)))return svg;
 const lo=Math.min(...values.map(r=>r.low)),hi=Math.max(...values.map(r=>r.high)),range=hi-lo||Math.max(Math.abs(hi)*.01,1e-12);
 const left=12,right=570,top=15,bottom=250,y=v=>bottom-(v-lo)/range*(bottom-top),step=(right-left)/values.length;
 for(let i=0;i<=4;i++){const p=lo+(hi-lo)*i/4,pos=y(p);svg.append(svgNode('line',{x1:left,x2:right,y1:pos,y2:pos,stroke:'currentColor',opacity:.15}));const label=svgNode('text',{x:right+4,y:pos+4,fill:'currentColor','font-size':9});label.textContent=p.toPrecision(5);svg.append(label);}
 values.forEach((r,i)=>{const x=left+(i+.5)*step,color=r.close>=r.open?'#169c73':'#da5656';
   const g=svgNode('g',{}),tip=svgNode('title',{});tip.textContent=new Date(r.time*1000).toISOString()+' O '+r.open+' H '+r.high+' L '+r.low+' C '+r.close;
   g.append(tip,svgNode('line',{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:color}),
     svgNode('rect',{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:step*.64,height:Math.max(1,Math.abs(y(r.open)-y(r.close))),fill:color}));svg.append(g);});
 return svg;
}
export function mountFinanceTerminal(root,{request,signal,toast,onHistory}){
 const box=el('section');box.className='feature-card';box.append(el('h3','Financial Terminal'),el('p','Закрытые исторические свечи и технические индикаторы. Не торговые сигналы.'));
 const pair=el('select'),interval=el('select'),watch=el('div'),chart=el('div'),manual=el('textarea');
 for(const p of pairs){const o=el('option',p);o.value=p;pair.append(o);}
 for(const i of intervals){const o=el('option',i===1440?'1 день':i+' мин');o.value=String(i);interval.append(o);}
 interval.value='60';
 const watched=new Set();
 function drawWatch(){watch.replaceChildren();for(const p of watched){const row=el('span');row.append(btn(p,()=>{pair.value=p;}),btn('Удалить',()=>{watched.delete(p);drawWatch();}));watch.append(row);}}
 const add=btn('В список наблюдения',()=>{watched.add(pair.value);drawWatch();});
 const guard=()=>{signal?.throwIfAborted();if(!box.isConnected)throw new DOMException('Cancelled','AbortError');};
 async function run(b,action,data){
   b.disabled=true;chart.replaceChildren();
   try{const r=await request(action,data,signal);guard();
     chart.append(el('h4',(r.pair||'Введённый ряд')+' · '+r.source),el('p','Последняя закрытая свеча: '+new Date(r.last_closed_at*1000).toISOString()),candleChart(r.candles));
     chart.append(el('p','Непрерывных свечей для расчёта: '+r.contiguous_bars+(r.gap_detected?' · обнаружены пропуски':'')));
     const dl=el('dl');for(const [k,v] of Object.entries(r.indicators))dl.append(el('dt',k.toUpperCase()),el('dd',v===null?'Недостаточно данных':String(v)));chart.append(dl);
     if(onHistory)chart.append(btn('Передать историю в Trading Lab',()=>onHistory(r)));
     for(const l of r.limitations)chart.append(el('p',l));
   }catch(e){if(!signal?.aborted&&e.name!=='AbortError')toast(e.message);}finally{if(!signal?.aborted)b.disabled=false;}
 }
 const load=btn('Загрузить историю Kraken',()=>run(load,'terminal-market',{pair:pair.value,interval:Number(interval.value)}));
 manual.maxLength=52000;manual.rows=5;manual.placeholder='JSON: [{"time":unixSeconds,"open":"100","high":"110","low":"90","close":"105","volume":"10"}]';
 const calculate=btn('Рассчитать по своим свечам',()=>{try{const candles=JSON.parse(manual.value);run(calculate,'terminal-analyze',{candles,interval:Number(interval.value)});}catch(e){toast('Проверь формат JSON.');}});
 const controls=el('div');controls.className='fin-actions';controls.append(pair,interval,add,load);const advanced=el('details');advanced.className='fin-fold';advanced.append(el('summary','Собственные свечи (JSON)'),manual,calculate);box.append(controls,el('p','Список наблюдения действует только до закрытия раздела; не сохраняется.'),watch,el('p','Kraken: требуется активация источника администратором. Не текущая цена исполнения.'),chart,advanced);root.append(box);
}

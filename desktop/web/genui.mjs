// VELIA GenUI v1: declarative, bounded data only, no arbitrary model HTML or code.
// Native DOM widgets and lazy same-origin Apache ECharts adapter.
const FENCE = String.fromCharCode(96).repeat(3);
const keys = {
 kcal:['Калорийность','Energy','kcal'], protein_g:['Белки','Protein','g'],fat_g:['Жиры','Fat','g'],
 carbs_g:['Углеводы','Carbohydrates','g'],fiber_g:['Клетчатка','Fiber','g'],sugar_g:['Сахара','Sugars','g'],
 sodium_mg:['Натрий','Sodium','mg'],calcium_mg:['Кальций','Calcium','mg'],iron_mg:['Железо','Iron','mg'],
 magnesium_mg:['Магний','Magnesium','mg'],potassium_mg:['Калий','Potassium','mg'],zinc_mg:['Цинк','Zinc','mg'],
 vitamin_c_mg:['Витамин C','Vitamin C','mg'],folate_ug:['Фолат','Folate','µg'],vitamin_b12_ug:['Витамин B12','Vitamin B12','µg'],
 vitamin_d_ug:['Витамин D','Vitamin D','µg'],vitamin_e_mg:['Витамин E','Vitamin E','mg'],vitamin_k_ug:['Витамин K','Vitamin K','µg'],
 vitamin_a_rae_ug:['Витамин A (RAE)','Vitamin A (RAE)','µg'],monounsaturated_fat_g:['Мононенасыщенные жиры','Monounsaturated fat','g']
};
const clean=(v,max=160)=>typeof v==='string'?v.trim().slice(0,max):'';
const number=v=>typeof v==='number'&&Number.isFinite(v)&&Math.abs(v)<=1e12;
const validNum=v=>number(v)&&v>=0;
export function validateGenUI(raw){
 if(!raw||raw.v!==1||raw.type!=='nutrition'||!Array.isArray(raw.foods)||raw.foods.length<1||raw.foods.length>4)return null;
 const foods=[];
 for(const f of raw.foods){
  if(!f||!Number.isSafeInteger(f.id)||f.id<1||!clean(f.name)||!f.values||typeof f.values!=='object'||Array.isArray(f.values))return null;
  const values=Object.fromEntries(Object.keys(keys).filter(k=>Object.hasOwn(f.values,k)&&validNum(f.values[k])).map(k=>[k,f.values[k]]));
  if(!Object.keys(values).length)return null;
  foods.push({id:f.id,name:clean(f.name,180),values,grams:validNum(f.grams)&&f.grams>0&&f.grams<=2500?f.grams:null,
    retrieval:f.retrieval==='local_usda'?'local_usda':'usda_api',photo:f.photo===true});
 }
 return {v:1,type:'nutrition',foods};
}
export function splitGenUI(value,{pending=false}={}){
 const s=String(value??'');
 const marker='\n'+FENCE+'velia-genui';
 const at=s.lastIndexOf(marker);
 if(at<0)return {text:s,spec:null};
 const start=at+marker.length;
 const tail=s.slice(start);
 // Only reserve the exact fence header. Do not eat ordinary code examples.
 if(!tail.startsWith('\n'))return pending&&tail===''?{text:s.slice(0,at),spec:null}:{text:s,spec:null};
 const close=tail.indexOf('\n'+FENCE,1);
 if(close<0)return pending?{text:s.slice(0,at),spec:null}:{text:s,spec:null};
 if(tail.slice(close+4).trim()||close>16000)return {text:s,spec:null};
 try{const spec=validateGenUI(JSON.parse(tail.slice(1,close)));return spec?{text:s.slice(0,at).trimEnd(),spec}:{text:s,spec:null};}catch{return {text:s,spec:null};}
}
function numeric(value){
 const s=String(value).trim().replace(/\s/g,'').replace(',','.');
 if(!/^[+-]?\d+(?:\.\d+)?%?$/.test(s))return null;
 const n=Number(s.replace('%',''));return number(n)?{value:n,unit:s.endsWith('%')?'%':''}:null;
}
export function tableChart(rows){
 if(!Array.isArray(rows)||rows.length<3||rows.length>13)return null;
 const headers=rows[0];
 if(!Array.isArray(headers)||headers.length<2||headers.length>9||rows.slice(1).some(r=>!Array.isArray(r)||r.length!==headers.length))return null;
 const labels=rows.slice(1).map(r=>clean(r[0],90));
 if(labels.some(x=>!x)||new Set(labels).size!==labels.length)return null;
 const columns=[];
 for(let c=1;c<headers.length;c++){
  const items=rows.slice(1).map(r=>numeric(r[c]));
  if(items.some(x=>x===null)||items.some(x=>x.unit!==items[0].unit))continue;
  const title=clean(headers[c],100);
  if(title)columns.push({title,unit:items[0].unit,values:items.map(x=>x.value)});
 }
 return columns.length?{labels,columns}:null;
}
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
const locale=txt=>/[А-Яа-яЁё]/u.test(txt)?'ru':'en';
const fnum=(v,lang)=>new Intl.NumberFormat(lang,{maximumFractionDigits:2}).format(v);
const unitLabel=(unit,lang)=>lang==='ru'?({kcal:'ккал',g:'г',mg:'мг','µg':'мкг'}[unit]||unit):unit;
const label=(key,lang)=>keys[key][lang==='ru'?0:1];
let chartLibrary;
function chartModule(){return chartLibrary??=import('/web/genui-echarts.mjs').catch(()=>{chartLibrary=null;return null;});}
function chartView(parent,labels,values,title,unit,lang,signal){
 const section=el('div','vgu-chart');
 const list=el('div','vgu-bars');
 const max=Math.max(1,...values.map(v=>Math.abs(v)));
 labels.forEach((name,i)=>{
  const row=el('div','vgu-bar-row'),top=el('div','vgu-between');
  top.append(el('span','vgu-bar-label',name),el('strong','',fnum(values[i],lang)+(unit?' '+unit:'')));
  const track=el('div','vgu-track'),fill=el('div','vgu-fill');
  fill.style.width=Math.max(0,Math.abs(values[i])/max*100)+'%';
  if(values[i]<0)fill.classList.add('vgu-negative');
  track.append(fill);row.append(top,track);list.append(row);
 });
 section.append(list);parent.append(section);
 // Only load the larger chart library after a deliberate action.
 const toggle=el('button','vgu-button',lang==='ru'?'Интерактивный график':'Interactive chart');toggle.type='button';
 section.append(toggle);
 let instance=null,observer=null;
 const dispose=()=>{observer?.disconnect();instance?.dispose();instance=null;};
 signal?.addEventListener('abort',dispose,{once:true});
 toggle.onclick=async()=>{
  if(instance){dispose();section.querySelector('.vgu-canvas')?.remove();list.hidden=false;return;}
  toggle.disabled=true;const lib=await chartModule();toggle.disabled=false;
  if(!lib||signal?.aborted||!section.isConnected)return;
  const view=el('div','vgu-canvas');section.insertBefore(view,toggle);list.hidden=true;
  const fg=getComputedStyle(section).getPropertyValue('--text').trim()||'#eee';
  const muted=getComputedStyle(section).getPropertyValue('--muted').trim()||'#999';
  try{
   instance=lib.init(view,null,{renderer:'svg'});
   instance.setOption({animation:false,color:['#269b75'],aria:{enabled:true},textStyle:{color:fg},
    tooltip:{trigger:'axis',renderMode:'richText',confine:true},
    grid:{top:16,right:16,bottom:48,left:48,containLabel:true},
    xAxis:{type:'category',data:labels,axisLabel:{color:muted,hideOverlap:true,width:100,overflow:'truncate'}},
    yAxis:{type:'value',axisLabel:{color:muted},name:unit||undefined},
    series:[{name:title,type:'bar',data:values,barMaxWidth:36,itemStyle:{borderRadius:[5,5,0,0]}}]});
   if(typeof ResizeObserver==='function'){observer=new ResizeObserver(()=>instance?.resize());observer.observe(view);}
  }catch{dispose();view.remove();list.hidden=false;}
 };
 return {dispose};
}
function nutritionNode(spec,lang,signal){
 const ru=lang==='ru',root=el('section','vgu-card');
 root.setAttribute('aria-label',ru?'Пищевая ценность':'Nutrition facts');
 root.append(el('div','vgu-kicker','VELIA NUTRITION'),el('h3','vgu-title',ru?'Пищевая ценность':'Nutrition facts'));
 root.append(el('p','vgu-muted',ru?'Данные USDA на 100 г. Совпадение продукта предварительное.':'USDA data per 100 g. Food matches are provisional.'));
 if(spec.foods.length>1){
  const select=el('select','vgu-select');select.setAttribute('aria-label',ru?'Нутриент':'Nutrient');
  const common=Object.keys(keys).filter(k=>spec.foods.every(f=>Object.hasOwn(f.values,k)));
  for(const key of common){const o=el('option','',label(key,lang));o.value=key;select.append(o);}
  if(common.length){
   const wrap=el('div','');let chart=null;
   const draw=()=>{chart?.dispose();wrap.replaceChildren();const key=select.value;chart=chartView(wrap,spec.foods.map(f=>f.name),spec.foods.map(f=>f.values[key]),label(key,lang),unitLabel(keys[key][2],lang),lang,signal);};
   root.append(select,wrap);select.onchange=draw;draw();
  }
 }
 for(const food of spec.foods){
  const part=el('div','vgu-food'),heading=el('div','vgu-between');
  heading.append(el('strong','vgu-food-name',food.name),el('span','vgu-source-tag',food.retrieval==='local_usda'?'USDA · Local':'USDA · API'));
  part.append(heading);
  const amount=el('label','vgu-between',ru?'Размер порции':'Portion');
  const qty=el('strong','');amount.append(qty);const slider=el('input','vgu-range');
  slider.type='range';slider.min='1';slider.max=String(Math.max(500,food.grams||100));slider.step='1';slider.value=String(Math.round(food.grams||100));slider.setAttribute('aria-label',ru?'Порция в граммах':'Portion in grams');
  part.append(amount,slider);
  const grid=el('div','vgu-metrics'),detail=el('details','vgu-details');detail.append(el('summary','',ru?'Все доступные нутриенты':'All available nutrients'));
  const values=el('div','vgu-details-grid');detail.append(values);
  const render=()=>{
   const grams=Number(slider.value);qty.textContent=fnum(grams,lang)+' '+unitLabel('g',lang);grid.replaceChildren();values.replaceChildren();
   for(const k of Object.keys(keys)){
    if(!Object.hasOwn(food.values,k))continue;
    const value=fnum(food.values[k]*grams/100,lang)+' '+unitLabel(keys[k][2],lang);
    if(['kcal','protein_g','fat_g','carbs_g','fiber_g'].includes(k)){
     const item=el('div','vgu-metric');item.append(el('span','vgu-muted',label(k,lang)),el('strong','',value));grid.append(item);
    }
    const line=el('div','vgu-between');line.append(el('span','',label(k,lang)),el('strong','',value));values.append(line);
   }
  };
  slider.oninput=render;render();part.append(grid,detail);
  const link=el('a','vgu-source-link','FDC '+food.id);link.href='https://fdc.nal.usda.gov/food-details/'+food.id+'/nutrients';link.target='_blank';link.rel='noopener noreferrer';
  part.append(link);if(food.photo)part.append(el('p','vgu-muted',ru?'Фото не определяет точный вес.':'A photo cannot establish exact weight.'));root.append(part);
 }
 return root;
}
export function mountGenUI(content,raw,{signal,tableCharts=true}={}){
 const {text,spec}=splitGenUI(raw);const lang=locale(text);
 if(spec){content.append(nutritionNode(spec,lang,signal));return;}
 if(!tableCharts)return;
 // Generic, local visualizations from already rendered numerical Markdown tables.
 // Original table remains visible; no fabricated numbers or claims of verification.
 for(const table of Array.from(content.querySelectorAll('table')).slice(0,2)){
  const rows=Array.from(table.rows).map(r=>Array.from(r.cells).map(c=>c.textContent));
  const data=tableChart(rows);if(!data)continue;
  const root=el('section','vgu-card vgu-table-card');
  root.append(el('h3','vgu-title',lang==='ru'?'Сравнение данных':'Data comparison'));
  const sel=el('select','vgu-select');sel.setAttribute('aria-label',lang==='ru'?'Показатель':'Metric');
  data.columns.forEach((c,i)=>{const o=el('option','',c.title);o.value=String(i);sel.append(o);});
  const wrap=el('div','');let chart=null;
  const draw=()=>{chart?.dispose();wrap.replaceChildren();const c=data.columns[Number(sel.value)||0];chart=chartView(wrap,data.labels,c.values,c.title,c.unit,lang,signal);};
  root.append(sel,wrap,el('p','vgu-muted',lang==='ru'?'Визуализация чисел из ответа.':'Visualization of numbers in the answer.'));table.after(root);sel.onchange=draw;draw();
 }
}

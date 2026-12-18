import {companyVisualData,companyVisualStatuses} from './company-visual-data.mjs';

const modes=[
 ['infographic','Отчёт','Итоги по задачам за семь календарных дней.'],
 ['graph','Карта','Связи проектов и записей. Это не зависимости между задачами.'],
 ['flow','Процесс','Черновик для редактирования. Рабочие задачи не изменятся.'],
 ['board','Доска','Набросок поверх рабочего плана. Скачай файл, чтобы сохранить правки.'],
 ['charts','Графики','Завершённые задачи и, если разрешено, учтённые оплаты.'],
];
const loaders={
 infographic:()=>import('/web/vis/viz-infographic.mjs'),
 graph:()=>import('/web/vis/viz-graph.mjs'),
 flow:()=>import('/web/vis/viz-flow.mjs'),
 board:()=>import('/web/vis/viz-board.mjs'),
 charts:()=>import('/web/vis/viz-charts.mjs'),
};
const formats={infographic:[['svg','Скачать SVG']],charts:[['svg','Скачать SVG']]};

export function mountCompanyVisualization(root,{source,project='',isCurrent=()=>true,onOpen=()=>{},loadersByMode=loaders}){
 const doc=root.ownerDocument;
 const create=(tag,label,css)=>{const n=doc.createElement(tag);if(label!==undefined)n.textContent=label;if(css)n.className=css;return n;};
 const button=(label,fn)=>{const b=create('button',label);b.type='button';b.onclick=fn;return b;};
 const select=(label,entries)=>{const n=create('select');n.setAttribute('aria-label',label);
  for(const [value,title] of entries){const o=create('option',title);o.value=value;n.append(o);}return n;};
 const alive=()=>isCurrent()&&root.isConnected;
 function download(result,kind){
  if(result==null)return; // Some adapters manage browser downloads themselves.
  const type={svg:'image/svg+xml',png:'image/png',json:'application/json'}[kind];
  const blob=result instanceof Blob?result:result?.blob;
  const owned=blob instanceof Blob;
  const url=owned?URL.createObjectURL(blob):typeof result==='string'
   &&result.startsWith('data:'+type)&&/^data:(image\/(svg\+xml|png)|application\/json)(;[a-z0-9=\-]+)*,/i.test(result)
   ?result:null;
  if(!url)throw Error('unexpected_export');
  const a=create('a');a.href=url;
  a.download=typeof result?.filename==='string'&&/^velia-[a-z0-9_-]+\.[a-z]{2,12}$/i.test(result.filename)
   ?result.filename:'velia-'+current+'.'+kind;
  doc.body.append(a);a.click();a.remove();
  if(owned)globalThis.setTimeout(()=>URL.revokeObjectURL(url),5000);
 }

 const sections=new Map();
 const modeButtons=new Map();
 const bar=create('div',undefined,'company-visual-tabs');
 const info=create('p',undefined,'field-hint'),status=create('p',undefined,'field-hint');
 status.setAttribute('role','status');
 const contents=create('div',undefined,'company-visual-content');
 const chooser=select('Проект для визуализации',[['','Все проекты'],...(source.records||[])
  .filter(r=>r.kind==='project'&&typeof r.id==='string').map(r=>[r.id,r.title])]);
 const label=create('label','Источник данных');label.className='company-visual-source';label.append(chooser);
 let current='',data,epoch=0,disposed=false;
 function disposeSections(){
  for(const state of sections.values()){try{state.instance?.destroy?.();}catch{}}
  sections.clear();contents.replaceChildren();
 }
 function openRecord(id){
  if(alive()&&!disposed&&data.graph.nodes.some(n=>n.id===id))onOpen(id);
 }
 function drawFallback(state,mode){
  if(mode==='infographic'){
   const wrap=create('dl',undefined,'company-visual-summary');
   for(const item of data.report.items)wrap.append(create('dt',item.label),create('dd',String(item.value)));
   state.extra.replaceChildren(wrap);
  }
  if(mode==='graph'){
   const summary=create('details'),list=create('ul');
   summary.append(create('summary','Открыть список записей'));
   for(const n of data.graph.nodes){const li=create('li');li.append(button(n.label+' · '+companyVisualStatuses[n.status],()=>openRecord(n.id)));list.append(li);}
   summary.append(data.graph.nodes.length?list:create('p','Добавь проект или задачу, чтобы увидеть карту.'));
   state.extra.replaceChildren(summary);
  }
  if(mode==='charts'&&state.chart){
   const summary=create('details'),list=create('ul');
   summary.append(create('summary','Показать числа'));
   state.chart.x.forEach((x,i)=>list.append(create('li',x+': '+state.chart.series.map(s=>s.data[i]+' '+s.name).join(' · '))));
   summary.append(list);state.extra.replaceChildren(summary);
  }
 }
 async function render(state,mode){
  const rev=++state.rev,view=epoch;state.failed=false;
  try{state.instance?.destroy?.();}catch{}
  state.instance=null;state.stage.replaceChildren();state.controls.replaceChildren();
  drawFallback(state,mode);
  const dto=mode==='infographic'?data.report:mode==='charts'?state.chart:data.graph;
  if(mode==='graph'&&!dto.nodes.length){state.stage.hidden=true;status.textContent='';return;}
  state.stage.hidden=false;
  const host=create('div',undefined,'company-visual-engine');state.stage.append(host);
  status.textContent='Открываю…';
  const valid=()=>alive()&&!disposed&&view===epoch&&rev===state.rev&&host.isConnected;
  try{
   const mod=await loadersByMode[mode]();
   if(!valid())return;
   const instance=await mod.mount(host,dto,{onOpen:openRecord});
   if(!valid()){instance?.destroy?.();return;}
   state.instance=instance;
   if(current===mode)status.textContent='';
   if(instance?.export)for(const [kind,caption] of formats[mode]||[]){
    if(Array.isArray(instance.formats)&&!instance.formats.includes(kind))continue;
    const b=button(caption,async()=>{
     if(!valid())return;
     b.disabled=true;
     try{const result=await instance.export(kind);if(valid()&&current===mode){download(result,kind);status.textContent='Файл подготовлен.';}}
     catch{if(valid()&&current===mode)status.textContent='Не получилось подготовить файл.';}
     finally{b.disabled=false;}
    });state.controls.append(b);
   }
  }catch{
   if(valid()){state.stage.hidden=true;state.failed=true;state.controls.append(button('Повторить',()=>void render(state,mode)));if(current===mode)status.textContent='Визуализация не загрузилась. Данные проекта не изменились.';}
  }
 }
 function show(mode){
  if(!alive()||disposed)return;
  current=mode;
  const item=modes.find(x=>x[0]===mode);
  info.textContent=item[2]+((mode==='graph'||mode==='flow'||mode==='board')&&data.graph.total>data.graph.nodes.length
    ?' Показаны первые '+data.graph.nodes.length+' из '+data.graph.total+' записей. Выбери проект, чтобы сузить выборку.':'');
  for(const [key,b] of modeButtons)b.setAttribute('aria-pressed',String(key===mode));
  for(const [key,state] of sections)state.box.hidden=key!==mode;
  let state=sections.get(mode);
  if(state){status.textContent=state.failed?'Визуализация не загрузилась.':state.instance?'':'Открываю…';state.instance?.resize?.();return;}
  const box=create('section'),extra=create('div'),stage=create('div',undefined,'company-visual-stage company-visual-'+mode);
  const controls=create('div',undefined,'feature-actions company-visual-actions');
  state={box,extra,stage,controls,rev:0};sections.set(mode,state);
  if(mode==='charts'){
   const choices=select('Показатель',data.charts.map(c=>[c.id,c.title]));
   state.chart=data.charts[0];choices.onchange=()=>{state.chart=data.charts.find(c=>c.id===choices.value)||data.charts[0];void render(state,mode);};
   box.append(choices);
  }
  box.append(stage,controls,extra);contents.append(box);
  void render(state,mode);
 }
 function selectProject(){
  epoch++;disposeSections();
  data=companyVisualData({...source,project:chooser.value});show('infographic');
 }
 chooser.value=project;
 if(!chooser.value)chooser.value='';
 function setProject(next){
  const previous=chooser.dataset.selected||'';
  if(next===previous)return true;
  if((sections.has('board')||sections.has('flow'))&&!doc.defaultView.confirm('Сменить проект? Нескачанные правки на доске и в процессе будут потеряны.')){
   chooser.value=previous;return false;
  }
  chooser.value=next;
  if(!chooser.value)chooser.value='';
  chooser.dataset.selected=chooser.value;
  selectProject();return true;
 }
 chooser.onchange=()=>setProject(chooser.value);
 chooser.dataset.selected=chooser.value;
 for(const [name,title] of modes){const b=button(title,()=>show(name));bar.append(b);modeButtons.set(name,b);}
 bar.setAttribute('role','group');bar.setAttribute('aria-label','Тип визуализации');
 root.replaceChildren(label,bar,info,status,contents);selectProject();
 return {setProject,destroy(){disposed=true;epoch++;disposeSections();root.replaceChildren();}};
}

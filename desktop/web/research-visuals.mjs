// VELIA Research Visuals: deterministic local figures, inspired by Google
// Gemini DemoLab research-visuals (Apache-2.0). No upstream code is executed.
// Never interpret model HTML/SVG, estimate data, or fetch remote visual assets.
const clean=(v,n=180)=>typeof v==='string'?v.replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/gu,' ').trim().slice(0,n):'';
const NS='http://www.w3.org/2000/svg';
const OPT_OUT=/(?:только\s+текст|без\s+(?:график|диаграмм|схем|иллюстрац|визуализац|картинок|изображен)|text[- ]only|plain text only|no\s+(?:charts?|diagrams?|visuals?|illustrations?|images?)|without\s+(?:charts?|diagrams?|visuals?|illustrations?|images?)|sadece\s+metin|grafik\s+olmasın|sin\s+(?:gráficos|diagramas|imágenes)|solo\s+texto|sans\s+(?:graphique|diagramme|illustration)|texte\s+uniquement|nur\s+text|ohne\s+(?:grafiken|diagramme)|仅文本|只要文字|不要图表)/iu;
const RESEARCH=/(?:исследован|научн|публикаци|метаанализ|мета-анализ|доказательн|статистик|сравнени.{0,20}данных|график|диаграмм|визуализ|research|studies|scientific|meta.analysis|evidence|statistics|data comparison|chart|diagram|visuali[sz]|araştırma|bilimsel|istatistik|grafik|investigaci[oó]n|estudios|científic|estadística|recherche|études|scientifique|statistique|forschung|studien|wissenschaft|statistik|ricerca|studi|pesquisa|estudos|науков|досліджен|badani[ae]|naukow|研究|科学|統計|統计|연구|과학|دراسات|بحث علمي|إحصاءات|अध्ययन|शोध)/iu;
export const textOnlyResearch=prompt=>OPT_OUT.test(String(prompt||''));
export const wantsResearchVisuals=prompt=>!textOnlyResearch(prompt)&&RESEARCH.test(String(prompt||''));
function url(value){
 try{const u=new URL(value);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password&&u.href.length<=2048?u.href:null;}catch{return null;}
}
function sourceList(raw){
 const out=[];
 for(const [index,s] of (Array.isArray(raw)?raw.slice(0,24):[]).entries()){
  const link=url(s?.url),title=clean(s?.title,160);
  if(!link||!title||out.some(x=>x.url===link))continue;
  out.push({id:index+1,url:link,title,year:s.year});
 }
 return out;
}
function ids(text,sources){
 const valid=new Set(sources.map(s=>s.id));
 return [...new Set(Array.from(String(text||'').matchAll(/\[(\d{1,2})\]/gu),m=>Number(m[1])).filter(n=>valid.has(n)))];
}
// Unlike titles of external sources, findings and values must never be
// shortened before rendering: a qualifier at the end can reverse a claim.
function completeText(value,max=360){
 if(typeof value!=='string')return '';
 const text=value.replace(/\s+/gu,' ').trim();
 return text.length<=max&&!/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(text)?text:'';
}
const stripRefs=(s,max=360)=>completeText(String(s||'').replace(/\[\d{1,2}\]/gu,''),max);
function numeric(text){
 const original=stripRefs(text,32);
 // Without authoritative number locale, a single separator followed by
 // three digits can mean either a decimal or a thousands separator.
 if(/^[+-]?(?!0[.,])\d{1,3}[.,]\d{3}%?$/u.test(original))return null;
 const raw=original.replace(',','.');
 if(!/^[+-]?\d{1,12}(?:\.\d{1,6})?%?$/u.test(raw)||raw.replace(/[^\d]/gu,'').replace(/^0+/u,'').length>15)return null;
 const value=Number(raw.replace('%',''));
 return Number.isFinite(value)&&Math.abs(value)<=1e12?{value,suffix:raw.endsWith('%')?'%':''}:null;
}
// A quantitative chart is allowed only when every row carries an actual
// citation ID. Values are from the answer; links alone do not verify them.
export function citedTableFigure(rows,sources){
 if(!Array.isArray(rows)||rows.length<3||rows.length>9||!Array.isArray(rows[0])||rows[0].length<2||rows[0].length>8)return null;
 const headers=rows[0],body=rows.slice(1);
 if(body.some(r=>!Array.isArray(r)||r.length!==headers.length))return null;
 const labels=body.map(r=>stripRefs(r[0],100));
 if(labels.some(l=>!l)||new Set(labels).size!==labels.length)return null;
 for(let c=1;c<headers.length;c++){
  const name=stripRefs(headers[c],100);
  if(!name||/^(?:источники?|ссылки?|sources?|references?|kaynak)$/iu.test(name))continue;
  const values=body.map(r=>numeric(r[c]));
  if(values.some(v=>!v)||values.some(v=>v.suffix!==values[0].suffix)||new Set(values.map(v=>v.value)).size<2)continue;
  // Only a citation directly in the datum/label or a designated source
  // column may be attached. Do not borrow a citation from unrelated metrics.
  const refColumns=headers.map((h,i)=>/^(?:источники?|ссылки?|sources?|references?|kaynak)$/iu.test(stripRefs(h))?i:-1).filter(i=>i>=0);
  const refs=body.map(r=>ids([r[0],r[c],...refColumns.map(j=>r[j])].join(' '),sources));
  if(refs.some(r=>!r.length))continue;
  return {type:'bar',title:name,rows:labels.map((label,i)=>({label,value:values[i].value,suffix:values[i].suffix,refs:refs[i]})),basis:'answer',sources};
 }
 return null;
}
export function chatResearchFigures({prompt='',answer='',sources:raw=[],tables=[]}={}){
 if(!wantsResearchVisuals(prompt))return [];
 const sources=sourceList(raw);
 if(!sources.length)return [];
 const charts=tables.slice(0,3).map(rows=>citedTableFigure(rows,sources)).filter(Boolean).slice(0,1);
 if(charts.length)return charts;
 // This is an evidence-link diagram, not a claim of causation or agreement.
 const rows=[];
 let inCode=false;
 if(String(answer).length>24000)return [];
 for(const line of String(answer).split(/\r?\n/u)){
  if(/^\s*```/u.test(line)){inCode=!inCode;continue;}
  if(inCode||/^\s*[|#]/u.test(line))continue;
  const refs=ids(line,sources),label=stripRefs(line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/u,'').replace(/\*\*/gu,''));
  if(refs.length&&!label)return []; // suppress instead of cropping a cited finding
  if(refs.length&&label.length>=20&&!rows.some(r=>r.label===label))rows.push({label,refs});
  if(rows.length===4)break;
 }
 return rows.length>=2?[{type:'evidence',rows,sources,basis:'answer'}]:[];
}
export function reportResearchFigures(view){
 if(!view||view.staleRetraction)return [];
 const sources=sourceList((view.sources||[]).filter(s=>s?.retraction!=='retracted'&&!s?.possibleDuplicate));
 const dated=new Map();
 for(const s of sources){
  const y=String(s.year||'');
  if(!/^(?:1[5-9]\d\d|20\d\d)$/u.test(y))continue;
  if(!dated.has(y))dated.set(y,[]);
  dated.get(y).push(s.id);
 }
 const result=[];
 if(dated.size>=2&&dated.size<=12)result.push({type:'bar',basis:'years',rows:[...dated].sort(([a],[b])=>a.localeCompare(b)).map(([label,refs])=>({label,value:refs.length,refs,suffix:''})),sources});
 const rows=[];
 for(const claim of (view.checkable||[]).slice(0,8)){
  if(!Array.isArray(claim.refs))continue;
  const refs=[...new Set(claim.refs.filter(r=>typeof r.quote==='string'&&r.quote.trim()).map(r=>sources.find(s=>s.url===url(r.source?.url))?.id).filter(Boolean))];
  if(refs.length&&refs.length<=6){
   const label=completeText(claim.statement);
   if(!label)continue;
   rows.push({label,refs});
  }
  if(rows.length===4)break;
 }
 if(rows.length>=2)result.push({type:'evidence',rows,basis:'report',sources});
 return result;
}
export function briefResearchFigures(brief){
 const sources=sourceList(brief?.sources);
 const rows=(brief?.claims||[]).slice(0,4).map(c=>({label:completeText(c.text),refs:[...new Set((c.refs||[]).map(r=>sources.find(s=>s.url===url(r.url))?.id).filter(Boolean))]})).filter(r=>r.label&&r.refs.length);
 return rows.length>=2?[{type:'evidence',rows,sources,basis:'report'}]:[];
}
const copy={ru:{evidence:'Связь отдельных выводов с источниками',years:'Источники по годам публикации',answer:'Числа из ответа, независимо не проверены. Сверьте значения и контекст с источниками.',report:'Связи с цитатами, не доказательство причинности или истинности.',yearNote:'Число приложенных источников с известным годом. Не оценка качества или всей литературы.',sources:'Источники',claim:'Вывод',error:'Не удалось сохранить изображение.',print:'Печать / PDF'},en:{evidence:'Selected findings and their sources',years:'Sources by publication year',answer:'Answer values, not independently verified. Check values and context against original sources.',report:'Citation links, not proof of causation or correctness.',yearNote:'Attached sources with known publication year. Not a measure of quality or all literature.',sources:'Sources',claim:'Finding',error:'Unable to export image.',print:'Print / PDF'},tr:{evidence:'Bulgular ve kaynakları',years:'Yayın yılına göre kaynaklar',answer:'Yanıttaki sayılar ve bağlantılar. Değerleri özgün kaynaklardan kontrol edin.',report:'Atıf bağlantıları, nedensellik kanıtı değildir.',yearNote:'Yılı bilinen ekli kaynaklar; tüm literatür veya kalite ölçümü değildir.',sources:'Kaynaklar',claim:'Bulgu',error:'Görsel kaydedilemedi.',print:'Yazdır / PDF'}};
// Complete lines, using the same browser font as SVG. Conservative fallback
// permits DOM-only tests and still leaves room for wide glyphs. No ellipsis.
function fullLines(doc,text,width,size,weight=400){
 let ctx;
 try{ctx=doc.createElement('canvas').getContext('2d');if(ctx)ctx.font=weight+' '+size+'px Arial, sans-serif';}catch{}
 const fits=s=>ctx?ctx.measureText(s).width<=width:Array.from(s).length*size<=width;
 const lines=[];let line='';
 for(const word of String(text).split(/\s+/u)){
  if(line&&fits(line+' '+word)){line+=' '+word;continue;}
  if(line){lines.push(line);line='';}
  if(fits(word)){line=word;continue;}
  for(const ch of Array.from(word)){
   if(line&&!fits(line+ch)){lines.push(line);line='';}
   line+=ch;
  }
 }
 if(line)lines.push(line);
 return lines;
}
const strings=lang=>copy[String(lang||'en').split('-')[0]]||copy.en;
const numberFormat=(n,lang)=>new Intl.NumberFormat(lang||'en',{maximumFractionDigits:12}).format(n);
function linesFor(text,limit=30,max=3){
 const chars=Array.from(text),lines=[];let rest=chars.join('');
 while(rest.length&&lines.length<max){
  if(Array.from(rest).length<=limit){lines.push(rest);return lines;}
  let part=Array.from(rest).slice(0,limit).join(''),i=part.lastIndexOf(' ');
  if(i>limit/2)part=part.slice(0,i);
  lines.push(part);rest=rest.slice(part.length).trimStart();
 }
 if(rest&&lines.length)lines[lines.length-1]=lines.at(-1).replace(/[.!?…]$/u,'')+'…';
 return lines;
}
function add(doc,parent,tag,attrs={},text){
 const item=doc.createElementNS(NS,tag);
 for(const [k,v] of Object.entries(attrs))item.setAttribute(k,String(v));
 if(text!==undefined)item.textContent=text;
 parent.append(item);return item;
}
export function renderResearchFigure(doc,figure,lang='en'){
 const t=strings(lang),title=figure.type==='evidence'?t.evidence:figure.basis==='years'?t.years:figure.title;
 const note=figure.basis==='years'?t.yearNote:figure.type==='bar'&&figure.basis==='answer'?t.answer:t.report;
 const used=figure.sources.filter(s=>figure.rows.some(r=>r.refs.includes(s.id)));
 const w=520,titleLines=fullLines(doc,title,480,21,700),top=Math.max(72,titleLines.length*22+28);
 // Compute a height for each row rather than hiding later lines. The canvas
 // and printed/exported image therefore contain the same complete finding.
 const layouts=figure.rows.map(r=>{
  const bar=figure.type==='bar';
  const labelLines=fullLines(doc,r.label,bar?146:310,bar?17:15);
  const refLines=fullLines(doc,r.refs.map(id=>'['+id+']').join(' '),bar?323:118,bar?13:14,bar?400:700);
  const height=bar?Math.max(75,labelLines.length*19+28,refLines.length*17+50):Math.max(88,labelLines.length*19+30,refLines.length*18+30);
  return {labelLines,refLines,height};
 });
 const footer=top+layouts.reduce((sum,r)=>sum+r.height,0)+12;
 const sourceLines=used.map(s=>({title:linesFor('['+s.id+'] '+s.title,65,3),url:linesFor(s.url,72,8)}));
 const noteLines=linesFor(note,63,3);
 const h=footer+28+noteLines.length*17+sourceLines.reduce((n,s)=>n+16*(s.title.length+s.url.length)+12,0);
 const svg=doc.createElementNS(NS,'svg');
 for(const [k,v] of Object.entries({viewBox:'0 0 '+w+' '+h,width:w,height:h,role:'img','aria-label':title}))svg.setAttribute(k,v);
 add(doc,svg,'title',{},title);add(doc,svg,'desc',{},note);
 add(doc,svg,'rect',{width:w,height:h,fill:'#fff'});
 const txt=(x,y,v,attributes={})=>add(doc,svg,'text',{x,y,'font-family':'Arial, sans-serif','font-size':17,fill:'#171c24',...attributes},v);
 titleLines.forEach((line,i)=>txt(20,26+i*22,line,{'font-size':21,'font-weight':700}));
 if(figure.type==='bar'){
  const min=Math.min(0,...figure.rows.map(r=>r.value)),max=Math.max(0,...figure.rows.map(r=>r.value)),span=max-min||1;
  const x=v=>177+(v-min)/span*175,zero=x(0);
  add(doc,svg,'line',{x1:zero,x2:zero,y1:top-10,y2:footer-16,stroke:'#adb7c4','stroke-width':1});
  let rowY=top;
  figure.rows.forEach((r,i)=>{
   const {labelLines,refLines,height}=layouts[i],y=rowY;rowY+=height;
   labelLines.forEach((l,j)=>txt(20,y+14+j*19,l));
   add(doc,svg,'rect',{x:Math.min(x(r.value),zero),y:y-3,width:Math.abs(x(r.value)-zero),height:20,rx:2,fill:'#237d71'});
   txt(500,y+12,numberFormat(r.value,lang)+r.suffix,{'font-size':14,'font-weight':700,'text-anchor':'end'});
   refLines.forEach((l,j)=>txt(177,y+35+j*17,l,{'font-size':13,fill:'#596577'}));
  });
 }else{
  let rowY=top;
  figure.rows.forEach((r,i)=>{
   const {labelLines,refLines,height}=layouts[i],y=rowY;rowY+=height;
   add(doc,svg,'rect',{x:20,y:y-8,width:330,height:height-16,rx:7,fill:'#f1f5f5',stroke:'#dbe5e5'});
   labelLines.forEach((l,j)=>txt(30,y+12+j*19,l,{'font-size':15}));
   const mid=y+(height-32)/2;
   add(doc,svg,'line',{x1:350,x2:375,y1:mid,y2:mid,stroke:'#829697','stroke-width':1.6});
   refLines.forEach((l,j)=>txt(382,y+12+j*18,l,{'font-size':14,'font-weight':700,fill:'#237d71'}));
  });
 }
 add(doc,svg,'line',{x1:20,x2:500,y1:footer,y2:footer,stroke:'#d9e0e8'});
 noteLines.forEach((l,i)=>txt(20,footer+20+i*17,l,{'font-size':13,fill:'#596577'}));
 let sourceY=footer+27+noteLines.length*17;
 sourceLines.forEach(s=>{
  s.title.forEach(line=>{txt(20,sourceY,line,{'font-size':13});sourceY+=16;});
  s.url.forEach(line=>{txt(20,sourceY,line,{'font-size':11,fill:'#596577'});sourceY+=16;});
  sourceY+=12;
 });
 svg.querySelector('desc').textContent=note+'\n'+figure.rows.map(r=>r.label+(figure.type==='bar'?': '+numberFormat(r.value,lang)+r.suffix:'')+' '+r.refs.map(id=>'['+id+']').join(' ')).join('\n')+'\n'+used.map(s=>'['+s.id+'] '+s.title+' '+s.url).join('\n');
 return {svg,used,title,note};
}
function download(doc,blob,name){
 const link=doc.createElement('a'),href=URL.createObjectURL(blob);link.href=href;link.download=name;doc.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(href),2000);
}
export function mountResearchVisuals(parent,figures,{language='en'}={}){
 const doc=parent.ownerDocument,t=strings(language);
 for(const [index,figure] of figures.slice(0,2).entries()){
  const {svg,used,title,note}=renderResearchFigure(doc,figure,language);
  const box=doc.createElement('figure');box.className='research-visual';
  const view=doc.createElement('div');view.className='research-visual-image';view.append(svg);
  const caption=doc.createElement('figcaption');caption.textContent=note;
  const links=doc.createElement('ul');links.className='research-visual-sources';
  for(const s of used){const li=doc.createElement('li'),a=doc.createElement('a');a.href=s.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='['+s.id+'] '+s.title;li.append(a);links.append(li);}
  const controls=doc.createElement('div');controls.className='research-visual-controls';
  const status=doc.createElement('span');status.setAttribute('role','status');
  const file='VELIA-research-'+(index+1);
  const asSvg=()=>new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml;charset=utf-8'});
  const button=(label,handler)=>{const b=doc.createElement('button');b.type='button';b.textContent=label;b.onclick=handler;controls.append(b);return b;};
  button('SVG',()=>download(doc,asSvg(),file+'.svg'));
  button('PNG',async()=>{
   const u=URL.createObjectURL(asSvg());
   try{const img=new Image();img.src=u;await img.decode();if(!box.isConnected)return;
    const canvas=doc.createElement('canvas');canvas.width=svg.viewBox.baseVal.width*2;canvas.height=svg.viewBox.baseVal.height*2;
    const ctx=canvas.getContext('2d');if(!ctx)throw Error('canvas');ctx.drawImage(img,0,0,canvas.width,canvas.height);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));if(!blob)throw Error('png');if(box.isConnected)download(doc,blob,file+'.png');
   }catch{status.textContent=t.error;}finally{URL.revokeObjectURL(u);}
  });
  button(t.print,()=>{
   const win=doc.defaultView;
   if(!win||!box.isConnected)return;
   // Print exactly this figure + sources, in a transient document-level layer.
   // No external frame, window or network request.
   if(doc.querySelector('.research-print-layer'))return;
   const layer=doc.createElement('section');layer.className='research-print-layer';
   layer.append(svg.cloneNode(true),links.cloneNode(true));doc.body.append(layer);doc.body.classList.add('research-printing');
   let timer;
   const done=()=>{clearTimeout(timer);win.removeEventListener('afterprint',done);layer.remove();doc.body.classList.remove('research-printing');};
   win.addEventListener('afterprint',done,{once:true});
   timer=setTimeout(done,120000);
   try{win.print();}catch{done();status.textContent=t.error;}
  });
  box.setAttribute('aria-label',title);controls.append(status);box.append(view,caption,links,controls);parent.append(box);
 }
 return figures.length;
}

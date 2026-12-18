// Convert only records already authorized and delivered to the current Company view.
const KINDS=new Set(['project','task','booking','deal']);
const STATUS={todo:'К выполнению',doing:'В работе',done:'Готово'};
const LIMIT=48;
const safeId=x=>typeof x==='string'&&/^[a-zA-Z0-9_-]{1,80}$/.test(x);
const text=(x,n=150)=>typeof x==='string'?x.replace(/[\u0000-\u001f\u007f]/gu,' ').trim().slice(0,n):'';
const amount=x=>Number.isSafeInteger(x)&&x>=0&&x<=1e12;
export const companyVisualStatuses=STATUS;

function localDay(instant,zone){
 const stamp=typeof instant==='number'?instant:typeof instant==='string'&&/^\d{4}-\d{2}-\d{2}T/.test(instant)?Date.parse(instant):NaN;
 if(!Number.isFinite(stamp))return '';
 const options={timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'};
 let parts;
 try{parts=new Intl.DateTimeFormat('en-CA',options).formatToParts(stamp);}
 catch{parts=new Intl.DateTimeFormat('en-CA',{...options,timeZone:'UTC'}).formatToParts(stamp);}
 const lookup=Object.fromEntries(parts.map(x=>[x.type,x.value]));
 return [lookup.year,lookup.month,lookup.day].join('-');
}
function calendarDays(now,zone){
 const date=Date.parse(localDay(now,zone)+'T00:00:00Z');
 return Array.from({length:7},(_,i)=>new Date(date+(i-6)*86400000).toISOString().slice(0,10));
}

export function companyVisualData({records,companyName='',project='',zone='UTC',now=Date.now(),payments,canSeePayments=false}={}){
 const inScope=new Map();const rows=Array.isArray(records)?records:[];
 for(const row of rows){
  if(!row||!safeId(row.id)||!KINDS.has(row.kind)||!Object.hasOwn(STATUS,row.status)||!text(row.title))continue;
  if(project&&row.id!==project&&row.project_id!==project)continue;
  if(!inScope.has(row.id))inScope.set(row.id,row);
 }
 const data=[...inScope.values()],tasks=data.filter(r=>r.kind==='task');
 const title=text(project?inScope.get(project)?.title:companyName)||'Компания';
 const graphRows=[...data.filter(r=>r.kind==='project'),...tasks,...data.filter(r=>r.kind==='booking'||r.kind==='deal')].slice(0,LIMIT);
 const nodes=graphRows.map(r=>({id:r.id,label:text(r.title,80),status:r.status,kind:r.kind}));
 const nodeIds=new Set(nodes.map(n=>n.id));
 const edges=[];
 for(const r of graphRows)if(r.kind!=='project'&&inScope.get(r.project_id)?.kind==='project'&&nodeIds.has(r.project_id))
  edges.push({id:'project:'+r.project_id+':'+r.id,source:r.project_id,target:r.id});
 const days=calendarDays(now,zone),recent=new Set(days);
 const completed=tasks.filter(r=>r.status==='done'&&recent.has(localDay(r.completed_at,zone)));
 const byDay=new Map(days.map(day=>[day,0]));
 for(const r of completed){const day=localDay(r.completed_at,zone);byDay.set(day,byDay.get(day)+1);}
 const incomplete=tasks.filter(r=>r.status!=='done');
 const late=incomplete.filter(r=>localDay(r.due_at,zone)&&Date.parse(r.due_at)<now).length;
 const report={title,description:'Сводка задач · '+days[0]+' — '+days[6]+' · '+zone,items:[
  {label:'Готово за 7 дней',value:completed.length},{label:'Открыто сейчас',value:incomplete.length},
  {label:'Просрочено сейчас',value:late},{label:'Без ответственного',value:incomplete.filter(r=>!r.assignee).length},
 ]};
 const charts=[{id:'completed',title:'Закрытые задачи за 7 дней',x:days.map(d=>d.slice(5)),
   series:[{name:'Задач',data:days.map(d=>byDay.get(d))}]}];
 if(canSeePayments&&payments&&typeof payments==='object'){
  const totals=new Map();
  for(const r of data){
   if(!Object.hasOwn(payments,r.id))continue;
   const entry=payments[r.id], iso=entry?.currency;
   if(typeof iso!=='string'||!/^[A-Z]{3}$/.test(iso)||!amount(entry.expected_minor)||!amount(entry.received_minor))continue;
   const acc=totals.get(iso)||[0,0];
   acc[0]+=entry.expected_minor;acc[1]+=entry.received_minor;
   totals.set(iso,acc);
  }
  for(const [iso,acc] of totals)if(acc.every(Number.isSafeInteger)){
   charts.push({id:'amount-'+iso,title:'Ожидалось и поступило · '+iso,x:['Ожидалось','Поступило'],
    series:[{name:iso,data:acc.map(n=>n/(iso==='JPY'?1:100))}]});
  }
 }
 return {report,graph:{title,nodes,edges,total:data.length},charts};
}

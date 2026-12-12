// Manual financial planning; no model or payment calls.
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const button=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const specs={
 budget:['Бюджет по категории',[['month','Месяц','month'],['project','Проект'],['category','Категория'],['limit','Лимит']]],
 goal:['Финансовая цель',[['target','Целевая сумма'],['saved','Накоплено вручную'],['due','Срок','date']]],
 recurring:['Регулярное поступление или платёж',[['amount','Сумма'],['start','Начало','date'],['end','Конец (необязательно)','date'],['day_of_month','День месяца'],['direction','Направление',['expense','income']]]],
 invoice:['Счёт / задолженность',[['counterparty','Контрагент'],['reference','Номер / ссылка'],['issued','Дата счёта','date'],['due','Срок оплаты','date'],['total','Сумма'],['paid','Оплачено вручную'],['direction','Тип',['receivable','payable']]]]
};
const localMonth=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0');};
export async function mountFinancePlans(root,{signal,request,toast}){
 const guard=()=>{signal?.throwIfAborted();if(!root.isConnected)throw new DOMException('Cancelled','AbortError');};
 const section=el('section');section.className='feature-card';const editor=el('details');editor.className='fin-fold';editor.append(el('summary','Создать или изменить план'));
 section.append(el('h3','Бюджеты, цели, платежи и счета'),el('p','Планы не изменяют остатки и не создают платежи. Счета — внутренний реестр, не юридически оформленные документы.'));
 root.append(section);
 const list=el('div'),form=el('div'),kind=el('select'),name=el('input'),code=el('input'),inputs=el('div'),month=el('input'),result=el('pre');
 list.className='fin-plan-list';form.className='fin-form';inputs.className='fin-fields';
 result.style.whiteSpace='pre-wrap';month.type='month';month.value=localMonth();code.value='USD';
 let state={revision:'',plans:{records:[]}},current=null,controls={},busy=false;
 for(const [k,[label]] of Object.entries(specs)){const o=el('option',label);o.value=k;kind.append(o);}
 const label=(txt,input)=>{const l=el('label',txt);l.append(input);return l;};
 function renderFields(data={}){
   inputs.replaceChildren();controls={};
   for(const [key,title,type] of specs[kind.value][1]){
     let i;
     if(Array.isArray(type)){i=el('select');for(const value of type){const o=el('option',({expense:'Расход',income:'Поступление',receivable:'К получению',payable:'К оплате'})[value]);o.value=value;i.append(o);}}
     else{i=el('input');if(type)i.type=type;}
     i.value=data[key]??(key==='month'?localMonth():key==='paid'||key==='saved'?'0':key==='day_of_month'?'1':Array.isArray(type)?type[0]:'');
     controls[key]=i;inputs.append(label(title,i));
   }
 }
 function reset(){current=null;kind.disabled=false;name.value='';code.value='USD';renderFields();}
 kind.addEventListener('change',()=>renderFields());
 function display(){
   list.replaceChildren();
   if(!state.plans.records.length)list.append(el('p','Пока нет сохранённых планов.'));
   for(const r of state.plans.records){
     const row=el('div');row.className='fin-plan-row';row.append(el('p',specs[r.kind][0]+': '+r.name+' · '+r.currency));
     row.append(button('Изменить',()=>{if(busy)return;editor.open=true;current=r.id;kind.value=r.kind;kind.disabled=true;name.value=r.name;code.value=r.currency;renderFields(r.data);}));
     row.append(button('Удалить',()=>run(async()=>{await change({action:'delete',id:r.id});})));list.append(row);
   }
 }
 async function refresh(){state=await request('plans-load',{},signal);guard();display();}
 async function change(edit){
   const revision=state.revision,p=await request('plans-preview',{edit,revision},signal);guard();
   if(!window.confirm('Проверь изменения:\n'+JSON.stringify(p.change,null,2)+'\nСохранить?'))return;
   await request('plans-commit',{edit,revision,preview_hash:p.preview_hash,confirmed:true},signal);
   guard();reset();result.textContent='Планы изменены. Обнови отчёт.';await refresh();
 }
 async function run(fn){if(busy)return;busy=true;try{await fn();}catch(e){if(e.name!=='AbortError'&&!signal?.aborted)toast(e.message);}finally{busy=false;}}
 const save=button('Проверить и сохранить',()=>run(async()=>{
   const data=Object.fromEntries(Object.entries(controls).map(([k,i])=>[k,i.value.trim()]));
   if(kind.value==='recurring'){data.day_of_month=Number(data.day_of_month);data.end=data.end||null;}
   await change({action:'upsert',record:{id:current||crypto.randomUUID(),kind:kind.value,name:name.value.trim(),currency:code.value.trim().toUpperCase(),data}});
 }));
 const show=button('Сформировать отчёт',()=>run(async()=>{
   const r=await request('plans-report',{month:month.value,time_zone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'},signal);guard();
   const lines=['Отчёт за '+r.month+' · данные на '+r.as_of,''];
   for(const b of r.budgets)lines.push('Бюджет '+b.name+': лимит '+b.data.limit+' '+b.currency+'; учтено '+(b.recorded_spend??'неизвестно')+'; остаток по записям '+(b.remaining_against_recorded??'неизвестно')+(b.date_range_covered?'':'; неполное покрытие'));
   for(const g of r.goals)lines.push('Цель '+g.name+': '+g.progress_percent+'%; осталось '+g.remaining+' '+g.currency+'; в день '+(g.daily_saving_needed??'—'));
   for(const p of r.recurring)lines.push('План '+p.name+': '+p.planned_date+' · '+p.data.amount+' '+p.currency+' · '+(p.data.direction==='expense'?'расход':'поступление')+'; оплата не проверена');
   for(const i of r.invoices)lines.push('Счёт '+i.name+': '+i.outstanding+' '+i.currency+' · '+(i.data.direction==='receivable'?'к получению':'к оплате')+' · '+({overdue:'просрочен',open:'открыт',settled_as_entered:'погашен по введённым данным'})[i.status]);
   for(const [c,t] of Object.entries(r.invoice_totals))lines.push(c+': к получению '+t.receivable+'; к оплате '+t.payable);
   lines.push('Данные не сверены с банком. Планы не включены автоматически в денежный поток.');
   result.textContent=lines.join('\n');
 }));
 form.append(label('Тип',kind),label('Название',name),label('Валюта',code),inputs,save,button('Новая запись',reset));
 editor.append(form);section.append(list,editor,label('Месяц отчёта',month),show,result);
 renderFields();await refresh();
}

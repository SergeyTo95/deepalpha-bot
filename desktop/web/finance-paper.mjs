const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
const button=(title,fn)=>{const b=el('button',title);b.type='button';b.onclick=fn;return b;};
const field=(label,initial='',type='text')=>{const l=el('label',label),i=el('input');i.type=type;i.value=initial;l.append(i);return [l,i];};
const date=()=>new Date().toISOString().slice(0,10);
export function mountPaperFund(root,{request,signal,toast}){
 const card=el('section');card.className='feature-card';
 card.append(el('h3','Виртуальный портфель'),el('p','Отдельный учебный счёт. Один актив, одна валюта, ручные цены и сделки. Реальные деньги не используются.'));
 const details=el('details');details.className='fin-fold';details.append(el('summary','Открыть портфель'));
 const content=el('div');content.className='fin-form';details.append(content);card.append(details);root.append(card);
 let state=null,busy=false;
 const valid=()=>!signal?.aborted&&card.isConnected;
 async function load(){state=await request('paper-load',{},signal);if(valid())render();}
 async function run(fn){if(busy)return;busy=true;try{await fn();}catch(e){if(valid())toast(e.message);}finally{busy=false;}}
 details.ontoggle=()=>{if(details.open&&!state)run(load);};
 async function save(edit){
   const revision=state.revision,p=await request('paper-preview',{revision,edit},signal);
   if(!valid())return;
   const r=p.report,last=r.journal.at(-1);
   const message=edit.action==='create'?'Создать учебный портфель '+r.asset+' с капиталом '+r.initial+' '+r.currency+'?':
     'Виртуальная запись: '+last.kind+' · '+last.date+'\nЦена: '+last.price+'; исполнение: '+(last.fill??'нет')+'\nКомиссия: '+last.fee+'\nДеньги: '+r.cash+' '+r.currency+'\nОценка капитала: '+r.equity+' '+r.currency+'\n'+(r.halted?'Порог риска сработал. Новые покупки заблокированы.\n':'')+'Сохранить?';
   if(!window.confirm(message))return;
   const saved=await request('paper-commit',{revision,edit,confirmed:true,preview_hash:p.preview_hash},signal);
   if(valid()){state=saved;render();toast('Виртуальный портфель сохранён.');}
 }
 function render(){
   content.replaceChildren();const r=state.report;const refresh=button('Обновить',()=>run(load));content.append(refresh);
   if(!r){
     const [al,a]=field('Актив (например BTC)','BTC'),[cl,c]=field('Валюта котировки','USD'),[il,i]=field('Начальный капитал','10000'),[dl,d]=field('Дата начала (UTC)',date(),'date');
     const inputs=el('div');inputs.className='fin-fields';inputs.append(al,cl,il,dl);
     const create=button('Создать виртуальный портфель',()=>run(()=>save({action:'create',fund:{asset:a.value.trim(),currency:c.value.trim().toUpperCase(),initial:i.value.trim(),start:d.value}})));
     create.className='feature-primary';content.append(inputs,create);return;
   }
   content.append(el('h4',r.asset+' / '+r.currency),el('p',r.last_date?'Последняя ручная цена: '+r.last_price+' · '+r.last_date:'Оценка актива ещё не внесена.'));
   const kpis=el('div');kpis.className='fin-kpis';
   for(const [label,value] of [['Капитал',r.equity+' '+r.currency],['Свободные средства',r.cash+' '+r.currency],['Актив',r.quantity+' '+r.asset],['Результат',r.return_percent+'%'],['Просадка',r.drawdown_percent+'%'],['Комиссии',r.fees+' '+r.currency]]){
     const k=el('div');k.className='fin-kpi';const v=el('div',value);v.className='fin-kpi-value';k.append(el('span',label),v);kpis.append(k);
   }
   content.append(kpis,el('p',r.halted?'Порог просадки 10% достигнут. Разрешены оценки и продажа, новые покупки заблокированы.':'Лимит позиции при покупке — 20%. Комиссия и проскальзывание — по 0,1%.'));
   const actions=el('div');actions.className='fin-fields';
   const kind=el('select');for(const [id,title] of [['mark','Обновить оценку'],['buy','Виртуальная покупка'],['sell','Виртуальная продажа']]){const o=el('option',title);o.value=id;o.disabled=id==='buy'&&r.halted;kind.append(o);}
   const label=el('label','Действие');label.append(kind);
   const [pl,p]=field('Цена за единицу',r.last_price??''),[ql,q]=field('Количество'),[dl,d]=field('Дата (UTC)',date(),'date'),[sl,s]=field('Источник цены','Введено вручную');
   ql.hidden=true;kind.onchange=()=>{ql.hidden=kind.value==='mark';};actions.append(label,pl,ql,dl,sl);content.append(actions);
   const append=button('Проверить и сохранить',()=>run(()=>{const e={id:crypto.randomUUID(),date:d.value,kind:kind.value,price:p.value.trim(),source:s.value.trim()};if(e.kind!=='mark')e.quantity=q.value.trim();return save({action:'append',event:e});}));append.className='feature-primary';content.append(append);
   const journal=el('details');journal.className='fin-fold';journal.append(el('summary','Журнал · '+r.journal.length+' из '+r.max_events));
   for(const item of [...r.journal].reverse()){journal.append(el('p',item.date+' · '+({buy:'Покупка',sell:'Продажа',mark:'Оценка'})[item.kind]+' · '+item.price+(item.quantity?' × '+item.quantity:'')+' · капитал '+item.equity+' '+r.currency+' · '+item.source));}
   journal.append(button('Экспорт журнала JSON',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));const a=el('a');a.href=url;a.download='velia-paper-journal.json';card.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}));
   content.append(journal,el('p','Цены не проверяются биржей. Порог риска проверяется только при ручных записях; убыток может превысить его. Оценка капитала учитывает предполагаемые расходы на выход.'));
   const reset=el('details');reset.className='fin-fold';reset.append(el('summary','Управление портфелем'),button('Удалить виртуальный портфель',()=>run(async()=>{if(!confirm('Удалить виртуальный портфель и весь его журнал? Реальные финансы не изменятся.'))return;state=await request('paper-delete',{revision:state.revision,confirmed:true},signal);if(valid())render();})));content.append(reset);
 }
}

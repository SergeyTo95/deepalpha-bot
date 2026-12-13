const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
const button=(title,fn)=>{const b=el('button',title);b.type='button';b.onclick=fn;return b;};
const field=(label,initial='',type='text')=>{const l=el('label',label),i=el('input');i.type=type;i.value=initial;l.append(i);return [l,i];};
const date=()=>new Date().toISOString().slice(0,10);
export function mountPaperFund(root,{request,signal,toast}){
 const card=el('section');card.className='feature-card';
 card.append(el('h3','Виртуальный портфель'),el('p','Отдельный учебный счёт. До 10 активов в одной валюте. Ручные сделки и справочные рыночные оценки. Реальные деньги не используются.'));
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
     'Виртуальная запись: '+last.asset+' · '+last.kind+' · '+last.date+'\nЦена: '+last.price+'; исполнение: '+(last.fill??'нет')+'\nКомиссия: '+last.fee+'\nДеньги: '+r.cash+' '+r.currency+'\nОценка капитала: '+r.equity+' '+r.currency+'\n'+(r.halted?'Порог риска сработал. Новые покупки заблокированы.\n':'')+'Сохранить?';
   if(!window.confirm(message))return;
   const saved=await request('paper-commit',{revision,edit,confirmed:true,preview_hash:p.preview_hash},signal);
   if(valid()){state=saved;render();toast('Виртуальный портфель сохранён.');}
 }
 function render(){
   content.replaceChildren();const r=state.report;const refresh=button('Обновить',()=>run(load));content.append(refresh);
   if(!r){
     const [al,a]=field('Первый актив (например BTC)','BTC'),[cl,c]=field('Валюта котировки','USD'),[il,i]=field('Начальный капитал','10000'),[dl,d]=field('Дата начала (UTC)',date(),'date');
     const inputs=el('div');inputs.className='fin-fields';inputs.append(al,cl,il,dl);
     const create=button('Создать виртуальный портфель',()=>run(()=>save({action:'create',fund:{asset:a.value.trim(),currency:c.value.trim().toUpperCase(),initial:i.value.trim(),start:d.value}})));
     create.className='feature-primary';content.append(inputs,create);return;
   }
   content.append(el('h4','Мой фонд · '+r.currency),el('p',r.last_date?'Последняя запись: '+r.last_date+' · ручные оценки':'Оценки ещё не внесены.'));
   const kpis=el('div');kpis.className='fin-kpis';
   for(const [label,value] of [['Капитал',r.equity+' '+r.currency],['Свободные средства',r.cash+' '+r.currency],['Активы',String(r.positions.filter(p=>Number(p.quantity)>0).length)+' / '+r.max_assets],['Результат',r.return_percent+'%'],['Просадка',r.drawdown_percent+'%'],['Комиссии',r.fees+' '+r.currency],['Экспозиция',r.gross_exposure_percent+'%']]){
     const k=el('div');k.className='fin-kpi';const v=el('div',value);v.className='fin-kpi-value';k.append(el('span',label),v);kpis.append(k);
   }
   content.append(kpis,el('p',r.halted?'Порог просадки 10% достигнут. Разрешены оценки и продажа, новые покупки заблокированы.':'При покупке: до 20% в одном активе и 60% суммарно. Комиссия и проскальзывание — по 0,1%.'));
   const holdings=el('div');holdings.className='fin-table-wrap';
   const table=el('table'),head=el('thead'),header=el('tr'),body=el('tbody');
   for(const label of ['Актив','Количество','Оценка '+r.currency,'Цена / дата'])header.append(el('th',label));
   head.append(header);table.append(head);
   for(const pos of r.positions){const row=el('tr');for(const value of [pos.asset,pos.quantity,pos.market_value,(pos.price??'—')+' · '+(pos.as_of??'—')+(pos.stale?' · ранее':'')])row.append(el('td',value));body.append(row);}
   table.append(body);holdings.append(table);content.append(el('h4','Позиции'),holdings);
   if(r.stale_positions)content.append(el('p','Есть позиции с более ранней оценкой. Перед новой покупкой обнови их цены на дату сделки.'));
   const market=el('details');market.className='fin-fold';market.append(el('summary','Рыночные цены · USD'));
   const marketContent=el('div');marketContent.className='fin-form';market.append(marketContent);content.append(market);
   const status=el('p','Получение цен только по запросу. Данные не сохраняются в журнале и не меняют лимиты риска.');
   const attribution=el('a','Data provided by CoinMarketCap.com');attribution.href='https://coinmarketcap.com/';attribution.target='_blank';attribution.rel='noopener noreferrer';
   const quoteOutput=el('div');quoteOutput.setAttribute('aria-live','polite');
   const marketRefresh=button('Получить рыночные цены',()=>run(async()=>{
     quoteOutput.replaceChildren();marketRefresh.disabled=true;
     try{
       const data=await request('paper-quotes',{},signal);
       if(!valid()||!marketContent.isConnected)return;
       const table=el('table'),head=el('thead'),h=el('tr'),body=el('tbody'),wrap=el('div');wrap.className='fin-table-wrap';
       for(const title of ['Актив','Цена USD','Время источника (UTC)'])h.append(el('th',title));head.append(h);table.append(head);
       for(const quote of data.quotes){const row=el('tr');for(const v of [quote.asset+' · '+quote.name,quote.price,quote.observed_at])row.append(el('td',v));body.append(row);}
       table.append(body);wrap.append(table);quoteOutput.append(el('p','Получено '+data.retrieved_at+' · справочные цены, не биржевые цены исполнения.'),wrap);
       if(data.missing.length)quoteOutput.append(el('p','Без свежей цены: '+data.missing.join(', ')));
       const held=r.positions.filter(p=>Number(p.quantity)>0);
       if(r.currency==='USD'&&held.length){
         const matches=held.map(pos=>({pos,quote:data.quotes.find(q=>q.asset===pos.asset.toUpperCase())}));
         if(matches.every(x=>x.quote)){
           const confirmMap=el('input');confirmMap.type='checkbox';
           const mapLabel=el('label','Подтверждаю соответствие активов: '+matches.map(x=>x.pos.asset+' = '+x.quote.name).join(', '));mapLabel.append(confirmMap);
           const estimated=el('p','Подтверди названия для приблизительной оценки.');
           confirmMap.onchange=()=>{if(!confirmMap.checked){estimated.textContent='Подтверди названия для приблизительной оценки.';return;}
             const gross=matches.reduce((sum,x)=>sum+Number(x.pos.quantity)*Number(x.quote.price),0);
             const value=Number(r.cash)+gross*(1-.001)*(1-.001);
             estimated.textContent='Справочная стоимость капитала: '+new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(value)+' USD. Не сохранено; не расчёт контроля рисков.';
           };
           quoteOutput.append(mapLabel,estimated);
         }else quoteOutput.append(el('p','Общий капитал не переоценён: отсутствуют свежие котировки для некоторых позиций.'));
       }else if(r.currency!=='USD')quoteOutput.append(el('p','Портфель в другой валюте: пересчёт не производится.'));
     }catch(e){if(valid())quoteOutput.replaceChildren(el('p',e.message));}
     finally{marketRefresh.disabled=false;}
   }));
   marketContent.append(status,marketRefresh,attribution,quoteOutput);
   const actions=el('div');actions.className='fin-fields';
   const selected=el('select');
   for(const pos of r.positions){const o=el('option',pos.asset);o.value=pos.asset;selected.append(o);}
   if(r.positions.length<r.max_assets){const o=el('option','＋ Другой актив');o.value='';selected.append(o);}
   const assetLabel=el('label','Актив');assetLabel.append(selected);
   const [newLabel,newAsset]=field('Название нового актива');newLabel.hidden=true;
   const kind=el('select');for(const [id,title] of [['mark','Обновить оценку'],['buy','Виртуальная покупка'],['sell','Виртуальная продажа']]){const o=el('option',title);o.value=id;o.disabled=id==='buy'&&r.halted;kind.append(o);}
   const label=el('label','Действие');label.append(kind);
   const [pl,p]=field('Цена за единицу',r.positions[0]?.price??''),[ql,q]=field('Количество'),[dl,d]=field('Дата (UTC)',date(),'date'),[sl,s]=field('Источник цены','Введено вручную');
   ql.hidden=true;kind.onchange=()=>{ql.hidden=kind.value==='mark';};
   selected.onchange=()=>{newLabel.hidden=selected.value!=='';p.value=r.positions.find(x=>x.asset===selected.value)?.price??'';};
   actions.append(assetLabel,newLabel,label,pl,ql,dl,sl);content.append(actions);
   const append=button('Проверить и сохранить',()=>run(()=>{const e={id:crypto.randomUUID(),date:d.value,kind:kind.value,asset:selected.value||newAsset.value.trim(),price:p.value.trim(),source:s.value.trim()};if(e.kind!=='mark')e.quantity=q.value.trim();return save({action:'append',event:e});}));append.className='feature-primary';content.append(append);
   const journal=el('details');journal.className='fin-fold';journal.append(el('summary','Журнал · '+r.journal.length+' из '+r.max_events));
   for(const item of [...r.journal].reverse()){journal.append(el('p',item.date+' · '+item.asset+' · '+({buy:'Покупка',sell:'Продажа',mark:'Оценка'})[item.kind]+' · '+item.price+(item.quantity?' × '+item.quantity:'')+' · капитал '+item.equity+' '+r.currency+' · '+item.source));}
   journal.append(button('Экспорт журнала JSON',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));const a=el('a');a.href=url;a.download='velia-paper-journal.json';card.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}));
   content.append(journal,el('p','Ручные цены не проверяются биржей. Сохранённый капитал и просадка рассчитаны по последним ручным оценкам каждого актива, которые могут относиться к разным датам. Порог риска проверяется только при записях; убыток может превысить его. Капитал учитывает предполагаемые расходы на выход.'));
   const reset=el('details');reset.className='fin-fold';reset.append(el('summary','Управление портфелем'),button('Удалить виртуальный портфель',()=>run(async()=>{if(!confirm('Удалить виртуальный портфель и весь его журнал? Реальные финансы не изменятся.'))return;state=await request('paper-delete',{revision:state.revision,confirmed:true},signal);if(valid())render();})));content.append(reset);
 }
}

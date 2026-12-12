import {financeRequest, financeReport} from './finance.mjs';
import {financeMission} from './finance-missions.mjs';
import {mountFinancePlans} from './finance-plans.mjs';
import {mountFinanceAutopilot} from './finance-autopilot.mjs';
import {mountFinanceResearch} from './finance-research.mjs';
import {mountFinanceTerminal} from './finance-terminal.mjs';
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const card=(title)=>{const x=el('section');x.className='feature-card';x.append(el('h3',title));return x;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const field=(label,value='')=>{const l=el('label',label),i=el('input');i.value=value;l.append(i);return [l,i];};
const errors={finance_market_disabled:'Официальные котировки пока не активированы.',finance_invalid_terminal_growth:'WACC должен превышать терминальный рост.',finance_import_invalid_columns:'Проверь заголовки CSV.',finance_market_busy:'Источник занят, повтори позже.'};
async function request(action,data,signal){
  const r=await fetch('/web-api/v1/finance/center/'+action,{method:'POST',credentials:'same-origin',signal,
    headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)});
  const d=await r.json();if(!r.ok||!d.ok)throw Error(errors[d.error]||'Не удалось проверить данные. Проверь поля и доступ.');
  return d.result;
}
const names={first_month_cash_flow:'Поток за первый месяц',closing_cash:'Конечный остаток',contribution_per_unit:'Вклад на единицу',break_even_units:'Точка безубыточности, ед.',mrr:'MRR',arr_run_rate:'ARR (темп)',gross_profit_per_customer_month:'Валовой доход на клиента / мес.',simple_ltv:'LTV (модель)',ltv_cac:'LTV / CAC',cac_payback_months:'Окупаемость CAC, мес.',monthly_payment:'Месячный платёж',total_paid:'Всего выплат',total_interest:'Проценты',ending_value:'Итоговый капитал',total_contributed:'Внесено',scenario_gain:'Прирост в сценарии',explicit_cash_flow_pv:'PV денежных потоков',terminal_value_pv:'PV терминальной стоимости',enterprise_value:'Стоимость предприятия',equity_value:'Стоимость собственного капитала',net_worth:'Чистый капитал',contribution:'Результат до косвенных расходов',contribution_per_hour:'Результат / час',gross_profit:'Валовая прибыль',ebitda:'EBITDA',ebit:'EBIT',pretax_profit:'Прибыль до налога',net_profit:'Чистая прибыль',scenario_value:'Стоимость в сценарии',scenario_change:'Изменение'};
function reportView(target,r){
  target.replaceChildren();
  const list=el('dl');
  for(const [key,value] of Object.entries(r.results||{})){
    list.append(el('dt',names[key]||key),el('dd',value===null?'Недоступно':String(value)));
  }
  target.append(el('p','Валюта: '+r.currency+'; коэффициенты, месяцы и единицы — без валюты.'),list);
  if(Object.hasOwn(r,'first_negative_month'))target.append(el('p',r.first_negative_month===null?'Кассовый разрыв в сценарии не обнаружен.':'Отрицательный остаток: месяц '+r.first_negative_month));
  if(r.series?.length){const details=el('details'),summary=el('summary','Прогноз по периодам');details.append(summary);
    for(const s of r.series)details.append(el('p',s.period+': '+(s.balance??s.fcff)));target.append(details);}
  for(const n of r.assumptions||[])target.append(el('p',n));
}
export async function mountFinanceCenter(root,{signal,toast,open,missionClient}){
  const guard=()=>{signal?.throwIfAborted();if(!root.isConnected)throw new DOMException('Cancelled','AbortError');};
  const run=async(b,fn)=>{b.disabled=true;try{await fn();}catch(e){if(e.name!=='AbortError'&&!signal?.aborted)toast(e.message);}finally{if(!signal?.aborted)b.disabled=false;}};
  const meta=await request('catalog',{},signal);guard();
  root.append(el('p','Финансовые данные и расчёты. Все сценарии являются оценками; никакие платежи и сделки не выполняются.'));
  const ledger=card('Мои финансы и портфель'),period=el('select');
  for(const [v,l] of [['all','Вся история'],['today','Сегодня'],['month','Месяц']]){const o=el('option',l);o.value=v;period.append(o);}
  const summary=el('pre');summary.style.whiteSpace='pre-wrap';
  const load=btn('Показать финансовую сводку',()=>run(load,async()=>{
    const tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
    const query={time_zone:tz};
    if(period.value==='today'){query.preset='today';}
    if(period.value==='month'){query.preset='month';}
    const r=await financeRequest('analyze',{time_zone:tz,query},signal);guard();summary.textContent=financeReport(r.report);
  }));ledger.append(period,load,summary,el('p','Для записи и изменения операций используй существующий финансовый чат.'));root.append(ledger);
  await mountFinanceAutopilot(root,{request,signal,toast,open});guard();
  try{await mountFinancePlans(root,{signal,request,toast});guard();}
  catch(e){guard();root.append(el('p','Планы пока недоступны. Другие финансовые инструменты можно использовать.'));}
  const calc=card('Финансовые калькуляторы'),select=el('select'),inputs=el('div'),result=el('div');
  for(const t of meta.tools){const o=el('option',t.title);o.value=t.id;select.append(o);}
  const [currencyLabel,currencyInput]=field('Валюта','USD');
  let controls={};
  const render=()=>{inputs.replaceChildren();result.replaceChildren();controls={};const t=meta.tools.find(x=>x.id===select.value);for(const f of t.fields){const [l,i]=field(f.label,f.default);controls[f.key]=i;inputs.append(l);}};
  select.addEventListener('change',render);render();
  const compute=btn('Рассчитать',()=>run(compute,async()=>{const id=select.value;const values=Object.fromEntries(Object.entries(controls).map(([k,i])=>[k,i.value.trim()]));const r=await request('calculate',{tool:id,inputs:values,currency:currencyInput.value.trim().toUpperCase()},signal);guard();if(select.value===id)reportView(result,r);}));
  calc.append(select,currencyLabel,inputs,compute,result);root.append(calc);
  const imports=card('Импорт CSV — предварительная проверка'),area=el('textarea'),preview=el('pre');
  area.placeholder='date,kind,amount,currency,account_id,category';area.maxLength=48000;preview.style.whiteSpace='pre-wrap';
  const parse=btn('Проверить CSV',()=>run(parse,async()=>{const r=await request('import-preview',{csv:area.value},signal);guard();preview.textContent='Строк: '+r.rows.length+'; возможные дубли: '+r.possible_duplicates+'. Не сохранено.\n'+r.rows.map(x=>[x.date,x.kind,x.amount,x.currency,x.account_id,x.category,x.possible_duplicate?'дубль?':''].join(' | ')).join('\n');}));
  let staged=null;
  const commit=btn('Подтвердить добавление в журнал',()=>run(commit,async()=>{
    const selected=staged;
    if(!selected||selected.csv!==area.value)throw Error('Сначала заново проверь изменённый CSV.');
    if(!window.confirm('Добавить '+selected.count+' записей в существующий журнал? Остатки счетов не изменятся.'))return;
    const r=await request('import-commit',{csv:selected.csv,revision:selected.revision,operation_id:selected.operation_id,preview_hash:selected.preview_hash,confirmed:true},signal);
    guard();staged=null;preview.textContent='Сохранено операций: '+r.count+'. Банковская сверка не выполнена.';
  }));
  commit.disabled=true;
  area.addEventListener('input',()=>{staged=null;commit.disabled=true;});
  const stage=btn('Проверить для добавления в журнал',()=>run(stage,async()=>{
    staged=null;commit.disabled=true;
    const csv=area.value, tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
    const context=await financeRequest('context',{time_zone:tz},signal);guard();
    const r=await request('import-stage',{csv,revision:context.revision,operation_id:crypto.randomUUID()},signal);guard();
    if(csv!==area.value)return;
    staged={...r,csv};commit.disabled=false;
    preview.textContent='К добавлению: '+r.count+'; проверь каждую строку.\n'+r.rows.map(x=>[x.date,x.kind,x.amount,x.account_id,x.category].join(' | ')).join('\n');
  }));
  imports.append(el('p','Предварительная проверка и отдельное подтверждение импорта. Только существующие счета, валюты и период. Возможные дубли блокируют весь пакет.'),area,parse,stage,commit,preview);root.append(imports);
  const market=card('Справочные валютные курсы ЕЦБ'),[label,code]=field('Валюта к EUR','USD'),quote=el('p');
  const get=btn('Получить курс',()=>run(get,async()=>{const r=await request('ecb',{currency:code.value.trim().toUpperCase()},signal);guard();quote.textContent='1 '+r.base+' = '+r.rate+' '+r.quote+' · '+r.date+' · '+r.source+'. Справочный, не цена сделки.';}));
  market.append(label,get,quote,el('p','Требуется разрешение администратора на внешний источник. Автообновление не включено.'));root.append(market);
  const advanced=card('Расширенная аналитика: проверяемые исходные данные');
  const advancedType=el('select'),advancedInput=el('textarea'),advancedResult=el('pre');
  advancedInput.maxLength=52000;advancedInput.rows=12;advancedResult.style.whiteSpace='pre-wrap';
  const examples={
    returns:['Доходность с учётом вводов и выводов', {currency:'USD',observations:[{date:'2020-01-01',value:'100',external_flow:'0'},{date:'2020-01-02',value:'120',external_flow:'10'},{date:'2020-01-03',value:'130',external_flow:'0'}]}],
    fifo:['Сделки: себестоимость FIFO',{currency:'USD',instrument:'Пример',trades:[{id:'1',date:'2020-01-01',side:'buy',quantity:'10',price:'10',fee:'1'},{id:'2',date:'2020-01-02',side:'sell',quantity:'5',price:'12',fee:'1'}]}],
    trial_balance:['Оборотно-сальдовая сверка',{currency:'USD',entries:[{id:'1',date:'2020-01-01',lines:[{account:'Cash',debit:'100',credit:'0'},{account:'Capital',debit:'0',credit:'100'}]}]}],
    concentration:['Концентрация и стресс-сценарий',{currency:'USD',positions:[{id:'Asset A',value:'600',shock_percent:'-20'},{id:'Asset B',value:'400',shock_percent:'-10'}]}],
    aging:['Сроки задолженности',{currency:'USD',as_of:'2020-04-01',invoices:[{id:'1',kind:'receivable',due_date:'2020-03-01',outstanding:'150'},{id:'2',kind:'payable',due_date:'2020-05-01',outstanding:'50'}]}]
  };
  for(const [k,[title]] of Object.entries(examples)){const o=el('option',title);o.value=k;advancedType.append(o);}
  const resetExample=()=>{advancedInput.value=JSON.stringify(examples[advancedType.value][1],null,2);advancedResult.textContent='';};
  advancedType.addEventListener('change',resetExample);resetExample();
  const evaluate=btn('Рассчитать расширенный отчёт',()=>run(evaluate,async()=>{const kind=advancedType.value;const r=await request('advanced',{tool:kind,inputs:JSON.parse(advancedInput.value)},signal);guard();if(advancedType.value===kind)advancedResult.textContent=JSON.stringify(r,null,2);}));
  advanced.append(el('p','Показан пример формата JSON. Замени исходные данные; расчёт не изменяет журнал и не создаёт сделки.'),advancedType,advancedInput,evaluate,advancedResult);root.append(advanced);
  const sec=card('Отчётность компаний SEC'),[secLabel,cik]=field('CIK компании',''),filings=el('div');
  const find=btn('Найти отчёты',()=>run(find,async()=>{const r=await request('sec',{cik:cik.value.trim()},signal);guard();filings.replaceChildren(el('h4',r.name));for(const f of r.filings){const a=el('a',f.form+' · '+f.filing_date);if(f.url.startsWith('https://www.sec.gov/Archives/edgar/data/')){a.href=f.url;a.target='_blank';a.rel='noopener noreferrer';const p=el('p');p.append(a);filings.append(p);}}}));
  sec.append(secLabel,find,filings,el('p','Официальные ссылки на документы SEC. Для извлечения годовых показателей используй Financial Research ниже.'));root.append(sec);
  mountFinanceResearch(root,{request,signal,toast});
  mountFinanceTerminal(root,{request,signal,toast});
  const roles=card('Финансовые помощники — шаблоны поручений');
  roles.append(el('p','Скопируй инструкцию для существующего чата. Это шаблоны ролей, а не отдельные обученные модели.'));
  for(const role of meta.roles){const p=el('p',role.name+': '+role.task_template);const copy=btn('Скопировать',()=>run(copy,async()=>{await navigator.clipboard.writeText(role.task_template);toast('Инструкция скопирована.');}));roles.append(p,copy);}
  if(missionClient){
    const team=card('Финансовая команда — аналитик и рецензент'),roleSelect=el('select'),modelSelect=el('select'),goal=el('textarea');
    for(const r of meta.roles){const o=el('option',r.name);o.value=r.id;roleSelect.append(o);}
    for(const [v,l] of [['velia-flash','Flash'],['velia-quantum','Quantum'],['velia-pro','PRO']]){const o=el('option',l);o.value=v;modelSelect.append(o);}
    goal.maxLength=3000;goal.placeholder='Опиши задачу финансовой команде';
    const ledgerLabel=el('label','Включить личную финансовую сводку за текущий месяц в контекст выбранной модели'),useLedger=el('input');useLedger.type='checkbox';ledgerLabel.prepend(useLedger);
    const note=el('p','Создаётся черновик миссии. Аналитик и рецензент используют выбранную модель, её обычные лимиты и токены. Если включена сводка, финансовые данные попадут в контекст модели. Отчёт требует проверки владельцем до экспорта.');
    const create=btn('Создать финансовую миссию',()=>run(create,async()=>{
      const data=financeMission({role:roleSelect.value,goal:goal.value,model:modelSelect.value,includeLedger:useLedger.checked,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC',requestId:crypto.randomUUID()});
      const m=await missionClient.create(data,signal);guard();toast('Миссия создана. Проверь план и запусти вручную.');open('autopilot',{tab:'missions',missionId:m.id});
    }));
    team.append(note,roleSelect,modelSelect,goal,ledgerLabel,create);root.append(team);
  }
  roles.append(btn('Работа и заработок',()=>open('work')),btn('Поручения',()=>open('autopilot')));root.append(roles);
}

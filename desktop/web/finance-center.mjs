import {financeRequest, financeReport} from './finance.mjs';
import {financeMission} from './finance-missions.mjs';
import {mountFinancePlans} from './finance-plans.mjs';
import {mountFinanceAutopilot} from './finance-autopilot.mjs';
import {mountFinanceResearch} from './finance-research.mjs';
import {mountFinanceTerminal} from './finance-terminal.mjs';
import {mountTradingLab} from './finance-trading-lab.mjs';
import {mountPaperFund} from './finance-paper.mjs';
const el=(tag,txt)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;return x;};
const card=(title)=>{const x=el('section');x.className='feature-card';x.append(el('h3',title));return x;};
const btn=(title,fn)=>{const b=el('button',title);b.type='button';b.addEventListener('click',fn);return b;};
const field=(label,value='')=>{const l=el('label',label),i=el('input');i.value=value;l.append(i);return [l,i];};
const errors={finance_quotes_not_configured:'Рыночный источник пока не активирован. Для работы нужен лицензированный API-ключ.',finance_market_stale:'Свежие цены недоступны. Старые котировки не показаны.',finance_market_invalid_data:'Источник вернул неподтверждённый формат данных.',finance_market_unavailable:'Источник временно недоступен.',finance_paper_total_exposure:'Суммарная позиция превысит 60% капитала.',finance_paper_asset_limit:'В фонде максимум 10 разных активов.',finance_paper_stale_prices:'Обнови цены всех открытых позиций на дату покупки.',finance_paper_exposure:'Превышен лимит позиции 20% капитала.',finance_paper_risk_stop:'Новые покупки заблокированы порогом просадки.',finance_paper_cash:'Недостаточно виртуальных средств.',finance_paper_quantity:'Недостаточно виртуальных единиц актива.',finance_paper_event_order:'Проверь даты и уникальность записи.',finance_paper_limit:'Достигнут лимит 200 записей.',finance_revision_conflict:'Данные изменились. Обнови портфель и повтори.',finance_paper_amount:'Проверь сумму, цену и количество.',finance_market_disabled:'Официальные котировки пока не активированы.',finance_invalid_terminal_growth:'WACC должен превышать терминальный рост.',finance_import_invalid_columns:'Проверь заголовки CSV.',finance_market_busy:'Источник занят, повтори позже.'};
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
import {mountFinanceOverview} from './finance-overview.mjs';

const tabs=[
 ['overview','Обзор','Финансовая картина и важные события'],
 ['ledger','Учёт','Счета, операции и импорт'],
 ['planning','Планирование','Бюджеты, цели и обязательства'],
 ['investment','Инвестиции','Портфель, риски и рынок'],
 ['research','Исследования','Компании и мировая экономика']
];
function folded(root,title,description){
  const d=el('details');d.className='fin-fold';const h=el('summary',title);
  d.append(h,el('p',description));const body=el('div');body.className='fin-fold-body';d.append(body);root.append(d);return body;
}
function group(root,title,description){
  const h=el('div');h.className='fin-section-heading';h.append(el('h2',title),el('p',description));root.append(h);
}
export async function mountFinanceCenter(root,{signal,toast,open,missionClient,backToChat}){
  root.classList.add('fin-center');
  const guard=()=>{signal?.throwIfAborted();if(!root.isConnected)throw new DOMException('Cancelled','AbortError');};
  const run=async(b,fn)=>{b.disabled=true;try{await fn();}catch(e){if(e.name!=='AbortError'&&!signal?.aborted)toast(e.message);}finally{if(!signal?.aborted)b.disabled=false;}};
  let catalogPromise=null;
  const getCatalog=()=>catalogPromise||(catalogPromise=request('catalog',{},signal).catch(e=>{catalogPromise=null;throw e;}));
  const nav=el('nav');nav.className='fin-tabs';nav.setAttribute('aria-label','Разделы финансов');nav.setAttribute('role','tablist');
  const panelHost=el('div');panelHost.className='fin-panels';
  const navButtons=new Map(),panels=new Map(),mounted=new Map();
  const uid='finance-'+crypto.randomUUID();
  for(const [id,title] of tabs){
    const b=btn(title,()=>activate(id));b.id=uid+'-tab-'+id;b.setAttribute('role','tab');b.setAttribute('aria-controls',uid+'-'+id);navButtons.set(id,b);nav.append(b);
    const panel=el('section');panel.className='fin-panel';panel.id=uid+'-'+id;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',b.id);panel.hidden=true;panels.set(id,panel);panelHost.append(panel);
  }
  let active='overview';
  nav.addEventListener('keydown',e=>{
    const ids=tabs.map(t=>t[0]);let i=ids.indexOf(active);
    if(e.key==='ArrowRight')i=(i+1)%ids.length;else if(e.key==='ArrowLeft')i=(i+ids.length-1)%ids.length;else if(e.key==='Home')i=0;else if(e.key==='End')i=ids.length-1;else return;
    e.preventDefault();activate(ids[i]);navButtons.get(ids[i]).focus();
  });
  root.append(nav,panelHost);
  async function activate(id){
    if(signal?.aborted||!panels.has(id))return;
    active=id;
    for(const [key,b] of navButtons){const selected=key===id;b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;panels.get(key).hidden=!selected;}
    const target=panels.get(id);
    if(mounted.has(id))return mounted.get(id);
    const status=el('p','Загрузка раздела…');status.setAttribute('role','status');status.className='fin-status';target.append(status);
    const task=Promise.resolve().then(async()=>{
      guard();status.remove();
      if(id==='overview'){
        await mountFinanceOverview(target,{signal,request,toast,open,activate,backToChat,mountFinanceAutopilot});
      }else if(id==='ledger'){
        group(target,'Учёт и отчётность','Записи, остатки, выписки и бухгалтерские расчёты.');
        mountLedger(target);
        mountImports(folded(target,'Импорт CSV','Проверка, подтверждение и добавление в журнал.'));
        mountAdvanced(folded(target,'Бухгалтерская аналитика','Сверка и сроки задолженности.'),['trial_balance','aging']);
      }else if(id==='planning'){
        group(target,'Финансовое планирование','Управляй бюджетом и будущими обязательствами.');
        const plansHost=el('div');target.append(plansHost);
        try{await mountFinancePlans(plansHost,{signal,request,toast});guard();}
        catch(e){guard();plansHost.replaceChildren(el('p','Сохранённые планы пока недоступны.'));}
        await mountCalculators(folded(target,'Калькуляторы для жизни и бизнеса','Кредиты, накопления, денежный поток и бизнес-модели.'),['business','break_even','saas','loan','compound','net_worth','income','pnl']);
      }else if(id==='investment'){
        group(target,'Инвестиции','Оценки активов, доходность и исторические рыночные данные.');
        target.append(btn('Сравнить активы по CSV',()=>open('deepalpha',{portfolio:true})));
        mountLedger(target,true);
        const trading=mountTradingLab(target,{signal,toast,open,missionClient});
        mountPaperFund(target,{request,signal,toast});
        mountFinanceTerminal(target,{request,signal,toast,onHistory:trading.acceptHistory});
        await mountCalculators(folded(target,'Оценка и стресс-тесты','DCF и сценарное изменение портфеля.'),['dcf','stress']);
        mountAdvanced(folded(target,'Расширенная аналитика портфеля','Доходность, FIFO, концентрация и риск.'),['returns','fifo','concentration']);
        mountMarket(folded(target,'Валютные курсы','Справочные данные ЕЦБ.'));
      }else{
        group(target,'Финансовые исследования','Первичные источники, компании и экономика.');
        mountResearch(target);
        await mountRoles(folded(target,'Финансовая ИИ-команда','Аналитик, рецензент и девять специализаций.'));
      }
    }).catch(e=>{
      if(signal?.aborted||e.name==='AbortError')return;
      target.replaceChildren(el('p','Не удалось открыть раздел.'),btn('Повторить',()=>{mounted.delete(id);target.replaceChildren();activate(id);}));
      mounted.delete(id);
    });
    mounted.set(id,task);return task;
  }
  function mountLedger(root,portfolioOnly=false){
    const ledger=card(portfolioOnly?'Мой портфель':'Финансовый журнал'),period=el('select'),summary=el('div');
    period.setAttribute('aria-label','Период отчёта');
    for(const [v,l] of [['all','Вся история'],['today','Сегодня'],['month','Этот месяц']]){const o=el('option',l);o.value=v;period.append(o);}
    const load=btn('Показать отчёт',()=>run(load,async()=>{
      const tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
      const r=await financeRequest('analyze',{time_zone:tz,query:{time_zone:tz,preset:period.value}},signal);guard();
      const report=r.report;summary.replaceChildren();
      const table=(headers,rows)=>{const wrap=el('div');wrap.className='fin-table-wrap';const t=el('table'),thead=el('thead'),tr=el('tr');for(const h of headers)tr.append(el('th',h));thead.append(tr);t.append(thead);const body=el('tbody');for(const row of rows){const r=el('tr');for(const v of row)r.append(el('td',String(v??'—')));body.append(r);}t.append(body);wrap.append(t);return wrap;};
      summary.append(el('p',report.period_start+' — '+report.period_end+' · данные пользователя'));
      if(portfolioOnly){
        const positions=report.portfolio?.positions||[];
        if(positions.length)summary.append(table(['Актив','Количество','Оценка','Дата'],positions.map(x=>[x.name,x.quantity+' '+x.unit,x.market_value==null?'—':x.market_value+' '+x.currency,x.as_of])));
        else summary.append(el('p','Нет зарегистрированных активов за выбранный период.'));
      }else{
        summary.append(table(['Проект','Валюта','Доходы','Расходы','Доступно'],report.rows.map(x=>[x.project??'Все проекты',x.currency,x.result==='no_data'?null:x.revenue,x.result==='no_data'?null:x.expense,x.available])));
        if(report.transactions?.length)summary.append(el('h4','Последние операции'),table(['Дата','Категория','Тип','Сумма'],report.transactions.map(t=>[t.date,t.category||'—',({revenue:'Доход',expense:'Расход',transfer_in:'Входящий перевод',transfer_out:'Исходящий перевод',investment_in:'Входящие инвестиции',investment_out:'Исходящие инвестиции',financing_in:'Финансирование +',financing_out:'Финансирование −'})[t.kind]||t.kind,t.amount+' '+(report.accounts.find(a=>a.id===t.account_id)?.currency||'')])));
      }
      const details=el('details');details.className='fin-fold';const pre=el('pre',financeReport(report));details.append(el('summary','Полный отчёт и допущения'),pre);summary.append(details);
    }));
    const actions=el('div');actions.className='fin-actions';actions.append(period,load);
    if(backToChat)actions.append(btn(portfolioOnly?'Добавить актив через чат':'Добавить операцию через чат',()=>backToChat()));
    ledger.append(actions,summary,el('p','Данные не сверены с банком; валюты не суммируются.'));root.append(ledger);
  }
  async function mountCalculators(root,allowed){
    const meta=await getCatalog();guard();
    if(!Array.isArray(meta.tools)||!meta.tools.some(t=>allowed.includes(t.id))){root.append(el('p','Калькуляторы пока недоступны.'));return;}
  const calc=card('Финансовые калькуляторы'),select=el('select'),inputs=el('div'),result=el('div');
  for(const t of meta.tools.filter(t=>allowed.includes(t.id))){const o=el('option',t.title);o.value=t.id;select.append(o);}
  const [currencyLabel,currencyInput]=field('Валюта','USD');
  let controls={};
  inputs.className='fin-fields';
  const render=()=>{inputs.replaceChildren();result.replaceChildren();controls={};const t=meta.tools.find(x=>x.id===select.value);for(const f of t.fields){const [l,i]=field(f.label,f.default);controls[f.key]=i;inputs.append(l);}};
  select.addEventListener('change',render);render();
  const compute=btn('Рассчитать',()=>run(compute,async()=>{const id=select.value;const values=Object.fromEntries(Object.entries(controls).map(([k,i])=>[k,i.value.trim()]));const r=await request('calculate',{tool:id,inputs:values,currency:currencyInput.value.trim().toUpperCase()},signal);guard();if(select.value===id)reportView(result,r);}));
  calc.append(select,currencyLabel,inputs,compute,result);root.append(calc);

  }
  function mountImports(root){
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

  }).finally(()=>{if(!signal?.aborted)commit.disabled=!staged;}));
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

  }
  function mountMarket(root){
  const market=card('Справочные валютные курсы ЕЦБ'),[label,code]=field('Валюта к EUR','USD'),quote=el('p');
  const get=btn('Получить курс',()=>run(get,async()=>{const r=await request('ecb',{currency:code.value.trim().toUpperCase()},signal);guard();quote.textContent='1 '+r.base+' = '+r.rate+' '+r.quote+' · '+r.date+' · '+r.source+'. Справочный, не цена сделки.';}));
  market.append(label,get,quote,el('p','Требуется разрешение администратора на внешний источник. Автообновление не включено.'));root.append(market);

  }
  function mountAdvanced(root,allowed){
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
  for(const [k,[title]] of Object.entries(examples).filter(([k])=>allowed.includes(k))){const o=el('option',title);o.value=k;advancedType.append(o);}
  const resetExample=()=>{advancedInput.value=JSON.stringify(examples[advancedType.value][1],null,2);advancedResult.textContent='';};
  advancedType.addEventListener('change',resetExample);resetExample();
  const evaluate=btn('Рассчитать расширенный отчёт',()=>run(evaluate,async()=>{const kind=advancedType.value;const r=await request('advanced',{tool:kind,inputs:JSON.parse(advancedInput.value)},signal);guard();if(advancedType.value===kind)advancedResult.textContent=JSON.stringify(r,null,2);}));
  advanced.append(el('p','Показан пример формата JSON. Замени исходные данные; расчёт не изменяет журнал и не создаёт сделки.'),advancedType,advancedInput,evaluate,advancedResult);root.append(advanced);

  }
  function mountResearch(root){
  const sec=card('Отчётность компаний SEC'),[secLabel,cik]=field('CIK компании',''),filings=el('div');
  const find=btn('Найти отчёты',()=>run(find,async()=>{const r=await request('sec',{cik:cik.value.trim()},signal);guard();filings.replaceChildren(el('h4',r.name));for(const f of r.filings){const a=el('a',f.form+' · '+f.filing_date);if(f.url.startsWith('https://www.sec.gov/Archives/edgar/data/')){a.href=f.url;a.target='_blank';a.rel='noopener noreferrer';const p=el('p');p.append(a);filings.append(p);}}}));
  sec.append(secLabel,find,filings,el('p','Официальные ссылки на документы SEC. Для извлечения годовых показателей используй Financial Research ниже.'));root.append(sec);
  mountFinanceResearch(root,{request,signal,toast});

  }
  async function mountRoles(root){
    const meta=await getCatalog();guard();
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
  await activate('overview');
}

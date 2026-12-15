const el=(tag,label,cls)=>{const n=document.createElement(tag);if(label!==undefined)n.textContent=label;if(cls)n.className=cls;return n;};
const action=(title,fn)=>{const n=el('button',title,'feature-primary');n.type='button';n.onclick=fn;return n;};
const format=(value,digits=2)=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:digits}).format(value);
const date=(value)=>new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeZone:'UTC'}).format(new Date(value));
const metricDefs=[
  ['Доходность','return_pct','%'],['Макс. просадка','max_drawdown_pct','%'],
  ['Дневная волатильность','daily_volatility_pct','%'],['Худший день','worst_day_pct','%'],
  ['Цена закрытия','last_close',' USDT'],
];

export function reportLabel(receipt){
  const r=receipt.report;
  return r.assets.join(' / ')+' · '+r.days+' дн. · '+date(r.as_of);
}

const venues=new Map([
  ['https://api.binance.com/api/v3/klines','Binance Spot'],
  ['https://api.bybit.com/v5/market/kline','Bybit Spot'],
]);
function sourceLink(source){
  try{
    const u=new URL(source.url);
    const venue=venues.get(u.origin+u.pathname);
    if(!venue||u.username||u.password)return null;
    const a=el('a','Данные '+venue+': '+source.asset+'/USDT');a.href=u.href;
    a.target='_blank';a.rel='noopener noreferrer';return a;
  }catch{return null;}
}
export function stressSummary(report){
  const s=report?.stress;
  if(s?.version!==1)return null;
  const byId=(s.regimes||[]).reduce((acc,r)=>({...acc,[r.id]:r}),{});
  const line=(title,r)=>r?title+': '+(Number.isFinite(r.correlation)?format(r.correlation,3):
    'данных недостаточно для оценки')+' ('+r.days+' дней)':null;
  const rows=[line('Спокойные дни '+s.reference_asset+' (движение в пределах ±1%)',byId.calm),
    line('Дни падения '+s.reference_asset+' (−2% и сильнее)',byId.down)].filter(Boolean);
  const rolling=s.rolling;
  if(rolling?.usable_windows)rows.push('За окна по '+rolling.window_days+' дней корреляция менялась от '+
    format(rolling.low,3)+' до '+format(rolling.high,3)+'.');
  const joint=s.joint_drop;
  if(joint)rows.push('Оба актива падали на 3% и сильнее: '+joint.count+' из '+joint.sample_days+' дней.');
  if(s.basket)rows.push('Историческая просадка условной корзины 50/50: '+format(s.basket.historical_max_drawdown_pct)+'%.');
  const b=s.block_scenario;
  const description=b?.status==='available'
    ? ['Собрали '+b.paths+' условных '+b.horizon_days+'-дневных сценария из общих для пары блоков по '+b.block_days+' дней.',
      'Типичная просадка в сценариях: '+format(b.median_drawdown_pct)+'%. В худших 10%: примерно '+format(b.p10_drawdown_pct)+'% или глубже.']
    : b?.status==='unverified_input'?['Стресс-тест скрыт: часть данных не прошла независимую сверку или в свечах не было объёма.']
    : ['Для стресс-теста нужно не менее '+(b?.min_days||180)+' закрытых дней.'];
  const quality=(report.quality||[]).map(q=>{
    const label={single_source:'одна биржа, отклонений по правилам проверки не найдено',
      cross_checked:'спорные даты сверены со второй биржей',partial_check:'сверена только часть спорных дат',
      unverified:'спорные свечи не удалось проверить'}[q.state];
    const dates=(q.checked_dates_utc||[]).filter(x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(x)).slice(0,3);
    return label?q.asset+': '+label+(q.checked_days?' ('+q.checked_days+' свечей'+(dates.length?', UTC: '+dates.join(', '):'')+').':'.'):null;
  }).filter(Boolean);
  return {rows,description,quality};
}
function stressCard(summary){
  if(!summary)return null;
  const card=el('section',undefined,'feature-card');
  const metrics=el('ul');
  for(const line of summary.rows)metrics.append(el('li',line));
  card.append(el('h3','Что происходит в плохом рынке'),metrics);
  for(const line of summary.description)card.append(el('p',line));
  card.append(el('p','Это сценарии на основе истории, не прогноз. Корзина 50/50 условная, с дневной ребалансировкой без торговых расходов.','field-hint'));
  if(summary.quality.length){
    const list=el('ul');
    for(const line of summary.quality)list.append(el('li',line));
    card.append(el('h4','Проверка данных'),list);
  }
  return card;
}

async function draw(root,report,signal){
  const [{default:Plot}]=await Promise.all([import('/web/uplot-vendor.mjs'),new Promise((resolve,reject)=>{
    const existing=document.querySelector('link[data-uplot-ready="1"]');
    if(existing){resolve();return;}
    const css=document.createElement('link');css.rel='stylesheet';css.href='/web/uplot-vendor.css';
    css.onload=()=>{css.dataset.uplotReady='1';resolve();};
    css.onerror=()=>{css.remove();reject(new Error('chart stylesheet unavailable'));};document.head.append(css);
  })]);
  if(signal.aborted||!root.isConnected)return;
  const index=report.indexed_close,times=report.close_times;
  if(!Array.isArray(times)||times.length!==report.days+1||!times.every(Number.isFinite)||
     !Array.isArray(index)||index.length!==2||index.some(row=>!Array.isArray(row)||row.length!==times.length||!row.every(Number.isFinite)))return;
  const utcStamp=stamp=>new Date(stamp*1000).toISOString().slice(5,10);
  const width=()=>Math.max(100,Math.floor(root.clientWidth));
  const theme=getComputedStyle(root).color||'#808080';
  const plot=new Plot({width:width(),height:240,series:[{label:'UTC',value:(_,v)=>v?utcStamp(v):''},
    {label:report.assets[0],stroke:'#22855d',width:2},{label:report.assets[1],stroke:'#6878e3',width:2}],
    axes:[{stroke:theme,values:(_,ticks)=>ticks.map(utcStamp)},{stroke:theme}]},[times,...index],root);
  const resize=new ResizeObserver(()=>{if(!signal.aborted)plot.setSize({width:width(),height:240});});
  resize.observe(root);
  signal.addEventListener('abort',()=>{resize.disconnect();plot.destroy();},{once:true});
}

export async function mountDeepAlpha(root,{request,signal,account,isCurrent,open,draft}){
  const alive=()=>!signal.aborted&&isCurrent()&&root.isConnected;
  const reportPanel=el('section',undefined,'feature-card'),formPanel=el('section',undefined,'feature-card'),
    saved=el('section',undefined,'feature-card');
  root.append(formPanel,reportPanel,saved);reportPanel.hidden=true;
  const status=el('p','Загрузка условий…','feature-notice');status.setAttribute('role','status');
  const settings=el('form',undefined,'feature-form');settings.hidden=true;
  const balanceText=el('p');
  const notice=el('p','Токены списываются только за готовый отчёт. Это анализ истории, не прогноз и не торговый сигнал.');
  const balance=action('Открыть баланс',()=>open('balance'));
  const portfolio=action('Риск портфеля из CSV',()=>open('deepalpha',{portfolio:true}));
  formPanel.append(el('h3','Сравнение криптоактивов'),notice,balanceText,status,settings,balance,portfolio);
  const a=el('select'),b=el('select'),d=el('select');
  function field(label,input){const l=el('label',label,'feature-input');l.append(input);settings.append(l);}
  field('Первый актив',a);field('Второй актив',b);field('Период (дней)',d);
  const go=el('button','Сравнить','feature-primary');go.type='submit';go.disabled=true;settings.append(go);
  const storageKey='velia-deepalpha-pending:'+account;
  let plan,pending=null,busy=false,painted=null;
  try{
    const saved=JSON.parse(sessionStorage.getItem(storageKey)||'null');
    if(saved?.data?.account===account&&/^[0-9a-f-]{36}$/.test(saved.key)&&Array.isArray(saved.data.assets))pending=saved;
  }catch{}
  function maintainPending(value){
    pending=value;
    try{if(value)sessionStorage.setItem(storageKey,JSON.stringify(value));else sessionStorage.removeItem(storageKey);}catch{}
  }
  const cleanup=()=>painted?.abort();signal.addEventListener('abort',cleanup,{once:true});
  function display(receipt){
    if(!alive())return;
    cleanup();
    const plotSignal=new AbortController();painted=plotSignal;
    const r=receipt.report;
    reportPanel.hidden=false;
    const rows=el('ul');
    for(const [label,key,suffix] of metricDefs){
      const values=r.metrics.map(x=>x.asset+': '+format(x[key],key==='last_close'?8:2)+suffix);
      rows.append(el('li',label+': '+values.join(' · ')));
    }
    const quote=r.correlation===null?'не определяется':' '+format(r.correlation,3);
    const notes=el('p','Корреляция дневных изменений: '+quote+'. Исходная точка графика = 100. Закрытые суточные свечи UTC.');
    const chart=el('div');chart.setAttribute('aria-label','График динамики двух активов от общей базы 100');
    const sources=el('ul');for(const source of r.sources){const a=sourceLink(source);if(a){const item=el('li');item.append(a);sources.append(item);}}
    const heading=el('h3',reportLabel(receipt));heading.tabIndex=-1;
    reportPanel.replaceChildren(heading,el('p','Списано: '+receipt.tokens_charged+' ток. VELIA'),rows,notes,chart);
    const stress=stressCard(stressSummary(r));
    if(stress)reportPanel.append(stress);
    reportPanel.append(sources);
    heading.focus({preventScroll:true});reportPanel.scrollIntoView({block:'start'});
    draw(chart,r,plotSignal.signal).catch(()=>{if(!plotSignal.signal.aborted&&alive())chart.replaceChildren(el('p','График недоступен. Показатели и источники выше.'));});
  }
  async function loadHistory(){
    const history=await request('deepalpha/risk/reports',{signal});
    if(!alive())return;
    saved.replaceChildren(el('h3','Последние отчёты'));
    if(!history.reports.length)saved.append(el('p','Отчётов пока нет.'));
    for(const receipt of history.reports)saved.append(action(reportLabel(receipt),()=>display(receipt)));
  }
  function update(){
    if(!alive()||!plan)return;
    const enabled=Number.isSafeInteger(plan.price_tokens)&&plan.price_tokens>0;
    settings.hidden=!enabled&&!pending;
    balanceText.textContent='Баланс: '+plan.balance_tokens+' ток. VELIA.'+
      (enabled&&plan.balance_tokens<plan.price_tokens?' На новый отчёт нужно '+plan.price_tokens+' ток.':'');
    go.textContent=pending?'Проверить этот запуск':enabled?'Сформировать отчёт · '+plan.price_tokens+' ток.':'Сравнить';
    go.disabled=busy||(!pending&&(!enabled||a.value===b.value||plan.balance_tokens<plan.price_tokens));
    for(const control of [a,b,d])control.disabled=busy||Boolean(pending);
  }
  async function refresh(init=false){
    const result=await request('deepalpha/risk/status',{signal});
    if(!alive())return;
    plan=result;
    if(init){
      for(const item of plan.assets){a.add(new Option(item,item));b.add(new Option(item,item));}
      for(const days of plan.days)d.add(new Option(days,days));
      b.selectedIndex=1;
      const selection=pending?.data||draft;
      if(selection?.assets?.length===2&&selection.assets.every(x=>plan.assets.includes(x))&&plan.days.includes(selection.days)){
        [a.value,b.value]=selection.assets;d.value=String(selection.days);
      }
    }
    update();
  }
  for(const control of [a,b,d])control.onchange=update;
  settings.onsubmit=async event=>{
    event.preventDefault();if(!alive()||go.disabled)return;
    if(!pending)maintainPending({key:crypto.randomUUID(),data:{assets:[a.value,b.value],days:Number(d.value),accept_tokens:plan.price_tokens,account}});
    const attempt=pending;
    busy=true;update();status.textContent='DeepAlpha проверяет закрытые свечи…';
    try{
      const {receipt}=await request('deepalpha/risk/reports',{method:'POST',...attempt,signal});
      if(!alive())return;
      maintainPending(null);display(receipt);status.textContent='Отчёт готов и сохранён.';
      await Promise.allSettled([refresh(),loadHistory()]);
    }catch(error){
      if(!alive())return;
      if(error.status===422||error.status===402||error.code==='deepalpha_price_changed'||error.code==='account_changed'){
        maintainPending(null);
        status.textContent=error.code==='deepalpha_market_disagreement'?'Две биржи показывают разные цены на спорные даты. Отчёт не сформирован, токены не списаны.'
          :error.status===422?'Отчёт не готов: не удалось получить полный набор данных. Токены не списаны.'
          :error.status===402?'Недостаточно токенов. Отчёт не оплачен.'
          :error.code==='deepalpha_price_changed'?'Цена изменилась. Проверь новую цену перед запуском.':'Аккаунт сменился. Открой инструмент снова.';
        await refresh().catch(()=>{});
      }else{
        status.textContent=error.code==='deepalpha_in_progress'?'Запрос ещё обрабатывается. Проверь этот же запуск чуть позже.'
          :error.status===429?'Сейчас достигнут лимит запусков. Повтори проверку позже.'
          :'Статус запуска не подтверждён. Проверь тот же запуск, не создавая новый.';
        await loadHistory().catch(()=>{});
      }
    }finally{busy=false;update();}
  };
  await refresh(true);
  if(!alive())return;
  status.textContent=pending?'У предыдущего запуска ещё нет подтверждённого результата. Проверь его той же кнопкой.':plan.price_tokens?'Выбери два разных актива и период.':'Запуск закрыт до установки цены. Сохранённые отчёты доступны.';
  await loadHistory();
}

export function renderCsvPair(container,report,signal){
  const heading=el('h3',reportLabel({report}));heading.tabIndex=-1;
  const rows=el('ul');
  for(const [label,key,suffix] of metricDefs){
    if(key==='last_close')continue;
    rows.append(el('li',label+': '+report.metrics.map(x=>x.asset+' '+format(x[key])+suffix).join(' · ')));
  }
  const chart=el('div');chart.setAttribute('aria-label','Динамика двух активов от базы 100');
  container.replaceChildren(heading,el('p','Корреляция: '+(report.correlation===null?'не определяется':format(report.correlation,3))),rows,chart);
  const content=stressCard(stressSummary(report));if(content)container.append(content);
  draw(chart,report,signal).catch(()=>{if(!signal.aborted)chart.replaceChildren(el('p','График недоступен. Показатели выше.'));});
  return heading;
}

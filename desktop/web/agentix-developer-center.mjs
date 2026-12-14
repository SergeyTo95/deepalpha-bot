// Opt-in authenticated developer dashboard. No direct blockchain requests.
export function mountDeveloperCenter(root,{request,isCurrent=()=>true}) {
  const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=String(text);if(cls)x.className=cls;return x;};
  const panel=el('section',undefined,'agentix-block agentix-developer-center');
  panel.hidden=true;root.append(panel);
  const alive=()=>isCurrent()&&panel.isConnected;
  const status=el('p','');status.setAttribute('role','status');
  const body=el('div');
  panel.append(el('h2','Agentix Developer Center'),status,body);
  let busy=false;
  const call=async(action,data)=>{
    if(data!==undefined)throw Error('read_only_rollout');
    const res=await request('agentix/developer/'+action,data===undefined?undefined:{method:'POST',data});
    if(res?.ok!==true)throw new Error('center_unavailable');
    return res.result;
  };
  const button=(text,fn)=>{const b=el('button',text);b.type='button';b.addEventListener('click',fn);return b;};
  const run=async(fn)=>{
    if(busy||!alive())return;
    busy=true;status.textContent='';
    try{await fn();}
    catch{if(alive())status.textContent='Операция недоступна или данные изменились. Обновите кабинет.';}
    finally{busy=false;}
  };
  const num=(value)=>{try{return BigInt(value).toLocaleString('ru-RU');}catch{return '—';}};
  const intInput=(label,min,max)=>{
    const input=el('input');input.type='number';input.min=String(min);input.max=String(max);input.step='1';input.setAttribute('aria-label',label);return input;
  };
  const parse=(input)=>{const s=input.value.trim();if(!/^\d+$/.test(s))throw Error('invalid');const n=Number(s);if(!Number.isSafeInteger(n)||n<1||n>2147483647)throw Error('invalid');return n;};
  const load=async()=>{
    const data=await call('dashboard');if(!alive())return;
    panel.hidden=false;body.replaceChildren();
    body.append(el('p','Оплаченных запусков: '+num(data.paid_runs)),el('p','Валовые начисления: '+num(data.gross_credits)+' токенов'));
    body.append(el('p','Начисления — внутренний учёт, не доступный для вывода баланс. Кабинет в режиме просмотра.'));
    const agents=el('div',undefined,'agentix-grid');body.append(el('h3','Мои агенты'),agents);
    if(!data.agents?.length)agents.append(el('p','Нет зарегистрированных агентов.'));
    const priceStates={none:'Нет предложения',pending:'На проверке',reviewed:'Рассмотрено',rejected:'Отклонено'};
    for(const a of data.agents||[]){
      const card=el('article',undefined,'agentix-card');
      card.append(el('h4',a.title),el('p','Запусков: '+num(a.paid_runs)+' · Начислено: '+num(a.gross_credits)),
        el('p',a.rating===null?'Оценок пока нет':'Рейтинг: '+a.rating+' / 5 ('+a.rating_count+')'),
        el('p',priceStates[a.review_state]||'Неизвестно'));
      const price=intInput('Предложение цены в токенах',1,2147483647);
      if(a.proposed_price!==null)price.value=String(a.proposed_price);
      if(false)card.append(el('label','Предлагаемая цена, токены'),price,button('Отправить на проверку',()=>run(async()=>{
        await call('price',{agent_id:a.id,price:parse(price),revision:a.revision});
        await load();if(alive())status.textContent='Предложение сохранено. Действующая цена не изменена.';
      })));
      agents.append(card);
    }
    const earnings=el('div');body.append(el('h3','История начислений'),earnings);
    const entries=await call('earnings');if(!alive())return;
    if(!entries.length)earnings.append(el('p','Начислений пока нет.'));
    for(const e of entries)earnings.append(el('p',e.agent_id+' · '+num(e.developer)+' токенов · '+new Date(e.settled_ms).toLocaleString()));
    body.append(el('h3','Заявки на вывод USDT'),el('p','Реальные выплаты отключены. Заявка не гарантирует конвертацию или выплату.'));
    if(false && data.payout_requests_enabled){
      const credits=intInput('Количество токенов для рассмотрения',1,2147483647);
      const address=el('input');address.placeholder='Адрес TRON';address.maxLength=34;address.setAttribute('aria-label','Адрес TRON');
      let attempt=null,payloadKey=null;
      body.append(credits,address,button('Отправить заявку на рассмотрение',()=>run(async()=>{
        const amount=parse(credits),recipient=address.value.trim();
        if(!/^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(recipient))throw Error('invalid');
        const key=amount+':'+recipient;
        if(!attempt||key!==payloadKey){attempt=crypto.randomUUID();payloadKey=key;}
        await call('payout-request',{attempt,credits:amount,recipient});attempt=null;
        await load();if(alive())status.textContent='Заявка принята на рассмотрение. Перевод не выполнен.';
      })));
    }
    const history=await call('payout-history');if(!alive())return;
    const states={pending:'На проверке',reviewed:'Рассмотрено (не выплачено)',rejected:'Отклонено',cancelled:'Отменено'};
    for(const p of history){
      const line=el('div');line.append(el('p',num(p.credits)+' токенов · '+(states[p.state]||'Неизвестно')));
      if(false && p.state==='pending')line.append(button('Отменить',()=>run(async()=>{await call('payout-cancel',{request_id:p.id});await load();})));
      body.append(line);
    }
  };
  void load().catch(()=>{if(alive()&&!panel.hidden)status.textContent='Не удалось загрузить часть данных.';});
}

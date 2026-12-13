// Standalone, opt-in VELIA Balance checkout. No direct browser calls to TronGrid.
export function formatUsdt(value) {
  const text=String(value);
  if (!/^\d{1,19}$/.test(text)) throw new Error('invalid_amount');
  const digits=text.padStart(7,'0');
  const fractional=digits.slice(-6).replace(/0+$/,'');
  return digits.slice(0,-6)+(fractional?'.'+fractional:'');
}
const states={pending:'Ожидаем перевод',awaiting_confirmation:'Ожидаем подтверждение сети',paid:'Оплата подтверждена',expired:'Срок счёта истёк'};
export function mountTronCheckout(container,{request,isCurrent=()=>true,onPaid=()=>{}}) {
  let disposed=false,timer=null,active=null,busy=false,attempt=null,selected=null,pollErrors=0;
  const alive=()=>!disposed&&isCurrent()&&container.isConnected;
  const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;};
  const panel=el('section',undefined,'feature-card tron-checkout');
  panel.hidden=true;
  const notice=el('p',''),packs=el('div'),details=el('div'),history=el('div');
  notice.setAttribute('role','status');
  panel.append(el('h3','Пополнение USDT · TRON'),notice,packs,details,el('h4','История пополнений'),history);
  container.append(panel);
  const stop=()=>{if(timer!==null)clearTimeout(timer);timer=null;};
  const call=async(action,data)=>{
    const response=await request('economy/tron/'+action,data===undefined?undefined:{method:'POST',data});
    if(!response||response.ok!==true)throw new Error(response?.error||'unavailable');
    return response;
  };
  const btn=(text,handler)=>{const b=el('button',text);b.type='button';b.addEventListener('click',handler);return b;};
  const message=error=>{
    const code=String(error?.message||'');
    return ({payment_requires_review:'Платёж требует ручной сверки. Не отправляйте повторный перевод.',
      payment_not_verified:'Перевод пока не подтверждён или не соответствует счёту.',
      active_invoice_limit:'Сначала завершите один из открытых счетов.',
      daily_invoice_limit:'Дневной лимит счетов исчерпан.',
      address_pool_unavailable:'Оплата временно недоступна.',
      rpc_unavailable:'Сеть временно недоступна. Проверьте статус позже.'})[code]||'Не удалось обновить данные. Проверьте историю перед повторной оплатой.';
  };
  const loadHistory=async()=>{
    const result=await call('history');
    if(!alive())return;
    history.replaceChildren();
    if(!result.items?.length)history.append(el('p','Пополнений пока нет.'));
    for(const item of result.items||[]){
      const line=el('div',undefined,'tron-history-item');
      line.append(el('span',formatUsdt(item.amount_sun)+' USDT · '+String(item.credits)+' токенов · '+(states[item.state]||'Проверка')));
      if(item.state!=='paid')line.append(btn('Открыть',()=>run(async()=>openInvoice(item.invoice_id))));
      history.append(line);
    }
  };
  const run=async task=>{
    if(!alive()||busy)return;
    busy=true;stop();
    try{await task();}
    catch(error){if(alive())notice.textContent=message(error);}
    finally{busy=false;if(alive()&&active?.state==='pending')schedule();}
  };
  const schedule=()=>{
    stop();
    if(!alive()||!active||active.state!=='pending'||pollErrors>=5)return;
    timer=setTimeout(()=>{timer=null;if(!alive())return;
      run(async()=>{
        try{await discover();pollErrors=0;}
        catch(error){pollErrors++;throw error;}
      });
    },15000);
  };
  const render=(data)=>{
    const i=data.invoice;
    if(!i||!/^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(i.recipient)||i.network!=='TRON'||i.asset!=='USDT')throw new Error('invalid_invoice');
    active={id:i.invoice_id,state:data.state||'pending'};
    details.replaceChildren(el('h4',states[active.state]||'Проверка платежа'),
      el('p',formatUsdt(i.amount_sun)+' USDT → '+String(i.credits)+' токенов VELIA'));
    if(active.state==='paid')return;
    if(active.state==='pending'){
      details.append(el('p','Отправьте только USDT в сети TRON (TRC-20). QR содержит адрес, сумму вводите отдельно.'));
      if(typeof data.qr==='string'&&/^data:image\/png;base64,[A-Za-z0-9+/=]{1,60000}$/.test(data.qr)){
        const qr=el('img');qr.src=data.qr;qr.alt='QR-код адреса TRON';qr.width=180;qr.height=180;details.append(qr);
      }
      const address=el('code',i.recipient);address.style.overflowWrap='anywhere';
      details.append(address,btn('Копировать адрес',async()=>{
        try{await navigator.clipboard.writeText(i.recipient);notice.textContent='Адрес скопирован.';}
        catch{notice.textContent='Скопируйте адрес вручную.';}
      }),el('p','Счёт действует до '+new Date(i.expires_ms).toLocaleString()));
    }else details.append(el('p','Не отправляйте средства на просроченный счёт. Если перевод уже отправлен, проверьте его статус.'));
    details.append(btn('Проверить оплату',()=>run(discover)));
    const tx=el('input');tx.placeholder='TXID (необязательно)';tx.maxLength=64;tx.setAttribute('aria-label','TXID');
    details.append(tx,btn('Проверить по TXID',()=>run(async()=>{
      const id=tx.value.trim();if(!/^[a-fA-F0-9]{64}$/.test(id)){notice.textContent='Укажите 64 символа TXID.';return;}
      const result=await call('confirm',{invoice_id:active.id,txid:id});
      await afterCheck(result);
    })));
  };
  const openInvoice=async id=>{
    const data=await call('status',{invoice_id:id});
    if(!alive())return;
    pollErrors=0;render(data);notice.textContent='';
  };
  const afterCheck=async result=>{
    if(!alive())return;
    if(result.state==='paid'){
      active.state='paid';stop();notice.textContent='Оплата подтверждена.';
      await openInvoice(active.id);await loadHistory();if(alive())onPaid();return;
    }
    if(result.state==='expired'){active.state='expired';await openInvoice(active.id);return;}
    notice.textContent=states[result.state]||'Проверяем перевод.';
  };
  const discover=async()=>{
    if(!active)return;
    const result=await call('discover',{invoice_id:active.id});
    await afterCheck(result);
  };
  const init=async()=>{
    try{
      const catalog=await call('catalog');if(!alive()||catalog.network!=='TRON'||catalog.asset!=='USDT'||!catalog.packs?.length)return;
      panel.hidden=false;
      for(const p of catalog.packs){
        packs.append(btn(formatUsdt(p.amount_sun)+' USDT · '+String(p.credits)+' токенов',()=>run(async()=>{
          if(active?.state==='pending'){notice.textContent='Сначала проверьте открытый счёт.';return;}
          if(selected!==p.id||!attempt){selected=p.id;attempt=crypto.randomUUID();}
          const result=await call('checkout',{pack_id:p.id,attempt});
          if(!alive())return;
          attempt=null;pollErrors=0;render(result);notice.textContent='';await loadHistory();
        })));
      }
      await loadHistory();
    }catch(error){if(alive()&&!panel.hidden)notice.textContent=message(error);}
  };
  void init();
  return ()=>{disposed=true;stop();panel.remove();};
}

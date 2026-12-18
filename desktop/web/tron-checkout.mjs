// Canonical VELIA USDT checkout. No second invoice or credit ledger.
// All amounts, addresses and fulfillment decisions come from the existing authority.
export function formatUsdt(value) {
  if (typeof value==='number'&&!Number.isSafeInteger(value)) throw Error('invalid_amount');
  const raw=String(value);
  if(!/^\d{1,19}$/.test(raw))throw Error('invalid_amount');
  const d=raw.padStart(7,'0'), fraction=d.slice(-6).replace(/0+$/,'');
  return d.slice(0,-6)+(fraction?'.'+fraction:'');
}
export function isTronCheckoutReady(catalog) {
  return catalog?.checkout_enabled===true&&Array.isArray(catalog.networks)&&
    catalog.networks.some(n=>n.network==='tron'&&n.asset==='USDT'&&n.asset_decimals===6&&n.configured===true&&n.checkout_ready===true);
}
const reference=value=>typeof value==='string'&&/^vpay_[a-f0-9]{32}$/.test(value);
const states={created:'Счёт создан',awaiting_payment:'Ожидаем перевод',detected:'Перевод обнаружен',confirming:'Подтверждение сети',confirmed:'Платёж подтверждён, ожидаем начисление',fulfilled:'Оплата и начисление завершены',expired:'Срок счёта истёк',failed:'Требуется проверка',cancelled:'Отменён'};
const pending=new Set(['created','awaiting_payment','detected','confirming','confirmed']);
export function mountTronCheckout(root,{request,account,isCurrent=()=>true,onPaid=()=>{}}) {
  const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=String(text);if(cls)x.className=cls;return x;};
  const section=el('section',undefined,'feature-card tron-checkout');
  section.hidden=false;root.append(section);
  const notice=el('p','Приём новых платежей TRON пока отключён. Идёт проверка платёжной системы.'),products=el('div'),detail=el('div'),history=el('div');
  notice.setAttribute('role','status');
  section.append(el('h3','USDT · TRON (TRC-20)'),notice,products,detail,el('h4','История платежей TRON'),history);
  let active=null,busy=false,disposed=false,timer=null,errors=0,ready=false;
  const attempts=new Map();
  const alive=()=>!disposed&&isCurrent()&&section.isConnected;
  const stop=()=>{if(timer!==null)clearTimeout(timer);timer=null;};
  const call=async(path,data)=>{
    if(!alive())throw Error('view_closed');
    if(data!==undefined&&(!ready||path!=='intents'))throw Error('checkout_unavailable');
    const response=await request('economy/usdt/'+path,data===undefined?undefined:{method:'POST',data});
    if(response?.ok!==true)throw Error(response?.error||'unavailable');
    return response;
  };
  const button=(text,fn)=>{const b=el('button',text);b.type='button';b.addEventListener('click',fn);return b;};
  const note=()=>{if(alive())notice.textContent='Не удалось обновить данные. Не повторяйте перевод без проверки истории.';};
  const schedule=()=>{
    stop();if(!alive()||!active||!pending.has(active.status)||errors>=5)return;
    timer=setTimeout(()=>{timer=null;void run(async()=>{try{await refresh();errors=0;}catch(e){errors++;throw e;}});},15000);
  };
  const run=async(fn)=>{
    if(!alive()||busy)return;busy=true;stop();
    try{await fn();}catch{note();}finally{busy=false;schedule();}
  };
  const loadHistory=async()=>{
    const response=await call('history');if(!alive())return;
    history.replaceChildren();
    const items=(response.items||[]).filter(i=>i.network==='tron'&&reference(i.public_reference));
    if(!items.length)history.append(el('p','Платежей пока нет.'));
    for(const i of items){
      const row=el('div');
      row.append(el('p',formatUsdt(i.amount_atomic)+' USDT · '+(states[i.status]||'Требуется проверка')),
        button('Открыть',()=>run(()=>openInvoice(i.public_reference))));
      history.append(row);
    }
  };
  const render=data=>{
    const i=data.intent;if(!i||!reference(i.public_reference)||i.network!=='tron'||i.asset!=='USDT'||i.asset_decimals!==6)throw Error('invalid_invoice');
    const amount=formatUsdt(i.amount_atomic);
    active=i;detail.replaceChildren(el('h4',states[i.status]||'Требуется проверка'),el('p',amount+' USDT · '+i.public_reference));
    const expiry=new Date(i.expires_at);
    const canSend=ready&&active.product_code==='credits_800'&&
      ['created','awaiting_payment'].includes(i.status)&&Number.isFinite(+expiry)&&+expiry>Date.now();
    if(canSend&&/^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(i.deposit_address||'')){
      detail.append(el('p','Переведите только USDT в сети TRON. Сумма должна совпасть до последнего знака.'));
      if(typeof data.qr==='string'&&/^data:image\/png;base64,[A-Za-z0-9+/=]{1,60000}$/.test(data.qr)){
        const qr=el('img');qr.src=data.qr;qr.alt='QR адреса TRON';qr.width=180;qr.height=180;detail.append(qr);
      }
      const code=el('code',i.deposit_address);code.style.overflowWrap='anywhere';
      detail.append(code,button('Копировать адрес',async()=>{try{await navigator.clipboard.writeText(i.deposit_address);if(alive())notice.textContent='Адрес скопирован.';}catch{if(alive())notice.textContent='Скопируйте адрес вручную.';}}),
        button('Копировать точную сумму',async()=>{try{await navigator.clipboard.writeText(amount);if(alive())notice.textContent='Сумма скопирована.';}catch{if(alive())notice.textContent='Введите точную сумму вручную.';}}),
        el('p','Счёт действует до '+expiry.toLocaleString()));
    }else if(i.status!=='fulfilled')detail.append(el('p','Не отправляйте повторный перевод. Проверяйте статус ранее отправленного платежа.'));
    if(i.status!=='fulfilled')detail.append(button('Обновить статус',()=>run(refresh)));
  };
  const openInvoice=async id=>{if(!reference(id))throw Error('invalid_reference');const data=await call('intents/'+id);if(!alive())return;errors=0;render(data);};
  const refresh=async()=>{
    if(!active)return;const previous=active.status;
    const data=await call('intents/'+active.public_reference);
    if(!alive())return;render(data);
    if(active.status==='fulfilled'&&previous!=='fulfilled'){
      stop();notice.textContent='Платёж исполнен. Обновляем баланс.';await loadHistory();if(alive())onPaid();
    }
  };
  const init=async()=>{
    try{
      const catalog=await call('catalog');if(!alive())return;
      ready=isTronCheckoutReady(catalog);
      section.hidden=false;
      notice.textContent=ready?'Выберите пакет, чтобы создать счёт.':'Новые платежи TRON временно недоступны. Ранее созданные счета можно проверить.';
      const offer=(Array.isArray(catalog.products)?catalog.products:[]).find(p=>
        p?.code==='credits_800'&&p.kind==='credits'&&p.credits===800&&p.discount_percent===20&&
        /^\d+\.\d{2}$/.test(p.usdt_price)&&/^\d+\.\d{2}$/.test(p.store_price_usd));
      if(offer){
        const ru=s=>s.replace('.',',');
        products.append(el('h4','800 токенов · скидка 20%'),
          el('p',ru(offer.usdt_price)+' USDT · базовая цена $'+ru(offer.store_price_usd)),
          el('p','Только USDT в сети TRON. Комиссия сети не включена.','field-hint'));
      }
      for(const p of (offer?[offer]:[])){
        if(typeof p.code!=='string'||!p.code||typeof p.usdt_price!=='string')continue;
        if(!ready)break;
        const label="Создать счёт · "+p.usdt_price.replace(".",",")+" USDT";
        products.append(button(label,()=>run(async()=>{
          if(!ready||active&&pending.has(active.status)){notice.textContent='Сначала проверьте открытый счёт.';return;}
          if(!attempts.has(p.code))attempts.set(p.code,crypto.randomUUID());
          const data=await call('intents',{account,product_code:p.code,network:'tron',idempotency_key:attempts.get(p.code)});
          if(!alive())return;attempts.delete(p.code);errors=0;render(data);notice.textContent='';await loadHistory();
        })));
      }
      await loadHistory();
    }catch{if(alive()){if(!products.childNodes.length)note();else history.replaceChildren(el('p','История платежей сейчас недоступна.'));}}
  };
  void init();
  return ()=>{disposed=true;stop();section.remove();};
}

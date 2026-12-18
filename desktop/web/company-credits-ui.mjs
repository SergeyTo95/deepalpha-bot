/** Manual, Company-scoped checkout. No wallet control or automatic transaction. */
const aref=/^[a-f0-9]{64}$/u;
const money=n=>Number.isSafeInteger(n)&&n>0?(n/1000000).toFixed(6):null;
const node=(doc,tag,label='')=>Object.assign(doc.createElement(tag),{textContent:label});
export function mountCompanyCredits({host,call,prefix,live,signal}){
 const doc=host.ownerDocument,el=(tag,label)=>node(doc,tag,label);
 const panel=el('details'),title=el('summary','Токены компании'),result=el('div');
 panel.append(title,result);host.append(panel);
 const active=()=>live()&&panel.isConnected&&!signal?.aborted;
 let requestKey=null,activated=false,seq=0,expiryTimer=0;
 signal?.addEventListener('abort',()=>clearTimeout(expiryTimer),{once:true});
 const say=(message)=>{const p=el('p',message);p.setAttribute('role','status');return p;};
 const labels={not_confirmed:'Подтверждённый перевод ещё не найден. Проверь хеш или попробуй позже.',
  no_matching_transfer:'Подтверждённый перевод не соответствует этому счёту.',
  manual_review:'Перевод требует ручной сверки. Не отправляй его повторно.',fulfilled:'Токены зачислены компании.'};
 function display(invoice){
  clearTimeout(expiryTimer);
  const price=money(invoice.amount_atomic),epoch=seq;
  if(!price||invoice.network!=='tron'||invoice.asset!=='USDT'||!Number.isSafeInteger(invoice.expires_at)||
     !/^[a-f0-9]{32}$/u.test(invoice.id)||!/^T[1-9A-HJ-NP-Za-km-z]{33}$/u.test(invoice.receiver)){
   result.replaceChildren(say('Не удалось проверить параметры счёта. Не отправляй оплату.'));return;
  }
  const pay=el('section'),expires=new Date(invoice.expires_at*1000);
  pay.append(el('p','Только USDT в сети TRON (TRC20). Переведи ровно '+price+' USDT до '+expires.toLocaleString('ru-RU')+'.'),
     el('code',invoice.receiver),el('p','Не используй другой токен, сеть или адрес. После истечения срока не переводи средства.'));
  const verify=el('form'),input=el('input'),submit=el('button','Проверить перевод'),status=el('div'),field=el('label','Хеш транзакции TRON');
  input.required=true;input.maxLength=64;input.autocomplete='off';input.spellcheck=false;
  field.append(input);verify.append(field,submit,status);
  verify.onsubmit=async e=>{
   e.preventDefault();const txid=input.value.trim().toLowerCase();
   if(!active()||seq!==epoch||!aref.test(txid)){
    if(active())status.replaceChildren(say('Укажи 64 символа хеша транзакции TRON.'));
    return;
   }
   submit.disabled=true;
   try{
    const response=await call(prefix+'/credits/verify',{method:'POST',data:{invoice:invoice.id,txid},signal});
    if(!active()||seq!==epoch)return;
    status.replaceChildren(say(labels[response.status]||'Не удалось подтвердить зачисление.'));
    if(response.status==='fulfilled'){pay.replaceChildren(say('Баланс компании: '+response.balance));return;}
   }catch{if(active()&&seq===epoch)status.replaceChildren(say('Проверка временно недоступна. Не отправляй повторный перевод.'));}
   finally{if(active()&&seq===epoch)submit.disabled=false;}
  };
  result.replaceChildren(pay,verify);
  function end(){if(active()&&seq===epoch&&pay.isConnected)pay.replaceChildren(say('Срок счёта истёк. Если уже отправил USDT, всё равно можно проверить хеш.'));}
  if(expires<=Date.now())end();
  else expiryTimer=setTimeout(end,Math.min(2_000_000,expires-Date.now()));
 }
 panel.addEventListener('toggle',async()=>{
  if(!active()||!panel.open||activated)return;
  activated=true;const epoch=++seq;
  result.replaceChildren(say('Проверяю доступность…'));
  try{
   const state=await call(prefix+'/credits',{signal});
   if(!active()||seq!==epoch)return;
   if(!state.available){result.replaceChildren(say('Пополнение токенов компании сейчас недоступно.'));return;}
   const balance=say('Общий баланс компании: '+state.balance+' токенов. Личный баланс не используется.');
   result.replaceChildren(balance);
   if(!state.can_top_up)return;
   const history=el('ul');
   for(const invoice of (state.recent_invoices||[])){
    if(!['unpaid','expired'].includes(invoice.status))continue;
    const li=el('li'),button=el('button','Открыть счёт · '+invoice.credits+' токенов'+(invoice.status==='expired'?' · срок истёк':''));
    button.type='button';button.onclick=()=>{if(active()&&seq===epoch)display(invoice);};li.append(button);history.append(li);
   }
   if(history.children.length)result.append(el('p','Недавние счета компании'),history);
   const form=el('form'),select=el('select'),field=el('label','Пакет токенов'),submit=el('button','Выставить счёт USDT TRON'),error=el('div');
   for(const pack of (state.packs||[])){
    const nominal=money(pack.base_atomic);if(!nominal)continue;
    const opt=el('option',pack.credits+' токенов · от '+nominal+' USDT');opt.value=pack.code;select.append(opt);
   }
   field.append(select);form.append(field,submit,error);result.append(form);
   form.onsubmit=async e=>{
    e.preventDefault();if(!active()||seq!==epoch)return;
    const pack=select.value;
    requestKey=requestKey?.pack===pack?requestKey:{pack,key:doc.defaultView.crypto.randomUUID()};
    submit.disabled=true;
    try{
     const response=await call(prefix+'/credits/invoice',{
      method:'POST',data:{pack,request_key:requestKey.key},signal});
     if(!active()||seq!==epoch)return;
     if(response.invoice?.status==='fulfilled'){result.replaceChildren(say('Этот счёт уже оплачен.'));return;}
     display(response.invoice);
    }catch{if(active()&&seq===epoch)error.replaceChildren(say('Счёт не подтверждён. Попробуй снова, не отправляя средства.'));}
    finally{if(active()&&seq===epoch)submit.disabled=false;}
   };
  }catch{if(active()&&seq===epoch){activated=false;result.replaceChildren(say('Не удалось проверить доступность.'));}}
 });
 return panel;
}

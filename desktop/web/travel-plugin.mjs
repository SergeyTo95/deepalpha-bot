import {connectionRow} from './connection-ui.mjs';

// The same account-bound mission client is used here and in flight results.
// There is no payment, booking or profile access in this search-only plugin.
export function letsfgAuthorizeTarget(value,origin){
  const u=new URL(value);
  if(u.origin!=='https://letsfg.co'||u.pathname!=='/connect'||u.username||u.password||u.hash||
    !['flights:search','flights:search hotels:search'].includes(u.searchParams.get('scope'))||u.searchParams.get('response_type')!=='code'||
    u.searchParams.get('code_challenge_method')!=='S256'||
    u.searchParams.get('redirect_uri')!==origin+'/web-api/v1/travel/letsfg/callback'||
    !u.searchParams.get('state')||!u.searchParams.get('code_challenge')||
    !/^lfg_client_[A-Za-z0-9_-]{6,300}$/.test(u.searchParams.get('client_id')||''))
    throw Error('Invalid LetsFG authorization link');
  return u.href;
}
export async function mountLetsFGPlugin(parent,{client,signal,toast=()=>{},navigate=url=>location.assign(url),origin=location.origin,language=document.documentElement.lang}){
  if(!client?.letsfg||signal.aborted)return null;
  const ru=String(language||'').startsWith('ru');
  const t=(r,e)=>ru?r:e;
  const desc=t('Авиабилеты и отели через личный аккаунт · бесплатный поиск','Flights and hotels via your account · free search');
  // Hide owner-pilot from other users until the public feature is enabled.
  let current;
  try{current=await client.letsfg('status',signal);}catch{return null;}
  if(signal.aborted||current.available!==true)return null;
  const item=connectionRow(parent,'LetsFG',desc);
  const icon=item.row.querySelector?.('.connection-icon');
  if(icon)icon.textContent='✈';
  const show=(value)=>{
    item.show(value,value?t('Подключён · только поиск поездок','Connected · travel search only'):desc);
    if(!ru){item.toggle.textContent=value?'Disconnect':'Connect';item.toggle.setAttribute('aria-label',item.toggle.textContent+' LetsFG');}
  };
  item.detail.hidden=false;
  item.detail.textContent=t('Поиск через LetsFG необязателен. Велия не запрашивает паспорт или карту и не оформляет бронирование.','LetsFG is optional. Velia does not request passport or card details or make reservations.');
  show(current.connected===true);
  if(current.connected===true&&current.hotel_connected===false)item.detail.textContent=t('Чтобы добавить отели, отключи LetsFG и подключи снова.','To add hotels, disconnect and reconnect LetsFG.');
  item.toggle.onclick=()=>item.run(async()=>{
    if(signal.aborted)return;
    // Read current status again to avoid disconnecting or reauthorizing stale state.
    const fresh=await client.letsfg('status',signal);
    if(signal.aborted)return;
    if(fresh.available!==true)throw Error(t('Подключение временно недоступно','Connection temporarily unavailable'));
    if(fresh.connected!==item.connected){show(fresh.connected===true);return;}
    if(item.connected){
      const result=await client.letsfg('disconnect',signal);
      if(!signal.aborted&&result.connected===false){show(false);toast(t('LetsFG отключён от Велии','LetsFG disconnected from Velia'));}
    }else{
      const result=await client.letsfg('authorize',signal);
      if(!signal.aborted)navigate(letsfgAuthorizeTarget(result.authorization_url,origin));
    }
  },{signal,toast}).finally(()=>{if(!signal.aborted&&!ru){item.toggle.textContent=item.connected?'Disconnect':'Connect';item.toggle.setAttribute('aria-label',item.toggle.textContent+' LetsFG');}});
  return item;
}

const draftPattern=/^[A-Za-z0-9_-]{24}$/u;
const prefix='#telegram-thoughts=';
export const TELEGRAM_THOUGHT_SETUP=prefix+'setup';
export function telegramThoughtDraft(hash){
  if(typeof hash!=='string'||!hash.startsWith(prefix))return '';
  const value=hash.slice(prefix.length);
  return draftPattern.test(value)?value:'';
}
export function pairingLink(value){
  try{
    const url=new URL(value);
    return url.origin==='https://t.me'&&!url.username&&!url.password&&!url.hash
      &&/^\/[A-Za-z][A-Za-z0-9_]{4,31}$/u.test(url.pathname)
      &&/^\?start=note_[A-Za-z0-9_-]{54}$/u.test(url.search)?url.href:'';
  }catch{return '';}
}
export function setupTelegramThoughts({owner,request}){
  const el=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n;};
  const button=text=>{const b=el('button',text);b.type='button';return b;};
  const dlg=el('dialog');dlg.className='voice-dialog page-explain';dlg.setAttribute('aria-labelledby','td-title');
  const title=el('h2','Голосовой блокнот в Telegram');title.id='td-title';
  const help=el('p','Блокнот пока доступен приглашённым. Вход через Telegram остаётся отдельным. Разрешая подключение, ты разрешаешь передавать свои голосовые из личного чата бота на распознавание в Groq и разбор в Велию. Записи не присылай, если в них есть чужие данные, пароли или коды.');
  const status=el('p');status.setAttribute('role','status');
  const link=el('a','Открыть бота в Telegram');link.rel='noopener noreferrer';link.target='_blank';link.hidden=true;
  const code=el('input');code.type='text';code.inputMode='numeric';code.autocomplete='off';code.maxLength=8;
  const lab=el('label','8 цифр из Telegram');lab.append(code);lab.hidden=true;
  const consent=el('input');consent.type='checkbox';
  const checked=el('label',' Разрешаю обработку моих записей для этого блокнота. ');checked.prepend(consent);checked.hidden=true;
  const confirm=button('Подключить'),disconnect=button('Отключить'),refreshLink=button('Получить новую ссылку'),back=button('К черновику');
  confirm.hidden=disconnect.hidden=true;
  dlg.append(title,help,status,link,refreshLink,lab,checked,confirm,disconnect,back);document.body.append(dlg);
  let state=null;
  const alive=s=>state===s&&s.account===owner()&&!s.op?.signal.aborted;
  function close(returnToDraft=false){
    if(!state)return;const s=state;state=null;s.op?.abort();code.value='';consent.checked=false;
    link.removeAttribute('href');link.hidden=lab.hidden=checked.hidden=confirm.hidden=disconnect.hidden=true;if(dlg.open)dlg.close();
    if(returnToDraft&&s.account===owner()&&!document.hidden)s.done?.();
  }
  function render(s){
    link.hidden=lab.hidden=checked.hidden=confirm.hidden=!s.link||s.connected;
    disconnect.hidden=!s.connected;refreshLink.hidden=s.connected;
    confirm.disabled=!!s.op||!consent.checked||!/^\d{8}$/u.test(code.value.trim());
    disconnect.disabled=refreshLink.disabled=!!s.op;code.disabled=consent.disabled=!!s.op;
  }
  async function run(action){
    const s=state;if(!s||!alive(s)||s.op)return;
    if(action==='confirm'&&(!consent.checked||!/^\d{8}$/u.test(code.value.trim())||!s.link))return;
    const op=new AbortController();s.op=op;render(s);status.textContent='Проверяю…';
    try{
      const data=await request({action,account:s.account,...(action==='confirm'?{code:code.value.trim()}:{})},op.signal);
      if(!alive(s))return;
      if(action==='start'){
        s.connected=data.connected===true;s.link=pairingLink(data.url);if(!s.link)throw Error('invalid_link');
        link.href=s.link;status.textContent=s.connected?'Подключено. Нажми «Разобрать голосовое» в личном чате с ботом.':
          'Открой бота, нажми Start и введи сюда полученный код. Ссылка действует 5 минут.';
      }else if(action==='confirm'){
        s.connected=true;code.value='';consent.checked=false;status.textContent='Подключено. Вернись в Telegram и нажми «Разобрать голосовое».';
      }else{
        s.connected=false;s.link='';code.value='';consent.checked=false;link.removeAttribute('href');
        status.textContent='Отключено. Черновик удалён из Велии. Сообщения в Telegram не удалены.';
      }
    }catch(error){
      if(alive(s))status.textContent=({telegram_thoughts_disabled:'Telegram-пилот пока не включён.',
        telegram_thoughts_invalid_code:'Код не подошёл или истёк. Запроси новую ссылку.'})[error.message]||'Не удалось завершить действие. Попробуй ещё раз.';
    }finally{if(state===s&&s.op===op){s.op=null;render(s);}}
  }
  refreshLink.onclick=()=>run('start');confirm.onclick=()=>run('confirm');disconnect.onclick=()=>run('disconnect');
  code.oninput=consent.onchange=()=>{if(state)render(state);};
  back.onclick=()=>close(true);
  dlg.addEventListener('cancel',e=>{e.preventDefault();close(true);});
  dlg.addEventListener('close',()=>{if(!dlg.open)close();});
  window.addEventListener('pagehide',()=>close());
  return {open(done){const account=owner();if(!account||state)return;state={account,done,op:null,link:'',connected:false};render(state);dlg.showModal();void run('start');},
    close:()=>close()};
}

/** Company-only plain-text chat. Run network refresh only in the open, visible chat. */
const MAX_BODY=2000, POLL_MS=20000;
export function mountCompanyTeamChat(root,{call,path,current,onDenied=()=>{},zone='UTC',onClose=()=>{}}){
 const doc=root.ownerDocument,win=doc.defaultView;
 const el=(tag,text,css)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(css)n.className=css;return n;};
 const button=(label,run)=>{const b=el('button',label);b.type='button';b.onclick=run;return b;};
 const back=button('← К команде',onClose), heading=el('h3','Чат команды');
 const header=el('header',undefined,'company-chat-header');heading.tabIndex=-1;header.append(back,heading);
 const info=el('p','Переписку и историю видят участники этой компании. Велия не читает этот чат для ответов.','field-hint');
 const banner=el('p',undefined,'field-hint');banner.setAttribute('role','status');banner.hidden=true;
 const history=el('div',undefined,'company-chat-history');
 history.setAttribute('role','region');history.setAttribute('aria-label','История чата команды');history.tabIndex=0;
 const rows=el('ol',undefined,'company-chat-messages');
 const empty=el('p','Сообщений пока нет.','field-hint');empty.hidden=true;
 const prior=button('Загрузить более ранние',()=>void load('prior'));prior.hidden=true;
 history.append(prior,empty,rows);
 const reload=button('Обновить',()=>void load('latest'));
 const editor=el('textarea');editor.rows=2;editor.maxLength=MAX_BODY;editor.required=true;
 editor.setAttribute('aria-label','Сообщение команде');editor.placeholder='Сообщение команде';
 const form=el('form',undefined,'company-chat-composer'),send=el('button','Отправить','feature-primary');
 send.type='submit';form.append(editor,send,reload);root.append(header,info,banner,history,form);
 const items=new Map(),rowsAt=new Map();
 let stop=false,visible=false,blocked=false,fetching=null,posting=null,timer=null,initialized=false;
 let retry=null,canLoadPrior=false,pollDelay=POLL_MS,pendingRefresh=false;
 const isCurrent=()=>!stop&&current()&&root.isConnected;
 const canFetch=()=>isCurrent()&&visible&&!doc.hidden&&!blocked;
 const notice=text=>{banner.textContent=text;banner.hidden=!text;};
 const clearTimer=()=>{if(timer!==null){win.clearTimeout(timer);timer=null;}};
 function schedule(){
  clearTimer();
  if(canFetch())timer=win.setTimeout(()=>{timer=null;void load('latest');},pollDelay);
 }
 function onVisibility(){
  if(canFetch())void load('latest');
  else {clearTimer();fetching?.abort();}
 }
 doc.addEventListener('visibilitychange',onVisibility);
 let date;try{date=new Intl.DateTimeFormat('ru',{dateStyle:'short',timeStyle:'short',timeZone:zone});}catch{date=new Intl.DateTimeFormat('ru',{dateStyle:'short',timeStyle:'short'});}
 function merge(messages,{prepend=false,follow=false}={}){
  const prevHeight=history.scrollHeight,prevTop=history.scrollTop;
  const nearEnd=prevHeight-history.clientHeight-prevTop<56;
  let changed=false;
  for(const m of Array.isArray(messages)?messages:[]){
   if(!m||!Number.isSafeInteger(m.seq)||m.seq<=0||items.has(m.seq)||typeof m.author!=='string'||
      typeof m.body!=='string'||m.body.length>MAX_BODY||!Number.isFinite(Date.parse(m.at)))continue;
   const li=el('li',undefined,'company-chat-message'+(m.mine?' is-mine':''));
   const byline=el('div',undefined,'company-chat-author'),time=el('time',date.format(new Date(m.at)));
   time.dateTime=m.at;byline.append(el('strong',m.mine?'Вы':m.author),time);
   li.append(byline,el('p',m.body));
   items.set(m.seq,m);rowsAt.set(m.seq,li);changed=true;
  }
  if(changed){
   const ordered=[...rowsAt].sort((a,b)=>a[0]-b[0]).map(item=>item[1]);
   rows.replaceChildren(...ordered);
   if(prepend)history.scrollTop=prevTop+history.scrollHeight-prevHeight;
   else if(follow||nearEnd)history.scrollTop=history.scrollHeight;
   else history.scrollTop=prevTop;
  }
  empty.hidden=!initialized||Boolean(items.size);
 }
 function deny(error){
  if(![401,403,404].includes(error?.status))return false;
  blocked=true;clearTimer();fetching?.abort();
  items.clear();rowsAt.clear();rows.replaceChildren();editor.value='';retry=null;
  prior.hidden=true;history.hidden=true;form.hidden=true;
  notice('Чат недоступен. Возможно, доступ к компании или аккаунт изменился.');
  onDenied(error);return true;
 }
 async function load(direction){
  if(!canFetch()||fetching)return;
  const ctl=new AbortController();fetching=ctl;clearTimer();
  const indices=[...items.keys()];
  const usePrior=direction==='prior'&&indices.length>0;
  const beyond=direction==='latest'&&initialized&&indices.length>0;
  const query=usePrior?'?before='+Math.min(...indices):beyond?'?after='+Math.max(...indices):'';
  const wasReady=initialized;
  if(!initialized)notice('Загружаю сообщения…');
  reload.disabled=true;prior.disabled=true;
  try{
   const packet=await call(path+query,{signal:AbortSignal.any([ctl.signal,AbortSignal.timeout(12000)])});
   if(!canFetch()||ctl.signal.aborted)return;
   if(!beyond)canLoadPrior=packet.more===true;
   initialized=true;merge(packet.messages,{prepend:usePrior,follow:!wasReady});prior.hidden=!canLoadPrior;
   if(!posting&&!retry)notice('');
   pollDelay=beyond&&packet.more===true?1500:POLL_MS;
  }catch(e){
   if(isCurrent()&&visible&&!ctl.signal.aborted&&!deny(e)){
    notice('Не удалось обновить чат. Попробуй ещё раз.');pollDelay=45000;
   }
  }finally{
   if(fetching===ctl)fetching=null;
   reload.disabled=false;prior.disabled=false;
   if(pendingRefresh&&canFetch()){pendingRefresh=false;void load('latest');}
   else schedule();
  }
 }
 form.onsubmit=async event=>{
  event.preventDefault();if(!canFetch()||posting)return;
  const body=editor.value.trim();if(!body||body.length>MAX_BODY)return;
  if(!retry||retry.body!==body)retry={body,client_id:win.crypto.randomUUID().replaceAll('-','')};
  const ctl=new AbortController();posting=ctl;send.disabled=true;editor.readOnly=true;
  notice('Отправляю…');
  let refresh=false;
  try{
   const packet=await call(path,{method:'POST',data:retry,signal:AbortSignal.any([ctl.signal,AbortSignal.timeout(12000)])});
   if(!isCurrent()||blocked)return;
   // A retained last-seen cursor allows a refresh to pull any messages sent
   // between the previously rendered history and our own post.
   if(initialized&&packet.message.seq===Math.max(0,...items.keys())+1)merge([packet.message],{follow:true});
   retry=null;editor.value='';notice('');refresh=true;
  }catch(e){
   if(isCurrent()&&!deny(e))notice(e.status===429?'Сообщения отправляются слишком часто. Подожди немного.':'Не удалось подтвердить отправку. Повтори с тем же текстом.');
  }finally{
   posting=null;send.disabled=false;editor.readOnly=false;
   if(refresh){if(fetching)pendingRefresh=true;else void load('latest');}
  }
 };
 return {
  heading,
  setVisible(value){
   if(visible===Boolean(value)||stop)return;
   visible=Boolean(value);
   onVisibility();
  },
  destroy(){
   stop=true;clearTimer();fetching?.abort();posting?.abort();
   doc.removeEventListener('visibilitychange',onVisibility);
   items.clear();rowsAt.clear();retry=null;rows.replaceChildren();editor.value='';
  },
 };
}

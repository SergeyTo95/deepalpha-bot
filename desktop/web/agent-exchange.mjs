// Local share review and explicit account-scoped continuation. Nothing auto-sends.
const TOKEN=/^[a-f0-9]{8}-[a-f0-9]{4}-[45][a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const IMAGE_TYPES=new Set(['image/jpeg','image/png','image/webp']);
export const CARD_FIELDS={goal:['Поручение',480],found:['Что уже нашли',720],next:['Что осталось',480],excluded:['Какие варианты отмели',480]};
const text=(value,max)=>typeof value==='string'?value.trim().slice(0,max):'';
function publicLink(value){
  try{
    const u=new URL(text(value,1600));if(!['https:','http:'].includes(u.protocol)||u.username||u.password)return '';
    u.hash='';u.search='';return u.href;
  }catch{return '';}
}
export function cleanShared(value){
  if(!value||typeof value!=='object')return null;
  const raw=text(value.text,4000);
  const trailing=raw.match(/(?:^|\s)(https?:\/\/[^\s<>"']+)$/i);
  const url=publicLink(value.url)||publicLink(trailing?.[1]||'');
  const excerpt=trailing&&(!publicLink(trailing[1])||publicLink(trailing[1])===url)?raw.slice(0,trailing.index).trim():raw;
  const image=value.image instanceof Blob&&IMAGE_TYPES.has(value.image.type)&&value.image.size>0&&value.image.size<=10*1024*1024?value.image:null;
  if(!url&&!excerpt&&!image)return null;
  return {title:text(value.title,200),excerpt,url,image};
}
export function shareDraft(shared,question=''){
  return [text(question,480)||'Помоги разобраться с этим материалом.',shared.url?'Ссылка: '+shared.url:'',
    shared.excerpt?'Фрагмент страницы (цитата): '+JSON.stringify(shared.excerpt):''].filter(Boolean).join('\n');
}
export function cardDraft(card){
  return 'Продолжим с того места.\n'+Object.entries(CARD_FIELDS).flatMap(([key,[label,limit]])=>{
    const value=text(card?.[key],limit);return value?[label+': '+value]:[];
  }).join('\n');
}
export function readShareHash(location,history){
  const hash=String(location.hash||'');
  if(!hash.startsWith('#velia-share='))return null;
  history.replaceState(history.state,'',location.pathname+location.search);
  const token=hash.slice('#velia-share='.length);
  return TOKEN.test(token)||token==='signin'?token:'unavailable';
}
export function workerShare(worker,message,timeoutMs=5000){
  return new Promise((resolve,reject)=>{
    if(!worker){reject(Error('no_share_worker'));return;}
    const channel=new MessageChannel();
    const done=(fn,value)=>{clearTimeout(timer);channel.port1.close();fn(value);};
    const timer=setTimeout(()=>done(reject,Error('share_worker_timeout')),timeoutMs);
    channel.port1.onmessage=({data})=>data?.ok?done(resolve,data.payload):done(reject,Error('share_unavailable'));
    try{worker.postMessage(message,[channel.port2]);}catch(err){done(reject,err);}
  });
}
const node=(tag,label='')=>{const el=document.createElement(tag);if(label)el.textContent=label;return el;};
const button=label=>{const el=node('button',label);el.type='button';return el;};

export function mountAgentExchange({owner,readWrite,stageChat,openVoice,openPage,toast}){
  const dialog=node('dialog');dialog.className='voice-dialog page-explain agent-exchange';
  const title=node('h2');title.id='agent-exchange-title';dialog.setAttribute('aria-labelledby',title.id);
  const hint=node('p'),status=node('p');status.setAttribute('role','status');
  const preview=node('p');preview.className='page-explain-output';
  const form=node('div'),actions=node('div');actions.className='voice-agent-page-actions';
  dialog.append(title,hint,preview,form,status,actions);document.body.append(dialog);
  let state=null;
  function close(){
    if(!state)return;
    const previous=state;state=null;previous.abort.abort();
    preview.textContent=title.textContent=hint.textContent=status.textContent='';
    form.replaceChildren();actions.replaceChildren();
    if(dialog.open)dialog.close();
  }
  dialog.addEventListener('cancel',event=>{event.preventDefault();close();});
  dialog.addEventListener('close',()=>{if(!dialog.open)close();});
  window.addEventListener('pagehide',close);

  function begin(label,description){
    close();const account=owner();if(!account)return null;
    const session={account,abort:new AbortController()};
    state=session;
    title.textContent=label;hint.textContent=description;
    dialog.showModal();
    return session;
  }
  function drawButtons(entries){
    actions.replaceChildren();
    for(const [label,handler] of [...entries,['Закрыть',close]]){
      const el=button(label);el.onclick=handler;actions.append(el);
    }
  }
  const active=session=>state===session&&session.account===owner()&&!session.abort.signal.aborted;
  const runCard=(session,action,card)=>readWrite({action,account:session.account,...(card?{card}:{})},session.abort.signal);

  function editor(session,card){
    preview.textContent='';status.textContent='';form.replaceChildren();
    const fields={};
    for(const [key,[label,max]] of Object.entries(CARD_FIELDS)){
      const field=node('textarea');field.rows=key==='goal'?2:3;field.maxLength=max;field.value=text(card?.[key],max);
      const row=node('label',label);row.append(field);form.append(row);fields[key]=field;
    }
    let saving=false;
    drawButtons([['Сохранить для другого устройства',async()=>{
      if(!active(session)||saving)return;
      const next=Object.fromEntries(Object.entries(fields).map(([key,field])=>[key,text(field.value,CARD_FIELDS[key][1])]));
      if(!next.goal){status.textContent='Впиши поручение.';fields.goal.focus();return;}
      saving=true;for(const field of Object.values(fields))field.disabled=true;
      status.textContent='Сохраняю карточку…';
      try{
        const result=await runCard(session,'save',next);
        if(!active(session))return;
        if(!result?.card)throw Error('not_saved');
        showCard(session,result.card);toast('Карточка сохранена в аккаунте.');
      }catch{if(active(session))status.textContent='Не удалось подтвердить сохранение. Проверь карточку перед повтором.';}
      finally{saving=false;for(const field of Object.values(fields))field.disabled=false;}
    }]]);
  }
  function showCard(session,card){
    form.replaceChildren();status.textContent='';
    if(!card){
      preview.textContent='Сохранённой карточки нет. После голосового поручения можно сохранить, на чём остановились.';
      drawButtons([['Новая карточка',()=>{if(active(session))editor(session,{})}]]);
      return;
    }
    preview.textContent=cardDraft(card).split('\n').slice(1).join('\n');
    drawButtons([
      ['Продолжить в чате',()=>{if(active(session)&&stageChat(cardDraft(card)))close();}],
      ['Изменить',()=>{if(active(session))editor(session,card);}],
      ['Убрать карточку',()=>{
        if(!active(session))return;
        status.textContent='Убрать карточку с других устройств? История чатов останется.';
        drawButtons([['Убрать',async()=>{
          if(!active(session))return;
          drawButtons([]);status.textContent='Убираю карточку…';
          try{await runCard(session,'clear');if(active(session))showCard(session,null);}
          catch{if(active(session)){showCard(session,card);status.textContent='Не удалось убрать карточку.';}}
        }],['Отмена',()=>showCard(session,card)]]);
      }]
    ]);
  }

  return {
    close,
    openResume(initial=null){
      const session=begin('Продолжить с того места','Одна личная карточка синхронизируется с твоим аккаунтом. Сохранение обновляет её. Ничего не запускается в фоне.');if(!session)return;
      if(initial){editor(session,initial);return;}
      drawButtons([]);status.textContent='Загружаю карточку…';
      void runCard(session,'read').then(value=>{if(active(session))showCard(session,value?.card);})
        .catch(()=>{if(active(session))status.textContent='Не удалось загрузить карточку.';});
    },
    openShare(shared){
      const session=begin('Поделиться → Velia','Пока ничего не отправлено. Выбери, что сделать с материалом.');if(!session)return;
      preview.textContent=[shared.title,shared.url,shared.excerpt,shared.image?'Получен снимок. Перед отправкой можно обрезать его.':''].filter(Boolean).join('\n');
      const question=node('input');question.maxLength=320;question.placeholder='Вопрос (необязательно)';question.setAttribute('aria-label','Вопрос к материалу');form.append(question);
      const page=(mode)=>{if(!active(session))return;const q=question.value;close();openPage({shared,question:q,mode});};
      const hasFragment=!!(shared.excerpt||shared.image);
      drawButtons([
        ['Спросить голосом',()=>{if(!active(session))return;const q=question.value;close();openVoice({shared,question:q});}],
        ...(hasFragment?[['Что это значит?',()=>page('explain')],['Сравнить страницы',()=>page('compare')],['Помочь с формой',()=>page('form')],['Перед оплатой',()=>page('checkout')],['Мои условия',()=>page('terms')],['Что изменилось?',()=>page('changes')],['Ответ для WhatsApp',()=>page('wa_reply')]]:[]),
        ...(!shared.image?[['В чат',()=>{if(active(session)&&stageChat(shareDraft(shared,question.value)))close();}]]:[]),
      ]);
    },
  };
}

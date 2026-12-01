const node=(tag,text,css)=>{
  const element=document.createElement(tag);
  if(text)element.textContent=text;
  if(css)element.className=css;
  return element;
};
const button=(label,handler)=>{
  const element=node('button',label);
  element.type='button';
  element.onclick=handler;
  return element;
};
const invitePattern=/^[a-f0-9]{32}\.[A-Za-z0-9_-]{43}$/u;
const inviteKey='velia-collaboration-invite';

export function pendingCollaborationInvite(window=globalThis.window){
  const hash=window.location.hash;
  const token=hash.startsWith('#join=')?hash.slice(6):'';
  try{
    if(invitePattern.test(token)){
      window.sessionStorage.setItem(inviteKey,token);
      window.history.replaceState(null,'',window.location.pathname+window.location.search);
      return token;
    }
    const pending=window.sessionStorage.getItem(inviteKey)||'';
    return invitePattern.test(pending)?pending:'';
  }catch{return invitePattern.test(token)?token:'';}
}
export function clearCollaborationInvite(window=globalThis.window){
  try{window.sessionStorage.removeItem(inviteKey);}catch{}
}

export function collaborationClient(currentAccount) {
  return async (path,{method='GET',data,signal}={})=>{
    const account=currentAccount();
    if(!account)throw Error('Войди в VELIA, чтобы открыть совместное пространство.');
    const response=await fetch('/web-api/v1/collaboration/'+path,{method,credentials:'same-origin',cache:'no-store',signal,
      headers:method==='GET'?{}:{'Content-Type':'application/json','X-Velia-Request':'1'},
      body:method==='GET'?undefined:JSON.stringify({...data,account})});
    const value=await response.json();
    signal?.throwIfAborted();
    if(account!==currentAccount()||value.ok&&value.account!==account)throw new DOMException('Account changed','AbortError');
    if(!response.ok||!value.ok){
      const error=Error(({collab_not_found:'Это пространство или чат недоступны в твоём аккаунте.',
        collab_invite_invalid:'Ссылка уже использована, отозвана или истекла.',
        collab_empty_chat:'В чате пока нет текста для публикации.',
        collab_limit:'Достигнут лимит памяти или числа записей в этом пространстве.',
        collab_conflict:'Это сообщение уже было сохранено в другой редакции.'})[value.error]||'Действие не выполнено. Попробуй ещё раз.');
      error.code=value.error;throw error;
    }
    return value;
  };
}

export async function mountAttachChat(parent,{chat,projects,projectRequest,collab,openProject,signal,toast}) {
  const section=node('section',null,'feature-card');
  section.append(node('h2','Добавить чат в проект'),node('p',chat.title));
  const picker=node('select');picker.setAttribute('aria-label','Существующий проект');
  for(const project of projects){
    const option=node('option',project.passport?.title||project.title||'Проект');option.value=project.id;picker.append(option);
  }
  async function attach(projectId){
    await collab('projects/'+projectId+'/chats',{method:'POST',data:{chat:chat.id,title:chat.title,remote:chat.remote},signal});
    toast('Чат добавлен в проект.');
    await openProject(projectId);
  }
  if(projects.length){
    const label=node('label','Существующий проект','feature-input');label.append(picker);
    section.append(label,button('Добавить в проект',async event=>{
      const control=event.currentTarget;
      control.disabled=true;
      try{await attach(picker.value);}catch(error){if(!signal.aborted)toast(error.message);}
      finally{control.disabled=false;}
    }));
  }
  const form=node('form',null,'feature-form'),label=node('label','Название нового проекта','feature-input'),title=node('input');
  title.required=true;title.maxLength=100;title.value=chat.title.slice(0,100);label.append(title);
  const submit=node('button','Создать проект и добавить чат','feature-primary');submit.type='submit';
  let id=crypto.randomUUID(),previous='';
  form.append(label,submit);
  form.onsubmit=async event=>{
    event.preventDefault();
    submit.disabled=true;
    try{
      const next=title.value.trim();
      if(!next)throw Error('Введи название проекта.');
      if(next!==previous){id=crypto.randomUUID();previous=next;}
      const {project}=await projectRequest('projects',{method:'POST',data:{passport:{title:next}},key:id,signal});
      await attach(project.id);
    }catch(error){if(!signal.aborted)toast(error.message);}
    finally{submit.disabled=false;}
  };
  section.append(form);parent.append(section);
}

export async function mountProjectChatLinks(parent,{id,collab,openChat,openRoom,localHistory,signal,toast}) {
  const panel=node('section',null,'feature-card');
  parent.append(panel);
  const endpoint='projects/'+id+'/chats';
  function action(label,callback){
    const control=button(label,async()=>{
      control.disabled=true;
      try{await callback();}catch(error){if(!signal.aborted)toast(error.message);}finally{control.disabled=false;}
    });return control;
  }
  async function room(){
    return (await collab('rooms',{method:'POST',data:{kind:'project',source:id},signal})).id;
  }
  async function draw(){
    const {links}=await collab(endpoint,{signal});
    panel.replaceChildren(node('h3','Чаты проекта'),action('Открыть совместный проект',async()=>openRoom(await room())));
    if(!links.length)panel.append(node('p','Открой обычный чат и выбери «Добавить в проект».'));
    for(const chat of links){
      const card=node('article',null,'feature-card');
      card.append(node('strong',chat.title));
      if(!chat.remote)card.append(node('small','Локальный чат'));
      const controls=node('div',null,'feature-actions');
      controls.append(action('Открыть чат',()=>openChat(chat)),action('Опубликовать текст для участников',async()=>{
        if(!confirm('Опубликовать недавние текстовые сообщения этого чата в совместном проекте?'))return;
        const roomId=await room(),snapshot=chat.remote?[]:localHistory(chat.id);
        await collab('rooms/'+roomId+'/publish',{method:'POST',data:{chat:chat.id,history:snapshot},signal});
        await openRoom(roomId);
      }),action('Убрать из списка',async()=>{
        await collab(endpoint,{method:'POST',data:{chat:chat.id,remove:true},signal});
        await draw();
      }));
      card.append(controls);panel.append(card);
    }
  }
  try{await draw();}catch(error){
    if(!signal.aborted)panel.append(node('p',error.message,'feature-notice'),action('Повторить',draw));
  }
}

export async function mountSharedRooms(parent,{collab,selected,invitation,openProject,openRoom,closeInvite,signal,toast}) {
  function action(label,callback){
    const control=button(label,async()=>{
      control.disabled=true;
      try{await callback();}catch(error){if(!signal.aborted&&error.name!=='AbortError')toast(error.message);}
      finally{control.disabled=false;}
    });return control;
  }
  if(invitation){
    const preview=node('section',null,'feature-card');
    preview.append(node('h2','Приглашение'));parent.append(preview);
    try{
      const {room}=await collab('join',{method:'POST',data:{token:invitation,preview:true},signal});
      preview.append(node('p',(room.kind==='project'?'Проект · ':'Чат · ')+room.title),
        action('Принять приглашение',async()=>{
          const result=await collab('join',{method:'POST',data:{token:invitation},signal});
          closeInvite();await openRoom(result.room.id);
        }));
    }catch(error){if(!signal.aborted)preview.append(node('p',error.message,'feature-notice'));}
    preview.append(button('Закрыть приглашение',async()=>{closeInvite();await openRoom(null);}));
    return;
  }
  if(!selected){
    const {rooms}=await collab('rooms',{signal});
    for(const room of rooms){
      const card=node('article',null,'feature-card');
      card.append(node('h2',room.title),node('p',room.kind==='project'?'Проект':'Чат'),button('Открыть',()=>openRoom(room.id)));
      parent.append(card);
    }
    if(!rooms.length)parent.append(node('p','Здесь появятся чаты и проекты, к которым ты пригласил участника или получил доступ.'));
    return;
  }
  const path='rooms/'+selected;
  const header=node('section',null,'feature-card'),transcripts=node('div'),discussion=node('section',null,'feature-card');
  const feed=node('div',null,'shared-messages'),problem=node('p',null,'feature-notice');
  problem.hidden=true;
  const form=node('form',null,'feature-form'),label=node('label','Сообщение участникам','feature-input'),input=node('textarea');
  input.required=true;input.rows=2;input.maxLength=3000;label.append(input);
  const send=node('button','Отправить','feature-primary');send.type='submit';
  form.append(label,send);
  discussion.append(node('h2','Обсуждение'),feed,form);
  parent.append(button('Все совместные пространства',()=>openRoom(null)),problem,header,transcripts,discussion);
  let room,version=0,latest=null,sending=false,access=true,reading=false,timer;
  function printTranscript(title,history){
    const group=node('details',null,'feature-card');
    group.open=room.kind==='chat';
    group.append(node('summary',title));
    for(const message of history){
      const row=node('div',null,'shared-message');
      row.append(node('strong',message.role==='assistant'?'Велия':'Автор чата'),node('p',message.content,'secretary-text'));
      group.append(row);
    }
    transcripts.append(group);
  }
  function update(next) {
    if(signal.aborted)return;
    const old=room;
    room=next;
    if(!old||JSON.stringify([old.title,old.about,old.invite,old.people])!==JSON.stringify([next.title,next.about,next.invite,next.people])){
      header.replaceChildren(node('h2',room.title));
      if(room.about)header.append(node('p',room.about,'secretary-text'));
      if(room.owner){
        if(room.kind==='project')header.append(button('Открыть мой проект',()=>openProject(room.source)));
        header.append(action(room.invite?'Выпустить новую ссылку':'Создать приглашение',()=>mutate('invite')));
        if(room.invite){
          const url=new URL(room.invite.url);
          if(url.origin===location.origin&&url.pathname==='/'&&invitePattern.test(url.hash.slice(6))){
            const copy=node('input');copy.readOnly=true;copy.value=url.href;copy.setAttribute('aria-label','Ссылка-приглашение');
            header.append(copy,action('Скопировать ссылку',async()=>{await navigator.clipboard.writeText(url.href);toast('Ссылка скопирована.');}),
              action('Отозвать ссылку',()=>mutate('cancel-invite')),node('small','Ссылка для одного аккаунта, действует до '+new Date(room.invite.expires*1000).toLocaleDateString('ru')));
          }
        }
        if(room.people?.length){
          const people=node('div');
          people.append(node('h3','Участники'));
          for(const member of room.people){
            const line=node('div',null,'feature-actions');
            const remove=action('Закрыть доступ',async()=>{
              if(confirm('Закрыть доступ для участника «'+member.name+'»?'))await mutate('remove',{member:member.id});
            });
            remove.setAttribute('aria-label','Закрыть доступ для '+member.name);
            line.append(node('span',member.name),remove);people.append(line);
          }
          header.append(people);
        }
      }
    }
    if(!old||JSON.stringify(old.chats)!==JSON.stringify(next.chats)||JSON.stringify(old.history)!==JSON.stringify(next.history)){
      transcripts.replaceChildren();
      if(room.history.length)printTranscript('Опубликованная история чата',room.history);
      for(const chat of room.chats){
        printTranscript(chat.title,chat.history);
        if(room.owner)transcripts.append(action('Снять публикацию «'+chat.title+'»',async()=>{
          if(confirm('Скрыть опубликованную историю для участников?'))await mutate('unpublish',{chat:chat.id});
        }));
      }
    }
    if(!old||JSON.stringify(old.discussion)!==JSON.stringify(next.discussion)){
      feed.replaceChildren();
      if(!next.discussion.length)feed.append(node('p','Здесь появятся сообщения участников.'));
      for(const message of room.discussion){
        const row=node('article',null,'shared-message');
        row.append(node('strong',message.name+(message.owner?' · владелец':'')),node('p',message.text,'secretary-text'));
        feed.append(row);
      }
    }
  }
  async function mutate(name,data={}){
    const step=++version;
    const result=await collab(path+'/'+name,{method:'POST',data,signal});
    if(step===version&&access)update(result.room);
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    if(sending||!access)return;
    const text=input.value.trim();
    if(!text)return;
    if(latest?.text!==text)latest={text,request_id:crypto.randomUUID()};
    sending=true;send.disabled=true;
    try{await mutate('say',latest);if(input.value.trim()===text)input.value='';latest=null;}
    catch(error){if(!signal.aborted)toast(error.message);}
    finally{sending=false;send.disabled=false;}
  };
  async function refresh(){
    if(document.hidden||!access||sending||reading)return;
    reading=true;
    const step=version;
    try{
      const revision=room?.revision?'?revision='+encodeURIComponent(room.revision):'';
      const result=await collab(path+revision,{signal});
      if(step===version&&access&&!result.room.unchanged)update(result.room);
    }catch(error){
      if(signal.aborted)return;
      if(['collab_not_found','unauthorized'].includes(error.code)){
        access=false;clearInterval(timer);
        header.replaceChildren();transcripts.replaceChildren();discussion.replaceChildren();
      }
      problem.textContent=error.message;problem.hidden=false;
      return;
    }finally{reading=false;}
    problem.hidden=true;
  }
  await refresh();
  if(!signal.aborted&&access){
    timer=setInterval(()=>void refresh(),10000);
    signal.addEventListener('abort',()=>clearInterval(timer),{once:true});
  }
}

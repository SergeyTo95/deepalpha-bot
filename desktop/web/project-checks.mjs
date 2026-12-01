const node=(tag,text,css)=>{
  const el=document.createElement(tag);
  if(text)el.textContent=text;
  if(css)el.className=css;
  return el;
};
const button=(label,fn)=>{
  const el=node('button',label);el.type='button';el.onclick=fn;return el;
};
const statuses={open:'Ждёт сотрудника',checking:'Проверка началась',passed:'Вход работает',issue:'Есть проблема',revoked:'Ссылка отозвана',expired:'Срок ссылки истёк'};
const stages={waiting:'Ожидание запуска',provider:'Запущен вход через Google',returned:'Google вернул пользователя в Велию',
  signed_in:'Велия открыла сессию',cancelled:'Вход прерван на стороне Google',failed:'Вход не завершился после возврата из Google',
  unavailable:'Вход через Google недоступен'};
export function wantsProjectCheck(value){
  const text=value.trim().replace(/^велия[,\s]+/iu,'');
  return /^(?:подготовь|поручи|создай|передай|выдай)\s/iu.test(text)&&/проверк|проверить/iu.test(text)
    &&/google|гугл/iu.test(text)&&/сотрудник|ссылк|поручен/iu.test(text);
}

export async function mountProjectChecks(parent,{projectId,selected,expanded=false,signal,account,toast}) {
  const path='/web-api/v1/projects/'+encodeURIComponent(projectId)+'/checks';
  const root=node('details',null,'feature-card project-checks');
  root.open=Boolean(selected||expanded);
  root.append(node('summary','Поручить проверку сотруднику'));
  const panel=node('div');
  root.append(panel);parent.append(root);
  let loaded=false,loading=false;
  async function call(extra='',data){
    const response=await fetch(path+extra,{method:data?'POST':'GET',cache:'no-store',credentials:'same-origin',signal,
      headers:data?{'Content-Type':'application/json','X-Velia-Request':'1'}:undefined,body:data?JSON.stringify({...data,account}):undefined});
    const value=await response.json();
    signal.throwIfAborted();
    if(!response.ok||!value.ok||value.account!==account)throw Error(value.error==='check_limit'?
      'Достигнут лимит проверок в аккаунте.':'Не удалось сохранить или открыть поручение.');
    return value;
  }
  function action(label,fn){
    const control=button(label,async()=>{
      control.disabled=true;
      try{await fn();}catch(error){if(!signal.aborted)toast(error.message);}finally{control.disabled=false;}
    });
    return control;
  }
  function draw(rows){
    panel.replaceChildren();
    const form=node('form',null,'feature-form');
    const label=node('label','Уточнение для сотрудника по желанию','feature-input');
    const instructions=node('textarea');instructions.rows=2;instructions.maxLength=600;
    instructions.placeholder='Например, проверь с телефона.';
    label.append(instructions);form.append(label);
    const create=node('button','Создать ссылку на проверку','feature-primary');create.type='submit';form.append(create);
    let requestId=crypto.randomUUID(),submitted='';
    form.onsubmit=async event=>{
      event.preventDefault();create.disabled=true;
      try{
        const note=instructions.value.trim();
        if(submitted!==note){requestId=crypto.randomUUID();submitted=note;}
        const {check}=await call('',{instructions:note,request_id:requestId});
        draw([check,...rows]);toast('Ссылка готова. Её можно скопировать и передать сотруднику.');
      }catch(error){if(!signal.aborted)toast(error.message);}finally{create.disabled=false;}
    };
    const list=node('div',null,'check-results');
    panel.append(form,list,action('Обновить результаты',()=>refresh()));
    for(const check of rows){
      const card=node('article',null,'feature-card');
      card.id='project-check-'+check.id;
      card.append(node('h4',check.title),node('strong',statuses[check.status]||check.status));
      if(check.instructions)card.append(node('p',check.instructions,'secretary-text'));
      if(check.report){
        const report=check.report;
        card.append(node('p',stages[report.stage]),node('p',report.session_verified?'Сессия проверена в браузере сотрудника.':
          'Подтверждённая сессия в браузере сотрудника отсутствует.'),
          node('small',new Date(report.at*1000).toLocaleString('ru')));
        if(report.note)card.append(node('p',report.note,'secretary-text'));
        if(report.screenshot){
          const link=node('a','Открыть скриншот');link.href=path+'/'+check.id+'/screenshot';link.target='_blank';link.rel='noopener noreferrer';
          card.append(link);
        }
      }else if(check.url){
        const link=new URL(check.url);
        if(link.origin===location.origin&&link.pathname==='/check'){
          const input=node('input');input.readOnly=true;input.value=link.href;input.setAttribute('aria-label','Ссылка для сотрудника');
          card.append(input,action('Скопировать ссылку',async()=>{await navigator.clipboard.writeText(link.href);toast('Ссылка скопирована.');}));
          if(navigator.share)card.append(action('Поделиться',async()=>{
            try{await navigator.share({title:check.title,url:link.href});}catch(error){if(error.name!=='AbortError')throw error;}
          }));
          card.append(action('Отозвать ссылку',async()=>{if(confirm('Отозвать ссылку на эту проверку?')){await call('/'+check.id+'/revoke',{});await refresh();}}),
            node('small','Ссылка действует до '+new Date(check.expires_at*1000).toLocaleDateString('ru')));
        }
      }
      list.append(card);
    }
  }
  async function refresh(){
    const {checks}=await call();
    draw(checks);loaded=true;
  }
  async function open(){
    if(!root.open||loaded||loading)return;
    loading=true;
    try {
      await refresh();
      const selectedCard=selected&&document.getElementById('project-check-'+selected);
      if(selectedCard){selectedCard.tabIndex=-1;selectedCard.focus({preventScroll:true});selectedCard.scrollIntoView({block:'center'});}
    }catch(error){
      if(!signal.aborted)panel.replaceChildren(node('p',error.message,'feature-notice'),action('Повторить',open));
    }finally{loading=false;}
  }
  root.ontoggle=()=>void open();
  await open();
}

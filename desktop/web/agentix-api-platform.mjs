// Agentix API Platform: existing project/key registry, no local credential persistence.
const keyPattern=/^da_test_[A-Za-z0-9_-]{43}$/;
export const API_READ_ENDPOINTS=Object.freeze(['account','usage','capabilities']);
export function apiExample(origin,endpoint='account'){
  if(!API_READ_ENDPOINTS.includes(endpoint))throw Error('invalid_endpoint');
  const base=new URL(origin);
  if(base.protocol!=='https:'&&base.hostname!=='localhost')throw Error('invalid_origin');
  return 'curl '+base.origin+'/api/v1/'+endpoint+' \\\n  -H "Authorization: Bearer $AGENTIX_API_KEY"';
}
export function mountAgentixApiPlatform(root,{isAuthenticated=()=>false,currentAccount=()=>null,openAuth,signal}={}){
  const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined&&text!==null)x.textContent=String(text);if(cls)x.className=cls;return x;};
  const account=currentAccount(),alive=()=>!signal?.aborted&&root.isConnected&&currentAccount()===account;
  const panel=el('section',null,'agentix-api-platform');
  const status=el('p','Тестовая среда. Вызовы моделей и коммерческие ключи пока закрыты.','field-hint');status.setAttribute('role','status');
  const workspace=el('div',null,'agentix-api-workspace'),secretBox=el('div',null,'agentix-api-secret');
  const btn=(label,action)=>{const b=el('button',label);b.type='button';b.addEventListener('click',action);return b;};
  panel.append(status,workspace,secretBox);root.append(panel);
  let busy=false,secret='',keyInput=null,output=null;
  const clearSecret=()=>{secret='';secretBox.replaceChildren();};
  const clearInputs=()=>{clearSecret();if(keyInput)keyInput.value='';if(output)output.textContent='';};
  signal?.addEventListener('abort',clearInputs,{once:true});
  root.addEventListener('toggle',()=>{if(!root.open)clearInputs();});
  const call=async(action,data)=>{
    if(!alive()||!isAuthenticated())throw Error('unauthorized');
    const r=await fetch('/web-api/v1/agentix/api-platform/'+action,{
      method:data===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',signal,
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},
      ...(data===undefined?{}:{body:JSON.stringify(data)})
    });
    const result=await r.json();if(!r.ok||result.ok!==true)throw Error('unavailable');return result;
  };
  const run=async(fn)=>{
    if(busy||!alive())return;busy=true;
    try{await fn();}catch{if(alive())status.textContent='Операция недоступна. Проверьте подключение и обновите данные перед повторной попыткой.';}
    finally{busy=false;}
  };
  const reveal=key=>{
    clearSecret();if(!alive()||!root.open||!keyPattern.test(key?.raw_key||''))return;
    secret=key.raw_key;
    const value=el('input');value.type='password';value.readOnly=true;value.value=secret;value.autocomplete='off';value.setAttribute('aria-label','Новый тестовый ключ');
    secretBox.append(el('strong','Новый ключ — сохраните сейчас'),el('p','Полный ключ показывается один раз. Не отправляйте его в чат.'),value,
      btn('Показать / скрыть',()=>{value.type=value.type==='password'?'text':'password';}),
      btn('Копировать',async()=>{try{if(!alive()||!secret)return;await navigator.clipboard.writeText(secret);if(alive())status.textContent='Ключ скопирован.';}catch{if(alive())status.textContent='Скопируйте ключ вручную.';}}),
      btn('Закрыть ключ',clearSecret));
  };
  const input=(placeholder)=>{const x=el('input');x.placeholder=placeholder;x.maxLength=80;x.setAttribute('aria-label',placeholder);return x;};
  const load=async()=>{
    const data=await call('overview');if(!alive())return;
    workspace.replaceChildren();
    status.textContent='Тестовая среда · только чтение аккаунта и использования.';
    const projectName=input('Название проекта');
    workspace.append(el('h3','Проекты и API-ключи'),projectName,btn('Создать проект',()=>run(async()=>{
      const name=projectName.value.trim();if(!name)return;await call('project',{name});await load();
    })));
    if(!data.projects?.length)workspace.append(el('p','Создайте первый проект для тестового ключа.'));
    for(const p of data.projects||[]){
      const card=el('article',null,'agentix-card agentix-api-project');
      card.append(el('h4',p.name),el('p','Запросов сегодня: '+String(p.usage_today??'—')+' / '+String(p.daily_request_limit??'—')),
        el('p','За месяц: '+String(p.usage_month??'—')+' / '+String(p.monthly_request_limit??'—')+' · '+String(p.rate_limit_per_minute??'—')+' в минуту'),
        el('p','Баланс API-проекта: '+String(p.credit_balance??'—')+' кредитов (отдельно от баланса чата).'));
      const name=input('Название ключа');
      card.append(name,btn('Создать тестовый ключ',()=>run(async()=>{
        clearSecret();const response=await call('key',{project_id:p.id,name:name.value.trim()||'default'});reveal(response.key);await load();
      })));
      for(const k of p.keys||[]){
        const row=el('div',null,'agentix-api-key');
        row.append(el('strong',k.name),el('code',String(k.key_prefix||'')+'…'),el('small',String(k.environment)+' · '+String(k.status)));
        if(k.environment==='test'&&k.status==='active'&&Array.isArray(k.scopes)&&k.scopes.every(s=>['account:read','usage:read'].includes(s))){
          row.append(btn('Отозвать',()=>run(async()=>{
            if(!confirm('Отозвать ключ? Приложения с этим ключом потеряют доступ.'))return;
            clearSecret();await call('revoke',{key_id:k.id});await load();
          })),btn('Заменить',()=>run(async()=>{
            if(!confirm('Заменить ключ? Старый ключ перестанет работать.'))return;
            clearSecret();const response=await call('rotate',{key_id:k.id});reveal(response.key);await load();
          })));
        }
        card.append(row);
      }
      workspace.append(card);
    }
  };
  const docs=el('section',null,'agentix-api-docs');
  docs.append(el('h3','Документация'),el('p','Три тестовых GET-метода: аккаунт, статистика использования и возможности. Модели Flash, Quantum и PRO, Vision, Voice, Search и Research — следующий этап.'));
  const pre=el('pre',apiExample(location.origin),'artifact-preview');docs.append(pre);
  docs.append(btn('Копировать пример',async()=>{try{await navigator.clipboard.writeText(pre.textContent);}catch{if(alive())status.textContent='Скопируйте пример вручную.';}}));
  const modelDocs=el('section',null,'agentix-api-docs');
  modelDocs.append(el('h3','Velyon Core · модели'),el('p','Flash, Quantum, PRO — закрытая проверка. Вызовы моделей пока не доступны пользователям.'),
    el('code','GET /v1/models'),el('code','POST /v1/chat/completions'),
    el('p','Текстовые запросы, до 1024 токенов ответа. Тарификация входящих и исходящих токенов. Streaming (SSE) подготовлен для закрытого тестирования; требуется отдельная активация. Инструменты пока недоступны.'));
  panel.append(modelDocs);
  const visionDocs=el('section',null,'agentix-api-docs');
  visionDocs.append(el('h3','Velyon Core · Vision'),
    el('p','Анализ изображений на существующем CPU-модуле. Закрытый пилот, требуется отдельное разрешение.'),
    el('code','POST /v1/vision/analyze'),
    el('p','visual — описание; detail — детальный анализ; ocr — распознавание текста. JPEG, PNG, WebP до 3 МБ. Только inline base64; без внешних ссылок. Генерация изображений не поддерживается.'));
  panel.append(visionDocs);
  const voiceDocs=el('section',null,'agentix-api-docs');
  voiceDocs.append(el('h3','Velyon Core · Voice'),el('p','Распознавание речи и синтез VELIA Velvet. Закрытый пилот, требуется отдельный доступ.'),
    el('code','POST /v1/voice/transcribe'),el('p','WAV PCM 16-bit mono, до 15 секунд и 1 МБ. Распознавание использует существующий внешний ASR-сервис.'),
    el('code','POST /v1/voice/speech'),el('p','Только velia-velvet, до 240 символов. Ответ — WAV в base64. Без клонирования голосов.'));
  panel.append(voiceDocs);
  const searchDocs=el('section',null,'agentix-api-docs');
  searchDocs.append(el('h3','Velyon Core · Search'),el('p','Интернет-поиск через существующий поисковый сервис. Закрытый пилот, отдельное разрешение.'),
    el('code','POST /v1/search'),el('p','Запрос до 400 символов, от 1 до 3 источников. Ответ: заголовки, ссылки, фрагменты и время получения. Данные из интернета могут быть неточными. Не передавайте конфиденциальные сведения.'));
  panel.append(searchDocs);
  const playground=el('section',null,'agentix-api-docs');playground.append(el('h3','Playground'));
  keyInput=input('Тестовый API-ключ');keyInput.type='password';keyInput.autocomplete='off';keyInput.spellcheck=false;
  const select=el('select');select.setAttribute('aria-label','API-метод');
  for(const endpoint of API_READ_ENDPOINTS){const opt=el('option','GET /api/v1/'+endpoint);opt.value=endpoint;select.append(opt);}
  output=el('pre','','artifact-preview');output.setAttribute('role','status');
  playground.append(keyInput,select,btn('Проверить запрос',()=>run(async()=>{
    const key=keyInput.value.trim();if(!keyPattern.test(key)){output.textContent='Введите действительный тестовый ключ.';return;}
    if(!API_READ_ENDPOINTS.includes(select.value))return;
    output.textContent='Проверяем…';keyInput.value='';
    try{
      const r=await fetch('/api/v1/'+select.value,{method:'GET',credentials:'omit',cache:'no-store',signal,headers:{Authorization:'Bearer '+key}});
      const data=await r.json();if(alive()&&root.open)output.textContent='HTTP '+r.status+'\n'+JSON.stringify(data,null,2).slice(0,12000);
    }catch{if(alive()&&root.open)output.textContent='API недоступен.';}
  })),output);
  panel.append(docs,playground);
  if(!isAuthenticated()){workspace.append(btn('Войти для управления ключами',()=>openAuth?.()));playground.hidden=true;}
  else{workspace.append(btn('Открыть тестовый кабинет',()=>run(load)));root.addEventListener('toggle',()=>{if(root.open&&!busy&&workspace.childElementCount===1)void run(load);});}
}

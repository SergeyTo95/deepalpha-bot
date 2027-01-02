/* Explicit local-only project storage. No provider requests or cloud persistence. */
(function (G) {
  'use strict';
  const DB_NAME='velia-media-projects-v1', MAX_PROJECTS=8, MAX_ASSETS=36;
  const MAX_BYTES=100*1024*1024, MAX_ASSET_BYTES=48*1024*1024, MAX_META_BYTES=32*1024;
  const MIME={image:['image/png','image/jpeg','image/webp'],video:['video/mp4','video/webm'],music:['audio/mpeg','audio/mp3','audio/wav','audio/webm','audio/ogg','audio/mp4']};
  const LABEL={image:'Картинка',video:'Видео',music:'Музыка'};
  const EXT={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','video/mp4':'mp4','video/webm':'webm','audio/mpeg':'mp3','audio/mp3':'mp3','audio/wav':'wav','audio/webm':'webm','audio/ogg':'ogg','audio/mp4':'m4a'};
  function cleanName(v, fallback='Без названия') {
    return typeof v==='string' ? (v.replace(/[\u0000-\u001f\u007f]/g,' ').trim().slice(0,100)||fallback) : fallback;
  }
  function namespace(v) {
    if (typeof v!=='string'||!(/^[a-f0-9]{64}$/i).test(v)) throw Error('Некорректный профиль проекта.');
    return 'owner:'+v;
  }
  function emptyState(){return {projects:[],activeId:null,assets:[]};}
  function normalize(s){return s && Array.isArray(s.projects) && Array.isArray(s.assets) ? s : emptyState();}
  function active(s){return s.projects.find(p=>p.id===s.activeId)||null;}
  function projectAssets(s){return active(s)?s.assets.filter(a=>a.projectId===s.activeId).sort((a,b)=>b.created-a.created):[];}
  function bytes(s){return s.assets.reduce((sum,a)=>sum+(a.blob?.size||0),0);}
  function makeId() {return G.crypto?.randomUUID?.() || 'local-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);}
  function cleanMeta(v,maxBytes=MAX_META_BYTES){
    if (v===undefined||v===null) return {};
    // JSON-only snapshot, never store session credentials or full source blobs.
    function safe(x,depth=0) {
      if(depth>8) throw Error('Настройки слишком сложные.');
      if(x===null||typeof x==='boolean') return x;
      if(typeof x==='string') {
        // Never persist an inline source or media payload as metadata, including in arrays.
        if(/^data:(?:image|audio|video)\//i.test(x.trim())) return null;
        return x;
      }
      if(typeof x==='number'&&Number.isFinite(x)) return x;
      if(Array.isArray(x)){if(x.length>100) throw Error('Слишком много настроек.');return x.map(y=>safe(y,depth+1));}
      if(typeof x==='object'&&Object.prototype.toString.call(x)==='[object Object]'){
        const o=Object.create(null);
        for(const [k,y] of Object.entries(x)){
          if(k==='__proto__'||k==='constructor'||k==='prototype'||/^(?:api.?key|token|authorization|password|secret|source.?images?|reference.?images?|mask.?image|style.?image|input.?audio|blob|url)$/i.test(k)) continue;
          if(y!==undefined) o[k]=safe(y,depth+1);
        }
        return o;
      }
      throw Error('Некорректные настройки проекта.');
    }
    const value=safe(v), json=JSON.stringify(value);
    if(!value||typeof value!=='object'||Array.isArray(value)||new TextEncoder().encode(json).length>maxBytes)throw Error('Слишком большие настройки проекта.');
    return JSON.parse(json);
  }
  const cleanPlan=v=>cleanMeta(v,Array.isArray(v?.shots)&&v.shots.length>5&&v.shots.length<=35?96*1024:MAX_META_BYTES);
  function apply(state, command, now=Date.now(), allocate=makeId){
    const s={...normalize(state),projects:[...normalize(state).projects],assets:[...normalize(state).assets]};
    let result=null;
    switch(command.type){
      case 'create':{
        if(s.projects.length>=MAX_PROJECTS)throw Error('Не более '+MAX_PROJECTS+' проектов. Удалите ненужный проект.');
        const p={id:allocate(),name:cleanName(command.name,'Новый проект'),created:now};
        s.projects.push(p);s.activeId=p.id;result=p;break;
      }
      case 'select':
        if(!s.projects.some(p=>p.id===command.id))throw Error('Проект не найден.');
        s.activeId=command.id;break;
      case 'rename':
        if(!s.projects.some(p=>p.id===command.id))throw Error('Проект не найден.');
        s.projects=s.projects.map(p=>p.id===command.id?{...p,name:cleanName(command.name,p.name)}:p);break;
      case 'removeProject':
        if(!s.projects.some(p=>p.id===command.id))throw Error('Проект не найден.');
        s.projects=s.projects.filter(p=>p.id!==command.id);
        s.assets=s.assets.filter(a=>a.projectId!==command.id);
        if(s.activeId===command.id)s.activeId=s.projects[0]?.id||null;
        break;
      case 'removeAsset':
        if(!s.assets.some(a=>a.id===command.id&&a.projectId===s.activeId))throw Error('Файл не найден в выбранном проекте.');
        s.assets=s.assets.filter(a=>a.id!==command.id);break;
      case 'savePlan':{
        if(!command.plan||typeof command.plan!=='object'||Array.isArray(command.plan))throw Error('Некорректная раскадровка.');
        const plan=cleanPlan(command.plan);
        if(!active(s)){
          const init=apply(s,{type:'create',name:'Мой проект'},now,allocate);
          s.projects=init.state.projects;s.activeId=init.state.activeId;
        }
        s.projects=s.projects.map(p=>p.id===s.activeId?{...p,plan}:p);
        result=plan;break;
      }
      case 'save':{
        const a=command.asset||{};
        if(!Object.hasOwn(MIME,a.kind)||!(a.blob instanceof Blob)||!MIME[a.kind].includes(a.blob.type.toLowerCase().split(';')[0])||!a.blob.size||a.blob.size>MAX_ASSET_BYTES)
          throw Error('Этот формат или размер файла не поддерживается для локального сохранения.');
        if(s.assets.length>=MAX_ASSETS||bytes(s)+a.blob.size>MAX_BYTES)throw Error('Лимит локального архива: 36 файлов и 100 МБ. Удалите ненужные варианты.');
        const meta=cleanMeta(a.meta);
        if(!active(s)){
          const init=apply(s,{type:'create',name:'Мой проект'},now,allocate);
          s.projects=init.state.projects;s.activeId=init.state.activeId;
        }
        const entry={id:allocate(),projectId:s.activeId,kind:a.kind,name:cleanName(a.name,LABEL[a.kind]+' '+(s.assets.length+1)),
          blob:a.blob,meta,created:now};
        s.assets.push(entry);result=entry;break;
      }
      default:throw Error('Неизвестное действие проекта.');
    }
    return {state:s,result};
  }
  function openDb(factory) {
    return new Promise((resolve,reject)=>{
      if(!factory){reject(Error('Браузер не поддерживает IndexedDB.'));return;}
      let req;try{req=factory.open(DB_NAME,1);}catch(e){reject(e);return;}
      req.onupgradeneeded=()=>{if(!req.result.objectStoreNames.contains('states'))req.result.createObjectStore('states');};
      req.onsuccess=()=>resolve(req.result);
      req.onerror=()=>reject(req.error||Error('Не удалось открыть локальное хранилище.'));
      req.onblocked=()=>reject(Error('Закройте другие вкладки студии и повторите.'));
    });
  }
  function storage(db, scope) {
    function use(command) {
      return new Promise((resolve,reject)=>{
        let tx, result, failure;
        try{tx=db.transaction('states',command?'readwrite':'readonly');}
        catch(e){reject(e);return;}
        const store=tx.objectStore('states'), req=store.get(scope);
        req.onsuccess=()=>{
          try{
            const state=normalize(req.result);
            if(command){result=apply(state,command);store.put(result.state,scope);}
            else result={state,result:null};
          }catch(e){failure=e;tx.abort();}
        };
        req.onerror=()=>{failure=req.error;};
        tx.oncomplete=()=>resolve(result);
        tx.onabort=()=>reject(failure||tx.error||Error('Локальное сохранение отменено.'));
        tx.onerror=()=>reject(failure||tx.error||Error('Не удалось сохранить файл.'));
      });
    }
    return {read:async()=> (await use()).state, change:use, close:()=>db.close()};
  }
  async function mount(container,{onRestore,onRestorePlan,onChange,namespace:providedNamespace}={}) {
    if(!container)throw Error('Требуется контейнер проектов.');
    const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
    const button=(text,click)=>{const b=el('button',text,'chip');b.type='button';b.addEventListener('click',click);return b;};
    const heading=el('h2','Мои медиапроекты'), detail=el('p','Файлы и настройки остаются в этом браузере. Сохраняйте только нужные варианты; при очистке данных браузера архив удалится.','notice');
    const status=el('p','','status');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const body=el('div',undefined,'media-projects-body');container.replaceChildren(heading,detail,body,status);
    let db, store, destroyed=false, previewUrl=null, previewMedia=null, state=emptyState(), busy=false;
    function clearPreview(){
      if(previewMedia){if(typeof previewMedia.pause==='function')previewMedia.pause();previewMedia.removeAttribute('src');previewMedia=null;}
      if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}
    }
    function say(message,error=false){status.textContent=message;status.classList.toggle('error',error);}
    function changed(){if(typeof onChange==='function')try{Promise.resolve(onChange(active(state))).catch(()=>{});}catch(_){}}
    function errorText(e){return e?.name==='QuotaExceededError'?'В браузере закончилось место. Освободите его или удалите ненужные файлы.':(e?.message||'Ошибка локального архива.');}
    async function change(command){
      if(!store||destroyed)throw Error('Локальный архив недоступен.');
      if(busy)throw Error('Подождите завершения предыдущей операции.');
      busy=true;
      try{const out=await store.change(command);state=out.state;render();changed();say('Проект сохранён локально.');return out.result;}
      catch(e){say(errorText(e),true);throw e;}
      finally{busy=false;}
    }
    function act(command){void change(command).catch(()=>{});}
    function render(){
      if(destroyed)return;
      clearPreview();body.replaceChildren();
      const selector=el('select');selector.setAttribute('aria-label','Выбранный проект');
      if(!state.projects.length){const placeholder=el('option','Нет проектов');placeholder.value='';selector.append(placeholder);selector.disabled=true;}
      else for(const p of state.projects){const opt=el('option',p.name);opt.value=p.id;opt.selected=p.id===state.activeId;selector.append(opt);}
      selector.addEventListener('change',()=>act({type:'select',id:selector.value}));
      const addName=el('input');addName.placeholder='Название нового проекта';addName.maxLength=100;addName.setAttribute('aria-label','Название нового проекта');
      const top=el('div',undefined,'row');top.append(selector,addName);
      const actions=el('div',undefined,'helper-actions');
      actions.append(button('Создать проект',()=>act({type:'create',name:addName.value})));
      const p=active(state);
      if(p){
        const rename=button('Переименовать',()=>{const v=G.prompt?.('Новое название проекта',p.name);if(v!==null&&v!==undefined&&v.trim())act({type:'rename',id:p.id,name:v});});
        const remove=button('Удалить проект',()=>{if(G.confirm?.('Удалить проект «'+p.name+'» и все его локальные файлы?'))act({type:'removeProject',id:p.id});});
        actions.append(rename,remove);
        if(p.plan&&typeof onRestorePlan==='function')actions.append(button('Открыть раскадровку',async()=>{try{await onRestorePlan(cleanPlan(p.plan));say('Раскадровка открыта.');}catch(e){say(errorText(e),true);}}));
      }
      body.append(top,actions,el('p',state.assets.length+' / '+MAX_ASSETS+' файлов · '+(bytes(state)/1048576).toFixed(1)+' / 100 МБ','notice'));
      const assets=projectAssets(state);
      if(!assets.length){body.append(el('p','Сохранённые результаты и варианты появятся здесь после нажатия «Сохранить в проект».','notice'));return;}
      const list=el('div',undefined,'media-projects-list'), preview=el('div',undefined,'result');preview.hidden=true;
      for(const a of assets){
        const card=el('div',undefined,'helper');card.append(el('strong',a.name),el('p',LABEL[a.kind]+' · '+(a.blob.size/1048576).toFixed(1)+' МБ · '+new Date(a.created).toLocaleString('ru'),'notice'));
        const row=el('div',undefined,'helper-actions');
        row.append(button('Просмотр',()=>{
          clearPreview();preview.replaceChildren();preview.hidden=false;
          previewUrl=URL.createObjectURL(a.blob);
          previewMedia=el(a.kind==='image'?'img':a.kind==='video'?'video':'audio');
          if(a.kind==='image')previewMedia.alt=a.name;
          else {previewMedia.controls=true;previewMedia.preload='metadata';if(a.kind==='video')previewMedia.playsInline=true;}
          previewMedia.src=previewUrl;preview.append(previewMedia,button('Закрыть',()=>{clearPreview();preview.hidden=true;preview.replaceChildren();}));
        }));
        if(typeof onRestore==='function')row.append(button('Открыть вариант',async()=>{try{await onRestore(a);say('Вариант открыт. Повторная генерация только по кнопке.');}catch(e){say(errorText(e),true);}}));
        row.append(button('Скачать',()=>{
          const url=URL.createObjectURL(a.blob), anchor=el('a');
          anchor.href=url;anchor.download=(a.name.replace(/[\\/:*?"<>|]/g,'-')||'velia')+'.'+(EXT[a.blob.type.toLowerCase().split(';')[0]]||'bin');
          anchor.hidden=true;container.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
        }),button('Удалить файл',()=>{if(G.confirm?.('Удалить этот сохранённый вариант?'))act({type:'removeAsset',id:a.id});}));
        card.append(row);list.append(card);
      }
      body.append(list,preview);
    }
    const api={
      getAssets:async()=>{if(!store||destroyed)return [];state=await store.read();return projectAssets(state);},
      saveResult:async(asset)=>change({type:'save',asset}),
      savePlan:async(plan)=>change({type:'savePlan',plan}),
      destroy:()=>{destroyed=true;clearPreview();store?.close();container.replaceChildren();},
      get activeProject(){return active(state);},
    };
    try{
      const scoped=namespace(providedNamespace);db=await openDb(G.indexedDB);store=storage(db,scoped);
      db.onversionchange=()=>{store?.close();store=null;say('Архив обновился в другой вкладке. Перезагрузите студию.',true);};
      state=await store.read();render();
    } catch(e){db?.close();store=null;say(errorText(e)+' Проекты недоступны, генераторы продолжат работать.',true);}
    return api;
  }
  G.VeliaMediaProjects=Object.freeze({mount,apply,projectAssets,emptyState,namespace,cleanMeta,limits:Object.freeze({MAX_PROJECTS,MAX_ASSETS,MAX_BYTES,MAX_ASSET_BYTES})});
})(globalThis);

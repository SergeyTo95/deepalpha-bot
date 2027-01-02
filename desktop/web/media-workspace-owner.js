/* VELIA private Studio workspace: local assets and explicit handoffs only. */
(() => {
  'use strict';
  const allowed = new Set(['image','video','music']);
  const mimeToExt = {'image/png':'png','image/jpeg':'jpg','image/webp':'webp','video/mp4':'mp4','video/webm':'webm','audio/mpeg':'mp3','audio/mp3':'mp3','audio/wav':'wav','audio/webm':'webm','audio/mp4':'m4a','audio/ogg':'ogg'};
  // No secrets, transport payloads or base64 source images in project history.
  function metadata(data) {
    const fields = ['model','prompt','genre','mood','theme','duration','draft','aspect_ratio','transparent_background','instrumental','description','language','arrangement','structure','ending','resolution','fps','scene_audio','bpm','tempo','vocal','vocal_character','instruments','lyrics','lyrics_mode','original_lyrics','lyrics_original','lyrics_own','lyrics_confirmed'];
    const settings={};
    for (const k of fields) {
      const v=data[k];
      if (typeof v==='string' && v.length<=8000) settings[k]=v;
      else if (typeof v==='boolean' || (typeof v==='number' && Number.isFinite(v))) settings[k]=v;
      else if(Array.isArray(v) && v.length<=12 && v.every(x=>typeof x==='string' && x.length<=64)) settings[k]=v.slice();
    }
    return {settings,sourceRequired:typeof data.source_image==='string'||Array.isArray(data.reference_images)&&data.reference_images.length>0,createdAt:Date.now()};
  }
  function extFor(blob, kind) {
    const mime=typeof blob?.type==='string'?blob.type.split(';')[0].toLowerCase():'';
    if(!allowed.has(kind)||!mimeToExt[mime] || (kind==='music'?!mime.startsWith('audio/'):!mime.startsWith(kind+'/')))return null;
    return mimeToExt[mime];
  }
  function validChoice(el,value) {
    return el && Array.from(el.options||[]).some(o=>o.value===String(value));
  }
  function setChoice(el,value) {if(validChoice(el,value))el.value=String(value);}
  function mergeAssets(current,saved) {
    const out=new Map();
    for(const a of [...saved,...current])if(a && allowed.has(a.kind)&&typeof a.id==='string'&&a.blob instanceof Blob&&extFor(a.blob,a.kind))out.set(a.id,a);
    return [...out.values()];
  }
  function waitEvent(el,success,error,timeout=12000) {
    return new Promise((resolve,reject)=>{
      let timer;
      const clear=()=>{clearTimeout(timer);el.removeEventListener(success,ok);el.removeEventListener(error,fail);};
      const ok=()=>{clear();resolve();},fail=()=>{clear();reject(Error('Не удалось прочитать локальный файл.'));};
      el.addEventListener(success,ok,{once:true});el.addEventListener(error,fail,{once:true});
      timer=setTimeout(fail,timeout);
    });
  }
  async function lastFrame(blob) {
    if(!extFor(blob,'video'))throw Error('Нужен совместимый видеофайл.');
    const v=document.createElement('video'),url=URL.createObjectURL(blob);
    try {
      v.preload='auto';v.muted=true;v.playsInline=true;
      const loaded=waitEvent(v,'loadeddata','error');v.src=url;await loaded;
      if(!Number.isFinite(v.duration)||v.duration<=0||!v.videoWidth||!v.videoHeight)throw Error('Не удалось определить параметры видео.');
      const t=Math.max(0,v.duration-.12);
      if(t>.02){const seeking=waitEvent(v,'seeked','error');v.currentTime=t;await seeking;}
      const scale=Math.min(1,1600/Math.max(v.videoWidth,v.videoHeight));
      const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(v.videoWidth*scale));canvas.height=Math.max(1,Math.round(v.videoHeight*scale));
      const context=canvas.getContext('2d');if(!context)throw Error('Редактор кадров недоступен.');
      context.drawImage(v,0,0,canvas.width,canvas.height);
      const image=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.9));
      if(!image||image.size>4*1024*1024)throw Error('Не удалось подготовить последний кадр.');
      return image;
    } finally {v.pause();v.removeAttribute('src');v.load();URL.revokeObjectURL(url);}
  }
  const api={metadata,extFor,mergeAssets,lastFrame};
  globalThis.VeliaMediaWorkspace=api;
  if(typeof document==='undefined')return;

  function init() {
    if(!document.getElementById('studio-workspaces'))return;
    let projectApi=null,editorApi=null,directorApi=null,maskApi=null,active='create';
    const notice=document.getElementById('workspace-notice');
    const display=(message,error=false)=>{notice.textContent=message;notice.classList.toggle('error',error);};
    const buttons=Array.from(document.querySelectorAll('[data-studio-pane]'));
    const open=(pane)=>{
      if(!['create','projects','director','montage','mask'].includes(pane))return;
      active=pane;showStudioFormat(pane==='create'?kind:pane);
      for(const id of ['create','projects','director','montage','mask'])document.getElementById('studio-pane-'+id).hidden=id!==pane;
      for(const button of buttons)button.setAttribute('aria-pressed',String(button.dataset.studioPane===pane));
      if(pane==='director')Promise.resolve(directorApi?.refreshTracks?.()).catch(e=>display(e.message,true));
      if(pane==='montage')Promise.resolve(editorApi?.refreshAssets?.()).catch(e=>display(e.message,true));
      if(pane==='mask')Promise.resolve(maskApi?.refreshAssets?.()).catch(e=>display(e.message,true));
    };
    for(const button of buttons)button.addEventListener('click',()=>open(button.dataset.studioPane));
    function assetOf(k,r) {
      if(!r?.blob||!extFor(r.blob,k))return null;
      return {id:r.id,kind:k,name:r.name||'VELIA '+({image:'картинка',video:'видео',music:'музыка'})[k],blob:r.blob,meta:r.meta||{}};
    }
    const getAssets=async()=>{let saved=[];try{if(projectApi)saved=await projectApi.getAssets();}catch(e){display(e.message,true);}return mergeAssets(Object.entries(results).flatMap(([k,r])=>[...priorResults[k],r].map(v=>assetOf(k,v))).filter(Boolean),saved);};
    const changed=()=>{if(active==='montage')Promise.resolve(editorApi?.refreshAssets?.()).catch(e=>display(e.message,true));if(active==='mask')Promise.resolve(maskApi?.refreshAssets?.()).catch(e=>display(e.message,true));};
    const saveResult=async (asset)=>{
      if(!projectApi)throw Error('Локальные проекты пока недоступны; можно скачать файл.');
      const saved=await projectApi.saveResult({...asset,id:asset.id||crypto.randomUUID()});
      changed();return saved;
    };
    const idle=()=>!(busy||sourceLoading||helperBusy);
    function prepareMode(mode) {
      if(!idle())throw Error('Подожди завершения текущего запроса.');
      if(!allowed.has(mode))throw Error('Неизвестный формат.');
      open('create');switchMode(mode);
    }
    async function onUseScene(input) {
      if(!input||!['image','video'].includes(input.kind)||typeof input.prompt!=='string'||input.prompt.length<5||input.prompt.length>800)throw Error('Проверь описание сцены.');
      const currentImage=input.animateCurrent?results.image?.blob:null;
      if(input.animateCurrent&&!currentImage)throw Error('Сначала создай или открой картинку для этой сцены.');
      prepareMode(input.kind);
      if(input.kind==='video') {
        if(source)removeSource();
        if(currentImage){await selectSource(currentImage,'Текущая картинка раскадровки',false);if(!source)throw Error('Не удалось подготовить картинку.');}
        $('scene-audio').checked=false;
        if(input.duration!=null)setChoice($('video-duration'),input.duration);
        if(input.resolution)setChoice($('video-resolution'),input.resolution);
        if(input.fps!=null)setChoice($('video-fps'),input.fps);
        if($('video-draft'))$('video-draft').checked=input.draft===true;
        if(validChoice($('model'),input.model))choices.video=input.model;
        else if(needsPVideo())choices.video='pvideo';
      }else if(validChoice($('model'),input.model))choices.image=input.model;
      $('model').value=activeModel();$('prompt').value=input.prompt;
      sync();display('Сцена перенесена в редактор. Проверь цену и нажми «Создать», когда будешь готов.');
      $('editor').scrollIntoView({block:'nearest'});
    }
    function onUseMusic(input) {
      if(!input||typeof input.description!=='string'||input.description.length>1800)throw Error('Проверь музыкальную идею.');
      prepareMode('music');$('music-idea').value=input.description;if(typeof input.instrumental==='boolean')$('instrumental').checked=input.instrumental;
      for(const k of ['genre','mood','theme','duration'])if(input[k]!=null)setChoice($(k),input[k]);
      sync();display('Музыкальная идея перенесена. Проверь параметры и запусти генерацию вручную.');
      $('editor').scrollIntoView({block:'nearest'});
    }
    function restore(asset) {
      if(!asset?.blob||!extFor(asset.blob,asset.kind))throw Error('Не удалось открыть сохранённый результат.');
      prepareMode(asset.kind);
      const data=asset.meta?.settings||{};
      if(asset.kind==='music'){
        const fieldMap={genre:'genre',mood:'mood',theme:'theme',duration:'duration',language:'music-language',arrangement:'music-arrangement',structure:'music-structure',ending:'music-ending',bpm:'music-bpm',tempo:'music-bpm',vocal:'music-vocal',vocal_character:'music-vocal',lyrics_mode:'music-lyrics-mode'};
        for(const [key,id] of Object.entries(fieldMap))setChoice($(id),data[key]);
        if(typeof data.description==='string')$('music-idea').value=data.description;
        if(typeof data.instrumental==='boolean')$('instrumental').checked=data.instrumental;
        // Advanced controls may have their own reset/sync callback.
        const tempo=$('music-tempo');if(tempo)tempo.value=Number.isInteger(data.tempo)&&data.tempo>=30&&data.tempo<=300?String(data.tempo):'';
        const instruments=$('music-instruments');if(instruments)for(const option of instruments.options)option.selected=Array.isArray(data.instruments)&&data.instruments.includes(option.value);
        const lyrics=$('music-lyrics'),manual=$('music-lyrics-use'),attestation=$('music-lyrics-original');
        if(lyrics)lyrics.value=typeof data.lyrics==='string'?data.lyrics:'';
        if(manual)manual.checked=Boolean(lyrics?.value)&&!$('instrumental').checked;
        if(attestation)attestation.checked=false;
      } else {
        if(typeof data.prompt==='string')$('prompt').value=data.prompt;
        if(validChoice($('model'),data.model))choices[asset.kind]=data.model;
        if(asset.kind==='image'){clearReferences();$('transparent-image').checked=data.transparent_background===true;if(['1:1','16:9','9:16'].includes(data.aspect_ratio)){formatPreference=data.aspect_ratio;showStudioFormat('image')}}
        if(asset.kind==='video') {
          if(['16:9','9:16'].includes(data.aspect_ratio)){formatPreference=data.aspect_ratio;showStudioFormat('video')}
          if(source)removeSource();
          for(const key of ['duration','resolution','fps'])setChoice($('video-'+key),data[key]);
          $('scene-audio').checked=data.scene_audio===true;
          if($('video-draft'))$('video-draft').checked=data.draft===true;
        }
        $('model').value=activeModel();
      }
      const old=results[asset.kind];if(old?.url)retainPrevious(asset.kind,old);
      results[asset.kind]={id:asset.id,url:URL.createObjectURL(asset.blob),ext:extFor(asset.blob,asset.kind),blob:asset.blob,name:asset.name,meta:asset.meta||{},qualitySource:asset.qualitySource||null,sceneAudio:data.scene_audio===true || asset.meta?.local===true,videoSettings:asset.kind==='video'&&data.duration&&data.resolution&&data.fps?{duration:data.duration,resolution:data.resolution,fps:data.fps,draft:data.draft===true,aspect_ratio:data.aspect_ratio}:null};
      sync();renderPreview();
      display(asset.meta?.local?'Локальный монтаж открыт. Его можно скачать или снова использовать в монтаже.':asset.meta?.sourceRequired?'Результат открыт. Для повторной генерации из изображения добавь исходную картинку вручную.':'Сохранённый вариант открыт. Повторная генерация только вручную.');
    }
    async function continueVideo(r) {
      if(!idle())throw Error('Подожди завершения текущего запроса.');
      sourceLoading=true;sync();
      try{
        const image=await lastFrame(r.blob);
        const bitmap=await createImageBitmap(image);try{formatPreference=bitmap.width<bitmap.height?'9:16':'16:9';}finally{bitmap.close();}
        sourceLoading=false;
        if(source)removeSource();
        open('create');switchMode('video');showStudioFormat('video');
        await selectSource(image,'Последний кадр ролика',true);
        videoParent=r.meta?.assetId||r.id;
        $('prompt').value='Продолжи изображённую сцену естественным движением. Сохрани внешний вид персонажей, окружение, свет и композицию. Плавно развивай действие, без резких скачков.';
        sync();display('Последний кадр загружен. Напиши, что произойдёт дальше. После подтверждения создастся новая сцена, а предыдущая останется в версиях; точное совпадение персонажей зависит от модели.');
      }finally{sourceLoading=false;sync();}
    }
    let repaintUrl=null;
    async function openRepaint(original){
      if(!idle())throw Error('Подожди завершения текущего запроса.');
      if(!crypto.subtle||!original.blob||original.ext!=='mp3')throw Error('Нужна оригинальная MP3 из Велии.');
      const host=$('result'), panel=node('div',undefined,'helper');
      host.querySelector('[data-music-repaint]')?.remove();
      if(repaintUrl){URL.revokeObjectURL(repaintUrl);repaintUrl=null;}
      panel.dataset.musicRepaint='1';host.append(panel);
      panel.append(node('strong','Редактирование фрагмента'),node('p','Меняется выбранный участок оригинальной песни; остальная часть сохраняется по запросу модели, но точное совпадение не гарантируется. Старый вариант не заменяется.','notice'));
      const status=node('p','Проверяю оригинал…','notice');panel.append(status);
      const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await original.blob.arrayBuffer()))).map(x=>x.toString(16).padStart(2,'0')).join('');
      const response=await fetch('/web-api/v1/media-pilot/music-repaint?digest='+digest,{cache:'no-store'});
      if(!response.ok){status.textContent='Репейнт доступен только для музыки, созданной Велией после включения этой функции. Старый файл не отправлен.';return;}
      const cost=await response.json();
      if(!Number.isInteger(cost.duration)||cost.duration<30||!Number.isInteger(cost.reserve))throw Error('Не удалось проверить цену.');
      const label=(title,input)=>{const l=node('label',title);l.append(input);return l;};
      const number=(value)=>{const x=node('input');x.type='number';x.min='0';x.max=String(cost.duration);x.step='1';x.value=String(value);return x;};
      const from=number(0),to=number(Math.min(15,cost.duration-1));
      const desired=node('textarea');desired.maxLength=1800;desired.placeholder='Например, мягкие струнные, выразительный бас и более мощная динамика';
      const consent=node('input');consent.type='checkbox';
      const confirmation=label('Подтверждаю: это моя оригинальная композиция. Разрешаю отправить файл на редактирование.',consent);confirmation.className='toggle-row';
      const go=node('button','Создать новый вариант','download');go.type='button';
      const check=()=>{const a=Number(from.value),b=Number(to.value);go.disabled=!idle()||!available||closed||running||!consent.checked||!desired.value.trim()||!Number.isInteger(a)||!Number.isInteger(b)||a<0||b-a<2||b>cost.duration||(a===0&&b===cost.duration)||(limit!==null&&reserved+cost.reserve>limit);};
      status.textContent='Весь трек: '+cost.duration+' сек · расчёт '+usd(cost.estimate)+' · резерв '+usd(cost.reserve)+'. Списания за участок отдельно не подтверждены, оценка консервативно за весь трек.';
      panel.append(label('От, сек',from),label('До, сек',to),label('Характер изменения',desired),confirmation,go);
      for(const el of [from,to,desired,consent])el.addEventListener('input',check);
      check();
      go.onclick=async()=>{
        check();if(go.disabled)return;
        busy=true;go.disabled=true;for(const el of [from,to,desired,consent])el.disabled=true;sync();status.textContent='Модель редактирует фрагмент…';
        const requestId=crypto.randomUUID(),change=desired.value.trim();
        try{
          const input_audio=await readDataUrl(original.blob);
          const r=await fetch('/web-api/v1/media-pilot/music-repaint',{method:'POST',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify({request_id:requestId,input_audio,confirmed:true,confirmed_reserve:cost.reserve,start:Number(from.value),end:Number(to.value),description:change})});
          if(!r.ok){const err=await r.json().catch(()=>({}));throw Error(friendlyError(err.error));}
          const blob=await r.blob();
          if(blob.type!=='audio/mpeg'||!blob.size)throw Error('Получен неожиданный формат.');
          if(repaintUrl)URL.revokeObjectURL(repaintUrl);repaintUrl=URL.createObjectURL(blob);
          const result=node('audio');result.controls=true;result.src=repaintUrl;
          const download=node('a','Скачать новый вариант','download');download.href=repaintUrl;download.download='velia-edited.mp3';
          const save=node('button','Сохранить новый вариант в проект','download');save.type='button';
          save.onclick=async()=>{try{await saveResult({id:requestId,kind:'music',name:'VELIA · отредактированный фрагмент',blob,meta:{edited:true,settings:{model:'music',duration:cost.duration,description:change}}});display('Новый вариант сохранён.');}catch(e){display(e.message,true);}};
          panel.append(node('strong','Новый вариант'),result,download,save);consent.checked=false;status.textContent='Готово. Сравни с оригиналом выше; старый вариант сохранён без изменений.';
        }catch(e){status.textContent=e.message||'Редактирование не завершилось.';consent.checked=false;}
        finally{busy=false;for(const el of [from,to,desired,consent])el.disabled=false;try{await refresh();}catch(e){available=false;sync();}check();}
      };
    }
    function sceneSequence(r){
      const history=new Map(priorResults.video.map(v=>[v.meta?.assetId||v.id,v]));const seq=[r],seen=new Set([r.meta?.assetId||r.id]);let parent=r.meta?.variantOf;
      while(parent&&history.has(parent)&&!seen.has(parent)&&seq.length<8){const v=history.get(parent);seq.unshift(v);seen.add(parent);parent=v.meta?.variantOf;}
      return seq;
    }
    const originalRender=renderPreview;
    renderPreview=function(){
      originalRender();
      const r=results[kind];if(!r)return;
      const actions=$('result').querySelector('.result-actions');if(!actions)return;
      const asset=assetOf(kind,r);if(!asset)return;if(r.meta?.local)$('result-meta').textContent='Локальный монтаж · без платной генерации';
      const button=(label,handler)=>{
        const el=node('button',label,'download');el.type='button';el.onclick=async()=>{
          el.disabled=true;try{await handler();}catch(e){display(e.message||'Действие недоступно.',true);}finally{el.disabled=false;}
        };actions.append(el);
      };
      button('Сохранить в проект',async()=>{await saveResult(asset);display('Результат сохранён локально в выбранном проекте.');});
      if(kind==='video'){button('Продолжить сцену',()=>continueVideo(r));if(sceneSequence(r).length>1)button('Сохранить сцены в проект',async()=>{const chain=sceneSequence(r);if(!window.confirm('Сохранить '+chain.length+' связанных сцен в выбранный проект?'))return;for(const v of chain)await saveResult(assetOf('video',v));display('Сцены сохранены локально. Можно добавить их в монтаж.');});}
      if(kind==='music'&&r.ext==='mp3')button('Изменить фрагмент',()=>openRepaint(r));
      if(kind==='music')button('Создать клип',async()=>{if(!idle()||!directorApi?.openClip)throw Error('Киностудия пока недоступна.');open('director');await directorApi.openClip(asset);});
      if(kind==='image')button('Изменить по описанию',async()=>{await beginImageEdit(r);$('editor').scrollIntoView({block:'nearest'});});
      if(kind==='image')button('Редактировать область',async()=>{if(!maskApi)throw Error('Редактор недоступен.');open('mask');await maskApi.openAsset(asset);});
      button('В монтаж',async()=>{open('montage');await editorApi?.refreshAssets?.();});
    };
    try{
      const namespace=document.getElementById('studio-workspaces').dataset.namespace;
      if(globalThis.VeliaMediaProjects){
        Promise.resolve(VeliaMediaProjects.mount($('project-mount'),{namespace,onRestore:restore,onChange:changed,onRestorePlan:plan=>{if(!directorApi)throw Error('Режиссёр недоступен.');open('director');directorApi.restorePlan(plan);}})).then(api=>{projectApi=api;changed();}).catch(e=>display(e.message||'Локальная история недоступна.',true));
      } else display('Локальная история недоступна.',true);
      if(globalThis.VeliaMediaDirector)
        directorApi=VeliaMediaDirector.mount($('director-mount'),{
          onUseScene,onUseMusic,getMusicAssets:getAssets,onCreateMusic:onUseMusic,analyzeMusic:(asset,length,start)=>VeliaMediaEditor.analyzeMusic(asset,length,start),onSaveAsset:saveResult,onReviewAsset:asset=>{restore(asset);const detail=$('result').querySelector('.quality-panel');if(detail){detail.open=true;detail.scrollIntoView({block:'nearest'});}},
          reviewFrames:async({frames,anchor,reserve,stopped,onResult})=>{
            if(!idle()||running)throw Error('Заверши текущую задачу.');
            busy=true;for(const b of buttons)b.disabled=true;sync();
            try{
              const ref=await readDataUrl(await canvasImage(anchor.blob,null,'contain',400*1024));
              for(const asset of frames){
                if(stopped())break;
                const response=await fetch('/web-api/v1/media-pilot',{cache:'no-store',credentials:'same-origin'});
                if(!response.ok)throw Error('Не удалось проверить резерв.');
                const c=await response.json();
                if(!c.quality_available||c.quality_reserve!==reserve||c.budget_closed||c.jobs?.some(x=>x.state==='running')||c.limit!==null&&c.reserved+reserve>c.limit)throw Error('Проверка недоступна или изменился резерв.');
                const result_image=await readDataUrl(await canvasImage(asset.blob,null,'contain',400*1024));
                if(stopped())break;
                const r=await fetch('/web-api/v1/media-pilot/quality',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify({request_id:crypto.randomUUID(),reference_image:asset.id===anchor.id?null:ref,result_image,consent:true,confirmed_reserve:reserve,purpose:'storyboard'})});
                const d=await r.json();if(!r.ok)throw Error('ИИ-проверка не завершилась.');onResult(asset,d);
              }
            }finally{busy=false;for(const b of buttons)b.disabled=false;try{await refresh();}catch{available=false;sync();}}
          },
          runFilm:async args=>{
            if(!idle()||running)throw Error('Заверши текущую задачу перед запуском фильма.');
            busy=true;for(const b of buttons)b.disabled=true;sync();
            try{
              return await VeliaMediaDirector.executeFilm({...args,
                getCatalog:async()=>{const response=await fetch('/web-api/v1/media-pilot',{cache:'no-store',credentials:'same-origin'});if(!response.ok)throw Error('Не удалось проверить цену.');return response.json();},
                prepare:async(blob,aspect)=>readDataUrl(await canvasImage(blob,aspect,'contain',aspect?4*1024*1024:400*1024)),
                generate:async data=>{
                  const response=await fetch('/web-api/v1/media-pilot',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)});
                  if(!response.ok){const error=await response.json().catch(()=>({}));throw Error(error.error==='quote_changed'?'quote_changed':friendlyError(error.error));}
                  return response.blob();
                }
              });
            }finally{busy=false;for(const b of buttons)b.disabled=false;try{await refresh();}catch{available=false;sync();}}
          },
          onFilmMontage:async(assets,format,clip)=>{
            if(!idle()||!editorApi?.loadSequence)throw Error('Монтаж пока недоступен.');
            const old=formatPreference;
            if(['16:9','9:16'].includes(format))formatPreference=format;
            open('montage');
            try{await editorApi.loadSequence(assets,clip);}catch(e){formatPreference=old;open('director');throw e;}
            display(clip?'Музыка и сцены соединены. Проверь переходы и нажми «Создать ролик».':'Сцены добавлены по порядку. Проверь ролик и нажми «Создать ролик».');
          },onSavePlan:async plan=>{if(!projectApi)throw Error('Локальные проекты недоступны.');return projectApi.savePlan(plan);},getBudget:()=>({catalog,videoOptions,musicOptions,available,helperAvailable,reserved,limit,closed,running}),onRefresh:refresh});
      else display('Режиссёр недоступен.',true);
      if(globalThis.VeliaMediaEditor)
        editorApi=VeliaMediaEditor.mount($('montage-mount'),{getAssets,saveResult});
      else display('Редактор недоступен.',true);
      if(globalThis.VeliaMediaMask)
        maskApi=VeliaMediaMask.mount($('mask-mount'),{getAssets,saveResult,getBudget:()=>({imageMaskOption,available,reserved,limit,closed,running,busy:!idle()}),onRefresh:refresh,
          runEdit:async data=>{
            if(!idle()||running||!available||closed)throw Error('Подожди завершения текущего запроса или проверь баланс.');
            busy=true;sync();
            try {
              const response=await fetch('/web-api/v1/media-pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)});
              if(!response.ok){const err=await response.json().catch(()=>({}));throw Error(({invalid_image_edit:'Проверь размер исходника и маску.',invalid_image_edit_result:'Провайдер вернул изображение другого размера или повреждённый файл. Исходник сохранён.'})[err.error]||friendlyError(err.error));}
              return await response.blob();
            }finally{busy=false;try{await refresh();}catch{available=false;}sync();}
          }});
    }catch(e){display(e.message||'Медиапроекты недоступны.',true);}
    window.addEventListener('pagehide',()=>{if(repaintUrl)URL.revokeObjectURL(repaintUrl);directorApi?.stopFilm?.();editorApi?.cancel?.();projectApi?.destroy?.();},{once:true});open('create');renderPreview();
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();

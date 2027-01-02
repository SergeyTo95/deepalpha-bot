/* Private owner studio: editable storyboard and explicitly approved sequential film. */
(function (root) {
  "use strict";
  const PATH = "/web-api/v1/media-pilot";
  const money = n => "$" + (n/1000000).toFixed(3);
  function estimate(plan, catalog) {
    if (!plan || !Array.isArray(plan.shots) || !catalog || !Array.isArray(catalog.models) || !Array.isArray(catalog.video_options) || !Array.isArray(catalog.music_options)) return null;
    let total=0, reserve=0;
    const add=x => { if(!x || !Number.isSafeInteger(x.estimate) || !Number.isSafeInteger(x.reserve) || x.estimate<0 || x.reserve<x.estimate) throw Error("no_quote"); total+=x.estimate; reserve+=x.reserve; };
    try {
      for(const shot of plan.shots) {
        if(shot.image) add(catalog.models.find(x=>x.id==="ming"));
        if(shot.video) add(catalog.video_options.find(x=>x.model==="pvideo" && x.duration===shot.duration && x.resolution===shot.resolution && x.fps===24));
      }
      if(plan.music.enabled) add(catalog.music_options.find(x=>x.duration===plan.music.duration));
      return {estimate:total,reserve};
    } catch {return null;}
  }
  const genres={pop:"Поп",ambient:"Эмбиент",electronic:"Электроника",cinematic:"Кинематографичная",acoustic:"Акустика",jazz:"Джаз",rock:"Рок",lofi:"Lo-fi"};
  const moods={calm:"Спокойное",uplifting:"Вдохновляющее",energetic:"Энергичное",dreamy:"Мечтательное",dramatic:"Драматичное",melancholic:"Меланхоличное"};
  const themes={journey:"Новое путешествие",nature:"Красота природы",hope:"Надежда и начало",work:"Творчество и фокус",night:"Тихая ночь",none:"Без сюжета"};
  function normalizedPlan(v) {
    const isPlain=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
    const shape=(x,keys)=>isPlain(x)&&Object.keys(x).sort().join("|")===keys.slice().sort().join("|");
    const text=(x,max)=>typeof x==="string"&&x.trim().length>0&&x.length<=max&&!/[\u0000-\u0008\u000b-\u001f]/.test(x)&&!/(?:https?:\/\/|www\.)/i.test(x);
    const fail=()=>{throw Error("invalid_local_director_plan")};
    if(!shape(v,["title","script","shots","music"])||!text(v.title,100)||!text(v.script,650)||!Array.isArray(v.shots)||v.shots.length<2||v.shots.length>5)fail();
    const shots=v.shots.map(s=>{
      if(!shape(s,["title","image_prompt","video_prompt","duration","image","video","resolution"])||!text(s.title,80)||!text(s.image_prompt,400)||!text(s.video_prompt,400)||![5,10].includes(s.duration)||!["720p","1080p"].includes(s.resolution)||typeof s.image!=="boolean"||typeof s.video!=="boolean")fail();
      return {...s};
    });
    const m=v.music;
    if(!shape(m,["description","genre","mood","theme","duration","enabled"])||!text(m.description,300)||!Object.hasOwn(genres,m.genre)||!Object.hasOwn(moods,m.mood)||!Object.hasOwn(themes,m.theme)||typeof m.enabled!=="boolean"||![30,60,120].includes(m.duration))fail();
    if(typeof m.genre!=="string"||typeof m.mood!=="string"||typeof m.theme!=="string")fail();
    return {title:v.title,script:v.script,shots,music:{...m}};
  }
  function filmQuote(plan,catalog,format="16:9",draft=false){
    try {
      plan=normalizedPlan(plan);
      if(!["16:9","9:16"].includes(format)||typeof draft!=="boolean"||plan.shots.some(s=>!s.image||!s.video||s.image_prompt.trim().length<5||s.video_prompt.trim().length<5)||!catalog.available||catalog.budget_closed)return null;
      const image=catalog.models.find(x=>x.id==="pimage");
      const options=draft?catalog.video_draft_options:catalog.video_options;
      const ops=plan.shots.flatMap((shot,i)=>{
        const video=options.find(x=>x.model==="pvideo"&&x.duration===shot.duration&&x.resolution===shot.resolution&&x.fps===24&&(!draft||x.draft===true));
        const q=(model,kind,prompt,x)=>{if(!x||!Number.isSafeInteger(x.estimate)||!Number.isSafeInteger(x.reserve)||x.estimate<0||x.reserve<x.estimate||x.reserve<=0)throw Error("no_quote");return {model,kind,prompt,estimate:x.estimate,reserve:x.reserve,scene:i};};
        return [q("pimage","image",shot.image_prompt,image),{...q("pvideo","video",shot.video_prompt,video),duration:shot.duration,resolution:shot.resolution,fps:24,draft}];
      });
      return {format,draft,ops,estimate:ops.reduce((n,x)=>n+x.estimate,0),reserve:ops.reduce((n,x)=>n+x.reserve,0)};
    }catch{return null;}
  }
  // Run only the frozen approved plan. Re-fetch before every POST; no replay or implicit fallback.
  async function executeFilm({plan,approved,getCatalog,generate,prepare,stopped=()=>false,onAsset=()=>{},onStep=()=>{}}){
    const frozen=normalizedPlan(plan),quote=structuredClone(approved),assets=[],images=new Map();
    let anchor=null,totalBytes=0;
    if(!quote||!Array.isArray(quote.ops))throw Error("no_approval");
    const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
    for(let j=0;j<quote.ops.length;j++){
      if(stopped())return {state:"stopped",assets};
      const op=quote.ops[j],data={model:op.model,prompt:op.prompt,aspect_ratio:quote.format};
      if(op.kind==="image"&&anchor)data.reference_images=[await prepare(anchor,null)];
      if(op.kind==="video"){
        const image=images.get(op.scene);if(!image)throw Error("missing_scene_image");
        Object.assign(data,{source_image:await prepare(image,quote.format),duration:op.duration,resolution:op.resolution,fps:op.fps,scene_audio:false});
        if(op.draft)data.draft=true;
      }
      if(stopped())return {state:"stopped",assets};
      const current=await getCatalog(),latest=filmQuote(frozen,current,quote.format,quote.draft);
      if(!latest||!same(latest,quote))throw Error("quote_changed");
      const remaining=quote.ops.slice(j).reduce((n,x)=>n+x.reserve,0);
      if(current.jobs?.some(x=>x.state==="running")||current.limit!==null&&(!Number.isSafeInteger(current.limit)||!Number.isSafeInteger(current.reserved)||current.reserved+remaining>current.limit))throw Error("budget_unavailable");
      if(stopped())return {state:"stopped",assets};
      onStep(op);
      const id=crypto.randomUUID();
      const blob=await generate({...data,request_id:id,confirmed_estimate:op.estimate,confirmed_reserve:op.reserve});
      const valid=op.kind==="image"?["image/png","image/jpeg","image/webp"].includes(blob?.type):blob?.type==="video/mp4";
      if(!valid||!blob.size)throw Error("invalid_scene_result");
      totalBytes+=blob.size;
      const asset={id,kind:op.kind,name:frozen.shots[op.scene].title,blob,qualitySource:op.kind==='video'?images.get(op.scene):anchor,meta:{assetId:id,settings:{model:op.model,prompt:op.prompt,aspect_ratio:quote.format,...(op.kind==="video"?{duration:op.duration,resolution:op.resolution,fps:op.fps,draft:op.draft,scene_audio:false}:{})},scene:op.scene,sourceRequired:op.kind==="video"||Boolean(anchor)}};
      if(op.kind==="image"){images.set(op.scene,blob);if(!anchor)anchor=blob;}
      assets.push(asset);onAsset(asset);
      if(totalBytes>160*1024*1024)throw Error("film_memory_limit");
    }
    return {state:stopped()?"stopped":"ready",assets};
  }
  function mount(container,{onUseScene,onUseMusic,onPlanChange,onSavePlan,getBudget,onRefresh,runFilm,onFilmMontage,onSaveAsset,onReviewAsset}={}) {
    if(!container) throw Error("director_container_required");
    const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
    const button=(text,fn)=>{const b=el("button",text,"chip");b.type="button";b.addEventListener("click",fn);return b};
    const label=(text,input)=>{const l=el("label",text);l.append(input);return l};
    const textinput=(value,max,changed,area=false)=>{const x=el(area?"textarea":"input");if(!area)x.type="text";x.maxLength=max;x.value=value;x.addEventListener("input",()=>changed(x.value));return x};
    const select=(options,value,changed)=>{const x=el("select");for(const [id,name] of Object.entries(options)){const o=el("option",name);o.value=id;x.append(o)}x.value=String(value);x.addEventListener("change",()=>changed(x.value));return x};
    const check=(text,value,changed)=>{const x=el("input");x.type="checkbox";x.checked=value;x.addEventListener("change",()=>changed(x.checked));const l=label(text,x);l.className="toggle-row";return l};
    container.replaceChildren();
    const heading=el("h2","Фильм из одной идеи"), intro=el("p","Создай сценарий, проверь сцены, затем запусти создание фильма. До подтверждения общего резерва медиа не заказываются.","notice");
    const idea=el("textarea");idea.maxLength=1800;idea.placeholder="Например, короткий рекламный фильм о кофе в космосе";
    let catalog=null, plan=null, busy=false, approval=null, filmBusy=false, stopRequested=false, filmAssets=[], urls=[];
    const count=select({2:"2 сцены",3:"3 сцены",4:"4 сцены",5:"5 сцен"},3,()=>{});
    const status=el("p","Проверяем доступность Flash…","notice"), panel=el("div"), totals=el("p","", "notice"), budget=el("input");budget.type="number";budget.min="0";budget.max="10";budget.step="0.01";budget.inputMode="decimal";budget.value="1";
    const approvalStatus=el("p","","notice");
    let approve,planButton,filmButton;
    const filmPanel=el("section",undefined,"card"),filmTotals=el("p","","notice"),filmStatus=el("p","","notice"),filmResults=el("div");
    const filmFormat=select({"16:9":"Горизонтально 16:9","9:16":"Вертикально 9:16"},"16:9",renderTotals);
    const filmQuality=select({standard:"Обычное качество",draft:"Черновик (экономия)"},"standard",renderTotals);
    const stop=button("Остановить после текущего запроса",()=>{stopRequested=true;stop.disabled=true;filmStatus.textContent="Останавливаем после текущего запроса. Готовые материалы останутся здесь."});
    stop.hidden=true;
    const montage=button("Собрать фильм",async()=>{try{await onFilmMontage(filmAssets.filter(a=>a.kind==="video"),filmAssets.find(a=>a.kind==="video")?.meta.settings.aspect_ratio);}catch(e){filmStatus.textContent=e.message||"Не удалось открыть монтаж.";}});
    montage.hidden=true;montage.className="primary";
    function showAsset(asset){
      filmAssets.push(asset);
      const card=el("section",undefined,"card"),url=URL.createObjectURL(asset.blob);urls.push(url);
      const media=el(asset.kind==="video"?"video":"img");media.src=url;media.style.cssText="display:block;max-width:100%;max-height:280px;object-fit:contain;margin:8px auto;border-radius:12px;";
      if(asset.kind==="video"){media.controls=true;media.playsInline=true;}else media.alt=asset.name;
      const dl=el("a","Скачать","download");dl.href=url;dl.download="velia-scene-"+(asset.meta.scene+1)+"-"+asset.kind+"."+({"image/png":"png","image/jpeg":"jpg","image/webp":"webp","video/mp4":"mp4"}[asset.blob.type]);
      card.append(el("h3",(asset.meta.scene+1)+". "+asset.name+" · "+(asset.kind==="video"?"Видео":"Кадр")),media,dl);
      if(onSaveAsset){const save=button("Сохранить в проект",async()=>{save.disabled=true;try{await onSaveAsset(asset);save.textContent="Сохранено";}catch(e){filmStatus.textContent=e.message||"Не удалось сохранить.";save.disabled=false;}});card.append(save);}
      if(onReviewAsset){const review=button("Проверить качество",()=>{if(filmBusy)return;try{onReviewAsset(asset)}catch(e){filmStatus.textContent=e.message||"Не удалось открыть результат."}});review.disabled=filmBusy;card.append(review);}
      filmResults.append(card);
    }
    function filmLock(){
      for(const item of panel.querySelectorAll("input,textarea,select,button"))item.disabled=filmBusy;
      for(const item of [idea,count,planButton])item.disabled=filmBusy||item===planButton&&!catalog?.prompt_available;
      stop.hidden=!filmBusy;stop.disabled=!filmBusy||stopRequested;
      // Download links remain available while processing. Montage only after film settles.
      montage.hidden=filmBusy||!filmAssets.some(a=>a.kind==="video");
    }
    async function startFilm(){
      if(filmBusy||busy||!plan||!runFilm)return;
      const frozen=normalizedPlan(plan),quote=filmQuote(frozen,catalog,filmFormat.value,filmQuality.value==="draft"),cap=Math.round(Number(budget.value)*1000000);
      if(!quote||quote.reserve>cap||!Number.isSafeInteger(cap)||cap<=0||cap>10000000)return;
      if(filmAssets.length&&!window.confirm("Новый запуск заменит результаты этого запуска на экране. Скачайте или сохраните нужные файлы заранее. Продолжить?"))return;
      if(!window.confirm("Создать "+frozen.shots.length+" сцен (P-Image → P-Video)? Оценка "+money(quote.estimate)+"; общий резерв "+money(quote.reserve)+". Первый созданный кадр будет отправляться как референс следующих сцен, каждый кадр — в генератор видео DeepInfra. Музыка не заказывается. До завершения оставь вкладку открытой; скачай или сохрани готовые сцены. Начать?"))return;
      filmBusy=true;stopRequested=false;approval=null;for(const u of urls)URL.revokeObjectURL(u);urls=[];filmAssets=[];filmResults.replaceChildren();filmLock();renderTotals();
      try{
        const result=await runFilm({plan:frozen,approved:quote,stopped:()=>stopRequested,onAsset:showAsset,onStep:op=>filmStatus.textContent="Сцена "+(op.scene+1)+"/"+frozen.shots.length+" · "+(op.kind==="image"?"создаём кадр":"оживляем кадр")+"… Оставь вкладку открытой."});
        filmStatus.textContent=result.state==="ready"?"Все сцены готовы. Проверьте и соберите фильм в монтаже.":"Остановлено. Готовые сцены доступны для скачивания и монтажа.";
      }catch(e){filmStatus.textContent=({quote_changed:"Цены изменились. Запуск остановлен, подтвердите новый резерв после обновления.",budget_unavailable:"Запуск остановлен: недостаточно резерва или есть незавершённый запрос.",film_memory_limit:"Достигнут лимит памяти. Скачайте готовые сцены."})[e.message]||"Создание остановлено: "+(e.message||"ошибка")+" Повтора не будет; готовые материалы сохранены на экране.";}
      finally{filmBusy=false;filmLock();await loadCatalog();renderTotals();}
    }
    function changed(){approval=null;renderTotals();if(plan&&onPlanChange)onPlanChange(structuredClone(plan));}
    function renderTotals(){
      const fq=filmQuote(plan,catalog,filmFormat.value,filmQuality.value==="draft"),fcap=Math.round(Number(budget.value)*1000000);
      filmTotals.textContent=fq?"Оценка фильма "+money(fq.estimate)+" · общий резерв "+money(fq.reserve)+" · без музыки.":"Для фильма нужны кадр и видео в каждой сцене и доступные цены.";
      if(filmButton)filmButton.disabled=busy||filmBusy||!fq||!Number.isSafeInteger(fcap)||fcap<=0||fcap>10000000||fq.reserve>fcap;
      const quote=estimate(plan,catalog), cap=Math.round(Number(budget.value)*1000000);
      totals.textContent=quote?"Оценка всех выбранных кадров и музыки: "+money(quote.estimate)+" · резерв "+money(quote.reserve)+" (без стоимости сценария)":"Оценка недоступна.";
      const valid=quote&&Number.isSafeInteger(cap)&&cap>0&&cap<=10000000&&quote.reserve<=cap;
      if(approve)approve.disabled=!valid||busy||filmBusy;
      approvalStatus.textContent=approval?"Бюджет плана подтверждён. Генерация каждого элемента остаётся отдельным ручным действием.":valid?"Подтвердите резерв, чтобы открыть передачу промптов в генераторы.":"Уменьшите число кадров или увеличьте допустимый резерв.";
      for(const b of panel.querySelectorAll("[data-handoff]"))b.disabled=!approval||busy||filmBusy||b.dataset.enabled!=="yes";
    }
    async function handoff(kind, shot,animateCurrent=false){
      if(busy||filmBusy||!approval||!plan)return;
      try {
      if(kind==="music"&&plan.music.enabled&&typeof onUseMusic==="function")await onUseMusic({...plan.music,instrumental:true});
      if(kind==="image"&&shot.image&&typeof onUseScene==="function")await onUseScene({kind,prompt:shot.image_prompt,model:"ming"});
      if(kind==="video"&&shot.video&&typeof onUseScene==="function")await onUseScene({kind,prompt:shot.video_prompt,model:"pvideo",duration:shot.duration,resolution:shot.resolution,fps:24,scene_audio:false,animateCurrent});
      status.textContent="Промпт перенесён в черновик. Проверьте настройки перед генерацией.";
      } catch(error) { status.textContent=error?.message||"Не удалось перенести промпт. Черновик раскадровки сохранён."; }
    }
    function renderPlan(){
      panel.replaceChildren();
      if(!plan)return;
      panel.append(el("p","Проверьте сценарий и раскройте сцены, если хотите изменить детали.","notice"));
      panel.append(label("Название",textinput(plan.title,100,v=>{plan.title=v;changed()})),label("Сценарий",textinput(plan.script,650,v=>{plan.script=v;changed()},true)));
      if(runFilm){
        filmButton=button("Создать фильм",startFilm);filmButton.className="primary";montage.className="primary";
        if(filmAssets.length)montage.hidden=!filmAssets.some(a=>a.kind==="video");
        filmPanel.replaceChildren(el("p","Для каждой сцены P-Image создаёт кадр, P-Video оживляет его. Первый кадр помогает сохранять визуальное единство, но точное совпадение не гарантируется. Музыку можно добавить позже в монтаже.", "notice"),label("Формат фильма",filmFormat),label("Режим видео",filmQuality),filmTotals,label("Максимальный резерв, USD",budget),filmButton,stop,filmStatus,montage);
        panel.append(filmPanel);
      }
      const manual=el("details",undefined,"card");manual.append(el("summary","Ручная генерация и музыкальный план"));
      plan.shots.forEach((shot,i)=>{
        const card=el("details",undefined,"card"),summary=el("summary",(i+1)+". "+shot.title+" · "+shot.duration+" сек");card.append(summary);
        card.append(label("Название",textinput(shot.title,80,v=>{shot.title=v;summary.textContent=(i+1)+". "+shot.title+" · "+shot.duration+" сек";changed()})),label("Промпт картинки",textinput(shot.image_prompt,400,v=>{shot.image_prompt=v;changed()},true)),label("Промпт видео",textinput(shot.video_prompt,400,v=>{shot.video_prompt=v;changed()},true)));
        card.append(check("Создать кадр (Ming)",shot.image,v=>{shot.image=v;for(const b of card.querySelectorAll("[data-handoff]"))if(b.dataset.mediaKind==="image")b.dataset.enabled=shot.image?"yes":"no";changed()}),check("Оживить / создать видео (P-Video)",shot.video,v=>{shot.video=v;for(const b of card.querySelectorAll("[data-handoff]"))if(b.dataset.mediaKind==="video")b.dataset.enabled=shot.video?"yes":"no";changed()}),label("Длительность",select({5:"5 сек",10:"10 сек"},shot.duration,v=>{shot.duration=Number(v);summary.textContent=(i+1)+". "+shot.title+" · "+shot.duration+" сек";changed()})),label("Качество",select({"720p":"720p","1080p":"1080p"},shot.resolution,v=>{shot.resolution=v;changed()})));
        for(const [kind,title] of [["image","В картинки"],["video","В видео"]]){
          const b=button(title,()=>handoff(kind,shot));b.dataset.handoff="yes";b.dataset.mediaKind=kind;b.dataset.enabled=shot[kind]?"yes":"no";card.append(b);
        }
        const animate=button("Оживить текущую картинку",()=>handoff("video",shot,true));animate.dataset.handoff="yes";animate.dataset.mediaKind="video";animate.dataset.enabled=shot.video?"yes":"no";card.append(animate);
        panel.append(card);
      });
      const m=plan.music, card=el("section","","card");card.append(el("h3","Оригинальная музыка"),check("Добавить музыкальное сопровождение",m.enabled,v=>{m.enabled=v;b.dataset.enabled=m.enabled?"yes":"no";changed()}),label("Музыкальное настроение",textinput(m.description,300,v=>{m.description=v;changed()},true)),label("Жанр",select(genres,m.genre,v=>{m.genre=v;changed()})),label("Настроение",select(moods,m.mood,v=>{m.mood=v;changed()})),label("Тема",select(themes,m.theme,v=>{m.theme=v;changed()})),label("Длительность",select({30:"30 сек",60:"1 мин",120:"2 мин"},m.duration,v=>{m.duration=Number(v);changed()})));
      const b=button("В музыку",()=>handoff("music"));b.dataset.handoff="yes";b.dataset.enabled=m.enabled?"yes":"no";card.append(b);manual.append(card);
      if(!runFilm)panel.append(label("Допустимый резерв плана, USD",budget));
      manual.append(totals);
      approve=button("Подтвердить бюджет плана",()=>{const quote=estimate(plan,catalog);if(!quote||quote.reserve>Math.round(Number(budget.value)*1000000))return;approval=quote;renderTotals()});manual.append(approve,approvalStatus);panel.append(manual);
      if(typeof onSavePlan==="function"){
        const save=button("Сохранить раскадровку в проект",async()=>{
          save.disabled=true;
          try{await onSavePlan(normalizedPlan(plan));status.textContent="Раскадровка сохранена в проект на устройстве.";}
          catch{status.textContent="Не удалось сохранить раскадровку. Проверьте проект и поля плана.";}
          finally{save.disabled=false;}
        });panel.append(save);
      }

      if(runFilm)panel.append(filmResults);
      renderTotals();
    }
    budget.addEventListener("input",changed);
    async function loadCatalog(){try{const r=await fetch(PATH,{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw Error();catalog=await r.json();status.textContent=catalog.prompt_available?"Создание плана использует один текстовый запрос Flash. Резерв "+money(catalog.director_reserve||5000)+". Медиа не заказываются.":"ИИ-режиссёр недоступен, генерация плана отключена.";planButton.disabled=!catalog.prompt_available||busy;renderTotals()}catch{catalog=null;status.textContent="Не удалось загрузить цены и доступность. Платные запросы отключены.";planButton.disabled=true;}}
    async function createPlan(){
      if(busy||filmBusy||!catalog?.prompt_available||idea.value.trim().length<5)return;
      const current=typeof getBudget==="function"?getBudget():null;
      if(current&&(current.closed||current.running||(current.limit!==null&&current.reserved+(catalog.director_reserve||5000)>current.limit))){
        status.textContent="Есть незавершённая задача или недостаточно резерва.";return;
      }
      if(!window.confirm("Создать сценарий через Flash? Резерв "+money(catalog.director_reserve||5000)+". Медиа не будут созданы."))return;
      busy=true;planButton.disabled=true;approval=null;renderTotals();status.textContent="Создаём план…";
      try {
        const r=await fetch(PATH+"/prompt",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Velia-Request":"1"},body:JSON.stringify({request_id:crypto.randomUUID(),model:"director",idea:idea.value.trim(),settings:{shot_count:Number(count.value)}})});
        const data=await r.json();if(!r.ok||!Array.isArray(data.shots)||!data.music)throw Error("plan_failed");
        planButton.className="chip";plan=normalizedPlan({title:data.title,script:data.script,shots:data.shots.map(s=>({...s,image:true,video:true,resolution:"720p"})),music:{...data.music,enabled:false,duration:30}});
        status.textContent="План готов. "+(Number.isSafeInteger(data.actual_cost)?"Списано за план "+money(data.actual_cost):Number.isSafeInteger(data.estimated_cost)?"Оценка стоимости плана "+money(data.estimated_cost):"Фактическая цена плана пока неизвестна.");
        renderPlan();changed();
      }catch{status.textContent="Не удалось создать план. Повторного автоматического запроса не будет.";}
      finally{busy=false;planButton.disabled=!catalog?.prompt_available;renderTotals();if(typeof onRefresh==="function")try{await onRefresh()}catch{}}
    }
    planButton=button("Создать сценарий",createPlan);planButton.disabled=true;planButton.className="primary";
    container.append(heading,intro,label("Идея",idea),label("Количество сцен",count),planButton,status,panel);
    loadCatalog();
    return {stopFilm(){stopRequested=true;},getPlan:()=>plan?structuredClone(plan):null,restorePlan(value){
      if(busy||filmBusy)throw Error("director_busy");
      const restored=normalizedPlan(value);plan=restored;approval=null;renderPlan();
      status.textContent="Раскадровка загружена с устройства. Подтвердите бюджет заново.";
      return structuredClone(restored);
    }};
  }
  root.VeliaMediaDirector={mount,estimate,normalizedPlan,filmQuote,executeFilm};
})(globalThis);

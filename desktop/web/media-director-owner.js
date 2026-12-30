/* Private owner studio: one explicit paid text-plan request, never paid media generation. */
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
  function mount(container,{onUseScene,onUseMusic,onPlanChange,onSavePlan,getBudget,onRefresh}={}) {
    if(!container) throw Error("director_container_required");
    const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
    const button=(text,fn)=>{const b=el("button",text,"chip");b.type="button";b.addEventListener("click",fn);return b};
    const label=(text,input)=>{const l=el("label",text);l.append(input);return l};
    const textinput=(value,max,changed,area=false)=>{const x=el(area?"textarea":"input");if(!area)x.type="text";x.maxLength=max;x.value=value;x.addEventListener("input",()=>changed(x.value));return x};
    const select=(options,value,changed)=>{const x=el("select");for(const [id,name] of Object.entries(options)){const o=el("option",name);o.value=id;x.append(o)}x.value=String(value);x.addEventListener("change",()=>changed(x.value));return x};
    const check=(text,value,changed)=>{const x=el("input");x.type="checkbox";x.checked=value;x.addEventListener("change",()=>changed(x.checked));const l=label(text,x);l.className="toggle-row";return l};
    container.replaceChildren();
    const heading=el("h2","ИИ-режиссёр"), intro=el("p","Одна идея превращается в сценарий, раскадровку и музыкальный план. Ни один кадр не создаётся автоматически.","notice");
    const idea=el("textarea");idea.maxLength=1800;idea.placeholder="Например, короткий рекламный фильм о кофе в космосе";
    let catalog=null, plan=null, busy=false, approval=null;
    const count=select({2:"2 сцены",3:"3 сцены",4:"4 сцены",5:"5 сцен"},3,()=>{});
    const status=el("p","Проверяем доступность Flash…","notice"), panel=el("div"), totals=el("p","", "notice"), budget=el("input");budget.type="number";budget.min="0";budget.max="10";budget.step="0.01";budget.inputMode="decimal";budget.value="1";
    const approvalStatus=el("p","","notice");
    let approve,planButton;
    function changed(){approval=null;renderTotals();if(plan&&onPlanChange)onPlanChange(structuredClone(plan));}
    function renderTotals(){
      const quote=estimate(plan,catalog), cap=Math.round(Number(budget.value)*1000000);
      totals.textContent=quote?"Оценка всех выбранных кадров и музыки: "+money(quote.estimate)+" · резерв "+money(quote.reserve)+" (без стоимости сценария)":"Оценка недоступна.";
      const valid=quote&&Number.isSafeInteger(cap)&&cap>0&&cap<=10000000&&quote.reserve<=cap;
      if(approve)approve.disabled=!valid||busy;
      approvalStatus.textContent=approval?"Бюджет плана подтверждён. Генерация каждого элемента остаётся отдельным ручным действием.":valid?"Подтвердите резерв, чтобы открыть передачу промптов в генераторы.":"Уменьшите число кадров или увеличьте допустимый резерв.";
      for(const b of panel.querySelectorAll("[data-handoff]"))b.disabled=!approval||busy||b.dataset.enabled!=="yes";
    }
    async function handoff(kind, shot,animateCurrent=false){
      if(busy||!approval||!plan)return;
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
      panel.append(el("p","Для каждой сцены: сначала создайте картинку, затем оживите её промптом видео из этой сцены. Можно также создать отдельное видео напрямую. Скачайте или сохраните полученные материалы для монтажа.","notice"));
      panel.append(label("Название",textinput(plan.title,100,v=>{plan.title=v;changed()})),label("Сценарий",textinput(plan.script,650,v=>{plan.script=v;changed()},true)));
      plan.shots.forEach((shot,i)=>{
        const card=el("section","","card");card.append(el("h3","Кадр "+(i+1)));
        card.append(label("Название",textinput(shot.title,80,v=>{shot.title=v;changed()})),label("Промпт картинки",textinput(shot.image_prompt,400,v=>{shot.image_prompt=v;changed()},true)),label("Промпт видео",textinput(shot.video_prompt,400,v=>{shot.video_prompt=v;changed()},true)));
        card.append(check("Создать кадр (Ming)",shot.image,v=>{shot.image=v;renderPlan();changed()}),check("Оживить / создать видео (P-Video)",shot.video,v=>{shot.video=v;renderPlan();changed()}),label("Длительность",select({5:"5 сек",10:"10 сек"},shot.duration,v=>{shot.duration=Number(v);changed()})),label("Качество",select({"720p":"720p","1080p":"1080p"},shot.resolution,v=>{shot.resolution=v;changed()})));
        for(const [kind,title] of [["image","В картинки"],["video","В видео"]]){
          const b=button(title,()=>handoff(kind,shot));b.dataset.handoff="yes";b.dataset.enabled=shot[kind]?"yes":"no";card.append(b);
        }
        const animate=button("Оживить текущую картинку",()=>handoff("video",shot,true));animate.dataset.handoff="yes";animate.dataset.enabled=shot.video?"yes":"no";card.append(animate);
        panel.append(card);
      });
      const m=plan.music, card=el("section","","card");card.append(el("h3","Оригинальная музыка"),check("Добавить музыкальное сопровождение",m.enabled,v=>{m.enabled=v;renderPlan();changed()}),label("Музыкальное настроение",textinput(m.description,300,v=>{m.description=v;changed()},true)),label("Жанр",select(genres,m.genre,v=>{m.genre=v;changed()})),label("Настроение",select(moods,m.mood,v=>{m.mood=v;changed()})),label("Тема",select(themes,m.theme,v=>{m.theme=v;changed()})),label("Длительность",select({30:"30 сек",60:"1 мин",120:"2 мин"},m.duration,v=>{m.duration=Number(v);changed()})));
      const b=button("В музыку",()=>handoff("music"));b.dataset.handoff="yes";b.dataset.enabled=m.enabled?"yes":"no";card.append(b);panel.append(card);
      panel.append(totals,label("Допустимый резерв плана, USD",budget));
      approve=button("Подтвердить бюджет плана",()=>{const quote=estimate(plan,catalog);if(!quote||quote.reserve>Math.round(Number(budget.value)*1000000))return;approval=quote;renderTotals()});panel.append(approve,approvalStatus);
      if(typeof onSavePlan==="function"){
        const save=button("Сохранить раскадровку в проект",async()=>{
          save.disabled=true;
          try{await onSavePlan(normalizedPlan(plan));status.textContent="Раскадровка сохранена в проект на устройстве.";}
          catch{status.textContent="Не удалось сохранить раскадровку. Проверьте проект и поля плана.";}
          finally{save.disabled=false;}
        });panel.append(save);
      }
      renderTotals();
    }
    budget.addEventListener("input",changed);
    async function loadCatalog(){try{const r=await fetch(PATH,{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw Error();catalog=await r.json();status.textContent=catalog.prompt_available?"Создание плана использует один текстовый запрос Flash. Резерв "+money(catalog.director_reserve||5000)+". Медиа не заказываются.":"ИИ-режиссёр недоступен, генерация плана отключена.";planButton.disabled=!catalog.prompt_available||busy;renderTotals()}catch{catalog=null;status.textContent="Не удалось загрузить цены и доступность. Платные запросы отключены.";planButton.disabled=true;}}
    async function createPlan(){
      if(busy||!catalog?.prompt_available||idea.value.trim().length<5)return;
      const current=typeof getBudget==="function"?getBudget():null;
      if(current&&(current.closed||current.running||(current.limit!==null&&current.reserved+(catalog.director_reserve||5000)>current.limit))){
        status.textContent="Есть незавершённая задача или недостаточно резерва.";return;
      }
      if(!window.confirm("Создать сценарий через Flash? Резерв "+money(catalog.director_reserve||5000)+". Медиа не будут созданы."))return;
      busy=true;planButton.disabled=true;approval=null;renderTotals();status.textContent="Создаём план…";
      try {
        const r=await fetch(PATH+"/prompt",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Velia-Request":"1"},body:JSON.stringify({request_id:crypto.randomUUID(),model:"director",idea:idea.value.trim(),settings:{shot_count:Number(count.value)}})});
        const data=await r.json();if(!r.ok||!Array.isArray(data.shots)||!data.music)throw Error("plan_failed");
        plan=normalizedPlan({title:data.title,script:data.script,shots:data.shots.map(s=>({...s,image:true,video:true,resolution:"720p"})),music:{...data.music,enabled:true,duration:30}});
        status.textContent="План готов. "+(Number.isSafeInteger(data.actual_cost)?"Списано за план "+money(data.actual_cost):Number.isSafeInteger(data.estimated_cost)?"Оценка стоимости плана "+money(data.estimated_cost):"Фактическая цена плана пока неизвестна.");
        renderPlan();changed();
      }catch{status.textContent="Не удалось создать план. Повторного автоматического запроса не будет.";}
      finally{busy=false;planButton.disabled=!catalog?.prompt_available;renderTotals();if(typeof onRefresh==="function")try{await onRefresh()}catch{}}
    }
    planButton=button("Создать сценарий",createPlan);planButton.disabled=true;
    container.append(heading,intro,label("Идея",idea),label("Количество сцен",count),planButton,status,panel);
    loadCatalog();
    return {getPlan:()=>plan?structuredClone(plan):null,restorePlan(value){
      if(busy)throw Error("director_busy");
      const restored=normalizedPlan(value);plan=restored;approval=null;renderPlan();
      status.textContent="Раскадровка загружена с устройства. Подтвердите бюджет заново.";
      return structuredClone(restored);
    }};
  }
  root.VeliaMediaDirector={mount,estimate,normalizedPlan};
})(globalThis);

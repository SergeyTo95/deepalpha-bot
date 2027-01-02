/* Private owner studio: editable storyboard and explicitly approved sequential film. */
(function (root) {
  "use strict";
  const PATH = "/web-api/v1/media-pilot";
  const MAX_SCENES=35, MAX_FULL_RESERVE=30000000;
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
  function similarText(a,b){
    const words=x=>new Set(String(x).toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)||[]);
    const x=words(a),y=words(b);if(!x.size||!y.size)return 0;
    const overlap=[...x].filter(w=>y.has(w)).length;
    return overlap/(x.size+y.size-overlap);
  }
  function normalizedPlan(v) {
    const isPlain=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
    const shape=(x,keys)=>isPlain(x)&&Object.keys(x).sort().join("|")===keys.slice().sort().join("|");
    const text=(x,max)=>typeof x==="string"&&x.trim().length>0&&x.length<=max&&!/[\u0000-\u0008\u000b-\u001f]/.test(x)&&!/(?:https?:\/\/|www\.)/i.test(x);
    const fail=()=>{throw Error("invalid_local_director_plan")};
    if(!shape(v,["title","script","shots","music"])||!text(v.title,100)||!text(v.script,6000)||!Array.isArray(v.shots)||v.shots.length<2||v.shots.length>MAX_SCENES)fail();
    const shots=v.shots.map(s=>{
      if(!shape(s,["title","image_prompt","video_prompt","duration","image","video","resolution"])||!text(s.title,80)||!text(s.image_prompt,400)||!text(s.video_prompt,400)||![5,10].includes(s.duration)||!["720p","1080p"].includes(s.resolution)||typeof s.image!=="boolean"||typeof s.video!=="boolean")fail();
      return {...s};
    });
    const m=v.music;
    if(!shape(m,["description","genre","mood","theme","duration","enabled"])||!text(m.description,300)||!Object.hasOwn(genres,m.genre)||!Object.hasOwn(moods,m.mood)||!Object.hasOwn(themes,m.theme)||typeof m.enabled!=="boolean"||![30,60,120].includes(m.duration))fail();
    if(typeof m.genre!=="string"||typeof m.mood!=="string"||typeof m.theme!=="string")fail();
    return {title:v.title,script:v.script,shots,music:{...m}};
  }
  function filmQuote(plan,catalog,format="16:9",draft=false,phased=false){
    try {
      plan=normalizedPlan(plan);
      if(!["16:9","9:16"].includes(format)||typeof draft!=="boolean"||plan.shots.some(s=>!s.image||!s.video||s.image_prompt.trim().length<5||s.video_prompt.trim().length<5)||!catalog.available||catalog.budget_closed)return null;
      const image=catalog.models.find(x=>x.id==="pimage");
      const options=draft?catalog.video_draft_options:catalog.video_options;
      let ops=plan.shots.flatMap((shot,i)=>{
        const video=options.find(x=>x.model==="pvideo"&&x.duration===shot.duration&&x.resolution===shot.resolution&&x.fps===24&&(!draft||x.draft===true));
        const q=(model,kind,prompt,x)=>{if(!x||!Number.isSafeInteger(x.estimate)||!Number.isSafeInteger(x.reserve)||x.estimate<0||x.reserve<x.estimate||x.reserve<=0)throw Error("no_quote");return {model,kind,prompt,estimate:x.estimate,reserve:x.reserve,scene:i};};
        return [q("pimage","image",shot.image_prompt+(phased?" Natural anatomy, no extra limbs, no text, logos, signs or watermarks. New composition and pose; reference conveys character styling only.":""),image),{...q("pvideo","video",shot.video_prompt+(phased?" Maintain source character and clothing. Natural, physically plausible movement, stable anatomy, no additional limbs, letters, overlays or logos. One continuous shot.":""),video),duration:shot.duration,resolution:shot.resolution,fps:24,draft}];
      });
      if(phased)ops.sort((a,b)=>Number(a.kind==="video")-Number(b.kind==="video"));
      return {format,draft,...(phased?{phased:true}:{}),ops,estimate:ops.reduce((n,x)=>n+x.estimate,0),reserve:ops.reduce((n,x)=>n+x.reserve,0)};
    }catch{return null;}
  }
  // Run only the frozen approved plan. Re-fetch before every POST; no replay or implicit fallback.
  async function executeFilm({plan,approved,getCatalog,generate,prepare,stopped=()=>false,onAsset=()=>{},onStep=()=>{},completedAssets=[],through=null,replaceScene=null}){
    const frozen=normalizedPlan(plan),quote=structuredClone(approved),assets=[],images=new Map();
    let anchor=null,totalBytes=0;
    if(!quote||!Array.isArray(quote.ops))throw Error("no_approval");
    const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
    // Only resume from an exact successful prefix retained in this tab.
    if(!Array.isArray(completedAssets)||completedAssets.length>quote.ops.length)throw Error("invalid_resume");
    for(const [j,asset] of completedAssets.entries()){
      const op=quote.ops[j],settings=asset?.meta?.settings;
      if(asset?.kind!==op.kind||asset.meta?.scene!==op.scene||!asset.blob?.size||settings?.model!==op.model||settings?.prompt!==op.prompt||settings?.aspect_ratio!==quote.format||op.kind==="video"&&(settings.duration!==op.duration||settings.resolution!==op.resolution||settings.draft!==op.draft))throw Error("invalid_resume");
      totalBytes+=asset.blob.size;assets.push(asset);
      if(op.kind==="image"){images.set(op.scene,asset.blob);if(!anchor)anchor=asset.blob;}
    }
    const memoryCap=(frozen.shots.length>5?640:160)*1024*1024;
    if(totalBytes>memoryCap)throw Error("film_memory_limit");
    const boundary=quote.phased?frozen.shots.length:quote.ops.length;
    if(quote.phased&&(!Number.isSafeInteger(through)||![boundary,quote.ops.length].includes(through)))throw Error("phase_required");
    if(quote.phased&&through===quote.ops.length&&completedAssets.length<boundary)throw Error("storyboard_required");
    if(replaceScene!==null&&(!quote.phased||completedAssets.length!==boundary||!Number.isSafeInteger(replaceScene)||replaceScene<0||replaceScene>=boundary||through!==boundary))throw Error("invalid_replace");
    const end=quote.phased?through:quote.ops.length;
    for(let j=replaceScene??completedAssets.length;j<(replaceScene!==null?replaceScene+1:end);j++){
      if(stopped())return {state:"stopped",assets};
      const op=quote.ops[j],data={model:op.model,prompt:op.prompt,aspect_ratio:quote.format};
      if(op.kind==="image"&&anchor&&op.scene!==0)data.reference_images=[await prepare(anchor,null)];
      if(op.kind==="video"){
        const image=images.get(op.scene);if(!image)throw Error("missing_scene_image");
        Object.assign(data,{source_image:await prepare(image,quote.format),duration:op.duration,resolution:op.resolution,fps:op.fps,scene_audio:false});
        if(op.draft)data.draft=true;
      }
      if(stopped())return {state:"stopped",assets};
      const current=await getCatalog(),latest=filmQuote(frozen,current,quote.format,quote.draft,!!quote.phased);
      if(!latest||!same(latest,quote))throw Error("quote_changed");
      const remaining=quote.ops.slice(j,replaceScene!==null?j+1:end).reduce((n,x)=>n+x.reserve,0);
      if(current.jobs?.some(x=>x.state==="running")||current.limit!==null&&(!Number.isSafeInteger(current.limit)||!Number.isSafeInteger(current.reserved)||current.reserved+remaining>current.limit))throw Error("budget_unavailable");
      if(stopped())return {state:"stopped",assets};
      onStep(op);
      const id=crypto.randomUUID();
      const blob=await generate({...data,request_id:id,confirmed_estimate:op.estimate,confirmed_reserve:op.reserve});
      const valid=op.kind==="image"?["image/png","image/jpeg","image/webp"].includes(blob?.type):blob?.type==="video/mp4";
      if(!valid||!blob.size)throw Error("invalid_scene_result");
      totalBytes+=blob.size;
      const asset={id,kind:op.kind,name:frozen.shots[op.scene].title,blob,qualitySource:op.kind==='video'?images.get(op.scene):op.scene===0?null:anchor,meta:{assetId:id,settings:{model:op.model,prompt:op.prompt,aspect_ratio:quote.format,...(op.kind==="video"?{duration:op.duration,resolution:op.resolution,fps:op.fps,draft:op.draft,scene_audio:false}:{})},scene:op.scene,sourceRequired:op.kind==="video"||op.scene!==0&&Boolean(anchor)}};
      if(op.kind==="image"){images.set(op.scene,blob);if(!anchor)anchor=blob;}
      if(replaceScene!==null){totalBytes-=assets[j].blob.size;assets[j]=asset;}else assets.push(asset);onAsset(asset,replaceScene);
      if(totalBytes>memoryCap)throw Error("film_memory_limit");
    }
    return {state:stopped()?"stopped":quote.phased&&end===boundary?"storyboard":"ready",assets};
  }
  function mount(container,{onUseScene,onUseMusic,onPlanChange,onSavePlan,getBudget,onRefresh,runFilm,onFilmMontage,onSaveAsset,onReviewAsset,reviewFrames,getMusicAssets,onCreateMusic,analyzeMusic}={}) {
    if(!container) throw Error("director_container_required");
    const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
    const button=(text,fn)=>{const b=el("button",text,"chip");b.type="button";b.addEventListener("click",fn);return b};
    const label=(text,input)=>{const l=el("label",text);input.setAttribute("aria-label",text);l.append(input);return l};
    const textinput=(value,max,changed,area=false)=>{const x=el(area?"textarea":"input");if(!area)x.type="text";x.maxLength=max;x.value=value;x.addEventListener("input",()=>changed(x.value));return x};
    const select=(options,value,changed)=>{const x=el("select");for(const [id,name] of Object.entries(options)){const o=el("option",name);o.value=id;x.append(o)}x.value=String(value);x.addEventListener("change",()=>changed(x.value));return x};
    const check=(text,value,changed)=>{const x=el("input");x.type="checkbox";x.checked=value;x.addEventListener("change",()=>changed(x.checked));const l=label(text,x);l.className="toggle-row";return l};
    container.replaceChildren();
    const heading=el("h2","Фильм из одной идеи"), intro=el("p","Создай сценарий, проверь сцены, затем запусти создание фильма. До подтверждения общего резерва медиа не заказываются.","notice");
    const idea=el("textarea");idea.maxLength=1800;idea.placeholder="Например, короткий рекламный фильм о кофе в космосе";
    let catalog=null, plan=null, busy=false, approval=null, filmBusy=false, stopRequested=false, filmAssets=[], urls=[];
    let track=null,analysis=null,analysisBusy=false,trackRevision=0,clipPlan=null,planMode="film",runClip=null,musicAssets=[],runRecord=null,restoredFull=false;
    let partialPlan=null,frameCards=new Map(),frameReviews=new Map();
    const canResumePlan=()=>isClip()&&partialPlan?.revision===trackRevision&&partialPlan.original===idea.value.trim()&&(partialPlan.parts>0||!!partialPlan.outline);
    const clipEnabled=typeof analyzeMusic==="function"&&typeof getMusicAssets==="function";
    const mode=select({film:"Фильм",clip:"Музыкальный клип"},"film",()=>{updateMode();});
    const clipTarget=select({full:"Вся песня (до 5 минут)",15:"15 секунд",30:"30 секунд",45:"45 секунд"},"full",()=>{if(track)void setTrack(track,analysis?.start||0);});
    const clipPanel=el("section",undefined,"card"),clipStatus=el("p","Выбери музыку.","notice"),trackLabel=el("p","Музыка не выбрана.","notice");
    const trackPick=select({"":"Выбрать трек из студии"},"",id=>{const a=musicAssets.find(x=>String(x.id)===id);if(a)void setTrack(a);else void setTrack(null);});
    const trackFile=el("input");trackFile.type="file";trackFile.accept="audio/mpeg,audio/wav,audio/x-wav,audio/mp4,audio/ogg,audio/webm,.mp3,.wav,.m4a,.ogg,.webm";trackFile.hidden=true;
    const upload=button("Загрузить свою музыку",()=>trackFile.click());
    const makeMusic=button("Создать оригинальную музыку",async()=>{try{await onCreateMusic?.({description:"",duration:clipTarget.value==="full"?180:Number(clipTarget.value)<=30?30:60,instrumental:true,genre:"cinematic",mood:"uplifting",theme:"none"});}catch(e){clipStatus.textContent=e.message||"Музыка пока недоступна.";}});
    const refreshMusic=button("Обновить список",()=>refreshTracks());
    const previewMusic=el("audio");previewMusic.controls=true;previewMusic.hidden=true;previewMusic.style.cssText="display:block;width:100%;max-width:100%;";trackLabel.style.overflowWrap="anywhere";
    let musicUrl=null;
    const usePosition=button("Начать клип с позиции плеера",()=>{if(track&&analysis&&clipTarget.value!=="full")void setTrack(track,Math.min(295,previewMusic.currentTime||0));});
    usePosition.hidden=true;

    trackFile.addEventListener("change",()=>{const f=trackFile.files?.[0];trackFile.value="";if(f){const ext=f.name.split(".").pop().toLowerCase(),mime=({"mp3":"audio/mpeg","wav":"audio/wav","m4a":"audio/mp4","ogg":"audio/ogg","webm":"audio/webm"})[ext];const blob=(!f.type||f.type==="audio/mp3")&&mime?f.slice(0,f.size,mime):f;void setTrack({id:crypto.randomUUID(),kind:"music",name:f.name,blob});}});
    clipPanel.append(el("h3","1. Музыка"),label("Из студии",trackPick),upload,makeMusic,refreshMusic,el("small","Если создаёшь новый трек, нажми «Создать клип» на его результате."),trackFile,trackLabel,previewMusic,usePosition,label("Длительность клипа",clipTarget),clipStatus);
    const isClip=()=>clipEnabled&&mode.value==="clip";
    async function refreshTracks(){
      try{musicAssets=(await getMusicAssets()).filter(a=>a?.kind==="music"&&a.blob instanceof Blob);
        trackPick.replaceChildren(new Option("Выбрать трек из студии",""),...musicAssets.map(a=>new Option(a.name,String(a.id))));
        trackPick.value=track&&musicAssets.some(a=>a.id===track.id)?String(track.id):"";
      }catch{clipStatus.textContent="Не удалось открыть музыку студии. Можно загрузить свой файл.";}
    }
    function updateMode(){
      const c=isClip();approval=null;clipPanel.hidden=!c;count.parentElement.hidden=c;
      heading.textContent=c?"Музыкальный клип":"Фильм из одной идеи";
      intro.textContent=c?"Выбери трек или создай оригинальную музыку, опиши идею клипа. Велия анализирует ритм локально и предлагает сцены.":"Создай сценарий, проверь сцены, затем запусти создание фильма. До подтверждения общего резерва медиа не заказываются.";
      idea.placeholder=c?"Опиши историю клипа: героев, сюжет, вступление, кульминацию и финал. Например, ночной город, светящиеся машины, кинематографичная история": "Например, короткий рекламный фильм о кофе в космосе";
      if(c){filmFormat.value="9:16";if(!plan||planMode!=="clip")budget.value="5";budget.max="30";void refreshTracks();}else{budget.max="10";if(Number(budget.value)>10)budget.value="10";}
      if(plan)renderPlan();else renderTotals();
    }
    async function setTrack(asset,start=0){
      if(busy||filmBusy)return;
      const revision=++trackRevision;
      track=asset;approval=null;partialPlan=null;analysis=null;analysisBusy=!!asset;trackPick.value=asset&&musicAssets.some(a=>a.id===asset.id)?String(asset.id):"";
      if(musicUrl)URL.revokeObjectURL(musicUrl);musicUrl=null;previewMusic.removeAttribute("src");previewMusic.hidden=true;usePosition.hidden=true;
      trackLabel.textContent=asset?asset.name:"Музыка не выбрана.";
      clipStatus.textContent=asset?"Анализирую ритм и динамику на устройстве…":"Выбери музыку.";
      renderTotals();
      if(!asset)return;
      try{const result=await analyzeMusic(asset,clipTarget.value==="full"?"full":Number(clipTarget.value),start);if(revision!==trackRevision)return;
        analysis=result;musicUrl=URL.createObjectURL(asset.blob);previewMusic.addEventListener("loadedmetadata",()=>{if(revision===trackRevision&&result.start>0)previewMusic.currentTime=result.start;},{once:true});
        previewMusic.src=musicUrl;previewMusic.hidden=false;usePosition.hidden=result.full;
        clipStatus.textContent=(result.full?"Весь трек · "+result.length.toFixed(1)+" сек · "+result.chapters.length+" частей сценария":"Фрагмент "+result.start.toFixed(1)+"–"+(result.start+result.length).toFixed(1)+" сек")+" · "+result.beats.length+" ритмических акцентов. В Flash передаются только общие характеристики, не аудио.";
      }catch(e){if(revision===trackRevision)clipStatus.textContent=e.message||"Не удалось анализировать музыку.";}
      finally{if(revision===trackRevision){analysisBusy=false;renderTotals();}}
    }
    function clipValid(){return !isClip()||!!track&&!!analysis&&!analysisBusy&&clipPlan?.revision===trackRevision;}
    function sceneCount(){return Math.min(5,Math.max(2,Math.ceil(analysis.length/9)));}
    function budgetLimit(){return isClip()&&analysis?.full?MAX_FULL_RESERVE:10000000;}

    const count=select({2:"2 сцены",3:"3 сцены",4:"4 сцены",5:"5 сцен"},3,()=>{});
    const status=el("p","Проверяем доступность Flash…","notice"), panel=el("div"), totals=el("p","", "notice"), budget=el("input");budget.type="number";budget.min="0";budget.max="10";budget.step="0.01";budget.inputMode="decimal";budget.value="1";
    const approvalStatus=el("p","","notice");
    let approve,planButton,filmButton;
    const filmPanel=el("section",undefined,"card"),filmTotals=el("p","","notice"),filmStatus=el("p","","notice"),filmResults=el("div");
    const filmFormat=select({"16:9":"Горизонтально 16:9","9:16":"Вертикально 9:16"},"16:9",renderTotals);
    const filmQuality=select({standard:"Обычное качество",draft:"Черновик (экономия)"},"standard",renderTotals);
    const clipResolution=select({"720p":"HD · экономно","1080p":"Full HD · высокая детализация"},"720p",v=>{if(plan&&planMode==="clip"){for(const shot of plan.shots)shot.resolution=v;renderPlan();changed();}});

    const aiReview=button("Проверить кадры ИИ",checkFrames);aiReview.hidden=true;
    const stop=button("Остановить после текущего запроса",()=>{stopRequested=true;stop.disabled=true;filmStatus.textContent="Останавливаем после текущего запроса. Готовые материалы останутся здесь."});
    stop.hidden=true;
    const montage=button("Собрать фильм",async()=>{try{await onFilmMontage(filmAssets.filter(a=>a.kind==="video"),filmAssets.find(a=>a.kind==="video")?.meta.settings.aspect_ratio,runClip);}catch(e){filmStatus.textContent=e.message||"Не удалось открыть монтаж.";}});
    montage.hidden=true;montage.className="primary";
    function showAsset(asset,replaced=null){
      if(replaced!==null){filmAssets[replaced]=asset;const oldCard=frameCards.get(replaced);if(oldCard?.dataset.mediaUrl){URL.revokeObjectURL(oldCard.dataset.mediaUrl);urls=urls.filter(u=>u!==oldCard.dataset.mediaUrl);}oldCard?.remove();if(replaced===0){frameReviews.clear();for(const c of frameCards.values())c.querySelector("[data-frame-status]")?.replaceChildren();}}else filmAssets.push(asset);
      const card=el("section",undefined,"card"),url=URL.createObjectURL(asset.blob);urls.push(url);card.dataset.mediaUrl=url;
      const media=el(asset.kind==="video"?"video":"img");if(asset.kind==="video")media.preload="none";else media.loading="lazy";media.src=url;media.style.cssText="display:block;max-width:100%;max-height:280px;object-fit:contain;margin:8px auto;border-radius:12px;";
      if(asset.kind==="video"){media.controls=true;media.playsInline=true;media.preload="none";}else {media.alt=asset.name;media.loading="lazy";}
      const dl=el("a","Скачать","download");dl.href=url;dl.download="velia-scene-"+(asset.meta.scene+1)+"-"+asset.kind+"."+({"image/png":"png","image/jpeg":"jpg","image/webp":"webp","video/mp4":"mp4"}[asset.blob.type]);
      card.append(el("h3",(asset.meta.scene+1)+". "+asset.name+" · "+(asset.kind==="video"?"Видео":"Кадр")),media,dl);
      if(onSaveAsset){const save=button("Сохранить в проект",async()=>{save.disabled=true;try{await onSaveAsset(asset);save.textContent="Сохранено";}catch(e){filmStatus.textContent=e.message||"Не удалось сохранить.";save.disabled=false;}});card.append(save);}
      if(onReviewAsset){const review=button("Проверить качество",()=>{if(filmBusy)return;try{onReviewAsset(asset)}catch(e){filmStatus.textContent=e.message||"Не удалось открыть результат."}});review.disabled=filmBusy;card.append(review);}
      if(asset.kind==="image"){const retry=button("Пересоздать кадр",()=>replaceFrame(asset.meta.scene));retry.dataset.frameRetry="yes";const qc=el("p","","notice");qc.dataset.frameStatus="yes";card.append(retry,qc);frameCards.set(asset.meta.scene,card);const following=[...filmResults.children].find(c=>Number(c.dataset.imageScene)>asset.meta.scene);card.dataset.imageScene=String(asset.meta.scene);if(following)filmResults.insertBefore(card,following);else filmResults.append(card);}else filmResults.append(card);
    }
    function filmLock(){
      for(const item of panel.querySelectorAll("input,textarea,select,button"))item.disabled=filmBusy;
      for(const item of [idea,count,planButton,mode,clipTarget,trackPick,upload,makeMusic,refreshMusic,usePosition])item.disabled=filmBusy||item===planButton&&!catalog?.prompt_available;
      stop.hidden=!filmBusy;stop.disabled=!filmBusy||stopRequested;
      // Download links remain available while processing. Montage only after film settles.
      montage.hidden=filmBusy||!filmAssets.some(a=>a.kind==="video")||Boolean(runClip)&&filmAssets.filter(a=>a.kind==="video").length!==(runRecord?.quote.ops.length/2);
      for(const b of filmResults.querySelectorAll("[data-frame-retry]"))b.disabled=filmBusy||!runRecord?.quote.phased||filmAssets.length!==runRecord.quote.ops.length/2;
    }
    function canResume(quote){
      const identity=q=>q&&JSON.stringify({format:q.format,draft:q.draft,phased:q.phased,ops:q.ops.map(({estimate,reserve,...op})=>op)});
      return !!runRecord&&!!quote&&filmAssets.length>0&&filmAssets.length<quote.ops.length&&runRecord.mode===mode.value&&(!isClip()||runRecord.revision===trackRevision)&&identity(runRecord.quote)===identity(quote);
    }
    async function startFilm(){
      if(filmBusy||busy||!plan||!runFilm||planMode!==mode.value||!clipValid())return;
      const frozen=normalizedPlan(plan),quote=filmQuote(frozen,catalog,filmFormat.value,filmQuality.value==="draft",true),cap=Math.round(Number(budget.value)*1000000);
      if(!quote||quote.reserve>cap||!Number.isSafeInteger(cap)||cap<=0||cap>budgetLimit()||isClip()&&frozen.shots.reduce((t,s)=>t+s.duration,0)<analysis.length)return;
      const resume=canResume(quote),start=resume?filmAssets.length:0,through=start<frozen.shots.length?frozen.shots.length:quote.ops.length,remaining=quote.ops.slice(start,through);
      const estimateRemaining=remaining.reduce((n,x)=>n+x.estimate,0),reserveRemaining=remaining.reduce((n,x)=>n+x.reserve,0);
      if(filmAssets.length&&!resume&&!window.confirm("Новый запуск заменит результаты этого запуска на экране. Скачайте или сохраните нужные файлы заранее. Продолжить?"))return;
      if(!window.confirm((through===frozen.shots.length?(resume?"Продолжить создание кадров? ":"Создать раскадровку? ")+"Видео пока не заказываются. ":"Подтверждаешь все кадры? Проверь руки, лица, надписи, одежду и различие сцен; даже после оценки ИИ. Только после подтверждения создаются видео. ")+"Оценка "+money(estimateRemaining)+"; резерв "+money(reserveRemaining)+". Кадры передаются DeepInfra для генерации. "+(resume?"Неудачный запрос мог быть оплачен. ":"")+"Оставь вкладку открытой. Начать?"))return;
      if(!resume){runClip=isClip()?{music:track,analysis:structuredClone(analysis)}:null;runRecord={mode:mode.value,revision:trackRevision,quote:structuredClone(quote)};for(const u of urls)URL.revokeObjectURL(u);urls=[];filmAssets=[];frameCards.clear();frameReviews.clear();filmResults.replaceChildren();}
      if(resume)runRecord.quote=structuredClone(quote);
      montage.textContent=runClip?"Собрать клип в такт":"Собрать фильм";
      filmBusy=true;stopRequested=false;approval=null;filmLock();renderTotals();
      try{
        const result=await runFilm({plan:frozen,approved:quote,completedAssets:resume?[...filmAssets]:[],through,stopped:()=>stopRequested,onAsset:showAsset,onStep:op=>filmStatus.textContent="Сцена "+(op.scene+1)+"/"+frozen.shots.length+" · "+(op.kind==="image"?"создаём кадр":"оживляем кадр")+"… Оставь вкладку открытой."});
        filmStatus.textContent=result.state==="storyboard"?"Раскадровка готова. Проверь каждый кадр: анатомия, надписи, внешность и разнообразие сцен. Плохой кадр можно пересоздать отдельно. Видео ещё не заказаны.":result.state==="ready"?(runClip?"Все сцены готовы. Собери клип в такт музыке.":"Все сцены готовы. Проверьте и соберите фильм в монтаже."):"Остановлено. Готовые сцены доступны для скачивания."+ (runClip?.analysis.full?" Для полного клипа нужны все сцены.":"");
      }catch(e){filmStatus.textContent=({quote_changed:"Цены изменились. Запуск остановлен, подтвердите новый резерв после обновления.",budget_unavailable:"Запуск остановлен: недостаточно резерва или есть незавершённый запрос.",film_memory_limit:"Достигнут лимит памяти. Скачайте готовые сцены."})[e.message]||"Создание остановлено: "+(e.message||"ошибка")+" Повтора не будет; готовые материалы сохранены на экране.";}
      finally{filmBusy=false;filmLock();await loadCatalog();renderTotals();}
    }
    async function checkFrames(){
      if(filmBusy||busy||!reviewFrames||!catalog?.quality_available||!runRecord?.quote.phased)return;
      const images=filmAssets.filter(a=>a.kind==="image");
      if(images.length!==runRecord.quote.ops.length/2||images.length!==filmAssets.length)return;
      const pending=images.filter(a=>!frameReviews.has(a.id));
      const reserve=catalog.quality_reserve*pending.length;
      if(!pending.length||!Number.isSafeInteger(reserve)||reserve<=0)return;
      if(!window.confirm("Проверить "+pending.length+" кадров через ИИ DeepInfra? Отправляются уменьшенные кадры и референс стиля, без музыки. Резерв "+money(reserve)+". Это приблизительный контроль, не гарантия."))return;
      filmBusy=true;stopRequested=false;filmLock();renderTotals();
      try{
        await reviewFrames({frames:pending,anchor:images[0],reserve:catalog.quality_reserve,stopped:()=>stopRequested,onResult:(asset,result)=>{
          const labels={consistency:"Стиль",lettering:"Надписи",artifacts:"Анатомия и объекты"};
          const parts=Object.entries(labels).map(([k,label])=>{const x=result[k];if(!x||!["match","difference","uncertain"].includes(x.status))throw Error("invalid_quality_result");return label+": "+(x.status==="match"?"OK":x.status==="difference"?"проверь":"не уверен");});
          frameReviews.set(asset.id,result);const c=frameCards.get(asset.meta.scene)?.querySelector("[data-frame-status]");if(c)c.textContent=parts.join(" · ");
        }});
        filmStatus.textContent=(stopRequested?"Проверка остановлена. ":"Проверка кадров завершена. ")+"Просмотри замечания; неудачные кадры можно пересоздать. Видео не заказаны.";
      }catch(e){filmStatus.textContent="Проверка остановлена: "+e.message+". Готовые оценки сохранены, автоматических повторов нет.";}
      finally{filmBusy=false;filmLock();await loadCatalog();renderTotals();}
    }
    async function replaceFrame(scene){
      if(filmBusy||busy||!plan||!runRecord||!clipValid())return;
      const frozen=normalizedPlan(plan),quote=filmQuote(frozen,catalog,filmFormat.value,filmQuality.value==="draft",true);
      if(!canResume(quote)||filmAssets.length!==frozen.shots.length)return;
      const op=quote.ops[scene];
      if(!op||op.kind!=="image"||!window.confirm("Пересоздать только кадр "+(scene+1)+"? Оценка "+money(op.estimate)+"; резерв "+money(op.reserve)+". Остальные кадры сохранятся."))return;
      filmBusy=true;stopRequested=false;filmLock();renderTotals();
      try{await runFilm({plan:frozen,approved:quote,completedAssets:[...filmAssets],through:frozen.shots.length,replaceScene:scene,stopped:()=>stopRequested,onAsset:showAsset,onStep:()=>filmStatus.textContent="Пересоздаём кадр "+(scene+1)+"…"});filmStatus.textContent="Проверь новый кадр перед созданием видео.";}
      catch(e){filmStatus.textContent="Кадр не заменён: "+e.message+". Старый результат сохранён.";}
      finally{filmBusy=false;filmLock();await loadCatalog();renderTotals();}
    }
    function changed(){approval=null;renderTotals();if(plan&&onPlanChange)onPlanChange(structuredClone(plan));}
    function renderTotals(){
      const fq=filmQuote(plan,catalog,filmFormat.value,filmQuality.value==="draft",true),fcap=Math.round(Number(budget.value)*1000000);
      budget.max=String(budgetLimit()/1000000);
      const clip=isClip(),validPlan=planMode===mode.value&&clipValid();
      const fqReady=canResume(fq)&&filmAssets.length===plan.shots.length;
      aiReview.hidden=!reviewFrames||!fqReady||!catalog?.quality_available;
      aiReview.disabled=busy||filmBusy||filmAssets.every(a=>frameReviews.has(a.id));
      aiReview.textContent="Проверить кадры ИИ · резерв "+money((catalog?.quality_reserve||0)*filmAssets.filter(a=>a.kind==="image"&&!frameReviews.has(a.id)).length);
      const enough=!clip||!!analysis&&plan?.shots?.reduce((t,s)=>t+s.duration,0)>=analysis.length;
      filmTotals.textContent=!validPlan?"Создай сценарий для выбранного режима и трека.":!enough?"Увеличь суммарную длительность сцен.":fq?"Оценка "+(clip?"клипа ":"фильма ")+money(fq.estimate)+" · общий резерв "+money(fq.reserve)+(fq.reserve>fcap?" · Увеличь допустимый резерв или выбери HD/черновик.":"")+(canResume(fq)?" · осталось "+money(fq.ops.slice(filmAssets.length).reduce((n,x)=>n+x.reserve,0))+" резерва":"")+(clip?" · монтаж и выбранная музыка без новых списаний.":" · без музыки."):"Нужны кадр и видео в каждой сцене и доступные цены.";
      if(clipEnabled){
        planButton.disabled=busy||filmBusy||!catalog?.prompt_available||clip&&(!analysis||analysisBusy);
        planButton.textContent=clip?(canResumePlan()?"Продолжить сценарий":"Сценарий под музыку"):"Создать сценарий";
        if(filmButton)filmButton.textContent=canResume(fq)?(filmAssets.length<plan.shots.length?"Продолжить кадры":"Подтвердить кадры и создать видео"):"Создать раскадровку";
        for(const item of [mode,clipTarget,trackPick,upload,makeMusic,refreshMusic,usePosition])item.disabled=busy||filmBusy||analysisBusy;
      }
      if(filmButton)filmButton.disabled=busy||filmBusy||!validPlan||!enough||!fq||!Number.isSafeInteger(fcap)||fcap<=0||fcap>budgetLimit()||fq.reserve>fcap;
      const quote=estimate(plan,catalog), cap=Math.round(Number(budget.value)*1000000);
      totals.textContent=quote?"Оценка всех выбранных кадров и музыки: "+money(quote.estimate)+" · резерв "+money(quote.reserve)+" (без стоимости сценария)":"Оценка недоступна.";
      const valid=quote&&Number.isSafeInteger(cap)&&cap>0&&cap<=budgetLimit()&&quote.reserve<=cap;
      if(approve)approve.disabled=!valid||!validPlan||busy||filmBusy;
      approvalStatus.textContent=approval?"Бюджет плана подтверждён. Генерация каждого элемента остаётся отдельным ручным действием.":valid?"Подтвердите резерв, чтобы открыть передачу промптов в генераторы.":"Уменьшите число кадров или увеличьте допустимый резерв.";
      for(const b of panel.querySelectorAll("[data-handoff]"))b.disabled=!approval||!validPlan||busy||filmBusy||b.dataset.enabled!=="yes";
    }
    async function handoff(kind, shot,animateCurrent=false){
      if(busy||filmBusy||!approval||!plan||planMode!==mode.value||!clipValid())return;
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
      panel.append(label("Название",textinput(plan.title,100,v=>{plan.title=v;changed()})),label("Сценарий",textinput(plan.script,6000,v=>{plan.script=v;changed()},true)));
      if(runFilm){
        filmButton=button(isClip()?"Создать клип":"Создать фильм",startFilm);filmButton.className="primary";montage.className="primary";
        if(filmAssets.length)filmLock();
        const bindPlan=button("Использовать сохранённый сценарий с этой музыкой",()=>{if(!isClip()||!analysis||analysisBusy||!restoredFull||plan.shots.reduce((n,s)=>n+s.duration,0)<analysis.length)return;clipPlan={revision:trackRevision};restoredFull=false;bindPlan.hidden=true;renderTotals();});bindPlan.hidden=!restoredFull||!isClip();
        filmPanel.replaceChildren(bindPlan,el("p",isClip()?"Сначала раскадровка, затем по отдельному подтверждению видео. Каждая сцена генерируется без звука. Весь трек монтируется под найденные акценты без повторного заказа музыки. Точность ритма приблизительная; синхронизация губ не предусмотрена. Экспорт Full HD; детализация зависит от исходных сцен. Для длинных клипов оставь вкладку открытой.":"Для каждой сцены P-Image создаёт кадр, P-Video оживляет его. Первый кадр помогает сохранять визуальное единство, но точное совпадение не гарантируется. Музыку можно добавить позже в монтаже.", "notice"),label(isClip()?"Формат клипа":"Формат фильма",filmFormat),label("Режим видео",filmQuality),...(isClip()?[label("Качество исходных сцен",clipResolution)]:[]),filmTotals,label("Максимальный резерв, USD",budget),filmButton,aiReview,stop,filmStatus,montage);
        panel.append(filmPanel);
      }
      const manual=el("details",undefined,"card");manual.append(el("summary",isClip()?"Сценарий и тонкие настройки":"Ручная генерация и музыкальный план"));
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
      const b=button("В музыку",()=>handoff("music"));b.dataset.handoff="yes";b.dataset.enabled=m.enabled?"yes":"no";card.append(b);if(!isClip())manual.append(card);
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
    idea.addEventListener("input",()=>{if(!busy){if(partialPlan&&partialPlan.original!==idea.value.trim())partialPlan=null;renderTotals();}});
    async function loadCatalog(){try{const r=await fetch(PATH,{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw Error();catalog=await r.json();status.textContent=catalog.prompt_available?"Создание плана использует Flash. Резерв за часть "+money(catalog.director_reserve||5000)+". Медиа не заказываются.":"ИИ-режиссёр недоступен, генерация плана отключена.";planButton.disabled=!catalog.prompt_available||busy;renderTotals()}catch{catalog=null;status.textContent="Не удалось загрузить цены и доступность. Платные запросы отключены.";planButton.disabled=true;}}
    async function createPlan(){
      if(busy||filmBusy||!catalog?.prompt_available||idea.value.trim().length<5||isClip()&&(!analysis||analysisBusy))return;
      const clip=isClip(),revision=trackRevision,snapshot=clip?structuredClone(analysis):null;
      const chapters=clip&&snapshot.full?snapshot.chapters:[{start:0,end:clip?snapshot.length:0,shots:clip?sceneCount():Number(count.value),energy:snapshot?.energy,onsets:snapshot?.beats.length}];
      const original=idea.value.trim(),resume=clip&&canResumePlan(),completed=resume?partialPlan.parts:0;
      const needsOutline=chapters.length>1&&!(resume&&partialPlan.outline),requests=chapters.length-completed+Number(needsOutline);
      const perRequest=catalog.director_reserve||5000,totalReserve=perRequest*requests;
      const current=typeof getBudget==="function"?getBudget():null;
      if(current&&(current.closed||current.running||(current.limit!==null&&current.reserved+totalReserve>current.limit))){
        status.textContent="Есть незавершённая задача или недостаточно резерва.";return;
      }
      if(!window.confirm((resume?"Продолжить сценарий с готовых частей? Неудачный запрос мог быть оплачен. ":"Создать сценарий через Flash? ")+requests+" текстовых запросов, общий резерв "+money(totalReserve)+". Медиа не будут созданы."))return;
      const saved=resume?partialPlan:null;
      const shots=saved?[...saved.shots]:[],scripts=saved?[...saved.scripts]:[];
      let first=saved?.first??null,actual=saved?.actual??0,costKnown=saved?.costKnown??true,previous=saved?.previous??"",parts=completed,outline=saved?.outline??null;
      if(!resume)partialPlan=null;
      if(clip)clipPlan=null;
      busy=true;planButton.disabled=true;approval=null;idea.disabled=true;renderTotals();status.textContent="Создаём план…";
      try {
        const request=async settings=>{
          const r=await fetch(PATH+"/prompt",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Velia-Request":"1"},body:JSON.stringify({request_id:crypto.randomUUID(),model:"director",idea:original,settings})});
          let data;try{data=await r.json();}catch{throw Error("prompt_provider_error");}
          if(!r.ok)throw Error(typeof data?.error==="string"?data.error:"prompt_provider_error");
          if(Number.isSafeInteger(data.actual_cost))actual+=data.actual_cost;else costKnown=false;
          return data;
        };
        const checkpoint=()=>{if(clip)partialPlan={revision,original,parts,shots:[...shots],scripts:[...scripts],first,actual,costKnown,previous,outline};};
        if(needsOutline){
          status.textContent="Режиссёр: создаём единый сюжет и образ героев…";
          const data=await request({shot_count:chapters.length,outline:chapters.map(c=>({seconds:Math.max(5,Math.min(45,Math.floor(c.end-c.start))),energy:c.energy}))});
          const v=normalizedPlan({title:data.title,script:data.script,shots:data.shots.map(s=>({...s,image:true,video:true,resolution:"720p"})),music:{...data.music,enabled:false,duration:30}});
          if(v.shots.length!==chapters.length||v.shots.some((x,i)=>v.shots.slice(0,i).some(y=>similarText(x.image_prompt,y.image_prompt)>=.78)))throw Error("duplicate_chapter");
          outline=v;checkpoint();
        }
        for(const [index,c] of chapters.entries()){
          if(index<completed)continue;
          status.textContent="Сценарий: часть "+(index+1)+"/"+chapters.length+"…";
          const requestSettings={shot_count:c.shots,...(clip?{clip:{seconds:Math.max(5,Math.min(45,Math.floor(c.end-c.start))),energy:c.energy,onsets:Math.min(205,c.onsets)},...(chapters.length>1?{chapter:{index:index+1,total:chapters.length,continuity:previous.slice(-400),assignment:(outline.shots[index].image_prompt+"; "+outline.shots[index].video_prompt).slice(0,550),style:outline.script.slice(0,650),earlier:shots.map(s=>s.title).join("; ").slice(-1000)}}:{})}:{})};
          const data=await request(requestSettings);
          if(!Array.isArray(data.shots)||data.shots.length!==c.shots||!data.music)throw Error("invalid_prompt_result");
          const part=normalizedPlan({title:data.title,script:data.script,shots:data.shots.map(s=>({...s,...(clip?{duration:c.end-c.start<=c.shots*5?5:10}:{}),image:true,video:true,resolution:clip?clipResolution.value:"720p"})),music:{...data.music,enabled:false,duration:30}});
          if(clip&&(scripts.some(old=>similarText(old,part.script)>=.72)||part.shots.some(x=>shots.some(y=>similarText(x.image_prompt,y.image_prompt)>=.85)))){checkpoint();throw Error("duplicate_chapter");}
          if(!first)first=part;shots.push(...part.shots);scripts.push(part.script);previous=part.script+"; last shot: "+part.shots.at(-1).title;
          parts=index+1;checkpoint();
        }
        const script=chapters.length===1?first.script:scripts.map((v,i)=>(i+1)+". "+Math.round(chapters[i].start)+"–"+Math.round(chapters[i].end)+" сек · "+v).join("\n").slice(0,6000);
        plan=normalizedPlan({...first,...(outline?{title:outline.title}:{}),script,shots:clip?shots.map(s=>({...s,resolution:clipResolution.value})):shots});
        planMode=clip?"clip":"film";clipPlan=clip?{revision}:null;restoredFull=false;partialPlan=null;
        status.textContent="План готов · "+shots.length+" сцен. "+(costKnown?"Списано за план "+money(actual):"Фактическая цена плана пока неизвестна.");
        renderPlan();changed();
      }catch(e){
        const reason=({duplicate_chapter:"Режиссёр обнаружил повтор сюжета. Повтори только эту часть.",invalid_prompt_result:"Flash вернул некорректный сценарий.",invalid_local_director_plan:"Некорректная структура сценария.",prompt_provider_error:"Flash временно не ответил корректно.",prompt_unavailable:"Flash недоступен.",provider_price_exceeded:"Цена ответа превысила резерв.",prompt_privacy_blocked:"Запрос остановлен проверкой приватности."})[e.message]||"Не удалось завершить сценарий.";
        status.textContent=reason+" "+(clip&&(parts>0||outline)&&parts<chapters.length?parts+" из "+chapters.length+" частей готовы. Нажми «Продолжить сценарий», чтобы не повторять готовые части. ":"Можно повторить вручную. ")+"Медиа не заказаны.";
        // The complete plan (if final assembly failed) cannot be resumed as an
        // empty request; discard only that invalid checkpoint.
        if(parts===chapters.length)partialPlan=null;
      }
      finally{busy=false;idea.disabled=false;planButton.disabled=!catalog?.prompt_available;renderTotals();if(typeof onRefresh==="function")try{await onRefresh()}catch{}}
    }
    planButton=button("Создать сценарий",createPlan);planButton.disabled=true;planButton.className="primary";
    container.append(heading,intro);
    if(clipEnabled){container.append(label("Режим",mode),clipPanel);clipPanel.hidden=true;}
    container.append(label("Идея",idea),label("Количество сцен",count),planButton,status,panel);
    loadCatalog();
    return {stopFilm(){stopRequested=true;if(musicUrl)URL.revokeObjectURL(musicUrl);},refreshTracks(){if(isClip())return refreshTracks();},async openClip(asset){if(!clipEnabled||busy||filmBusy)throw Error("Киностудия занята.");mode.value="clip";updateMode();await setTrack(asset);},getPlan:()=>plan?structuredClone(plan):null,restorePlan(value){
      if(busy||filmBusy)throw Error("director_busy");
      const restored=normalizedPlan(value);restoredFull=restored.shots.length>5;mode.value=restoredFull?"clip":"film";planMode=mode.value;clipPlan=null;plan=restored;approval=null;updateMode();renderPlan();
      status.textContent=restoredFull?"Раскадровка загружена. Выбери трек и нажми «Использовать сохранённый сценарий с этой музыкой»; цена проверяется заново.":"Раскадровка загружена с устройства. Подтвердите бюджет заново.";
      return structuredClone(restored);
    }};
  }
  root.VeliaMediaDirector={mount,estimate,normalizedPlan,filmQuote,executeFilm,similarText};
})(globalThis);

import {cinemaVoices,synthesizeCinemaLine} from './cinema-voice.mjs';
import {cinemaEnabled,cinemaPath,timecode,timeline,canRender,referenceKey,videoPreviewPath} from './cinema-core.mjs';

const BASE='studio/cinema/projects';
const el=(tag,value,cls)=>{
  const n=document.createElement(tag);
  if(value!==undefined&&value!==null)n.textContent=String(value);
  if(cls)n.className=cls;return n;
};
function button(label,handler,primary=false){
  const b=el('button',label,primary?'feature-primary':'cinema-button');
  b.type='button';b.onclick=handler;return b;
}
function field(label,input){
  const n=el('label',null,'cinema-field');n.append(el('span',label),input);return n;
}
const labels={planned:'Запланирована',requested:'Запрос записан',pending:'В очереди',completed:'Готово',error:'Ошибка'};
const statusLabel=s=>labels[s]||'Неизвестно';
const card=(title)=>{const n=el('section',null,'cinema-card');n.append(el('h3',title));return n;};

export async function mountCinema(parent,{request,mediaPath,signal}){
  const root=el('div',null,'cinema-root'),notice=el('p','Проверяю доступ…','cinema-notice');
  notice.setAttribute('role','status');notice.setAttribute('aria-live','polite');
  parent.replaceChildren(root);root.append(notice);
  if(typeof request!=='function'){notice.textContent='Cinema скоро появится.';return;}
  const call=(path,options={})=>request(path,{...options,signal});
  const live=()=>!signal.aborted;
  let access;
  try{access=await call('studio/status');}
  catch(error){if(live())notice.textContent=error.status===401?'Войди в VELIA.':'Cinema пока недоступна.';return;}
  if(!live())return;
  if(!cinemaEnabled(access)){
    const intro=el('section',null,'cinema-hero');
    intro.append(el('span','VELYON CORE · CINEMA','cinema-kicker'),el('h2','От сценария до фильма'),el('p','Сценарии, персонажи, раскадровка и монтажная шкала в одном пространстве.'));
    notice.textContent='Скоро · доступ пока закрыт.';
    root.prepend(intro);return;
  }
  let voiceCatalog=[];
  let projects=[],project=null,sessions=[],session='',musicSessions=[],musicSession='',musicId='',selected='',scriptDraft='',newTitle='',newScript='',creating=false,busy=false;
  const refs=new Map(),previews=new Map();
  const workspace=el('div',null,'cinema-workspace');
  root.append(workspace);
  function tell(message){if(live())notice.textContent=message||'';}
  function locked(value){
    busy=value;workspace.setAttribute('aria-busy',String(value));
    if(value){
      for(const n of workspace.querySelectorAll('button,input,textarea,select')){
        n.dataset.cinemaDisabled=String(n.disabled);n.disabled=true;
      }
    }else{
      for(const n of workspace.querySelectorAll('[data-cinema-disabled]')){
        n.disabled=n.dataset.cinemaDisabled==='true';delete n.dataset.cinemaDisabled;
      }
    }
  }
  async function run(task,{drawAfter=true}={}){
    if(busy||!live())return;locked(true);tell('Выполняю действие…');
    try{await task();if(live()){tell('');if(drawAfter)draw();}}
    catch(error){
      if(!live())return;
      tell(error.status===409?'Данные изменились или запрос уже записан. Обнови проект.':
        error.message||'Не удалось выполнить действие.');
    }finally{if(live())locked(false);}
  }
  async function loadList(){const result=await call(BASE);if(live())projects=result.projects||[];}
  async function loadSessions(){
    const result=await call('studio/sessions?mode=video');
    if(!live())return;sessions=(result.sessions||[]).filter(s=>s.mode==='video');
    if(!sessions.some(s=>s.id===session))session=sessions[0]?.id||'';
    if(access.music?.enabled===true){
      const m=await call('studio/sessions?mode=music');if(!live())return;
      musicSessions=(m.sessions||[]).filter(s=>s.mode==='music');
      if(!musicSessions.some(s=>s.id===musicSession))musicSession=musicSessions[0]?.id||'';
    }
  }
  function acceptProject(value,{preserveDraft=false}={}){
    if(!live()||!value)return;
    const changed=!project||project.id!==value.id||project.revision!==value.revision;
    if(preserveDraft&&changed&&project&&scriptDraft!==project.script)throw Error('На сервере новая версия сценария. Скопируй черновик и открой проект заново.');
    if(changed){refs.clear();previews.clear();musicId='';}
    project=value;creating=false;
    if(!preserveDraft||changed)scriptDraft=value.script;
    const boundSessions=[...new Set(Object.values(value.plan?.casting||{}).filter(x=>x.status==='ready').map(x=>x.session_id))];
    if(boundSessions.length===1&&sessions.some(s=>s.id===boundSessions[0]))session=boundSessions[0];
    if(!(value.plan?.shots||[]).some(s=>s.id===selected))selected=value.plan?.shots?.[0]?.id||'';
  }
  const dirty=()=>!!project&&scriptDraft!==project.script;
  const leaveDraft=()=>!dirty()||window.confirm('Открыть другой проект без сохранения изменений сценария?');
  async function openProject(id){
    const r=await call(cinemaPath(id));acceptProject(r.project);
    await loadList();
  }
  function createForm(){
    const box=card('Новый фильм'),form=el('form',null,'cinema-form');
    const title=el('input');title.maxLength=160;title.required=true;title.value=newTitle;title.placeholder='Название фильма';
    const script=el('textarea');script.maxLength=24000;script.required=true;script.rows=8;script.value=newScript;script.placeholder='Сценарий, события, персонажи и диалоги…';
    title.oninput=()=>{newTitle=title.value;};script.oninput=()=>{newScript=script.value;};
    const submit=el('button','Создать проект','feature-primary');submit.type='submit';
    form.append(field('Название',title),field('Сценарий',script),submit);
    form.onsubmit=e=>{e.preventDefault();run(async()=>{
      const r=await call(BASE,{method:'POST',data:{title:newTitle.trim(),script:newScript.trim()}});
      acceptProject(r.project);newTitle='';newScript='';await loadList();
    });};
    box.append(form);return box;
  }
  function directorPanel(){
    const box=card('ИИ-режиссёр');
    if(access.cinema?.director_enabled!==true){box.append(el('p','Автоматическая режиссура пока закрыта.','cinema-muted'));return box;}
    const idea=el('textarea');idea.rows=4;idea.maxLength=6000;idea.value=project.script.slice(0,6000);
    const style=el('input');style.maxLength=300;style.placeholder='Кинематографичный, научная фантастика…';
    const duration=el('select');
    for(const seconds of [15,30,45,60]){const opt=el('option',seconds+' секунд');opt.value=String(seconds/5);duration.append(opt);}
    duration.value='6';
    const start=button('Подготовить сценарий и сцены',()=>run(async()=>{
      if(dirty())throw Error('Сначала сохрани текущий сценарий.');
      if(!idea.value.trim())throw Error('Опиши идею фильма.');
      if(!window.confirm('Запустить один запрос к ИИ-режиссёру? Он использует текстовую модель и заменит текущий сценарий и план. Клипы в Studio сохранятся.'))return;
      const r=await call(cinemaPath(project.id,'/direct'),{method:'POST',data:{revision:project.revision,confirm:true,idea:idea.value.trim(),style:style.value.trim(),shots:Number(duration.value),language:'ru'}});
      acceptProject(r.project);await loadList();
    }),true);
    markRequiresSaved(start);
    box.append(el('p','ИИ создаёт сценарий, описания персонажей, сцены, диалоги и задание для музыки. Медиа не генерируются автоматически.','cinema-muted'),field('Идея фильма',idea),field('Стиль',style),field('Длительность',duration),start);
    return box;
  }
  async function downloadFilm(musicId,includeDialogue,resolution){
    const response=await fetch('/web-api/v1/features/'+cinemaPath(project.id,'/export'),{
      method:'POST',credentials:'same-origin',cache:'no-store',
      headers:{'Content-Type':'application/json','X-Velia-Request':'1'},
      body:JSON.stringify({revision:project.revision,confirm:true,music_id:musicId||null,include_dialogue:includeDialogue,resolution}),
      signal:AbortSignal.any([signal,AbortSignal.timeout(350000)])
    });
    if(!response.ok||response.headers.get('content-type')?.split(';')[0]!=='video/mp4'){
      throw Error('Не удалось собрать MP4. Проверь готовность клипов и доступность экспорта.');
    }
    const blob=await response.blob();
    if(!live())return;
    if(blob.size===0||blob.size>32*1024*1024)throw Error('Некорректный размер фильма.');
    const url=URL.createObjectURL(blob),link=el('a');
    link.href=url;link.download='VELIA-film.mp4';document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  function exportPanel(){
    const box=card('Финальный монтаж');
    const shots=timeline(project);
    const allReady=shots.length>0&&shots.length<=12&&shots.every(s=>s.status==='completed');
    const music=el('input');music.maxLength=100;music.value=musicId;music.oninput=()=>{musicId=music.value.trim();};music.placeholder='ID готового трека Studio (необязательно)';
    if(project.plan?.music_prompt){
      box.append(el('p','Музыкальное задание: '+project.plan.music_prompt,'cinema-muted'));
      if(access.music?.enabled===true){
        const select=el('select'),empty=el('option','Выбери музыкальную сессию');empty.value='';select.append(empty);
        for(const s of musicSessions){const opt=el('option',s.title||s.id);opt.value=s.id;select.append(opt);}
        select.value=musicSession;select.onchange=()=>{musicSession=select.value;draw();};
        const key=()=>('cinema-music-'+project.id+'-'+project.revision+'-'+musicSession);
        const recover=async()=>{
          const r=await call('studio/sessions/'+encodeURIComponent(musicSession)+'/recover?client_request_id='+encodeURIComponent(key()));
          const g=r.generation;if(g?.status==='completed'&&g.media?.id){musicId=g.media.id;return;}
          throw Error(g?.status==='error'?'Музыкальная генерация завершилась ошибкой.':'Трек пока не готов. Проверь статус позже.');
        };
        const newMusic=button('Новая музыкальная сессия',()=>run(async()=>{
          const r=await call('studio/sessions',{method:'POST',data:{mode:'music',title:project.title.slice(0,90)}});
          await loadSessions();musicSession=r.session?.id||musicSession;
        }));
        const generateMusic=button('Создать инструментальный саундтрек',()=>run(async()=>{
          if(dirty()||!musicSession)throw Error('Сохрани сценарий и выбери музыкальную сессию.');
          const seconds=shots.length*5;
          const supported=(access.music.duration_options_seconds||[]).filter(n=>Number.isInteger(n)&&n>=seconds&&n<=60).sort((a,b)=>a-b);
          if(!supported.length)throw Error('Нет подходящей длительности музыкального движка.');
          if(!window.confirm('Создать один инструментальный трек? Действуют лимиты Studio.'))return;
          const r=await call('studio/sessions/'+encodeURIComponent(musicSession)+'/generate',{method:'POST',key:key(),data:{
            prompt:project.plan.music_prompt,duration_seconds:supported[0],lyrics_mode:'instrumental',lyrics:''
          }});
          if(r.generation?.status==='completed'&&r.generation.media?.id)musicId=r.generation.media.id;
          else if(r.generation?.status==='error')throw Error('Музыкальная генерация завершилась ошибкой.');
        }));
        markRequiresSaved(generateMusic,!musicSession||!shots.length||shots.length>12);
        const check=button('Проверить саундтрек',()=>run(recover));check.disabled=!musicSession;
        box.append(field('Музыкальная сессия',select),newMusic,generateMusic,check);
      }
    }
    const resolution=el('select');
    for(const [id,label] of [['480p','Standard · 864×480'],['1080p','Full HD · 1920×1080 (30 сек)'],['4k','4K · 3840×2160 (15 сек)']]){
      if(id!=='480p'&&access.cinema?.hd_enabled!==true)continue;
      const option=el('option',label);option.value=id;option.disabled=id==='4k'?shots.length>3:id==='1080p'?shots.length>6:false;resolution.append(option);
    }
    const dialogueToggle=el('input');dialogueToggle.type='checkbox';dialogueToggle.checked=shots.some(s=>s.dialogue)&&shots.filter(s=>s.dialogue).every(s=>project.plan.dialogue_audio?.[s.id]);
    const start=button('Собрать и скачать MP4',()=>run(async()=>{
      if(dirty()||!allReady)throw Error('Сначала сохрани сценарий и дождись всех клипов.');
      if(!window.confirm('Собрать готовые клипы в один MP4? Будет использован CPU, новая генерация не запускается.'))return;
      await downloadFilm(music.value.trim(),dialogueToggle.checked,resolution.value);
    }),true);
    markRequiresSaved(start,!allReady||access.cinema?.export_enabled!==true);
    box.append(el('p',access.cinema?.export_enabled===true?'До 12 клипов (60 секунд). Сохраняется звук сцен; готовый трек можно добавить фоном.':'Экспорт пока отключён сервером.','cinema-muted'),field('Разрешение (масштабирование, не AI-апскейл)',resolution),field('Музыкальная дорожка',music),field('Добавить записанные диалоги (все реплики должны быть готовы)',dialogueToggle),start);
    return box;
  }
  function scriptPanel(){
    const box=card('Сценарий'),form=el('form',null,'cinema-form'),input=el('textarea');
    input.rows=8;input.maxLength=24000;input.required=true;input.value=scriptDraft;
    const save=el('button','Сохранить сценарий','feature-primary');save.type='submit';save.disabled=!dirty();
    const hint=el('p','Изменение сценария сбрасывает текущую раскадровку и связи с клипами. Старые клипы остаются в Studio.','cinema-muted');
    input.oninput=()=>{scriptDraft=input.value;save.disabled=!dirty()||!input.value.trim();for(const b of workspace.querySelectorAll('[data-requires-saved]'))b.disabled=dirty()||b.dataset.ineligible==='true';};
    form.onsubmit=e=>{e.preventDefault();if(!dirty())return;
      if(project.plan?.shots?.length&&!window.confirm('Сохранить новую версию и сбросить раскадровку?'))return;
      run(async()=>{const r=await call(cinemaPath(project.id,'/script'),{method:'PUT',data:{revision:project.revision,script:scriptDraft.trim()}});acceptProject(r.project);await loadList();});
    };
    form.append(field('Текст сценария',input),hint,save);box.append(form);
    const imp=el('div',null,'cinema-form'),file=el('input');file.type='file';file.accept='.json,application/json';
    const load=button('Импортировать раскадровку',()=>run(async()=>{
      if(dirty())throw Error('Сначала сохрани сценарий.');
      const f=file.files?.[0];if(!f||f.size>1000000)throw Error('Выбери JSON PenShot размером до 1 МБ.');
      let result;try{result=JSON.parse(await f.text());}catch{throw Error('Файл не является корректным JSON.');}
      if(!live())return;
      if(project.plan?.shots?.length&&!window.confirm('Заменить раскадровку текущей версии?'))return;
      const r=await call(cinemaPath(project.id,'/penshot'),{method:'POST',data:{revision:project.revision,result}});
      acceptProject(r.project);await loadList();
    }),true);
    load.dataset.requiresSaved='1';load.disabled=dirty();
    imp.append(el('h4','Раскадровка PenShot'),el('p','Импорт готового результата SDK. Автоматический вызов режиссёра пока не подключён.','cinema-muted'),field('Файл JSON',file),load);
    box.append(imp);return box;
  }
  function canonicalRef(shot){
    const frame=project?.plan?.scene_frames?.[shot.id];
    if(frame?.status==='ready'&&frame.session_id===session)return frame.reference_id;
    const binding=project?.plan?.casting?.[shot.first_frame_asset_id];
    return binding?.status==='ready'&&binding.session_id===session?binding.reference_id:'';
  }
  function effectiveRef(shot){return canonicalRef(shot)||refs.get(referenceKey(project,session,shot))||'';}
  function assetPanel(){
    const box=card('Персонажи и референсы'),assets=project.plan?.assets||[];
    if(!assets.length){box.append(el('p','После импорта здесь появятся визуальные задания для персонажей и локаций.','cinema-muted'));return box;}
    const grid=el('div',null,'cinema-assets');
    for(const asset of assets){
      const item=el('article',null,'cinema-asset');
      item.append(el('span',asset.view||'Референс','cinema-kicker'),el('strong',asset.id),el('p',asset.prompt));
      if(access.cinema?.cast_enabled===true){
        const binding=project.plan.casting?.[asset.id];
        const state=el('p',binding?.status==='ready'?'Референс сохранён · '+binding.session_id:binding?.status==='running'?'Генерация запрошена':binding?.status==='error'?'Ошибка генерации':'Референс не создан','cinema-muted');
        item.append(state);
        if(binding?.status==='ready'){
          const preview=button('Показать референс',()=>run(async()=>{
            const r=await call(cinemaPath(project.id,'/assets/'+encodeURIComponent(asset.id)+'/preview'));
            const url=mediaPath(r.asset?.content_url);
            if(!url||!url.startsWith('/web-api/v1/features/studio-assets/'))throw Error('Референс недоступен.');
            const image=el('img');image.src=url;image.alt=asset.id;image.loading='lazy';image.className='cinema-reference-preview';item.append(image);preview.disabled=true;
          },{drawAfter:false}));
          item.append(preview);
        }else{
          const generate=button('Создать постоянный референс',()=>run(async()=>{
            if(!session||dirty())throw Error('Сохрани сценарий и выбери видеосессию.');
            if(!window.confirm('Создать одно изображение на собственном GPU? Действуют лимиты Studio.'))return;
            const r=await call(cinemaPath(project.id,'/assets/'+encodeURIComponent(asset.id)+'/generate'),{method:'POST',data:{revision:project.revision,confirm:true,session_id:session}});
            acceptProject(r.project,{preserveDraft:true});
          }));
          markRequiresSaved(generate,!session||!access.enabled||!!binding);item.append(generate);
        }
        const voice=el('select'),empty=el('option','Выбери голос');empty.value='';voice.append(empty);
        for(const v of voiceCatalog){const o=el('option',v.name||v.voiceURI);o.value=v.voiceURI;voice.append(o);}
        voice.value=project.plan.voices?.[asset.id]||'';
        const assign=button('Закрепить голос',()=>run(async()=>{
          if(!voice.value)throw Error('Выбери доступный голос.');
          const r=await call(cinemaPath(project.id,'/assets/'+encodeURIComponent(asset.id)+'/voice'),{method:'PUT',data:{revision:project.revision,voice:voice.value}});
          acceptProject(r.project,{preserveDraft:true});
        }));
        markRequiresSaved(assign,!voiceCatalog.length);item.append(field('Голос персонажа',voice),assign);
      }
      grid.append(item);
    }
    if(access.cinema?.cast_enabled===true){
      const batch=button('Создать все недостающие референсы',()=>run(async()=>{
        if(dirty()||!session)throw Error('Сохрани сценарий и выбери видеосессию.');
        const ids=assets.filter(a=>!project.plan.casting?.[a.id]).slice(0,16).map(a=>a.id);
        if(!ids.length)throw Error('Нет новых референсов для создания.');
        if(!window.confirm('Создать '+ids.length+' изображений на нашем GPU? Действуют лимиты Studio.'))return;
        for(const id of ids){if(!live())break;
          const r=await call(cinemaPath(project.id,'/assets/'+encodeURIComponent(id)+'/generate'),{method:'POST',data:{revision:project.revision,confirm:true,session_id:session}});
          acceptProject(r.project,{preserveDraft:true});
        }
      }));
      markRequiresSaved(batch,!session||!access.enabled||!assets.some(a=>!project.plan.casting?.[a.id]));box.append(batch);
    }
    box.append(grid);return box;
  }
  function markRequiresSaved(b,ineligible=false){b.dataset.requiresSaved='1';b.dataset.ineligible=String(ineligible);b.disabled=dirty()||ineligible;return b;}
  function storyboard(){
    const box=card('Раскадровка и монтажная шкала'),shots=timeline(project);
    if(!shots.length){box.append(el('p','Импортируй план, чтобы увидеть последовательность сцен.','cinema-muted'));return box;}
    const total=shots.at(-1).end,ready=shots.filter(s=>s.status==='completed').length;
    const stats=el('div',null,'cinema-statline');
    stats.append(el('span',shots.length+' сцен'),el('span',timecode(total)+' итоговая длительность клипов'),el('span',ready+' / '+shots.length+' готово'));
    const track=el('ol',null,'cinema-timeline');track.setAttribute('aria-label','Монтажная последовательность');
    for(const shot of shots){
      const item=el('li'),b=button('',()=>{selected=shot.id;draw();});
      b.className='cinema-shot';b.setAttribute('aria-pressed',String(selected===shot.id));
      b.append(el('span','СЦЕНА '+String(shot.index).padStart(2,'0'),'cinema-kicker'),el('strong',timecode(shot.start)+' – '+timecode(shot.end)),el('span',statusLabel(shot.status),'cinema-shot-state'),el('span',shot.prompt,'cinema-shot-prompt'));
      item.append(b);track.append(item);
    }
    box.append(stats,track);
    const shot=shots.find(s=>s.id===selected)||shots[0];selected=shot.id;
    const detail=el('div',null,'cinema-shot-detail');
    detail.append(el('h4','Сцена '+shot.index+' · '+shot.duration+' сек'),el('p',shot.prompt),el('p','Длительность в исходном плане: '+shot.source_duration_seconds+' сек.','cinema-muted'));
    if(shot.dialogue){
      detail.append(el('p','Диалог: '+shot.dialogue,'cinema-muted'));
      if(access.cinema?.cast_enabled===true){
        const voice=project.plan.voices?.[shot.speaker_id],recorded=project.plan.dialogue_audio?.[shot.id];
        detail.append(el('p',recorded?'Озвучено · '+recorded.seconds.toFixed(1)+' сек':voice?'Голос закреплён: '+voice:'Назначь голос говорящему персонажу.','cinema-muted'));
        const speak=button('Озвучить реплику',()=>run(async()=>{
          if(!voice||dirty())throw Error('Сохрани сценарий и закрепи голос.');
          if(!window.confirm('Озвучить одну реплику выбранным голосом?'))return;
          const wav=await synthesizeCinemaLine(shot.dialogue,voice,AbortSignal.any([signal,AbortSignal.timeout(100000)]));
          if(!live())return;
          const r=await call(cinemaPath(project.id,'/shots/'+encodeURIComponent(shot.id)+'/dialogue'),{method:'POST',data:{revision:project.revision,voice,wav_base64:wav}});
          acceptProject(r.project,{preserveDraft:true});
        }));
        markRequiresSaved(speak,!!recorded||!voiceCatalog.some(v=>v.voiceURI===voice));detail.append(speak);
      }
    }
    if(shot.audio_prompt)detail.append(el('p','Звук (заметка режиссёра): '+shot.audio_prompt,'cinema-muted'));
    if(shot.asset_ids?.length)detail.append(el('p','Референсы: '+shot.asset_ids.join(', '),'cinema-muted'));
    if(access.cinema?.scene_frames_enabled===true){
      const frame=project.plan.scene_frames?.[shot.id];
      const ids=shot.asset_ids||[];
      const eligible=ids.length>=1&&ids.length<=3&&ids.every(id=>{
        const a=project.plan.casting?.[id];return a?.status==='ready'&&a.session_id===session;
      });
      const make=button('Создать отдельный кадр сцены',()=>run(async()=>{
        if(dirty()||!eligible)throw Error('Подготовь все референсы сцены в одной видеосессии.');
        if(!window.confirm('Создать один кадр на собственном GPU? Действуют лимиты изображений.'))return;
        const r=await call(cinemaPath(project.id,'/shots/'+encodeURIComponent(shot.id)+'/frame/generate'),{method:'POST',data:{revision:project.revision,session_id:session,confirm:true}});
        acceptProject(r.project,{preserveDraft:true});
      }));
      markRequiresSaved(make,!eligible||!!frame||!!project.renders?.[shot.id]||!access.enabled);
      detail.append(el('p',frame?.status==='ready'?'Индивидуальный кадр сцены сохранён.':frame?.status==='running'?'Кадр создаётся.':frame?.status==='error'?'Ошибка создания кадра.':'Можно создать новый кадр с сохранёнными персонажами.','cinema-muted'),make);
    }
    const render=project.renders?.[shot.id];
    if(render?.request_id&&render?.session_id){
      const load=button('Проверить клип',()=>run(async()=>{
        const g=await call('studio/sessions/'+encodeURIComponent(render.session_id)+'/recover?client_request_id='+encodeURIComponent(render.request_id));
        const url=videoPreviewPath(g.generation?.media?.content_url,mediaPath);
        if(url)previews.set(shot.id,url);
        const r=await call(cinemaPath(project.id));acceptProject(r.project,{preserveDraft:true});
        if(!url){draw();throw Error('Готовый видеофайл пока недоступен. Статус проверен.');}
      }));
      detail.append(load);
    }
    if(previews.has(shot.id)){
      const video=el('video');video.controls=true;video.preload='metadata';video.playsInline=true;video.src=previews.get(shot.id);detail.append(video);
    }
    const controls=el('div',null,'cinema-form'),sessionSelect=el('select');
    const empty=el('option','Выбери видеосессию');empty.value='';sessionSelect.append(empty);
    for(const s of sessions){const o=el('option',s.title||s.id);o.value=s.id;sessionSelect.append(o);}
    sessionSelect.value=session;
    sessionSelect.onchange=()=>{session=sessionSelect.value;draw();};
    const newSession=button('Новая видеосессия',()=>run(async()=>{
      const r=await call('studio/sessions',{method:'POST',data:{mode:'video',title:project.title.slice(0,90)}});
      await loadSessions();session=r.session?.id||session;
    }));
    newSession.disabled=!access.enabled;
    controls.append(field('Видеосессия Studio',sessionSelect),newSession);
    const key=referenceKey(project,session,shot),ref=el('input');ref.maxLength=128;ref.value=effectiveRef(shot);ref.readOnly=!!canonicalRef(shot);ref.placeholder='ID загруженного референса';
    const reference=el('input');reference.type='file';reference.accept='image/png,image/jpeg,image/webp';
    const upload=button('Загрузить первый кадр',()=>run(async()=>{
      if(!session)throw Error('Выбери видеосессию.');
      const f=reference.files?.[0];if(!f||f.size>15*1024*1024||!['image/png','image/jpeg','image/webp'].includes(f.type))throw Error('Выбери PNG, JPEG или WebP до 15 МБ.');
      const r=await call('studio/sessions/'+encodeURIComponent(session)+'/assets',{method:'POST',file:f});
      if(!r.asset?.id)throw Error('Не удалось получить ID референса.');
      refs.set(key,r.asset.id);
    }));
    upload.disabled=!session||!access.enabled||!!canonicalRef(shot);
    controls.append(el('p',shot.first_frame_asset_id?'Обязательный первый кадр: '+shot.first_frame_asset_id:'Первый кадр необязателен.','cinema-muted'),field('Файл референса',reference),upload,field('Референс в текущей видеосессии',ref));
    const renderButton=button('Сгенерировать сцену · 5 сек',()=>run(async()=>{
      if(!canRender({project,shot,session,reference:ref.value.trim(),studioReady:access.enabled,dirty:dirty()}))throw Error('Сначала сохрани сценарий, выбери сессию и добавь обязательный кадр.');
      if(!window.confirm('Запустить одну генерацию видео? Действуют обычные лимиты Studio.'))return;
      await call(cinemaPath(project.id,'/shots/'+encodeURIComponent(shot.id)+'/render'),{method:'POST',data:{revision:project.revision,session_id:session,reference_asset_id:ref.value.trim()||null}});
      const r=await call(cinemaPath(project.id));acceptProject(r.project,{preserveDraft:true});await loadList();
    }),true);
    const sync=()=>{
      const allowed=canRender({project,shot,session,reference:ref.value.trim(),studioReady:access.enabled&&project.plan.scene_frames?.[shot.id]?.status!=='running',dirty:false});
      markRequiresSaved(renderButton,!allowed);
    };
    ref.oninput=()=>{refs.set(key,ref.value.trim());sync();};sync();
    controls.append(renderButton);
    if(!access.enabled)controls.append(el('p','GPU-генерация пока выключена на сервере.','cinema-muted'));
    detail.append(controls);
    const batch=button('Запустить готовые к генерации сцены',()=>run(async()=>{
      if(dirty()||!session)throw Error('Сохрани сценарий и выбери видеосессию.');
      const candidates=timeline(project).filter(s=>s.status==='planned'&&project.plan.scene_frames?.[s.id]?.status!=='running'&&canRender({
        project,shot:s,session,reference:effectiveRef(s),
        studioReady:access.enabled,dirty:false
      })).slice(0,12);
      if(!candidates.length)throw Error('Нет сцен, готовых к генерации. Добавь необходимые референсы.');
      if(!window.confirm('Отправить '+candidates.length+' сцен в Studio? Действуют обычные лимиты генерации.'))return;
      try{
        for(const s of candidates){
          if(!live())break;
          const r=await call(cinemaPath(project.id,'/shots/'+encodeURIComponent(s.id)+'/render'),{
            method:'POST',data:{revision:project.revision,session_id:session,reference_asset_id:effectiveRef(s)||null}
          });
          if(r.attached!==true||r.generation?.status==='error')throw Error('Пакет остановлен: одна из сцен не принята.');
        }
      }finally{
        if(live()){const r=await call(cinemaPath(project.id));acceptProject(r.project,{preserveDraft:true});draw();}
      }
    }));
    markRequiresSaved(batch,!session||!access.enabled);
    box.append(detail,batch,el('p','Пакет отправляет до 12 подготовленных сцен. Сцены без обязательного кадра пропускаются.','cinema-muted'));
    return box;
  }
  function draw(){
    if(!live())return;
    const hero=el('section',null,'cinema-hero'),head=el('div',null,'cinema-hero-head');
    head.append(el('div','VELYON CORE · CINEMA','cinema-kicker'),el('span','Режиссёрская версия','cinema-tag'));
    hero.append(head,el('h2',project&&!creating?project.title:'Твоя киностудия'),el('p',project&&!creating?'Версия '+project.revision+' · рабочее пространство фильма':'Создай сценарий и собери свою историю кадр за кадром.'));
    const layout=el('div',null,'cinema-layout'),aside=card('Кинопроекты'),content=el('div',null,'cinema-content');
    aside.append(button('+ Новый фильм',()=>{if(leaveDraft()){creating=true;draw();}},true));
    for(const p of projects){
      const b=button(p.title,()=>{if(leaveDraft())run(()=>openProject(p.id));});
      b.className='cinema-project';b.setAttribute('aria-pressed',String(!creating&&project?.id===p.id));aside.append(b);
    }
    if(!projects.length)aside.append(el('p','Пока нет проектов.','cinema-muted'));
    if(creating||!project)content.append(createForm());
    else{
      const bar=el('div',null,'cinema-stages');
      const states=project.stages||{};
      for(const [label,stage] of [['Сценарий',states.script],['Материалы',states.assets],['Раскадровка',states.storyboard],['Клипы',states.final]]){
        const item=el('div',null,'cinema-stage');item.append(el('strong',label),el('span',({ready:'Готово',planned:'План',clips_ready:'Клипы готовы',empty:'Ожидает'})[stage]||'Ожидает'));bar.append(item);
      }
      const refresh=button('Обновить статус',()=>run(async()=>{const r=await call(cinemaPath(project.id));acceptProject(r.project,{preserveDraft:true});await loadList();}));
      content.append(bar,refresh,directorPanel(),scriptPanel(),assetPanel(),storyboard(),exportPanel());
    }
    layout.append(aside,content);workspace.replaceChildren(hero,layout);
  }
  try{
    await loadList();if(!live())return;
    if(projects.length)await openProject(projects[0].id);else creating=true;
    if(access.enabled){try{await loadSessions();}catch(error){if(live())tell('Видеосессии недоступны: '+error.message);}}
    if(access.cinema?.cast_enabled===true){try{voiceCatalog=await cinemaVoices(signal);}catch{voiceCatalog=[];}
      const bound=[...new Set(Object.values(project?.plan?.casting||{}).filter(x=>x.status==='ready').map(x=>x.session_id))];
      if(bound.length===1&&sessions.some(s=>s.id===bound[0]))session=bound[0];
    }
    if(live()){if(notice.textContent==='Проверяю доступ…')tell('');draw();}
  }catch(error){if(live())tell(error.message||'Не удалось открыть кинопроекты.');}
}

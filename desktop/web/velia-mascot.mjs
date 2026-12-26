// Original VELIA character. Presentation only: no access to prompts, camera,
// microphone, permissions, user identity, or any network/API.
import {createRibbonShape} from './velia-ribbon-shape.mjs';
import {createPetPreferences,applyPetLook,mountPetStage,mountPetControls,createPetGreeting} from './velia-pet.mjs';

const neutral = ['neutral','', 'Велия рядом'];
export const ambientExpressions=Object.freeze([
 ['neutral','🙂','breathe'],['happy','😊','dance'],['focused','🤔','ponder'],['surprised','😮','hop'],
 ['doubtful','🧐','ponder'],['compassionate','🤍','nod'],['curious','👀','peek'],['playful','😉','dance'],
 ['happy','👋','wave'],['compassionate','🤗','hug'],['neutral','☀️','stretch'],['playful','🙌','high-five'],
 ['curious','🌸','bloom'],['laughing','😄','giggle'],['curious','🫧','bubble'],['compassionate','🫶','heart'],
 ['playful','💫','twirl'],['happy','🎶','sway'],
].map(Object.freeze));
export function ambientGesture(mood){return ambientExpressions.find(([id])=>id===mood)?.[2]||'';}
export function chooseAmbient(previous,random=Math.random){
 const last=ambientExpressions.includes(previous)?previous[2]:ambientGesture(previous);
 // Draw one ticket per movement. Shared dance/ponder faces don't get extra odds.
 const groups=new Map();
 for(const item of ambientExpressions){
   if(item[2]===last)continue;
   const group=groups.get(item[2])||[];group.push(item);groups.set(item[2],group);
 }
 const pick=items=>items[Math.min(items.length-1,Math.floor(random()*items.length))];
 return pick(pick([...groups.values()]));
}

// Two bounded timers alternate, with at most one scheduled at a time.
export function createAmbientLoop({eligible,paint,random=Math.random,setTimer=setTimeout,clearTimer=clearTimeout}){
 const visibleFor=3200;
 let ticket=null,current=null,last=null,seen=false;
 function later(fn,delay){
  const token={id:null};ticket=token;
  token.id=setTimer(()=>{
    if(ticket!==token)return;
    ticket=null;fn();
  },delay);
 }
 function start(){
  if(ticket||current||!eligible())return;
  const delay=seen?ambientRepeatDelay(random):700+random()*550;
  later(()=>{
   if(!eligible())return;
   current=last=chooseAmbient(last,random);seen=true;
   later(()=>{
    current=null;paint(null);start();
   },visibleFor);
   paint(current);
  },delay);
 }
 function sync(){
  if(eligible()){start();return;}
  if(ticket){clearTimer(ticket.id);ticket=null;}
  if(current){current=null;paint(null);}
 }
 return {sync};
}
export function ambientRepeatDelay(random=Math.random){return 8800+random()*8000;}

const categories=Object.freeze({
  chat:neutral, voice:['focused','♫','Голосовой разговор'],
  agent:['focused','✧','Режим Agent'], agents:['focused','✧','ИИ-помощники'],
  work:['focused','✓','Работа'], workbench:['focused','✓','Работа'],
  projects:['focused','✦','Проекты'], autopilot:['focused','✓','Задачи и поручения'],
  deepalpha:['doubtful','↗','DeepAlpha'], finance:['focused','↗','Финансы'],
  research:['focused','⌕','Исследования'], map:['surprised','⌖','Места и маршруты'],
  medical:['compassionate','♡','Здоровье'], tutor:['happy','☺','Обучение'],
  notes:['happy','✎','Заметки'], memory:['focused','✧','Память'],
  pulse:['happy','◷','Напоминания'], today:['happy','◷','Мой день'],
  studio:['happy','☺','Студия'], agentix:['happy','✦','Agentix'],
  plugins:['focused','⊞','Подключения'], guardian:['focused','◇','Безопасность'],
  shared:['happy','✦','Совместная работа'], secretary:['focused','✓','Секретарь'],
  balance:['neutral','◇','Тариф и токены'], profile:['neutral','✧','Профиль'],
});
const phaseReactions=Object.freeze({
  connecting:['focused','…','Велия подключает голос'],
  listening:['focused','◌','Велия слушает'],
  thinking:['focused','…','Велия готовит ответ'],
  speaking:['happy','♫','Велия говорит'],
  paused:['neutral','Ⅱ','Разговор на паузе'],
  error:['doubtful','!','Голосовой разговор требует внимания'],
});
export function mascotPresentation({phase='idle',busy=false,section='chat',agent=false,level=0,ambient=null,signal=null}={}){
  const voice=Object.hasOwn(phaseReactions,phase)?phase:null;
  const category=section==='chat'&&agent?'agent':section;
  const idle=ambientExpressions.find(item=>item===ambient);
  const notice=signal==='notice'?['curious','🔔','Новые уведомления']:null;
  const [expression,reaction,label]=voice?phaseReactions[voice]:busy?phaseReactions.thinking:
    notice?notice:idle?[idle[0],idle[1],'Велия рядом']:(Object.hasOwn(categories,category)?categories[category]:neutral);
  const shape=voice==='speaking'||voice==='listening'||voice==='thinking'?voice:
    !voice&&busy?'thinking':'idle';
  return {phase:shape,expression,reaction,label,gesture:!voice&&!busy?(notice?'peek':idle?idle[2]:''):'',level:shape==='speaking'&&Number.isFinite(level)?Math.min(1,Math.max(0,level)):0};
}

// The badge and accessibility status are immediate; only the character poses
// wait for a stable turn. A short synth buffer or retry shouldn't flip the body.
const poseHold=Object.freeze({idle:320,listening:240,thinking:680,speaking:150});
export function createMascotPoseController(paint,{setTimer=setTimeout,clearTimer=clearTimeout}={}){
  const neutralPose={phase:'idle',expression:'neutral',level:0};
  let shown=neutralPose,latest=neutralPose,pending=null,timer=null;
  const equal=(a,b)=>a&&b&&a.phase===b.phase&&a.expression===b.expression;
  const cancel=()=>{if(timer!==null)clearTimer(timer);timer=null;pending=null;};
  const render=()=>paint({...shown,level:shown.phase==='speaking'&&latest.phase==='speaking'?latest.level:0});
  return {
    update(view){
      latest=view;
      if(equal(view,shown))cancel();
      else if(!equal(view,pending)){
        cancel();pending={phase:view.phase,expression:view.expression};
        const requested=pending,delay=view.phase===shown.phase?180:
          shown.phase==='speaking'&&view.phase==='thinking'?950:(poseHold[view.phase]??320);
        timer=setTimer(()=>{
          // A retargeted callback cannot override the newest request.
          if(requested!==pending)return;
          timer=null;pending=null;shown=requested;render();
        },delay);
      }
      render();
    },
    reset(){
      cancel();shown=latest=neutralPose;render();
    },
  };
}

// Vector reaction marks stay legible even if the device has no emoji font.
const marks=Object.freeze({
  '♫':'M5 10V4l7-2v6 M5 10c0 1.4-4 2.5-4 .6 0-1.2 2.3-2 4-1.7 M12 8c0 1.4-4 2.5-4 .6 0-1.2 2.3-2 4-1.7',
  '✧':'M7 1l1.5 4.5L13 7 8.5 8.5 7 13 5.5 8.5 1 7 5.5 5.5z',
  '✦':'M7 1l1.5 4.5L13 7 8.5 8.5 7 13 5.5 8.5 1 7 5.5 5.5z',
  '✓':'M2 7l3 3 7-7', '↗':'M2 11L11 2 M5 2h6v6',
  '⌕':'M9.5 9.5l3 3 M11 6.3a4.7 4.7 0 1 1-9.4 0 4.7 4.7 0 0 1 9.4 0z',
  '⌖':'M7 1v3m0 6v3M1 7h3m6 0h3 M10 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0z',
  '♡':'M7 12S1 8.5 1 5c0-3 4-3.9 6-.9C9 1.1 13 2 13 5c0 3.5-6 7-6 7z',
  '✎':'M2 12l1-4 7-7 3 3-7 7-4 1z M8 3l3 3',
  '◷':'M12 7a5 5 0 1 1-10 0 5 5 0 0 1 10 0z M7 4v3l2 1',
  '⊞':'M2 2h10v10H2z M7 4v6m-3-3h6', '◇':'M7 1l6 6-6 6-6-6z',
  '◌':'M11 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M7 7h.01',
  '…':'M3 7h.01M7 7h.01M11 7h.01','Ⅱ':'M5 3v8m4-8v8','!':'M7 2v6m0 3h.01',
  '☺':'M5 5h.01M9 5h.01M4 8q3 4 6 0',
});
function addPortrait(root){
  const doc=root.ownerDocument, art=doc.createElement('span'),reaction=doc.createElement('span'),emoji=doc.createElement('span');
  art.className='velia-mascot-art';art.setAttribute('aria-hidden','true');
  reaction.className='velia-mascot-reaction';reaction.setAttribute('aria-hidden','true');
  const svg=doc.createElementNS('http://www.w3.org/2000/svg','svg'),ink=doc.createElementNS(svg.namespaceURI,'path');
  svg.setAttribute('viewBox','0 0 14 14');ink.setAttribute('fill','none');ink.setAttribute('stroke','currentColor');
  ink.setAttribute('stroke-width','1.3');ink.setAttribute('stroke-linecap','round');ink.setAttribute('stroke-linejoin','round');
  svg.append(ink);emoji.className='velia-mascot-emoji velia-emotion-cloud';emoji.hidden=true;reaction.append(svg,emoji);
  const shape=createRibbonShape(art);
  root.replaceChildren(art,reaction);
  const pose=createMascotPoseController(view=>{
    if(root.dataset.pose!==view.phase)root.dataset.pose=view.phase;
    if(root.dataset.expression!==view.expression)root.dataset.expression=view.expression;
    shape.update(view);
  });
  return {reset:pose.reset,update(view){
    if(root.dataset.phase!==view.phase)root.dataset.phase=view.phase;
    const path=marks[view.reaction]||'';
    if(ink.getAttribute('d')!==path)ink.setAttribute('d',path);
    const smilie=ambientExpressions.some(([,face])=>face===view.reaction)||['🎉','😴','🔔','✨'].includes(view.reaction)?view.reaction:'';
    if(emoji.textContent!==smilie)emoji.textContent=smilie;
    if(view.gesture){if(root.dataset.gesture!==view.gesture)root.dataset.gesture=view.gesture;}else if(root.hasAttribute('data-gesture'))delete root.dataset.gesture;
    shape.gesture(view.gesture);
    emoji.hidden=!smilie;svg.style.display=smilie?'none':'';
    reaction.hidden=!path&&!smilie;
    const label=root.classList.contains('velia-mascot-compact')?'Навигатор Велии':view.label;
    if(root.title!==label){root.title=label;root.setAttribute('aria-label',label);}
    pose.update(view);
  }};
}

export function mountVeliaMascot({bar,featureView,onNavigate=()=>{}}={}){
  const noop=()=>{};
  if(!bar)return {voice:noop,busy:noop,agent:noop,mountVoice:noop,mountPetSettings:noop,celebrate:noop,notice:noop};
  const doc=bar.ownerDocument,top=doc.createElement('button');
  top.id='velia-mascot';top.className='velia-mascot velia-mascot-compact';top.type='button';top.setAttribute('aria-haspopup','dialog');top.onclick=()=>{onNavigate();syncIdle();render();};
  let compact;
  try{compact=addPortrait(top);}catch{return {voice:noop,busy:noop,agent:noop,mountVoice:noop,mountPetSettings:noop,celebrate:noop,notice:noop};}
  const label=bar.querySelector('.space-label');bar.insertBefore(top,label);bar.classList.add('has-velia-mascot');
  let modal=null,voiceRoot=null,activePortrait=null,phase='idle',section='chat',busy=false,agent=false,level=0,ambient=null,pageAway=false;
  let storage,session;try{storage=doc.defaultView.localStorage;session=doc.defaultView.sessionStorage;}catch{}
  const greet=createPetGreeting(session);
  const prefs=createPetPreferences(storage);
  const decorate=root=>{applyPetLook(root,prefs.get());let a=root.querySelector(':scope > .velia-pet-accessory');if(!a){a=doc.createElement('span');a.className='velia-pet-accessory';a.setAttribute('aria-hidden','true');root.append(a);}a.textContent=({bow:'🎀',star:'✦',crown:'👑'})[prefs.get().accessory]||'';};
  let homePet=null,settingsPet=null,controls=null,celebration=null,celebrationTimer=null,lastNoticeAt=-Infinity;
  const companionAllowed=()=>prefs.get().enabled&&!pageAway&&!doc.hidden&&!busy&&phase==='idle'&&!['medical','nutrition','finance','deepalpha','voice'].includes(section);
  const ambientAllowed=()=>companionAllowed()&&!agent&&!reduce.matches;
  const reduce=doc.defaultView.matchMedia('(prefers-reduced-motion: reduce)');
  const eligible=()=>ambientAllowed()&&!doc.querySelector('dialog[open]')&&(!homePet||homePet.stage.hidden||!homePet.stage.getClientRects().length);
  const loop=createAmbientLoop({eligible,paint:next=>{ambient=next&&greet()?ambientExpressions.find(x=>x[2]==='wave'):next;render();}});
  const syncIdle=()=>{if(!companionAllowed()&&celebrationTimer!==null){clearTimeout(celebrationTimer);celebrationTimer=null;celebration=null;}loop.sync();homePet?.sync();settingsPet?.sync();};
  const render=()=>{
    const view=mascotPresentation({phase,section,busy,agent,level,ambient:companionAllowed()&&celebration?celebration:eligible()?ambient:null,signal:companionAllowed()&&celebration==='notice'?'notice':null});
    const visible=voiceRoot?.closest('dialog')?.open&&modal?modal:compact;
    if(visible!==activePortrait){activePortrait?.reset();activePortrait=visible;}
    visible.update(view);
  };
  const onSection=()=>{
    const next=featureView&&!featureView.hidden?featureView.querySelector(':scope > .feature-body[data-feature]')?.dataset.feature||'chat':'chat';
    if(next!==section){section=next;syncIdle();render();}
  };
  if(featureView){
    const observer=new MutationObserver(onSection);
    // Inspect only public section identifiers, never descendant chat/content.
    observer.observe(featureView,{attributes:true,attributeFilter:['hidden'],childList:true});
    onSection();
  }
  const visibility=()=>{syncIdle();render();};
  // A dialog may be closed programmatically, not just
  // closed by the mascot. Keep idle motion in sync with native modal state.
  const dialogState=new MutationObserver(records=>{
    if(records.some(r=>r.target.tagName==='DIALOG'))visibility();
  });
  dialogState.observe(doc.body,{subtree:true,attributes:true,attributeFilter:['open']});
  doc.addEventListener('close',e=>{if(e.target?.tagName==='DIALOG')visibility();},true);
  doc.defaultView.addEventListener('pagehide',()=>{pageAway=true;visibility();});
  doc.defaultView.addEventListener('pageshow',()=>{pageAway=false;visibility();});
  doc.addEventListener('visibilitychange',visibility);reduce.addEventListener?.('change',visibility);
  const home=doc.querySelector('.welcome-symbol');
  if(home){
    const original=home.querySelector('img');
    homePet=mountPetStage(home,{makePortrait:addPortrait,prefs,greet,allowed:()=>companionAllowed()&&!doc.querySelector('dialog[open]')&&section==='chat'});
    prefs.subscribe(p=>{if(original)original.hidden=p.enabled;syncIdle();});
    const welcome=home.closest('#welcome');
    if(welcome)new MutationObserver(visibility).observe(welcome,{attributes:true,attributeFilter:['hidden']});
  }
  prefs.subscribe(()=>{decorate(top);if(voiceRoot)decorate(voiceRoot);syncIdle();render();});
  new MutationObserver(()=>{controls?.sync();homePet?.sync();settingsPet?.sync();}).observe(doc.documentElement,{attributes:true,attributeFilter:['lang']});
  syncIdle();render();
  return {
    mountPetSettings(parent){
      if(!parent||settingsPet)return;
      const host=doc.createElement('div');
      settingsPet=mountPetStage(host,{makePortrait:addPortrait,prefs,allowed:()=>companionAllowed()&&Boolean(controls?.panel.open)&&Boolean(parent.closest('dialog')?.open)});
      controls=mountPetControls(parent,prefs,settingsPet);syncIdle();
    },
    celebrate(){
      if(!companionAllowed())return;
      if(homePet?.celebrate()||settingsPet?.celebrate())return;
      celebration=ambientExpressions.find(x=>x[2]==='high-five');
      clearTimeout(celebrationTimer);celebrationTimer=setTimeout(()=>{celebration=null;celebrationTimer=null;render();},3000);render();
    },
    notice(){
      if(!companionAllowed()||celebration||doc.querySelector('dialog[open]')||Date.now()-lastNoticeAt<60000)return;
      lastNoticeAt=Date.now();
      if(homePet?.notice())return;
      celebration='notice';
      clearTimeout(celebrationTimer);celebrationTimer=setTimeout(()=>{celebration=null;celebrationTimer=null;render();},2200);render();
    },
    mountVoice(root){
      try{modal=addPortrait(root);}catch{return;}
      voiceRoot=root;root.classList.add('velia-mascot','velia-mascot-call');decorate(root);render();
    },
    voice(next,value=0){if(phase!==next){phase=next;syncIdle();}level=value;render();},
    busy(value){if(busy!==Boolean(value)){busy=Boolean(value);syncIdle();}render();},
    agent(value){if(agent!==Boolean(value)){agent=Boolean(value);syncIdle();}render();},
  };
}

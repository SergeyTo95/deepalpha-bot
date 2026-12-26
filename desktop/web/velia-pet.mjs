// Original, browser-only companion. No model, network, audio or user content access.
export const PET_PREF_KEY='velia-pet-look-v1';
const choices={
 tone:['original','rose','gold','violet'], accessory:['none','bow','star','crown'],
 character:['gentle','curious','playful']
};
export const defaultPet=Object.freeze({enabled:true,tone:'original',accessory:'none',character:'gentle'});
export function normalizePet(value){
 const source=value&&typeof value==='object'?value:{};
 const result={enabled:source.enabled!==false};
 for(const [key,list] of Object.entries(choices))result[key]=list.includes(source[key])?source[key]:defaultPet[key];
 return result;
}
export function createPetPreferences(storage){
 let value=defaultPet;
 try{value=normalizePet(JSON.parse(storage?.getItem(PET_PREF_KEY)||'null'));}catch{}
 const subscribers=new Set();
 return {get:()=>({...value}),set(next){
  value=normalizePet({...value,...next});
  try{storage?.setItem(PET_PREF_KEY,JSON.stringify(value));}catch{}
  for(const fn of subscribers)fn({...value});
 },subscribe(fn){subscribers.add(fn);fn({...value});return ()=>subscribers.delete(fn);}};
}
export const petPoint=(v)=>Number.isFinite(v)?Math.max(0,Math.min(1,v)):.5;
export const petDelay=(character,random=Math.random)=>({gentle:14000,curious:10500,playful:7500}[character]||14000)+4000*petPoint(random());
const frames={
 rest:['neutral','','breathe'],sleep:['neutral','😴','breathe'],dance:['happy','😊','dance'],wander:['curious','👀','peek'],play:['playful','😉','hop'],
 pet:['compassionate','🤍','hug'],celebrate:['happy','🎉','dance']
};
export function petFrame(action){return frames[action]||frames.rest;}
// At most one timer; events override idle, hidden/inactive state cancels all motion.
export function createPetPlay({eligible,motion=()=>true,preferences,draw,random=Math.random,setTimer=setTimeout,clearTimer=clearTimeout}){
 let timer=null,current=null,x=.5,active=false;
 function cancel(){if(timer){clearTimer(timer.id);timer=null;}}
 function later(fn,ms){const token={id:null};timer=token;token.id=setTimer(()=>{if(timer!==token)return;timer=null;fn();},ms);}
 function paint(action,toy=null){current=action;draw({action,x,toy});}
 function rest(){paint('rest');if(eligible()&&motion())later(wander,petDelay(preferences().character,random));}
 function wander(){
  if(!eligible())return sync();if(!motion())return rest();
  const ticket=petPoint(random()),personality=preferences().character;
  const sleepChance=personality==='gentle'?.28:.15,danceChance=personality==='playful'?.56:.24;
  if(ticket<sleepChance){paint('sleep');later(rest,5000);return;}
  if(ticket>1-danceChance){paint('dance');later(rest,3300);return;}
  x=x<.5?.65+.35*petPoint(random()):.35*petPoint(random());paint('wander');later(rest,3400);
 }
 function sync(){
  if(!eligible()){if(active||timer){cancel();active=false;x=.5;paint('rest');}return;}
  if(active&&(!timer||motion()||current!=='rest'))return;cancel();active=true;rest();
 }
 function act(kind,point){
  if(!eligible())return false;
  cancel();active=true;
  if(kind==='play'){const toy=petPoint(point);x=motion()?toy:.5;paint('play',toy);later(rest,3800);}
  else if(kind==='pet'||kind==='celebrate'){paint(kind);later(rest,3100);}
  else rest();
  return true;
 }
 return {sync,act,get state(){return current;}};
}

const words={
 ru:{title:'Моя Велия',pet:'Погладить Велию',play:'Бросить клубок',hint:'Коснись свободного места или Велии.',enable:'Живой персонаж',tone:'Цвет',accessory:'Аксессуар',character:'Характер',original:'Оригинальный',rose:'Розовый',gold:'Золотой',violet:'Лиловый',none:'Без аксессуара',bow:'Бантик',star:'Звезда',crown:'Корона',gentle:'Спокойная',curious:'Любопытная',playful:'Игривая'},
 en:{title:'My Velia',pet:'Pet Velia',play:'Throw yarn',hint:'Tap a free spot or Velia.',enable:'Live companion',tone:'Colour',accessory:'Accessory',character:'Personality',original:'Original',rose:'Rose',gold:'Gold',violet:'Violet',none:'None',bow:'Bow',star:'Star',crown:'Crown',gentle:'Gentle',curious:'Curious',playful:'Playful'}
};
export function petWords(lang){return words[String(lang||'').toLowerCase().startsWith('ru')?'ru':'en'];}
export function applyPetLook(root,preferences){
 root.dataset.petTone=preferences.tone;root.dataset.petAccessory=preferences.accessory;
}
// Each stage stays bounded to reserved space. It cannot intercept chat, menus or text inputs.
export function mountPetStage(parent,{makePortrait,prefs,allowed,wordsFor=()=>petWords(parent.ownerDocument.documentElement.lang)}){
 const doc=parent.ownerDocument,win=doc.defaultView;
 const stage=doc.createElement('div');stage.className='velia-pet-stage';
 const lane=doc.createElement('div');lane.className='velia-pet-lane';
 const toy=doc.createElement('span');toy.className='velia-pet-toy';toy.textContent='🧶';toy.hidden=true;toy.setAttribute('aria-hidden','true');
 const avatar=doc.createElement('button');avatar.type='button';avatar.className='velia-mascot velia-pet-avatar';
 const portrait=makePortrait(avatar);
 const accessory=doc.createElement('span');accessory.className='velia-pet-accessory';accessory.setAttribute('aria-hidden','true');avatar.append(accessory);
 lane.append(toy,avatar);stage.append(lane);parent.append(stage);
 let inView=false;
 const reduce=win.matchMedia('(prefers-reduced-motion: reduce)');
 const visible=()=>inView&&allowed()&&prefs.get().enabled&&!doc.hidden&&stage.getClientRects().length>0;
 const controller=createPetPlay({eligible:visible,motion:()=>!reduce.matches,preferences:prefs.get,draw({action,x,toy:target}){
  stage.dataset.action=action;lane.style.setProperty('--pet-x',String(x));
  if(target===null)toy.hidden=true;else{toy.hidden=false;toy.style.setProperty('--toy-x',String(target));}
  const [expression,reaction,gesture]=petFrame(action);
  portrait.update({phase:'idle',expression,reaction,label:wordsFor().pet,gesture:action==='rest'?'':gesture,level:0});
  avatar.title=wordsFor().pet;avatar.setAttribute('aria-label',wordsFor().pet);
 }});
 function update(){
  stage.hidden=!prefs.get().enabled;applyPetLook(avatar,prefs.get());
  accessory.textContent=({bow:'🎀',star:'✦',crown:'👑'})[prefs.get().accessory]||'';
  avatar.title=wordsFor().pet;avatar.setAttribute('aria-label',wordsFor().pet);
  controller.sync();
 }
 if(win.IntersectionObserver){const observer=new win.IntersectionObserver(entries=>{inView=entries[0]?.isIntersecting===true;update();});observer.observe(stage);}
 else inView=true;
 avatar.addEventListener('click',()=>controller.act('pet'));
 stage.addEventListener('click',event=>{if(event.target.closest('button'))return;const rect=lane.getBoundingClientRect();controller.act('play',rect.width?(event.clientX-rect.left)/rect.width:.5);});
 prefs.subscribe(update);
 reduce.addEventListener?.('change',()=>{controller.act('rest');update();});
 return {sync:update,play:()=>controller.act('play',.15+.7*Math.random()),celebrate:()=>controller.act('celebrate'),stage};
}

export function mountPetControls(parent,prefs,stage){
 const doc=parent.ownerDocument;
 const panel=doc.createElement('details');panel.className='velia-pet-controls';
 const summary=doc.createElement('summary');panel.append(summary);
 const form=doc.createElement('div');form.className='velia-pet-settings';panel.append(form);
 const enabled=doc.createElement('input');enabled.type='checkbox';
 const toggle=doc.createElement('label'),toggleText=doc.createElement('span');toggle.append(enabled,toggleText);form.append(toggle);
 const fields={};
 for(const [key,values] of Object.entries(choices)){
  const label=doc.createElement('label'),span=doc.createElement('span'),select=doc.createElement('select');
  for(const value of values){const option=doc.createElement('option');option.value=value;select.append(option);}
  select.addEventListener('change',()=>prefs.set({[key]:select.value}));label.append(span,select);form.append(label);fields[key]={span,select};
 }
 const play=doc.createElement('button');play.type='button';play.addEventListener('click',()=>stage.play());
 const hint=doc.createElement('small');form.append(play,hint);
 enabled.addEventListener('change',()=>prefs.set({enabled:enabled.checked}));
 function sync(){
  const p=prefs.get(),w=petWords(doc.documentElement.lang);summary.textContent=w.title;toggleText.textContent=w.enable;enabled.checked=p.enabled;
  for(const [key,{span,select}] of Object.entries(fields)){span.textContent=w[key];for(const option of select.options)option.textContent=w[option.value];select.value=p[key];}
  play.textContent=w.play;play.disabled=!p.enabled;hint.textContent=w.hint;
 }
 prefs.subscribe(sync);panel.addEventListener('toggle',()=>{sync();stage.sync();});
 parent.insertBefore(panel,parent.querySelector('.velia-navigator-results'));form.prepend(stage.stage);
 return {panel,sync};
}

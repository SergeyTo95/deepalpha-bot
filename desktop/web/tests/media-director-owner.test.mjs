import test from 'node:test';
import assert from 'node:assert/strict';
import '../media-director-owner.js';
const {estimate}=globalThis.VeliaMediaDirector;
test('director estimates selected media, including quality and duration, using exact catalog',()=>{
  const catalog={models:[{id:'ming',estimate:10000,reserve:30000}],video_options:[{model:'pvideo',duration:5,resolution:'720p',fps:24,estimate:100000,reserve:200000},{model:'pvideo',duration:10,resolution:'1080p',fps:24,estimate:400000,reserve:800000}],music_options:[{duration:30,estimate:30000,reserve:60000}]};
  const plan={shots:[{image:true,video:true,duration:5,resolution:'720p'},{image:false,video:true,duration:10,resolution:'1080p'}],music:{enabled:true,duration:30}};
  assert.deepEqual(estimate(plan,catalog),{estimate:540000,reserve:1090000});
  plan.shots[1].video=false;
  assert.deepEqual(estimate(plan,catalog),{estimate:140000,reserve:290000});
  plan.music.duration=123;
  assert.equal(estimate(plan,catalog),null);
});
test('validate local storyboard and reject unbounded values, arbitrary preset or extra fields',()=>{
  const {normalizedPlan}=globalThis.VeliaMediaDirector;
  const shot={title:'Кадр',image_prompt:'Warm forest landscape',video_prompt:'Camera moves gently',duration:5,image:true,video:true,resolution:'720p'};
  const plan={title:'Мой проект',script:'Короткая история',shots:[shot,shot],music:{description:'Ambient piano',genre:'ambient',mood:'calm',theme:'nature',enabled:true,duration:30}};
  assert.deepEqual(normalizedPlan(plan),plan);
  assert.notEqual(normalizedPlan(plan).shots[0],shot);
  assert.throws(()=>normalizedPlan({...plan,approval:true}));
  assert.throws(()=>normalizedPlan({...plan,shots:[shot,{...shot,duration:600}]}));
  assert.throws(()=>normalizedPlan({...plan,music:{...plan.music,genre:['ambient']}}));
  assert.throws(()=>normalizedPlan({...plan,shots:[shot,{...shot,image_prompt:'https://example.com'}]}));
});

const {filmQuote,executeFilm}=globalThis.VeliaMediaDirector;
const sample=()=>({title:'A film',script:'A small journey',shots:[1,2].map(i=>({title:'Scene '+i,image_prompt:'Small forest path '+i,video_prompt:'Camera moves gently '+i,duration:5,image:true,video:true,resolution:'720p'})),music:{description:'Ambient piano',genre:'ambient',mood:'calm',theme:'nature',enabled:true,duration:30}});
const tariff=()=>({available:true,budget_closed:false,limit:null,reserved:0,jobs:[],models:[{id:'pimage',estimate:8000,reserve:30000}],video_options:[{model:'pvideo',duration:5,resolution:'720p',fps:24,estimate:100000,reserve:200000}],video_draft_options:[{model:'pvideo',draft:true,duration:5,resolution:'720p',fps:24,estimate:25000,reserve:50000}]});
const simulate=()=>{const sent=[],assets=[];return {sent,assets,generate:async data=>{sent.push(data);return new Blob([data.model],{type:data.model==='pimage'?'image/png':'video/mp4'});},prepare:async (blob,format)=>'fake:'+await blob.text()+':'+format,onAsset:a=>assets.push(a)};};
test('film quote includes every paid image and video, not music, with exact selected draft quote',()=>{
 const standard=filmQuote(sample(),tariff(),'9:16',false),draft=filmQuote(sample(),tariff(),'9:16',true);
 assert.equal(standard.estimate,216000);assert.equal(standard.reserve,460000);
 assert.equal(draft.estimate,66000);assert.equal(draft.reserve,160000);
 const plan=sample();plan.shots[1].image=false;assert.equal(filmQuote(plan,tariff()),null);
 assert.equal(filmQuote(sample(),{...tariff(),video_draft_options:[]},'9:16',true),null);
});
test('film freezes approved inputs; passes exact guard and chains one source/anchor, never music',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff(),'9:16',true),mock=simulate();
 const result=await executeFilm({...mock,plan,approved,getCatalog:async()=>tariff(),onStep:()=>{plan.shots[1].video_prompt='unapproved change';}});
 assert.equal(result.state,'ready');
 assert.deepEqual(mock.sent.map(x=>x.model),['pimage','pvideo','pimage','pvideo']);
 assert.equal(mock.sent[0].aspect_ratio,'9:16');assert.equal(mock.sent[1].source_image,'fake:pimage:9:16');
 assert.deepEqual(mock.sent[2].reference_images,['fake:pimage:null']);
 assert.equal(mock.sent[3].prompt,'Camera moves gently 2');assert.equal(mock.sent[3].draft,true);
 assert.equal(mock.sent[3].confirmed_estimate,25000);assert.equal(mock.sent[0].confirmed_reserve,30000);
 assert.equal(mock.assets.length,4);assert.equal(new Set(mock.sent.map(x=>x.request_id)).size,4);
});
test('film cancellation after current job preserves assets; no paid retry or later job',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff()),mock=simulate();
 const result=await executeFilm({...mock,plan,approved,getCatalog:async()=>tariff(),stopped:()=>mock.assets.length>=2});
 assert.equal(result.state,'stopped');assert.equal(mock.sent.length,2);assert.equal(result.assets.length,2);
});
test('quote drift and insufficient remaining reserve stop before next POST',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff()),mock=simulate();
 let checks=0;
 await assert.rejects(executeFilm({...mock,plan,approved,getCatalog:async()=>{const t=tariff();if(++checks===2)t.video_options[0].estimate++;return t;}}),/quote_changed/);
 assert.equal(mock.sent.length,1);assert.equal(mock.assets.length,1);
 const a=simulate();await assert.rejects(executeFilm({...a,plan,approved,getCatalog:async()=>({...tariff(),limit:100000})}),/budget_unavailable/);assert.equal(a.sent.length,0);
});
test('provider failure and invalid blob stop with no retry',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff()),mock=simulate();
 let tries=0;
 await assert.rejects(executeFilm({...mock,plan,approved,getCatalog:async()=>tariff(),generate:async data=>{if(++tries===2)throw Error('provider_failed');return mock.generate(data);}}),/provider_failed/);
 assert.equal(tries,2);assert.equal(mock.assets.length,1);
});

test('complete five-minute storyboard can quote 34 unique shots; 36 rejected',()=>{
 const plan=sample();plan.shots=Array.from({length:34},(_,i)=>({...plan.shots[0],title:'Scene '+i}));
 const q=filmQuote(plan,tariff());
 assert.equal(q.ops.length,68);assert.equal(q.reserve,34*230000);
 assert.throws(()=>globalThis.VeliaMediaDirector.normalizedPlan({...plan,shots:Array(36).fill(plan.shots[0])}));
});
test('resume exact successful prefix skips paid requests already completed',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff()),first=simulate();
 const partial=await executeFilm({...first,plan,approved,getCatalog:async()=>tariff(),stopped:()=>first.assets.length>=3});
 assert.equal(partial.assets.length,3);
 const second=simulate();
 const done=await executeFilm({...second,plan,approved,getCatalog:async()=>tariff(),completedAssets:partial.assets});
 assert.equal(done.assets.length,4);assert.equal(second.sent.length,1);assert.equal(second.sent[0].model,'pvideo');
 assert.equal(second.sent[0].prompt,'Camera moves gently 2');
 const bad=[{...partial.assets[0],meta:{...partial.assets[0].meta,scene:9}}];
 await assert.rejects(executeFilm({...second,plan,approved,getCatalog:async()=>tariff(),completedAssets:bad}),/invalid_resume/);
});

test('full music clip UI sends bounded chapter plans and the complete user idea; no media request before approval',async()=>{
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.style={};this.events={};this.value='';this.hidden=false;this.textContent='';}
  append(...kids){for(const x of kids){this.children.push(x);if(x&&typeof x==='object')x.parentElement=this;}}
  replaceChildren(...kids){this.children=[];this.append(...kids);}
  setAttribute(k,v){this[k]=v;}
  removeAttribute(k){delete this[k];}
  addEventListener(k,f){this.events[k]=f;}
  querySelectorAll(query){const flat=[];const visit=n=>{if(typeof n!=='object')return;flat.push(n);n.children?.forEach(visit);};this.children.forEach(visit);if(query==='[data-handoff]')return flat.filter(n=>n.dataset?.handoff);return flat;}
 }
 const document={createElement:t=>new Element(t)};
 const Option=function(text,value){const n=new Element('option');n.textContent=text;n.value=value;return n;};
 const requests=[],confirms=[];let failSecond=true;
 const cat={...tariff(),prompt_available:true,director_reserve:5000,music_options:[],video_options:[{model:'pvideo',duration:10,resolution:'720p',fps:24,estimate:200000,reserve:400000}]};
 const original='A detailed cinematic story about a city at night. '+ 'A further scene of the city waking to a new day. '.repeat(35);
 assert.ok(original.length<1800&&original.length>1050);
 const nouns=['orchard blossoms sunrise','subway tunnel graffiti','desert dunes twilight','storm ocean waves','glass mountain summit','forest wildlife canopy','city plaza lanterns'];
 const shot=(i,n)=>({title:'Shot '+n+' '+i,image_prompt:nouns[n]+' framing angle '+i,video_prompt:'Slow camera move '+i,duration:10});
 const old={document:globalThis.document,Option:globalThis.Option,window:globalThis.window,fetch:globalThis.fetch};
 Object.assign(globalThis,{document,Option,window:{confirm:s=>{confirms.push(s);return true;}},fetch:async(path,opts)=>{
  if(!opts?.method)return {ok:true,json:async()=>cat};
  assert.match(path,/\/prompt$/);const req=JSON.parse(opts.body);requests.push(req);
  if(req.settings.chapter?.index===2&&failSecond){failSecond=false;return {ok:false,json:async()=>({error:'invalid_prompt_result'})};}
  return {ok:true,json:async()=>({title:'A journey',script:req.settings.outline?'A recurring fictional heroine wears a silver jacket.':nouns[req.settings.chapter.index-1]+' moves forward',shots:Array.from({length:req.settings.shot_count},(_,i)=>shot(i,req.settings.outline?i:req.settings.chapter.index-1)),music:{description:'Original ambient mood',genre:'ambient',mood:'calm',theme:'none'},actual_cost:1000})};
 }});
 try{
  const root=new Element('div'),api=globalThis.VeliaMediaDirector.mount(root,{getMusicAssets:async()=>[],analyzeMusic:async(asset,target)=>{
   assert.equal(target,'full');return {length:300,start:0,duration:300,beats:[],energy:['low','high','medium'],full:true,chapters:Array.from({length:7},(_,i)=>({start:i*300/7,end:(i+1)*300/7,shots:i===6?4:5,energy:['low','high','medium'],onsets:12}))};
  },runFilm:async()=>{throw Error('Unexpected paid media');}});
  await new Promise(r=>setImmediate(r));
  await api.openClip({id:'own',kind:'music',name:'Own audio',blob:new Blob(['fixture'],{type:'audio/wav'})});
  const flat=root.querySelectorAll('*'),idea=flat.find(n=>n.tag==='textarea');
  idea.value=original;
  const button=flat.find(n=>n.tag==='button'&&n.textContent==='Сценарий под музыку');
  assert.ok(button&&!button.disabled);
  await button.events.click();
  assert.equal(requests.length,3);assert.equal(api.getPlan(),null);assert.equal(button.textContent,'Продолжить сценарий');
  await button.events.click();
  assert.equal(requests.length,9);assert.equal(api.getPlan().shots.length,34);assert.equal(confirms.length,2);
  assert.match(confirms[0],/\$0\.040/);assert.match(confirms[1],/\$0\.030/);
  assert.deepEqual(requests.map(r=>r.settings.chapter?.index),[undefined,1,2,2,3,4,5,6,7]);
  assert.equal(requests[0].settings.outline.length,7);
  for(let i=1;i<requests.length;i++){
   assert.equal(requests[i].idea,original.trim());
   assert.ok(requests[i].settings.clip.seconds<=45);
   assert.equal(requests[i].settings.chapter.total,7);
   assert.ok(requests[i].settings.chapter.assignment.includes(nouns[requests[i].settings.chapter.index-1]));
   assert.match(requests[i].settings.chapter.style,/silver jacket/);
   assert.equal(Object.keys(requests[i].settings.clip).sort().join(','),'energy,onsets,seconds');
  }
 }finally{Object.assign(globalThis,old);}
});

test('phased storyboard cannot order any video until a separate approved call, supports individual replacement',async()=>{
 const plan=sample(),approved=filmQuote(plan,tariff(),'9:16',false,true),first=simulate();
 assert.deepEqual(approved.ops.map(x=>x.kind),['image','image','video','video']);
 assert.match(approved.ops[0].prompt,/no extra limbs/);
 assert.match(approved.ops[2].prompt,/stable anatomy/);
 await assert.rejects(executeFilm({...first,plan,approved,getCatalog:async()=>tariff(),through:4}),/storyboard_required/);
 await assert.rejects(executeFilm({...first,plan,approved,getCatalog:async()=>tariff()}),/phase_required/);
 const frames=await executeFilm({...first,plan,approved,getCatalog:async()=>tariff(),through:2});
 assert.equal(frames.state,'storyboard');assert.deepEqual(first.sent.map(x=>x.model),['pimage','pimage']);
 const repl=simulate(),updated=await executeFilm({...repl,plan,approved,getCatalog:async()=>tariff(),through:2,replaceScene:1,completedAssets:frames.assets});
 assert.equal(repl.sent.length,1);assert.equal(updated.assets[0].id,frames.assets[0].id);assert.notEqual(updated.assets[1].id,frames.assets[1].id);
 const clips=simulate(),complete=await executeFilm({...clips,plan,approved,getCatalog:async()=>tariff(),through:4,completedAssets:updated.assets});
 assert.equal(complete.state,'ready');assert.deepEqual(clips.sent.map(x=>x.model),['pvideo','pvideo']);assert.equal(complete.assets.length,4);
});
test('duplicate detection distinguishes repeated scene descriptions from new events',()=>{
 const {similarText}=globalThis.VeliaMediaDirector;
 assert.equal(similarText('woman runs neon streets toward golden horizon','Woman runs neon streets toward golden horizon.'),1);
 assert.ok(similarText('woman runs neon streets toward golden horizon','a forest fox burrows into the earth')<.3);
});

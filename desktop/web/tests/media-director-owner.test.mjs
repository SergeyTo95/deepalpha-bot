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

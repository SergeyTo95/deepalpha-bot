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

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('../media-studio-owner.html', import.meta.url), 'utf8');
const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];
new vm.Script(script);
const sync = script.match(/^function sync\(\).*$/m)[0];

test('owner UI accepts a request after the old lifetime cap, but retains safety gates', () => {
  const elements = {};
  const $ = id => elements[id] ||= {
    value: 'Animate the scene', replaceChildren() {}, classList: {toggle() {}},
  };
  const state = {
    $, quote: () => ({estimate: 400000, reserve: 800000}),
    node: () => ({}), usd: n => '$' + n / 1000000,
    document: {createTextNode: s => s}, tabs: [], errors: {},
    kind: 'video', helperBusy: false, syncHelper() {}, busy: false, sourceLoading: false, running: false,
    available: true, closed: false, reserved: 5000000, limit: null,
    needsPVideo: () => true, activeModel: () => 'pvideo',
    videoFormat: () => '1080p',
  };
  const ctx = vm.createContext(state);
  const draw = new vm.Script(sync + '\nsync();');
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, false);
  assert.match(elements.budget.textContent, /без общего лимита/);
  assert.equal(elements.status.textContent, '');
  state.limit = 5000000;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
  assert.match(elements.status.textContent, /Недостаточно резерва/);
  state.limit = null;
  state.closed = true;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
  assert.match(elements.status.textContent, /цена провайдера/);
  state.closed = false;
  state.running = true;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
});

test('prompt assistance previews without replacing the idea or submitting media', async () => {
  const elements = {};
  const $ = id => elements[id] ||= {
    value: '', textContent: '', hidden: true, disabled: false, options: [],
    addEventListener() {}, querySelectorAll() {return []},
  };
  $('prompt').value = 'Еноты, робот и сварка';
  const ops = [];
  const context = vm.createContext({
    $, kind: 'video', activeModel: () => 'pvideo', videoSettings: () => ({duration:10,resolution:'1080p',fps:24}),
    source: {}, sceneAudio: () => true, helperBusy:false, helperAvailable:true,
    helperSuggestion:null, helperUndo:null, helperReserve:2000, busy:false, sourceLoading:false,
    running:false, closed:false, reserved:6000000, limit:null, tabs:[],
    api:'/web-api/v1/media-pilot', crypto:{randomUUID:()=> 'fake-id'},
    usd: n => '$'+n/1000000, sync() {}, refresh: async()=>{},
    friendlyError: code=>code,
    fetch: async (url,options) => {
      ops.push({url,body:JSON.parse(options.body)});
      return {ok:true,json:async()=>({prompt:'Real raccoon with natural paw motion and welding sparks.',estimated_cost:25,actual_cost:null})};
    },
  });
  const start=script.indexOf('function helperInput()');
  const end=script.indexOf('async function refresh()',start);
  new vm.Script(script.slice(start,end)).runInContext(context);
  await $('improve').onclick();
  assert.equal(ops.length,1);
  assert.equal(ops[0].url,'/web-api/v1/media-pilot/prompt');
  assert.deepEqual(ops[0].body.settings,{duration:10,resolution:'1080p',fps:24,source:true,scene_audio:true});
  assert.equal($('prompt').value,'Еноты, робот и сварка');
  assert.equal($('helper-result').hidden,false);
  $('helper-apply').onclick();
  assert.match($('prompt').value,/Real raccoon/);
  assert.equal(ops.length,1);
  $('helper-undo').onclick();
  assert.equal($('prompt').value,'Еноты, робот и сварка');
});

test('music description is always in music editor, not dependent on Flash availability', () => {
  const musicArea=html.slice(html.indexOf('id="music-fields"'),html.indexOf('id="prompt-helper"'));
  assert.match(musicArea,/id="music-idea" maxlength="1800"/);
  assert.equal((html.match(/id="music-idea"/g)||[]).length,1);
  assert.match(script,/description:\$\('music-idea'\).value.trim\(\)/);
  assert.match(script,/\$\('prompt-helper'\).hidden=false/);
  assert.match(script,/\$\('helper-availability'\).hidden=helperAvailable/);
});

test('vocal language and arrangement are explicit and sent with music generation', () => {
  const musicArea=html.slice(html.indexOf('id="music-fields"'),html.indexOf('id="prompt-helper"'));
  assert.match(musicArea,/id="music-language"><option value="en">English/);
  assert.match(musicArea,/id="music-arrangement"><option value="western">/);
  assert.match(script,/language:\$\('music-language'\).value,arrangement:\$\('music-arrangement'\).value/);
  assert.match(script,/\$\('music-language'\).disabled=\$\('instrumental'\).checked/);
});

test('long tracks offer six durations and obtain matching costs from server', () => {
  const durations=[30,60,120,180,240,300];
  const select=html.match(/<select id="duration">([\s\S]*?)<\/select>/)[1];
  assert.deepEqual([...select.matchAll(/value="(\d+)"/g)].map(x=>Number(x[1])),durations);
  const quote=script.match(/^function quote\(\).*$/m)[0];
  const musicOptions=durations.map(duration=>({duration,estimate:duration*1000,reserve:duration*2000}));
  const selected={value:'300'};
  const ctx=vm.createContext({$:()=>selected,kind:'music',catalog:{music:{}},activeModel:()=> 'music',musicOptions});
  const evaluate=new vm.Script(quote+'\nquote();');
  for (const option of musicOptions) {
    selected.value=String(option.duration);
    assert.equal(evaluate.runInContext(ctx),option);
  }
  selected.value='500';
  assert.equal(evaluate.runInContext(ctx),null);
  assert.match(script,/musicOptions=Array.isArray\(d.music_options\)/);
});

test('music structure and ending are explicit choices included in generation', () => {
  const a=html.slice(html.indexOf('id="music-fields"'),html.indexOf('id="prompt-helper"'));
  assert.match(a,/id="music-structure".*value="emotional" selected/);
  assert.match(a,/id="music-ending".*value="fade" selected/);
  assert.match(script,/structure:\$\('music-structure'\).value,ending:\$\('music-ending'\).value/);
  const submit=script.match(/^form.onsubmit=.*$/m)[0];
  assert.match(submit,/structure:\$\('music-structure'\).value,ending:\$\('music-ending'\).value/);
});

test('music advanced input validates tempo, instruments and opt-in original lyrics; instrumental omits vocals', () => {
  const elements={};
  const $=id=>elements[id]||=( {value:'',checked:false,selectedOptions:[],textContent:''} );
  $('music-vocal').value='powerful_female';
  $('music-instruments').selectedOptions=[{value:'bass'},{value:'synth'}];
  $('music-tempo').value='112';
  $('music-lyrics-use').checked=true;
  $('music-lyrics').value='[verse]\nMy own song\n[chorus]\nMy own refrain';
  const start=script.indexOf('function musicAdvancedInput()'),end=script.indexOf('function syncMusicAdvanced()',start);
  const ctx=vm.createContext({$});
  new vm.Script(script.slice(start,end)).runInContext(ctx);
  const valid=()=>vm.runInContext('musicAdvancedValid()',ctx), input=()=>JSON.parse(vm.runInContext('JSON.stringify(musicAdvancedInput())',ctx));
  assert.equal(valid(),false);
  $('music-lyrics-original').checked=true;
  assert.equal(valid(),true);
  assert.deepEqual(input(),{tempo:112,vocal:'powerful_female',instruments:['bass','synth'],lyrics:'[verse]\nMy own song\n[chorus]\nMy own refrain',lyrics_original:true});
  $('music-tempo').value='301';assert.equal(valid(),false);
  $('music-tempo').value='';assert.equal(valid(),true);
  $('music-lyrics').value='[invalid tag]\nWords';assert.equal(valid(),false);
  $('instrumental').checked=true;
  assert.equal(valid(),true);
  assert.equal(input().lyrics,'');assert.equal(input().vocal,'auto');
  assert.match(script,/\.\.\.musicAdvancedInput\(\)/);
  assert.match(script,/if\(id==='music-lyrics'\)\$\('music-lyrics-original'\)\.checked=false/);
});

test('draft mode uses a separate quoted catalog and explicit draft field',()=>{
 const elements={'video-draft':{checked:true},'video-duration':{value:'5'},'video-resolution':{value:'720p'},'video-fps':{value:'24'},'media-format':{value:'16:9'}};
 const ctx=vm.createContext({$:id=>elements[id],kind:'video',catalog:{pvideo:{}},activeModel:()=> 'pvideo',videoOptions:[{model:'pvideo',duration:5,resolution:'720p',fps:24,estimate:100000,reserve:200000}],videoDraftOptions:[{model:'pvideo',duration:5,resolution:'720p',fps:24,estimate:25000,reserve:50000}]});
 const defs=['videoSettings','draftVideo','quote'].map(name=>script.match(new RegExp('^function '+name+'\\(\\).*$','m'))[0]).join('\n');
 new vm.Script(defs).runInContext(ctx);
 assert.equal(vm.runInContext('quote().estimate',ctx),25000);
 elements['video-draft'].checked=false;
 assert.equal(vm.runInContext('quote().estimate',ctx),100000);
 assert.match(script,/if\(draftVideo\(\)\)data.draft=true/);
});
test('local quality signals are bounded objective observations, not an identity score',()=>{
 const ctx=vm.createContext({});
 const start=script.indexOf('function qualityRatio('),end=script.indexOf('function qualityEvent(',start);
 new vm.Script(script.slice(start,end)).runInContext(ctx);
 assert.equal(vm.runInContext('qualityRatio(1080,1920,"9:16")',ctx),true);
 assert.equal(vm.runInContext('qualityRatio(1920,1080,"9:16")',ctx),false);
 assert.equal(vm.runInContext('qualityRatio(1024,1024,null)',ctx),null);
 assert.equal(vm.runInContext('qualityDelta(new Uint8Array([0,0,0,255]),new Uint8Array([255,255,255,255]))',ctx),1);
 assert.equal(vm.runInContext('qualityMotion([0,.001,.002]).nearlyStatic',ctx),true);
 assert.equal(vm.runInContext('qualityMotion([.1,.6]).largeChanges',ctx),1);
 assert.match(script,/consent:true/);
 assert.match(script,/window.confirm\('Отправить референс/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const context=vm.createContext({Blob,TextEncoder});
vm.runInContext(readFileSync(new URL('../media-projects-owner.js',import.meta.url),'utf8'),context);
const {apply,emptyState,projectAssets,namespace,cleanMeta,limits}=context.VeliaMediaProjects;
let sequence=0;
const op=(s,c)=>apply(s,c,1000,()=>String(++sequence));
const file=(name='One',meta={})=>({kind:'image',name,blob:new Blob(['fake'],{type:'image/png'}),meta});
test('scoped project persistence requires owner pseudonym',()=>{
  assert.equal(namespace('a'.repeat(64)),'owner:'+'a'.repeat(64));
  assert.notEqual(namespace('a'.repeat(64)),namespace('b'.repeat(64)));
  assert.throws(()=>namespace(undefined),/профиль/);
  assert.throws(()=>namespace('unscoped'),/профиль/);
});
test('explicit initial save creates a project; variants remain separate and preserve settings',()=>{
  const s=emptyState(), r1=op(s,{type:'save',asset:file('Первый',{settings:{prompt:'A scene',duration:5,source_image:'hidden'},sourceRequired:true})});
  const r2=op(r1.state,{type:'save',asset:file('Второй')});
  assert.equal(s.projects.length,0);
  assert.equal(r2.state.projects.length,1);
  assert.equal(projectAssets(r2.state).length,2);
  assert.notEqual(r1.result.id,r2.result.id);
  assert.equal(r1.result.meta.settings.prompt,'A scene');
  assert.equal(r1.result.meta.settings.duration,5);
  assert.equal(r1.result.meta.sourceRequired,true);
  assert.equal(r1.result.meta.settings.source_image,undefined);
});
test('create/select/rename/delete and asset removal are project-isolated',()=>{
  const a=op(emptyState(),{type:'save',asset:file('A')});
  const b=op(a.state,{type:'create',name:'Project B'});
  const c=op(b.state,{type:'save',asset:file('B')});
  assert.equal(projectAssets(c.state).length,1);
  assert.equal(projectAssets(c.state)[0].name,'B');
  assert.throws(()=>op(c.state,{type:'removeAsset',id:a.result.id}),/не найден/);
  const d=op(c.state,{type:'rename',id:b.result.id,name:'B new'});
  assert.equal(d.state.projects.find(p=>p.id===b.result.id).name,'B new');
  const e=op(d.state,{type:'removeProject',id:b.result.id});
  assert.equal(e.state.assets.length,1);
  assert.equal(projectAssets(e.state)[0].name,'A');
  const f=op(e.state,{type:'removeAsset',id:a.result.id});
  assert.equal(f.state.assets.length,0);
});
test('enforces file MIME, size and archive limits; validates metadata',()=>{
  assert.throws(()=>op(emptyState(),{type:'save',asset:{kind:'music',name:'x',blob:new Blob(['x'],{type:'text/html'})}}),/формат/);
  assert.throws(()=>op(emptyState(),{type:'save',asset:{kind:'__proto__',blob:file().blob}}),/формат/);
  assert.throws(()=>op(emptyState(),{type:'save',asset:file('x',{settings:{prompt:'x'.repeat(40000)}})}),/большие/);
  const m=cleanMeta(JSON.parse('{"authorization":"foo","settings":{"apiKey":"bar","genre":"rock"},"__proto__":{"bad":true}}'));
  assert.equal(m.authorization,undefined);assert.equal(m.settings.apiKey,undefined);assert.equal(m.settings.genre,'rock');
  let s=emptyState();
  for(let i=0;i<limits.MAX_PROJECTS;i++)s=op(s,{type:'create',name:'x'}).state;
  assert.throws(()=>op(s,{type:'create',name:'too many'}),/Не более/);
  for(let i=0;i<limits.MAX_ASSETS;i++)s=op(s,{type:'save',asset:file()}).state;
  assert.throws(()=>op(s,{type:'save',asset:file()}),/Лимит/);
});

test('explicit storyboard saves replace one scoped plan and rename preserves it',()=>{
  const plan={title:'Story',scenes:[{prompt:'A scene',duration:5}]};
  const a=op(emptyState(),{type:'savePlan',plan});
  assert.equal(a.state.projects.length,1);
  const id=a.state.activeId;
  assert.equal(a.state.projects[0].plan.scenes[0].duration,5);
  const b=op(a.state,{type:'create',name:'Other'});
  assert.equal(b.state.projects.find(p=>p.id===b.state.activeId).plan,undefined);
  const c=op(b.state,{type:'savePlan',plan:{title:'Other plan'}});
  const d=op(c.state,{type:'rename',id,name:'renamed'});
  assert.equal(d.state.projects.find(p=>p.id===id).plan.title,'Story');
  const e=op(d.state,{type:'select',id});
  const f=op(e.state,{type:'savePlan',plan:{title:'Replacement'}});
  assert.equal(f.state.projects.find(p=>p.id===id).plan.title,'Replacement');
  assert.equal(f.state.projects.find(p=>p.id!==id).plan.title,'Other plan');
  assert.throws(()=>op(f.state,{type:'savePlan',plan:{scenes:[{prompt:'я'.repeat(20000)}]}}),/большие/);
  assert.throws(()=>op(f.state,{type:'savePlan',plan:[plan]}),/Некорректная/);
  const g=op(f.state,{type:'removeProject',id});
  assert.equal(g.state.projects.length,1);
  assert.equal(g.state.projects[0].plan.title,'Other plan');
});

test('multi-reference and continuation settings retain format without saving inline source pixels',()=>{
  const data='data:image/jpeg;base64,ZmFrZQ==';
  const m=cleanMeta({settings:{aspect_ratio:'9:16',reference_count:10,sourceRequired:true,
    reference_images:[data],mask_image:data,sourceImage:data,input_audio:'data:audio/mpeg;base64,ZmFrZQ==',
    unrelated:[data,'ok'],nested:{style_image:data}}});
  assert.equal(m.settings.aspect_ratio,'9:16');
  assert.equal(m.settings.reference_count,10);
  assert.equal(m.settings.sourceRequired,true);
  assert.equal(m.settings.reference_images,undefined);
  assert.equal(m.settings.mask_image,undefined);
  assert.equal(m.settings.sourceImage,undefined);
  assert.equal(m.settings.input_audio,undefined);
  assert.equal(m.settings.unrelated[0],null);
  assert.equal(m.settings.unrelated[1],'ok');
  assert.equal(m.settings.nested.style_image,undefined);
  assert.ok(!JSON.stringify(m).includes('base64'));
});

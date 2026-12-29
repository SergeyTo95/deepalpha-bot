import {test} from 'node:test';
import assert from 'node:assert/strict';
import {repositoryKey,visibleStudioTools,roleBrief} from '../it-studio.mjs';
import {navigationIntent} from '../intelligence-home.mjs';
import {menuIds} from '../feature-menu.mjs';

test('IT Studio is a separate entry from image Studio',()=>{
 assert.ok(menuIds().includes('it-studio'));
 assert.ok(menuIds().includes('studio'));
 assert.equal(navigationIntent('Велия, открой IT-студия'), 'it-studio');
 assert.equal(navigationIntent('покажи написание кода'), 'it-studio');
 assert.equal(navigationIntent('open IT Studio'), 'it-studio');
});
test('private or unknown repositories never get Cloud Shell',()=>{
 const good={id:7,repository_full_name:'me/repo'};
 assert.equal(repositoryKey(good),'7');
 assert.equal(repositoryKey({id:'repo/../../x'}),'');
 assert.deepEqual(visibleStudioTools(good,true),['work','tests','review','readiness','compare','team','preview','publication']);
 assert.deepEqual(visibleStudioTools({...good,private:true},false),['work','tests','readiness','compare','team','preview','publication']);
 assert.deepEqual(visibleStudioTools({...good,private:false},false),['work','tests','readiness','compare','team','preview','publication','shell']);
 assert.deepEqual(visibleStudioTools({...good,repository_full_name:'https://evil.invalid/me/repo',private:false},true),['work']);
});
test('roles are editable briefs, not execution; require success criteria',()=>{
 const goal='Обновить сообщение пустого состояния',criteria='Новый текст виден на мобильном без прокрутки';
 for(const role of ['planning','coding','checking']){
  const draft=roleBrief('ru',role,goal,criteria);
  assert.ok(draft.includes(goal));assert.ok(draft.includes(criteria));
 }
 assert.match(roleBrief('ru','checking',goal,criteria),/Не исправляй и не сливай/);
 assert.match(roleBrief('en','coding',goal,criteria),/Do not merge or deploy/);
 assert.equal(roleBrief('ru','__proto__',goal,criteria),'');
 assert.equal(roleBrief('ru','coding',goal,''),'');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const code=readFileSync(new URL('../media-mask-owner.js',import.meta.url),'utf8');
const c=vm.createContext({});new vm.Script(code).runInContext(c);const M=c.VeliaMediaMask;
test('exact dimension cap and mobile pointer scaling',()=>{
  assert.equal(M.dimensionsOK(1024,1024),true);
  assert.equal(M.dimensionsOK(1200,1000),true);
  assert.equal(M.dimensionsOK(1201,1000),false);
  assert.equal(M.dimensionsOK(200,500),false);
  assert.deepEqual(Array.from(M.point(125,240,{left:25,top:40,width:200,height:400},1000,2000)),[500,1000]);
});
test('binary opaque mask is white only in painted region',()=>{
  const data=new Uint8ClampedArray([127,127,127,14,128,128,128,10,255,255,255,255]);
  const stats=M.binaryMask(data);
  assert.equal(stats.white,2);assert.equal(stats.pixels,3);
  assert.deepEqual([...data],[0,0,0,255,255,255,255,255,255,255,255,255]);
});
test('UI locks exact bounded budget, requires explicit confirm and preserves variant',()=>{
  const good={available:true,busy:false,running:false,closed:false,reserved:0,limit:null,imageMaskOption:{max_pixels:1200000,estimate:8000,reserve:30000}};
  assert.equal(M.budgetOK(good),true);
  assert.equal(M.budgetOK({...good,running:true}),false);
  assert.equal(M.budgetOK({...good,limit:29000}),false);
  assert.equal(M.budgetOK({...good,imageMaskOption:{...good.imageMaskOption,reserve:1}}),false);
  assert.match(code,/window.confirm\(/);
  assert.match(code,/await runEdit\(data\)/);
  assert.match(code,/variantOf:source.id/);
  assert.doesNotMatch(code,/thumbnail|resizeWidth|resizeHeight/);
});

test('phone photos are fitted without enlargement or extreme aspect distortion',()=>{
  for(const [w,h] of [[4000,3000],[3000,4000],[8000,6000],[1080,1920]]){
    const size=Array.from(M.workSize(w,h));
    assert.ok(M.dimensionsOK(...size));assert.ok(size[0]<=w&&size[1]<=h);
    assert.ok(Math.abs(size[0]/size[1]-w/h)<.01);
  }
  assert.deepEqual(Array.from(M.workSize(1024,1024)),[1024,1024]);
  assert.equal(M.workSize(100,1000),null);
  assert.equal(M.workSize(10000,260),null);
});
test('photo-first progressive UI, live selection, no manual refresh or open',()=>{
  assert.match(code,/work.hidden=!sourcePNG/);
  assert.match(code,/chooseSaved.hidden=!assets.length/);
  assert.match(code,/picker.onchange=async/);
  assert.match(code,/upload.hidden=true/);
  assert.doesNotMatch(code,/Обновить список|Отменить штрих|Ретушь по маске/);
  assert.match(code,/Рабочая копия/);
  assert.match(code,/уменьшенная рабочая копия/);
  assert.match(code,/submit.className='primary retouch-submit'/);
});

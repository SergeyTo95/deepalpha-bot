import test from 'node:test';import assert from 'node:assert/strict';import {mountStudioPreview} from '../it-studio-preview.mjs';
class El extends EventTarget{constructor(tag,text){super();this.tag=tag;this.textContent=text;this.children=[];this.style={};this.attrs={};if(tag==='iframe')this.contentWindow={postMessage(){}};}setAttribute(k,v){this.attrs[k]=v;}append(...e){this.children.push(...e);}replaceChildren(...e){this.children=e;} }
function descendants(e){return [e,...e.children.flatMap(descendants)];}
test('both sandboxed frames use one selector, preserving single preview and cleanup',()=>{
 const root=new El('div'),abort=new AbortController();globalThis.window=new EventTarget();
 mountStudioPreview(root,{locale:'en',signal:abort.signal,element:(...x)=>new El(...x),
 button:(s,f)=>{const e=new El('button',s);e.addEventListener('click',f);return e;}});
 const query=(tag)=>descendants(root).filter(e=>e.tag===tag);
 query('textarea')[0].value='<p>before</p>';query('button').find(e=>e.textContent==='Show preview').dispatchEvent(new Event('click'));assert.equal(query('iframe').length,1);
 const toggle=query('input').find(e=>e.type==='checkbox');toggle.checked=true;toggle.dispatchEvent(new Event('change'));
 query('textarea')[1].value='<p>after</p>';query('button').find(e=>e.textContent==='Show both versions').dispatchEvent(new Event('click'));
 assert.equal(query('iframe').length,2);
 for(const e of query('iframe'))assert.deepEqual([e.attrs.sandbox,e.src,e.referrerPolicy,e.width],['allow-scripts','/web/it-preview-frame.html','no-referrer','390']);
 const mode=query('select')[0];mode.value='tablet';mode.dispatchEvent(new Event('change'));assert.deepEqual(query('iframe').map(e=>e.width),['768','768']);
 toggle.checked=false;toggle.dispatchEvent(new Event('change'));assert.equal(query('iframe').length,1);
 abort.abort();assert.equal(query('iframe').length,0);assert.equal(query('textarea')[0].value,'');
});

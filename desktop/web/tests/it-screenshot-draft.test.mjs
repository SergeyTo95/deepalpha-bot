import test from 'node:test';
import assert from 'node:assert/strict';
import {mountScreenshotDraft,screenshotTaskText,validLocalScreenshot} from '../it-screenshot-draft.mjs';

const raster=(mime,bytes)=>new File([Uint8Array.from(bytes)],'SECRET-DO-NOT-SEND.png',{type:mime});
const png=()=>raster('image/png',[137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82]);

test('raster type, size and signature gate; SVG and spoofed PNG rejected',async()=>{
 assert.equal(await validLocalScreenshot(png()),true);
 assert.equal(await validLocalScreenshot(raster('image/png',new Array(16).fill(0))),false);
 assert.equal(await validLocalScreenshot(raster('image/svg+xml',[137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82])),false);
 assert.equal(await validLocalScreenshot({size:10*1024*1024+1,type:'image/png',slice(){throw new Error('would read oversized file');}}),false);
});

test('manual draft sends only typed fields, never inferred text or metadata',()=>{
 const text=screenshotTaskText({actual:' Screen blank ',expected:' List is visible ',repro:'Click Saved\r\nInspect list',filename:'never-include.png',image:'never-attach'},'en-US');
 assert.match(text,/Actual behavior:\nScreen blank/u);
 assert.match(text,/Steps to reproduce:\nClick Saved\nInspect list/u);
 assert.doesNotMatch(text,/never-|filename/u);
 assert.equal(screenshotTaskText({actual:'',expected:'x',repro:'y'},'en'),'');
});

test('local preview requires explicit submit; replacement and abort revoke local URL',async()=>{
 class Node{
  constructor(tag,doc){this.tag=tag;this.ownerDocument=doc;this.children=[];this.listeners={};this.style={};}
  append(...children){this.children.push(...children);}setAttribute(){}removeAttribute(){delete this.src;}
  addEventListener(name,cb){this.listeners[name]=cb;}setCustomValidity(){}focus(){this.focused=true;}
  remove(){this.removed=true;}
 }
 const made=[],revoked=[],requests=[],doc={createElement(tag){return new Node(tag,this);},defaultView:{URL:{createObjectURL(blob){made.push(blob);return 'blob:test-'+made.length;},revokeObjectURL(src){revoked.push(src);}}}};
 const host=new Node('div',doc),ctrl=new AbortController();
 mountScreenshotDraft(host,{locale:'en',signal:ctrl.signal,onDraft:text=>requests.push(text)});
 const [panel]=host.children,form=panel.children[2];
 const [fileField,paste,fig,a,b,r]=form.children;
 const file=fileField.children[1],image=fig.children[1].children[0];
 const pending=()=>new Promise(resolve=>setImmediate(resolve));
 file.files=[png()];file.listeners.change();await pending();
 assert.equal(image.src,'blob:test-1');assert.equal(fig.hidden,true);
 image.onload();assert.equal(fig.hidden,false);assert.equal(requests.length,0);
 a.children[1].value='Actual';b.children[1].value='Expected';r.children[1].value='Steps';
 await form.onsubmit({preventDefault(){}});
 assert.equal(requests.length,1);
 assert.doesNotMatch(requests[0],/SECRET|blob:/u);
 paste.listeners.paste({clipboardData:{items:[{kind:'file',type:'image/png',getAsFile:png}]},preventDefault(){}});
 await pending();assert.equal(image.src,'blob:test-2');assert.deepEqual(revoked,['blob:test-1']);
 ctrl.abort();assert.deepEqual(revoked,['blob:test-1','blob:test-2']);assert.equal(panel.removed,true);
});

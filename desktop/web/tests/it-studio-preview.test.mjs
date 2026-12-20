import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
import {PREVIEW_WIDTHS,validMarkup} from '../it-studio-preview.mjs';

const read=url=>readFileSync(new URL(url,import.meta.url),'utf8');
const renderer=read('../it-preview-frame.js');

test('Preview uses three fixed viewport widths and verifies UTF-8 file size',()=>{
 assert.deepEqual(Object.values(PREVIEW_WIDTHS),[390,768,1280]);
 assert.equal(validMarkup('<p>Привет</p>'),true);
 assert.equal(validMarkup('  '),false);
 assert.equal(validMarkup('я'.repeat(128*1024+1)),false);
});

test('Preview has standalone CSP, never hands out the application origin or form permissions',()=>{
 const views=['../../web_routes.py','../../desktop/web_routes.py'];
 const routes=read(views.find(path=>existsSync(new URL(path,import.meta.url))));
 assert.match(routes,/default-src 'none'; script-src 'sha256-\{digest\}'/);
 assert.match(routes,/img-src data:; frame-ancestors 'self'; base-uri 'none'; form-action 'none';/);
 assert.match(routes,/sandbox allow-scripts/);
 assert.match(routes,/add_get\("\/web\/it-preview-frame.html", it_preview_frame\)/);
 const client=read('../it-studio-preview.mjs');
 assert.match(client,/setAttribute\('sandbox','allow-scripts'\)/);
 assert.match(client,/event\.source!==frame\.contentWindow\|\|event\.origin!=='null'/);
 assert.doesNotMatch(client,/fetch\(|localStorage|sessionStorage/);
});

function tag(localName,values={},childNodes=[]){
 return {localName,namespaceURI:'http://www.w3.org/1999/xhtml',nodeType:1,attributes:Object.entries(values).map(([name,value])=>({name,value})),
  childNodes,attrs:{},append(...nodes){this.childNodes.push(...nodes);},replaceChildren(...nodes){this.childNodes=nodes;},
  setAttribute(k,v){this.attrs[k]=v;},getAttribute(k){return values[k]??null;}};
}
function fixture(nodes){
 const body=tag('body'),doc={body,createElement(name){
   const n=tag(name);if(name==='template')n.content={childNodes:nodes};return n;
  },createDocumentFragment(){return tag('fragment');},createTextNode(data){return {data,nodeType:3};}};
 const parent={postMessage(){}};
 let handler,reply;
 vm.runInNewContext(renderer,{parent,window:{},document:doc,TextEncoder,addEventListener(_,fn){handler=fn;},removeEventListener(){}});
 const invoke=(source=parent,markup='<main>Layout</main>')=>handler({source,data:{type:'velia-preview-content',markup},
  ports:[{postMessage(state){reply=state.ok;},close(){}}]});
 return {invoke,body,get reply(){return reply;}};
}
test('Sandbox renders inert HTML and CSS; drops scripts, links, external assets and event attributes',()=>{
 const text={nodeType:3,data:'Nova layout'};
 const form=tag('form',{action:'https://example.com/'},[tag('button')]);
 const style=tag('style');style.textContent='main{display:grid}';
 const f=fixture([tag('main',{class:'page',onclick:'example'},[text,tag('a',{href:'https://example.com/'},[text]),
  tag('img',{src:'https://example.com/p.png'}),tag('img',{src:'data:image/png;base64,YQ=='}),tag('script'),form,style])]);
 f.invoke({});
 assert.equal(f.reply,undefined);
 f.invoke();
 assert.equal(f.reply,true);
 const main=f.body.childNodes[0].childNodes[0];
 assert.deepEqual(main.attrs,{class:'page'});
 assert.deepEqual(main.childNodes.map(n=>n.localName??n.data),['Nova layout','a','img','img','style']);
 assert.deepEqual(main.childNodes[1].attrs,{});
 assert.deepEqual(main.childNodes[2].attrs,{});
 assert.equal(main.childNodes[3].attrs.src,'data:image/png;base64,YQ==');
 assert.equal(main.childNodes[4].textContent,'main{display:grid}');
});
test('Overdeep layouts abort without partial output',()=>{
 let tree=tag('main');
 for(let n=0;n<63;n++)tree=tag('div',{},[tree]);
 const f=fixture([tree]);f.invoke();assert.equal(f.reply,false);assert.equal(f.body.childNodes.length,0);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {mascotPresentation} from '../velia-mascot.mjs';
import {voiceMascotPhase} from '../voice.mjs';

test('mascot shows emotion from product category, not user emotion or conversation',()=>{
 assert.equal(mascotPresentation({section:'medical'}).expression,'compassionate');
 assert.equal(mascotPresentation({section:'deepalpha'}).expression,'doubtful');
 assert.equal(mascotPresentation({section:'map'}).expression,'surprised');
 assert.equal(mascotPresentation({section:'tutor'}).expression,'happy');
 assert.equal(mascotPresentation({section:'voice'}).phase,'idle');
 assert.equal(mascotPresentation({section:'constructor'}).label,'Велия рядом');
});

test('voice states override categories and do not claim to listen on permission/mute',()=>{
 const open={dialogOpen:true,active:true};
 assert.equal(voiceMascotPhase('listening',open),'idle');
 assert.equal(voiceMascotPhase('listening',{...open,nativeOpen:true}),'listening');
 assert.equal(voiceMascotPhase('listening',{...open,capturing:true}),'listening');
 assert.equal(voiceMascotPhase('listening',{...open,capturing:true,muted:true}),'idle');
 assert.equal(voiceMascotPhase('listening',{...open,nativeOpen:true,dialogOpen:false}),'idle');
 assert.equal(voiceMascotPhase('thinking',open),'connecting');
 assert.equal(voiceMascotPhase('thinking',{...open,working:true}),'thinking');
 assert.equal(mascotPresentation({phase:'listening',section:'finance',busy:true}).phase,'listening');
 assert.equal(mascotPresentation({phase:'paused',busy:true}).phase,'idle');
 assert.equal(mascotPresentation({phase:'idle',level:1}).level,0);
 assert.equal(mascotPresentation({phase:'speaking',level:5}).level,1);
});

test('reduced motion keeps distinct shapes and expressions without scheduling animation',async()=>{
 const {createRibbonShape}=await import('../velia-ribbon-shape.mjs');
 const doc={defaultView:{matchMedia:()=>({matches:true}),requestAnimationFrame(){throw Error('must not animate');}},
  createElementNS(ns,tag){return element(tag);}};
 function element(tag){return {tag,ownerDocument:doc,attrs:{},children:[],removed:false,
  setAttribute(k,v){this.attrs[k]=v;},append(node){this.children.push(node);},remove(){this.removed=true;}};}
 const root=element('div'),art=createRibbonShape(root);
 function collect(n,tag){return [n,...n.children.flatMap(child=>collect(child,tag))].filter(x=>x.tag===tag);}
 const svg=root.children[0],snapshot=()=>collect(svg,'path').map(n=>n.attrs.d);
 const v=snapshot();art.update({phase:'listening',expression:'focused'});const circle=snapshot();
 art.update({phase:'thinking',expression:'focused'});const diamond=snapshot();
 assert.notEqual(v[1],circle[1]);assert.notEqual(circle[1],diamond[1]);
 art.update({phase:'thinking',expression:'surprised'});const surprised=snapshot();
 assert.equal(surprised[1],diamond[1]);assert.notDeepEqual(surprised.slice(4),diamond.slice(4));
 art.update({phase:'speaking',expression:'neutral',level:1});assert.equal(snapshot()[1],v[1]);
 art.destroy();assert.ok(svg.removed);
});

test('ribbon retargets in flight, settles within 240ms, and sound levels do not redraw paths',async()=>{
 const {createRibbonShape,RIBBON_MORPH_MS}=await import('../velia-ribbon-shape.mjs');
 let clock=0,id=0,shapeWrites=0;
 const queued=new Map(),doc={defaultView:{matchMedia:()=>({matches:false}),performance:{now:()=>clock},
  requestAnimationFrame(fn){queued.set(++id,fn);return id;},cancelAnimationFrame(n){queued.delete(n);}},
  createElementNS(ns,tag){return make(tag);}};
 function make(tag){return {ownerDocument:doc,tag,attrs:{},style:{},children:[],
  append(e){this.children.push(e);},setAttribute(k,v){this.attrs[k]=v;if(k==='d')shapeWrites++;},remove(){}};}
 function tick(at){clock=at;const snapshot=[...queued.values()];queued.clear();for(const fn of snapshot)fn(at);}
 const host=make('div'),view=createRibbonShape(host),svg=host.children[0];
 const pose=svg.children.find(x=>x.attrs.class==='velia-ribbon-pose'),body=pose.children.filter(x=>x.tag==='path')[1];
 const v=body.attrs.d;assert.match(v,/C/);
 view.update({phase:'listening',expression:'focused'});tick(70);const mid=body.attrs.d;
 assert.notEqual(mid,v);
 view.update({phase:'thinking',expression:'focused'});assert.equal(body.attrs.d,mid);
 tick(70+RIBBON_MORPH_MS);const diamond=body.attrs.d;assert.notEqual(diamond,mid);assert.equal(queued.size,0);
 view.update({phase:'speaking',expression:'neutral',level:.1});tick(70+2*RIBBON_MORPH_MS);
 const before=shapeWrites;assert.equal(body.attrs.d,v);
 view.update({phase:'speaking',expression:'neutral',level:.9});
 assert.match(pose.style.transform,/rotate/);assert.equal(shapeWrites,before);assert.equal(queued.size,0);
 view.update({phase:'idle',expression:'neutral'});assert.equal(pose.style.transform,'none');
 view.destroy();assert.equal(queued.size,0);
});

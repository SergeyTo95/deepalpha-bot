import test from 'node:test';
import assert from 'node:assert/strict';
import {COSTUME_IDS,COSTUMES,costumeId,costumeGesture,mountCostume} from '../velia-pet-costumes.mjs';
import {normalizePet,createPetPlay,petFrame,petWords} from '../velia-pet.mjs';
test('classic plus ten original costume presets have named artwork and movements',()=>{
 assert.equal(COSTUME_IDS.length,11);
 assert.equal(costumeId('constructor'),'classic');assert.equal(costumeId('<svg>'),'classic');
 assert.equal(normalizePet({costume:'https://invalid'}).costume,'classic');
 assert.equal(normalizePet({costume:'space-knight'}).costume,'space-knight');
 assert.equal(normalizePet({theme:'snow'}).costume,'classic');
 const visuals=new Set();
 for(const id of COSTUME_IDS){
  assert.ok(petWords('ru')[id]);assert.ok(petWords('en')[id]);
  if(id!=='classic'){assert.ok(costumeGesture(id));assert.ok(COSTUMES[id].back.length);assert.ok(COSTUMES[id].front.length);assert.equal(petFrame('costume',id)[2],costumeGesture(id));}
  visuals.add(JSON.stringify(COSTUMES[id].front));
 }
 assert.equal(visuals.size,11);
 assert.ok(COSTUMES['space-knight'].front.some(p=>p[1].class==='velia-costume-lightblade'));
});
test('wardrobe layers are bounded vector-only, non-interactive and removed on switching back to classic',()=>{
 function node(tag='div'){
  return {tag,dataset:{},children:[],attrs:{},parent:null,ownerDocument:doc,
   append(n){this.children.push(n);n.parent=this;},remove(){this.parent.children=this.parent.children.filter(n=>n!==this);},
   setAttribute(k,v){this.attrs[k]=v;},
   querySelectorAll(q){const klass=q.slice(1);return this.children.flatMap(n=>[...((n.attrs.class||'').split(' ').includes(klass)?[n]:[]),...n.querySelectorAll(q)]);},
   querySelector(q){return this.querySelectorAll(q)[0]||null;}
  };
 }
 const doc={createElementNS(ns,tag){assert.equal(ns,'http://www.w3.org/2000/svg');assert.ok(['svg','g','path','line','ellipse'].includes(tag));return node(tag);}};
 const root=node(),art=node('span');art.attrs.class='velia-mascot-art';root.append(art);
 for(const id of COSTUME_IDS){
  mountCostume(root,id);assert.equal(root.dataset.petCostume,id);
  assert.equal(art.querySelectorAll('.velia-costume-layer').length,id==='classic'?0:2);
  mountCostume(root,id);assert.equal(art.querySelectorAll('.velia-costume-layer').length,id==='classic'?0:2);
  for(const layer of art.children){assert.equal(layer.attrs.viewBox,'0 0 140 140');assert.equal(layer.attrs['aria-hidden'],'true');assert.equal(layer.attrs.focusable,'false');}
 }
 mountCostume(root,'classic');assert.equal(art.children.length,0);
});
test('costume performance stays on one timer, never interrupts hidden or classic state',()=>{
 let enabled=true,look='space-knight',seq=0;const rendered=[],timers=new Map();
 const actor=createPetPlay({eligible:()=>enabled,preferences:()=>({character:'curious',costume:look}),draw:x=>rendered.push(x),
  setTimer(fn){timers.set(++seq,fn);return seq;},clearTimer:id=>timers.delete(id)});
 actor.sync();assert.equal(actor.act('costume'),true);assert.equal(rendered.at(-1).action,'costume');assert.equal(timers.size,1);
 enabled=false;actor.sync();assert.equal(timers.size,0);assert.equal(actor.act('costume'),false);
 enabled=true;look='classic';actor.sync();assert.equal(actor.act('costume'),false);
});

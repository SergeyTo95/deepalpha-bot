import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizePet,defaultPet,createPetPreferences,createPetPlay,petPoint,petDelay,petWords,petGaze,createPetGreeting,petThemeIcon} from '../velia-pet.mjs';
test('pet settings are allowlisted, persist only harmless preferences, and work without storage',()=>{
 assert.deepEqual(normalizePet({tone:'url(http://bad)',accessory:'<img>',character:'invalid',enabled:0,identity:'no'}),defaultPet);
 const data=new Map(),storage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)};
 const prefs=createPetPreferences(storage);prefs.set({enabled:false,tone:'rose',accessory:'bow',character:'playful'});
 assert.deepEqual(createPetPreferences(storage).get(),{enabled:false,tone:'rose',accessory:'bow',character:'playful',theme:'stars',costume:'classic'});
 assert.doesNotThrow(()=>createPetPreferences({getItem(){throw Error()},setItem(){throw Error()}}).set({tone:'gold'}));
 assert.equal(petWords('tr').title,'My Velia');assert.equal(petWords('ru-RU').title,'Моя Велия');
});
function setup(){
 let visible=true,motion=true,seq=0;
 const queue=new Map(),frames=[];
 const play=createPetPlay({eligible:()=>visible,motion:()=>motion,preferences:()=>({character:'gentle'}),draw:f=>frames.push(f),random:()=>.5,
 setTimer(fn,ms){const id=++seq;queue.set(id,{fn,ms});return id;},clearTimer:id=>queue.delete(id)});
 function tick(){const [id,{fn}]=[...queue][0];queue.delete(id);fn();}
 return {play,queue,frames,tick,hide(){visible=false;play.sync();},show(){visible=true;play.sync();},reduce(){motion=false;}};
}
test('bounded wandering, throw, pet, and celebration use at most one timer and pause when hidden',()=>{
 const {play,queue,frames,tick,hide,show}=setup();
 play.sync();play.sync();assert.equal(queue.size,1);assert.equal(frames.at(-1).action,'rest');
 tick();assert.equal(frames.at(-1).action,'wander');assert.equal(queue.size,1);
 assert.equal(play.act('play',4),true);assert.deepEqual(frames.at(-1),{action:'play',x:1,toy:1});
 play.act('pet');assert.equal(frames.at(-1).action,'pet');assert.equal(queue.size,1);
 play.act('celebrate');assert.equal(frames.at(-1).action,'celebrate');assert.equal(queue.size,1);
 hide();assert.equal(queue.size,0);assert.equal(play.act('play',0),false);assert.equal(frames.at(-1).action,'rest');
 show();assert.equal(queue.size,1);
 assert.equal(petPoint(NaN),.5);assert.equal(petPoint(-3),0);assert.ok(petDelay('gentle',()=>0)>petDelay('playful',()=>0));
});
test('reduced motion allows manual reaction without automatic wandering or chase',()=>{
 const {play,queue,frames,tick,reduce}=setup();reduce();play.sync();assert.equal(queue.size,0);
 assert.equal(play.act('play',0),true);assert.equal(frames.at(-1).x,.5);assert.equal(frames.at(-1).toy,0);tick();assert.equal(queue.size,0);
 play.act('pet');assert.equal(frames.at(-1).action,'pet');
});
test('the gentle companion takes naps and playful companion spontaneously dances',()=>{
 for(const [character,random,action] of [['gentle',()=>.1,'sleep'],['playful',()=>.95,'dance']]){
  const frames=[],queue=[];
  const play=createPetPlay({eligible:()=>true,preferences:()=>({character}),draw:f=>frames.push(f),random,setTimer(fn){queue.push(fn);return queue.length;},clearTimer(){}});
  play.sync();queue.shift()();assert.equal(frames.at(-1).action,action);
  queue.shift()();if(action==='sleep'){assert.equal(frames.at(-1).action,'wake');queue.shift()();}assert.equal(frames.at(-1).action,'rest');
 }
});

test('gaze stays within a tiny local range and greeting happens once per browser session',()=>{
 const rect={left:10,top:20,width:40,height:40};
 assert.deepEqual(petGaze(30,40,rect),[0,0]);assert.deepEqual(petGaze(1000,-1000,rect),[2.5,-1.5]);assert.deepEqual(petGaze(NaN,0,rect),[0,0]);
 const data=new Map(),storage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)};
 const greet=createPetGreeting(storage);assert.equal(greet(),true);assert.equal(greet(),false);assert.equal(createPetGreeting(storage)(),false);
});
test('rare optional themed surprises, no forced hemisphere, and notification never interrupts play',()=>{
 const queue=[],frames=[];
 const play=createPetPlay({eligible:()=>true,preferences:()=>({character:'gentle',theme:'snow'}),draw:f=>frames.push(f),random:()=>.01,setTimer(fn){queue.push(fn);return queue.length;},clearTimer(){}});
 play.sync();
 for(let i=0;i<3;i++){queue.shift()();assert.equal(frames.at(-1).action,'sleep');queue.shift()();queue.shift()();}
 queue.shift()();assert.equal(frames.at(-1).action,'surprise');assert.equal(petThemeIcon('snow'),'❄');assert.equal(petThemeIcon('none'),'');
 assert.equal(play.act('notice'),false);play.act('play',.4);assert.equal(play.act('notice'),false);
});

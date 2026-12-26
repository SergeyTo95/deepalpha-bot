import test from 'node:test';
import assert from 'node:assert/strict';
import {mascotPresentation,createMascotPoseController,ambientExpressions,chooseAmbient,ambientGesture,createAmbientLoop} from '../velia-mascot.mjs';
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

test('ribbon retargets in flight, settles within its natural motion window, and sound levels do not redraw paths',async()=>{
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

test('short buffers never pull the ribbon into a different pose, but sound motion stops immediately',()=>{
 let now=0,seq=0;
 const pending=new Map(),poses=[];
 const clock={setTimer(fn,ms){pending.set(++seq,[now+ms,fn]);return seq;},
  clearTimer(id){pending.delete(id);}};
 const art=createMascotPoseController(p=>poses.push(p),clock);
 function advance(ms){
  const end=now+ms;
  for(const [id,[at,fn]] of [...pending].sort(([,a],[,b])=>a[0]-b[0])){
   if(at>end)break;
   if(pending.delete(id)){now=at;fn();}
  }
  now=end;
 }
 const send=(phase,level=0)=>art.update(mascotPresentation({phase,level}));
 send('listening');advance(239);assert.equal(poses.at(-1).phase,'idle');
 advance(1);assert.equal(poses.at(-1).phase,'listening');
 send('thinking');advance(400);assert.equal(poses.at(-1).phase,'listening');
 send('speaking',.8);advance(150);assert.equal(poses.at(-1).phase,'speaking');assert.equal(poses.at(-1).level,.8);
 send('thinking');assert.equal(poses.at(-1).level,0);
 advance(450);assert.equal(poses.at(-1).phase,'speaking');
 send('speaking',.3);advance(750);assert.equal(poses.at(-1).phase,'speaking');assert.equal(poses.at(-1).level,.3);
 send('thinking');advance(950);assert.equal(poses.at(-1).phase,'thinking');
 send('listening');art.reset();advance(1000);assert.equal(poses.at(-1).phase,'idle');
});

test('all idle emoji are distinct and never override voice or a busy reply',()=>{
 assert.equal(ambientExpressions.length,18);
 assert.equal(new Set(ambientExpressions.map(x=>x[2])).size,16);
 assert.equal(new Set(ambientExpressions.map(x=>x[1])).size,18);
 assert.notEqual(chooseAmbient(ambientExpressions[0][0],()=>0)[0],ambientExpressions[0][0]);
 for(const ambient of ambientExpressions){
  assert.equal(mascotPresentation({ambient}).reaction,ambient[1]);
  assert.equal(mascotPresentation({ambient,busy:true}).reaction,'…');
  assert.equal(mascotPresentation({ambient,phase:'listening'}).reaction,'◌');
 }
});

test('ambient moods have body gestures without replacing voice poses',()=>{
 assert.equal(ambientGesture('happy'),'dance');
 assert.equal(ambientGesture('surprised'),'hop');
 assert.equal(ambientGesture('constructor'),'');
 for(const ambient of ambientExpressions){
  assert.ok(mascotPresentation({ambient}).gesture);
  assert.equal(mascotPresentation({ambient,busy:true}).gesture,'');
  assert.equal(mascotPresentation({ambient,phase:'speaking'}).gesture,'');
 }
});

test('all eight new gestures pair with their intended emoji and random playback avoids repeating the movement',()=>{
 const expected={wave:'👋',hug:'🤗',stretch:'☀️','high-five':'🙌',bloom:'🌸',giggle:'😄',bubble:'🫧',heart:'🫶',twirl:'💫',sway:'🎶'};
 for(const [gesture,emoji] of Object.entries(expected)){
  const frame=ambientExpressions.find(x=>x[2]===gesture);
  assert.equal(mascotPresentation({ambient:frame}).reaction,emoji);
  assert.equal(mascotPresentation({ambient:frame}).gesture,gesture);
 }
 const range=Array.from({length:14},(_,i)=>(i+.25)/14);
 assert.equal(new Set(range.map(r=>chooseAmbient(null,()=>r)[2])).size,14);
 const dance=ambientExpressions.find(x=>x[2]==='dance');
 for(const r of range)assert.notEqual(chooseAmbient(dance,()=>r)[2],'dance');
});

test('the ribbon tips articulate separately and return smoothly to rest',async()=>{
 const {ribbonTips}=await import('../velia-ribbon-shape.mjs');
 const atRest=[0,0,0,0];
 for(const g of ['wave','hug','high-five','bloom','heart']){
  assert.deepEqual(ribbonTips(g,0),atRest);
  assert.deepEqual(ribbonTips(g,1),atRest);
  assert.notDeepEqual(ribbonTips(g,.44),atRest);
 }
 const wave=ribbonTips('wave',.32);
 assert.deepEqual(wave.slice(0,2),[0,0]);assert.notEqual(wave[2],0);
 assert.ok(Math.abs(ribbonTips('bloom',.5299)[0]-ribbonTips('bloom',.5301)[0])<.06);
});

test('ambient reactions start within a second, cycle repeatedly, and resume after a blocked interval',()=>{
 let now=0,seq=0,enabled=true;
 const scheduled=new Map(),seen=[];
 const loop=createAmbientLoop({eligible:()=>enabled,random:()=>.5,paint:frame=>seen.push([now,frame?.[2]]),
  setTimer(fn,delay){scheduled.set(++seq,[now+delay,fn]);return seq;},clearTimer(id){scheduled.delete(id);}});
 function advance(target){
  for(;;){
   const next=[...scheduled].sort((a,b)=>a[1][0]-b[1][0])[0];
   if(!next||next[1][0]>target)break;
   const [id,[at,fn]]=next;now=at;scheduled.delete(id);fn();
  }
  now=target;
 }
 loop.sync();loop.sync();
 assert.equal(scheduled.size,1);
 advance(975);assert.ok(seen[0][1]);advance(33000);
 const gestures=seen.filter(x=>x[1]);
 assert.deepEqual(gestures.map(x=>x[0]),[975,16975,32975]);
 assert.notEqual(gestures[0][1],gestures[1][1]);
 assert.notEqual(gestures[1][1],gestures[2][1]);
 enabled=false;loop.sync();
 assert.equal(seen.at(-1)[1],undefined);assert.equal(scheduled.size,0);
 advance(60000);assert.equal(seen.filter(x=>x[1]).length,3);
 enabled=true;loop.sync();advance(73900);
 assert.equal(seen.filter(x=>x[1]).length,4);
});

test('notification expression does not override voice, busy state or its real label',()=>{
 assert.equal(mascotPresentation({signal:'notice'}).reaction,'🔔');
 assert.equal(mascotPresentation({signal:'notice',busy:true}).reaction,'…');
 assert.equal(mascotPresentation({signal:'notice',phase:'speaking'}).reaction,'♫');
});

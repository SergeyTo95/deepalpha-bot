/** Original VELIA ribbon. Procedural SVG, no textures or external libraries. */
const NS='http://www.w3.org/2000/svg';
let instance=0;
const STEPS=44, PI=Math.PI;
export const RIBBON_MORPH_MS=540;
const RESPONSE=.0125;
const clamp=(n)=>Math.max(0,Math.min(1,n));
const round=n=>Math.round(n*100)/100;
const V=[[27,34],[31,49],[43,71],[56,92],[68,102],[81,93],[96,72],[106,47],[111,28]];
const PHASE={idle:[0,0,91],listening:[1,0,70],thinking:[0,1,69],speaking:[0,0,91]};
// Left and right aperture, slant, eye smile, width, gaze offset, brow.
const FACE={
 neutral:[1,1,0,0,0,1,0,0,0],
 happy:[.79,.76,-4,4,.50,1.04,0,-.75,.65],
 focused:[.86,.84,8,-8,0,.98,0,.45,-.3],
 surprised:[1.23,1.22,0,0,0,1.07,0,-1.1,1.5],
 doubtful:[.8,1.12,13,-8,0,1,2,0,1.45],
 compassionate:[.91,.91,-11,11,.25,.95,0,1.2,.15],
 curious:[1.16,.94,4,-6,.08,1.01,-1.5,-.7,1.1],
 playful:[.42,1.05,-3,4,.65,1.03,1,-.35,.4],
 laughing:[.46,.46,-3,3,.96,1.01,0,-.35,.7],
};
function catmull(t){
 const u=t*(V.length-1),i=Math.min(V.length-2,Math.floor(u)),s=u-i;
 const [a,b,c,d]=[V[Math.max(0,i-1)],V[i],V[i+1],V[Math.min(V.length-1,i+2)]];
 return [0,1].map(k=>.5*(2*b[k]+(-a[k]+c[k])*s+(2*a[k]-5*b[k]+4*c[k]-d[k])*s*s+(-a[k]+3*b[k]-3*c[k]+d[k])*s*s*s));
}
function halo(t,diamond){
 const a=-1.88-5.68*t;
 const shape=x=>Math.sign(x)*Math.pow(Math.abs(x),diamond?1.49:1);
 return [70+(diamond?47:38)*shape(Math.cos(a)),69+(diamond?47:39)*shape(Math.sin(a))];
}
const bases=Array.from({length:STEPS+1},(_,i)=>{
 const t=i/STEPS;
 return {v:catmull(t),c:halo(t,false),d:halo(t,true),sin:Math.sin(PI*t),twist:Math.cos((t-.18)*PI*2)};
});
const tipGestures=new Set(['wave','hug','high-five','bloom','heart']);
const TIP_MS=1850;
export function ribbonTips(gesture,progress){
 if(progress<=0||progress>=1||!tipGestures.has(gesture))return [0,0,0,0];
 const ease=Math.sin(PI*progress)**1.45;
 if(gesture==='wave')return [0,0,17*ease*Math.sin(PI*4*progress),-5*ease];
 if(gesture==='high-five')return [0,0,-5*ease,-21*ease];
 if(gesture==='hug')return [27*ease,17*ease,-27*ease,19*ease];
 if(gesture==='bloom'){
  const p=progress<.53?Math.sin(PI*progress/.53):-.52*Math.sin(PI*(progress-.53)/.47);
  return [19*p,23*p,-19*p,24*p];
 }
 return [36*ease,-7*ease,-36*ease,-3*ease];
}
function geometry(c,d,tips){
 const points=bases.map(({v,c:o,d:h},i)=>{
  const t=i/STEPS,l=(1-t)**3,r=t**3;
  return [v[0]+(o[0]-v[0])*c+(h[0]-v[0])*d+l*tips[0]+r*tips[2],
   v[1]+(o[1]-v[1])*c+(h[1]-v[1])*d+l*tips[1]+r*tips[3]];
 });
 return points.map(([x,y],i)=>{
  const [a,b]=points[Math.max(0,i-1)],[p,q]=points[Math.min(STEPS,i+1)];
  const tangent=Math.hypot(p-a,q-b)||1,{sin,twist}=bases[i];
  const body=(13.8+4.8*sin+3.3*twist)*(1-(c+d)*.23),taper=.42+.58*Math.pow(sin,.28);
  return [x,y,-(q-b)/tangent,(p-a)/tangent,body*taper];
 });
}
function band(rails,lo,hi,rounded=true){
 const edge=f=>rails.map(([x,y,nx,ny,w],i)=>{
  const k=typeof f==='function'?f(i/STEPS):f;
  return [x+nx*w*k,y+ny*w*k];
 });
 const front=edge(lo),back=edge(hi).reverse(),xy=([x,y])=>round(x)+','+round(y);
 // Semicircular caps follow the tangent so the ends soften into the band.
 const cap=(from,to,rail,direction)=>{
  const k=Math.hypot(to[0]-from[0],to[1]-from[1])*2/3;
  const dx=rail[3]*direction*k,dy=-rail[2]*direction*k;
  return 'C'+xy([from[0]+dx,from[1]+dy])+' '+xy([to[0]+dx,to[1]+dy])+' '+xy(to);
 };
 if(!rounded)return 'M'+front.concat(back).map(xy).join('L')+'Z';
 return 'M'+front.map(xy).join('L')+cap(front.at(-1),back[0],rails.at(-1),1)
  +'L'+back.slice(1).map(xy).join('L')+cap(back.at(-1),front[0],rails[0],-1)+'Z';
}
function eyePath(ry,smile){
 const width=6.7,top=-ry*(1+.4*smile),lower=ry*(1-smile)-ry*.38*smile;
 return 'M'+(-width)+',0 C'+(-width*.7)+','+round(top)+' '+(width*.75)+','+round(top)+' '+width+',0 C'+(width*.72)+','+round(lower)+' '+(-width*.8)+','+round(lower)+' '+(-width)+',0Z';
}

export function createRibbonShape(root){
 const doc=root.ownerDocument,win=doc.defaultView,id='velia-ribbon-'+(++instance)+'-';
 const attrs=(node,values)=>{for(const [k,v] of Object.entries(values))node.setAttribute(k,String(v));};
 const node=(tag,a={},parent)=>{
  const e=doc.createElementNS(NS,tag);attrs(e,a);parent?.append(e);return e;
 };
 const url=name=>'url(#'+id+name+')';
 const svg=node('svg',{viewBox:'0 0 140 140',width:'100%',height:'100%','aria-hidden':'true',focusable:'false',class:'velia-ribbon-shape'});
 const defs=node('defs',{},svg);
 function gradient(type,name,a,colors){
  const g=node(type,{id:id+name,...a},defs);
  for(const [offset,color,opacity=1] of colors)node('stop',{offset,'stop-color':color,'stop-opacity':opacity},g);
 }
 gradient('radialGradient','shadow',{},[[0,'#112949',.3],[.58,'#133f57',.13],[1,'#132a44',0]]);
 gradient('linearGradient','edge',{gradientUnits:'userSpaceOnUse',x1:12,y1:32,x2:120,y2:125},[
  [0,'#529a99'],[.29,'#154c64'],[.64,'#10335e'],[1,'#152b5b']]);
 gradient('linearGradient','satin',{gradientUnits:'userSpaceOnUse',x1:11,y1:68,x2:106,y2:125},[
  [0,'#93daca'],[.21,'#a8e3d4'],[.46,'#45b7b4'],[.68,'#4282ae'],[.86,'#34589a'],[1,'#555894']]);
 gradient('linearGradient','turn',{gradientUnits:'userSpaceOnUse',x1:18,y1:96,x2:117,y2:40},[
  [0,'#105073',.46],[.3,'#174f70',.12],[.56,'#2a7194',.25],[.8,'#a4e8d8',.18],[1,'#d2fff2',.28]]);
 gradient('linearGradient','gloss',{gradientUnits:'userSpaceOnUse',x1:22,y1:37,x2:110,y2:112},[
  [0,'#effff8',.56],[.33,'#c4fff1',.3],[.62,'#94e0f3',.01],[1,'#d5dcff',.26]]);
 gradient('radialGradient','iris',{cx:'42%',cy:'30%',r:'72%'},[[0,'#15546c'],[.54,'#0b344d'],[1,'#07172e']]);
 const shadow=node('ellipse',{cx:70,cy:123,rx:39,ry:10,fill:url('shadow')},svg);
 gradient('radialGradient','face',{cx:'47%',cy:'46%',r:'55%'},[[0,'#3a829f',.53],[.57,'#286a89',.3],[1,'#204560',0]]);
 const floating=node('g',{class:'velia-ribbon-pose'},svg);
 const face=node('ellipse',{cx:70,cy:69,rx:29,ry:25,fill:url('face'),opacity:0},floating);
 const under=node('path',{fill:url('edge'),stroke:url('edge'),'stroke-width':2.4,'stroke-linejoin':'round',transform:'translate(1.8 3.3)'},floating);
 const body=node('path',{fill:url('satin'),stroke:url('satin'),'stroke-width':2.2,'stroke-linejoin':'round'},floating);
 const fold=node('path',{fill:url('turn')},floating),gloss=node('path',{fill:url('gloss')},floating);
 const eyeGroup=node('g',{class:'velia-mascot-eyes'},floating);
 const eyes=[0,1].map(()=>{
  const g=node('g',{},eyeGroup);
  const rim=node('path',{fill:'#a9ddd9','fill-opacity':.75,stroke:'#e6fff7','stroke-opacity':.55,'stroke-width':1.25},g);
  const iris=node('path',{fill:url('iris'),stroke:'#0c2c44','stroke-width':.4},g);
  const shine=node('circle',{cx:-1.45,cy:-1.45,r:1.06,fill:'#ecfff9'},g);
  const brow=node('path',{d:'M-4.8 -6.8Q0 -9.5 4.7 -7',fill:'none',stroke:'#0b3954','stroke-width':1.05,'stroke-linecap':'round'},g);
  return {g,rim,iris,shine,brow};
 });
 root.append(svg);
 const mq=win?.matchMedia?.('(prefers-reduced-motion: reduce)');
 const request=win?.requestAnimationFrame?.bind(win),cancel=win?.cancelAnimationFrame?.bind(win);
 const now=()=>win?.performance?.now?.()??Date.now();
 let phase='idle',expression='neutral',energy=0;
 let current=[...PHASE.idle,...FACE.neutral],from=current,to=current,velocity=current.map(()=>0),startVelocity=velocity;
 let start=0,frame=null,dead=false,paintedGeometry='',paintedEnergy=-1;
 let gestureName='',gestureStart=0,gestureFrame=-1;
 function paintEnergy(){
  if(energy===paintedEnergy)return;
  paintedEnergy=energy;
  const motion=mq?.matches?0:energy;
  if(floating.style)floating.style.transform=motion?'rotate('+round(motion*1.1)+'deg) scale('+round(1+motion*.025)+')':'none';
 }
 function paint(){
  let [c,d,ey,l,r,sl,sr,smile,width,dx,dy,brows]=current;
  c=clamp(c);d=clamp(d);
  const total=Math.max(1,c+d);c/=total;d/=total;
  const tips=ribbonTips(gestureName,gestureFrame*1000/24/TIP_MS);
  const key=c.toFixed(3)+':'+d.toFixed(3)+':'+tips.map(round).join(',');
  if(key!==paintedGeometry){
   paintedGeometry=key;
   const rails=geometry(c,d,tips),outline=band(rails,-1,1);
   under.setAttribute('d',outline);body.setAttribute('d',outline);
   fold.setAttribute('d',band(rails,.34,t=>1-.1*Math.sin(PI*t),false));
   gloss.setAttribute('d',band(rails,t=>-.69+.2*Math.sin(PI*t),t=>-.12+.1*Math.sin(2*PI*t),false));
   attrs(shadow,{rx:round(39-5*c-5*d),opacity:round(1-.16*c-.09*d)});
   attrs(face,{opacity:round(c*.65+d*.6),rx:round(29+4*d),ry:round(25+3*d)});
  }
  paintEnergy();
  for(const [i,e] of eyes.entries()){
   const open=i?r:l,slant=i?sr:sl,x=70+(i?8.9:-8.9)+dx,y=ey+dy+(i?-.14:.14)*brows;
   e.g.setAttribute('transform','translate('+round(x)+','+round(y)+') rotate('+round(slant)+') scale('+round(width)+',1)');
   const path=eyePath(6.15*Math.max(.3,open),clamp(smile));
   e.rim.setAttribute('d',path);e.iris.setAttribute('d',path);
   attrs(e.shine,{cy:round(-1.65*open-1.01*smile),opacity:round(1-smile*.72)});
   attrs(e.brow,{transform:'translate(0,'+round(-brows-(open-1)*4)+')',opacity:round(clamp(.46+Math.abs(brows)*.28))});
  }
 }
 const target=()=>[...PHASE[phase],...FACE[expression]];
 function stopFrame(){if(frame!==null)cancel?.(frame);frame=null;}
 function instant(){stopFrame();current=to=target();velocity=current.map(()=>0);paint();}
 // Retarget in flight without resetting velocity, e.g. when a reply is interrupted.
 function advance(ts){
  const time=Math.max(0,ts-start);
  if(time>=RIBBON_MORPH_MS){current=to;velocity=to.map(()=>0);return false;}
  const decay=Math.exp(-RESPONSE*time);
  current=from.map((value,i)=>{
   const delta=value-to[i],sum=startVelocity[i]+RESPONSE*delta;
   return to[i]+(delta+sum*time)*decay;
  });
  velocity=from.map((value,i)=>{
   const delta=value-to[i],sum=startVelocity[i]+RESPONSE*delta;
   return (startVelocity[i]-RESPONSE*sum*time)*decay;
  });
  return true;
 }
 function step(ts){
  frame=null;if(dead)return;
  const running=advance(ts),moving=Boolean(gestureName&&ts-gestureStart<TIP_MS);
  const nextFrame=moving?Math.floor((ts-gestureStart)*24/1000):-1;
  if(running||gestureFrame!==nextFrame||!moving){
   gestureFrame=nextFrame;paint();
  }
  if((running||moving)&&request)frame=request(step);
 }
 function update({phase:nextPhase,expression:nextExpression,level}={}){
  if(dead)return;
  nextPhase=Object.hasOwn(PHASE,nextPhase)?nextPhase:phase;
  nextExpression=Object.hasOwn(FACE,nextExpression)?nextExpression:expression;
  const nextEnergy=nextPhase==='speaking'&&!mq?.matches&&Number.isFinite(level)?Math.round(clamp(level)*32)/32:0;
  if(nextEnergy!==energy){energy=nextEnergy;paintEnergy();}
  if(nextPhase===phase&&nextExpression===expression)return;
  const time=now();if(frame!==null)advance(time);
  phase=nextPhase;expression=nextExpression;
  if(mq?.matches||!request){instant();return;}
  from=current;startVelocity=velocity;to=target();start=time;
  if(frame===null)frame=request(step);
 }
 function gesture(next){
  const name=!mq?.matches&&request&&tipGestures.has(next)?next:'';
  if(dead||gestureName===name)return;
  gestureName=name;gestureFrame=-1;gestureStart=now();
  if(name&&frame===null)frame=request(step);
  else if(!name)paint();
 }
 const motionChange=()=>{if(mq?.matches){energy=0;gestureName='';gestureFrame=-1;}paintedEnergy=-1;instant();};
 mq?.addEventListener?.('change',motionChange);
 if(!mq?.addEventListener)mq?.addListener?.(motionChange);
 paint();
 return {update,gesture,destroy(){
  if(dead)return;dead=true;stopFrame();mq?.removeEventListener?.('change',motionChange);
  if(!mq?.removeEventListener)mq?.removeListener?.(motionChange);
  svg.remove();
 }};
}

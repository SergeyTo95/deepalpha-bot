/** Original VELIA ribbon. Procedural SVG, no textures or external libraries. */
const NS='http://www.w3.org/2000/svg';
let instance=0;
const STEPS=48, PI=Math.PI;
const clamp=(n)=>Math.max(0,Math.min(1,n));
const round=n=>Math.round(n*100)/100;
const V=[[27,34],[31,49],[43,71],[56,92],[68,102],[81,93],[96,72],[106,47],[111,28]];
const PHASE={idle:[0,0,91],listening:[1,0,70],thinking:[0,1,69],speaking:[0,0,91]};
// Left and right aperture, slant, eye smile, width, gaze offset, brow.
const FACE={
 neutral:[1,1,0,0,0,1,0,0,0],
 happy:[.65,.65,-5,5,.72,1.08,0,-1.2,1],
 focused:[.77,.77,12,-12,0,.95,0,.65,-.6],
 surprised:[1.33,1.33,0,0,0,1.13,0,-1.5,2.1],
 doubtful:[.8,1.12,13,-8,0,1,2,0,1.45],
 compassionate:[.91,.91,-11,11,.25,.95,0,1.2,.15],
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
 return {v:catmull(t),c:halo(t,false),d:halo(t,true),sin:Math.sin(PI*t),twist:Math.cos((t-.18)*PI*2),pulse:Math.sin(2*PI*t)};
});
function geometry(c,d,level){
 const points=bases.map(({v,c:o,d:h,sin,pulse})=>[
  v[0]+(o[0]-v[0])*c+(h[0]-v[0])*d+pulse*level*4,
  v[1]+(o[1]-v[1])*c+(h[1]-v[1])*d+sin*level*3
 ]);
 return points.map(([x,y],i)=>{
  const [a,b]=points[Math.max(0,i-1)],[p,q]=points[Math.min(STEPS,i+1)];
  const tangent=Math.hypot(p-a,q-b)||1,{sin,twist}=bases[i];
  const body=(13.8+4.8*sin+3.3*twist)*(1-(c+d)*.23),taper=.42+.58*Math.pow(sin,.28);
  return [x,y,-(q-b)/tangent,(p-a)/tangent,(body+level*2.6)*taper];
 });
}
function band(rails,lo,hi){
 const edge=f=>rails.map(([x,y,nx,ny,w],i)=>{
  const k=typeof f==='function'?f(i/STEPS):f;
  return round(x+nx*w*k)+','+round(y+ny*w*k);
 });
 return 'M'+edge(lo).concat(edge(hi).reverse()).join('L')+'Z';
}
function eyePath(ry,smile){
 const width=6.2,top=-ry*(1+.4*smile),lower=ry*(1-smile)-ry*.38*smile;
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
  [0,'#86e0cf'],[.18,'#a2efd7'],[.43,'#29b9b5'],[.67,'#3678ad'],[.84,'#2c519d'],[1,'#544d94']]);
 gradient('linearGradient','turn',{gradientUnits:'userSpaceOnUse',x1:18,y1:96,x2:117,y2:40},[
  [0,'#054a72',.78],[.3,'#164d78',.23],[.56,'#286897',.54],[.8,'#a3f5de',.4],[1,'#d4fff2',.56]]);
 gradient('linearGradient','gloss',{gradientUnits:'userSpaceOnUse',x1:22,y1:37,x2:110,y2:112},[
  [0,'#f0fff8',.87],[.33,'#b8fff1',.51],[.62,'#94e0f3',.01],[1,'#d5dcff',.53]]);
 gradient('radialGradient','iris',{cx:'42%',cy:'30%',r:'72%'},[[0,'#15546c'],[.54,'#0b344d'],[1,'#07172e']]);
 const shadow=node('ellipse',{cx:70,cy:123,rx:39,ry:10,fill:url('shadow')},svg);
 const floating=node('g',{},svg);
 const under=node('path',{fill:url('edge'),stroke:url('edge'),'stroke-width':2.4,'stroke-linejoin':'round',transform:'translate(1.8 3.3)'},floating);
 const body=node('path',{fill:url('satin'),stroke:url('satin'),'stroke-width':2.2,'stroke-linejoin':'round'},floating);
 const fold=node('path',{fill:url('turn')},floating),gloss=node('path',{fill:url('gloss')},floating);
 const eyeGroup=node('g',{class:'velia-mascot-eyes'},floating);
 const eyes=[0,1].map(()=>{
  const g=node('g',{},eyeGroup);
  const rim=node('path',{fill:'#b9f4eb','fill-opacity':.8,stroke:'#e6fff7','stroke-opacity':.8,'stroke-width':1.5},g);
  const iris=node('path',{fill:url('iris'),stroke:'#0c2c44','stroke-width':.4},g);
  const shine=node('circle',{cx:-1.45,cy:-1.45,r:.92,fill:'#ecfff9'},g);
  const brow=node('path',{d:'M-4.8 -6.8Q0 -9.5 4.7 -7',fill:'none',stroke:'#0b3954','stroke-width':1.05,'stroke-linecap':'round'},g);
  return {g,rim,iris,shine,brow};
 });
 root.append(svg);
 const mq=win?.matchMedia?.('(prefers-reduced-motion: reduce)');
 const request=win?.requestAnimationFrame?.bind(win),cancel=win?.cancelAnimationFrame?.bind(win);
 const now=()=>win?.performance?.now?.()??Date.now();
 let phase='idle',expression='neutral',energy=0;
 let current=[...PHASE.idle,0,...FACE.neutral],from=current,to=current;
 let start=0,duration=0,frame=null,dead=false;
 function paint(){
  const [c,d,ey,level,l,r,sl,sr,smile,width,dx,dy,brows]=current,motion=mq?.matches?0:level;
  const rails=geometry(c,d,motion),outline=band(rails,-1,1);
  under.setAttribute('d',outline);body.setAttribute('d',outline);
  fold.setAttribute('d',band(rails,.31,t=>1-.07*Math.sin(PI*t)));
  gloss.setAttribute('d',band(rails,t=>-.65+.24*Math.sin(PI*t),t=>-.15+.13*Math.sin(2*PI*t)));
  floating.setAttribute('transform','rotate('+round(motion*(2.8-2*c))+' 70 76)');
  attrs(shadow,{rx:round(39-5*c-5*d+3*motion),opacity:round(1-.16*c-.09*d-.07*motion)});
  for(const [i,e] of eyes.entries()){
   const open=i?r:l,slant=i?sr:sl,x=70+(i?8.45:-8.45)+dx,y=ey+dy+(i?-.14:.14)*brows;
   e.g.setAttribute('transform','translate('+round(x)+','+round(y)+') rotate('+round(slant)+') scale('+round(width)+',1)');
   const path=eyePath(5.6*open,smile);
   e.rim.setAttribute('d',path);e.iris.setAttribute('d',path);
   attrs(e.shine,{cy:round(-1.65*open-1.01*smile),opacity:round(1-smile*.72)});
   attrs(e.brow,{transform:'translate(0,'+round(-brows-(open-1)*4)+')',opacity:round(clamp(.46+Math.abs(brows)*.28))});
  }
 }
 const target=()=>[...PHASE[phase],mq?.matches?0:energy,...FACE[expression]];
 function stopFrame(){if(frame!==null)cancel?.(frame);frame=null;}
 function instant(){stopFrame();current=target();paint();}
 function step(ts){
  frame=null;if(dead)return;
  const t=clamp((ts-start)/Math.max(1,duration)),e=t*t*(3-2*t);
  current=from.map((v,i)=>v+(to[i]-v)*e);paint();
  if(t<1&&request)frame=request(step);
 }
 function update({phase:nextPhase,expression:nextExpression,level}={}){
  if(dead)return;
  nextPhase=Object.hasOwn(PHASE,nextPhase)?nextPhase:phase;
  nextExpression=Object.hasOwn(FACE,nextExpression)?nextExpression:expression;
  level=nextPhase==='speaking'&&!mq?.matches&&Number.isFinite(level)?clamp(level):0;
  const changed=nextPhase!==phase||nextExpression!==expression;
  if(!changed&&Math.abs(level-energy)<.015)return;
  if(phase==='speaking'&&nextPhase!=='speaking')current=current.map((v,i)=>i===3?0:v);
  phase=nextPhase;expression=nextExpression;energy=level;to=target();
  if(mq?.matches||!request){instant();return;}
  if(changed||frame===null){from=current;start=now();duration=changed?390:90;}
  if(frame===null)frame=request(step);
 }
 const motionChange=()=>{if(mq?.matches)energy=0;instant();};
 mq?.addEventListener?.('change',motionChange);
 if(!mq?.addEventListener)mq?.addListener?.(motionChange);
 paint();
 return {update,destroy(){
  if(dead)return;dead=true;stopFrame();mq?.removeEventListener?.('change',motionChange);
  if(!mq?.removeEventListener)mq?.removeListener?.(motionChange);
  svg.remove();
 }};
}

// Original small SVG costumes for the VELIA ribbon, not copied character art.
// Every contour is decorative, in the same 140x140 viewBox as the mascot.
const NS='http://www.w3.org/2000/svg';
const path=(d,fill,stroke='none',width=1,cls='')=>['path',{d,fill,stroke,'stroke-width':width,'stroke-linecap':'round','stroke-linejoin':'round',...(cls?{class:cls}:{})}];
const ellipse=(cx,cy,rx,ry,fill,stroke='none',width=1,cls='')=>['ellipse',{cx,cy,rx,ry,fill,stroke,'stroke-width':width,...(cls?{class:cls}:{})}];
const line=(x1,y1,x2,y2,stroke,width,cls='')=>['line',{x1,y1,x2,y2,stroke,'stroke-width':width,'stroke-linecap':'round',...(cls?{class:cls}:{})}];
const group=(cls,...parts)=>['g',{class:cls},parts];
const gem=(x,y,color)=>path('M'+x+' '+(y-5)+'l4 5-4 5-4-5z',color,'#fff3',.8);
const cape=(fill,edge)=>path('M42 61Q23 91 18 121Q41 131 66 118Q92 132 120 120Q113 87 99 61L70 91Z',fill,edge,1.5);
const belt=(fill,buckle)=>[path('M51 109Q70 115 89 109L87 116Q70 121 53 116Z',fill,'#141b24',.9),path('M65 111h10v7H65z',buckle,'#fff8',.8)];
const collar=(left,right,edge)=>[path('M36 50L49 64L56 80L47 79L38 70Z',left,edge,1),path('M104 50L91 64L84 80L93 79L102 70Z',right,edge,1)];
const crystal=(x,y)=>path('M'+x+' '+(y-8)+'l5 9-5 8-5-8Z','#bdfcff','#5d9fd5',1);
const star=(x,y,fill)=>path('M'+x+' '+(y-7)+'l2 5 5 2-5 2-2 5-2-5-5-2 5-2Z',fill,'#fff5',.8);
export const COSTUMES=Object.freeze({
 classic:{gesture:'',back:[],front:[]},
 business:{
  gesture:'nod',back:[path('M40 68L20 113L56 124L70 110L84 124L120 113L100 68Z','#26364b','#7586a1',1.5)],
  front:[...collar('#273c54','#344f69','#b0c3d1'),path('M59 101l11 6 11-6-5 12H64Z','#f7ede2','#b9c0d5',1),...belt('#192838','#d0b18c'),ellipse(80,107,1.9,1.9,'#f4cf78')]
 },
 evening:{
  gesture:'twirl',back:[path('M52 83Q50 100 30 119Q70 138 110 119Q90 100 88 83Z','#6f204a','#edb6ce',1.5),path('M54 94Q46 116 44 123M86 94Q94 116 96 123','none','#c46392',1.4)],
  front:[...collar('#d35a97','#8c3a71','#f7bddb'),path('M52 112Q70 118 88 112L84 117Q70 123 56 117Z','#f4d7a1','#a96b40',1),gem(70,116,'#fff1b4'),star(26,102,'#f8d7ed')]
 },
 cozy:{
  gesture:'stretch',back:[path('M35 70Q30 91 25 118Q70 129 115 118Q110 91 105 70Z','#bb795f','#e7b6a1',1.6)],
  front:[path('M40 57Q45 81 58 93L51 99Q35 85 31 65Z','#dfaa88','#775446',1),path('M100 57Q95 81 82 93L89 99Q105 85 109 65Z','#dfaa88','#775446',1),path('M50 105Q70 111 90 105L89 118Q70 124 51 118Z','#e9b99c','#98634f',1.4),line(58,112,58,118,'#a86752',1.3),line(64,113,64,119,'#a86752',1.3),line(70,114,70,120,'#a86752',1.3),line(76,113,76,119,'#a86752',1.3),line(82,112,82,118,'#a86752',1.3)]
 },
 sport:{
  gesture:'hop',back:[path('M41 70L27 114Q70 128 113 114L99 70Z','#5b3bb0','#d5cef8',1.7)],
  front:[path('M34 52L42 69L52 83L47 89L36 75L29 60Z','#6450d8','#eae5ff',1.1),path('M106 52L98 69L88 83L93 89L104 75L111 60Z','#6450d8','#eae5ff',1.1),path('M51 107Q70 114 89 107L86 117Q70 122 54 117Z','#382884','#e7dfff',1.2),line(55,112,85,112,'#caff79',2.3),ellipse(70,29,27,4,'#e8e4ff','#7c63ca',1.3)]
 },
 'forest-princess':{
  gesture:'wave',back:[path('M51 80Q44 105 24 122Q68 135 116 122Q96 105 89 80Z','#3f7958','#d9c38c',1.6),ellipse(22,33,9,5,'#78bd72','#275c4a',1.5),ellipse(118,33,9,5,'#78bd72','#275c4a',1.5)],
  front:[...collar('#41895f','#65b779','#d8bd77'),...belt('#467358','#efd2a1'),path('M54 25L58 13L64 20L70 10L76 20L82 13L86 25Z','#efd88c','#ad8b50',1.3),gem(70,20,'#5aaa88'),ellipse(24,30,3,3,'#e4ce8c'),ellipse(116,30,3,3,'#e4ce8c')]
 },
 'space-knight':{
  gesture:'sway',back:[cape('#3a3449','#907a8b'),path('M31 59Q32 21 70 13Q107 21 109 59L96 48Q92 28 70 25Q48 28 44 48Z','#55445a','#aa95a8',1.4)],
  front:[...collar('#d6bda0','#b69a88','#f8debe'),...belt('#33283b','#c6a681'),group('velia-costume-lightblade',
    line(110,98,128,33,'#146fbb',11),line(110,98,128,33,'#68dbff',7),line(110,98,128,33,'#eeffff',3),
    line(107,108,111,96,'#d2cbd4',6),line(109,102,111,97,'#595168',3),ellipse(107,108,2.6,2.3,'#ece4d3'))]
 },
 'ice-queen':{
  gesture:'twirl',back:[path('M44 62Q27 98 15 122Q52 130 70 119Q88 130 125 122Q113 98 96 62Z','#356f9b','#a8e6fc',2),path('M26 118l13-37 9 29 10-23 12 28 12-28 10 23 9-29 13 37Z','#9edcf5','#e8fdff',1.1)],
  front:[...collar('#77b9d9','#a9ddf1','#e3fbff'),path('M49 29L52 14L60 21L70 6L80 21L88 14L91 29Z','#c0f5ff','#589acf',1.3),crystal(70,21),...belt('#5d9fc7','#e7fdff'),group('velia-costume-glint',crystal(18,67),crystal(122,67),star(96,119,'#f0fbff'))]
 },
 witch:{
  gesture:'ponder',back:[cape('#422f68','#9676c4'),path('M40 27L67 7L77 16L81 28Z','#483071','#b68de5',1.5)],
  front:[path('M40 28Q68 20 98 28L96 34Q68 39 39 34Z','#604087','#d9b7ee',1.5),path('M58 22L72 24L71 28H59Z','#e2bd72','#fff1bc',1),...collar('#604087','#7b4ca3','#d7a7ed'),...belt('#432c62','#e2bd72'),group('velia-costume-wand',line(111,105,126,62,'#dfb6f4',3.5),star(128,58,'#fff2ab'))]
 },
 cyber:{
  gesture:'hop',back:[path('M35 65L19 120L53 124L70 110L87 124L121 120L105 65Z','#243047','#3bedd3',1.5)],
  front:[path('M34 45L50 63L59 85L50 81L32 62Z','#35465d','#6bf9e0',1.6),path('M106 45L90 63L81 85L90 81L108 62Z','#35465d','#6bf9e0',1.6),path('M52 107L70 113L88 107L84 119H56Z','#2c3b50','#6bf9e0',1.6),group('velia-costume-glint',gem(70,115,'#83ffe1'),line(21,63,29,78,'#69ffe1',3),line(119,63,111,78,'#69ffe1',3))]
 },
 fairy:{
  gesture:'sway',back:[group('velia-costume-wings',path('M44 77Q8 16 7 55Q8 89 45 100Q12 89 17 113Q41 128 61 98Z','#b9e9da','#70bcb4',1.5),path('M96 77Q132 16 133 55Q132 89 95 100Q128 89 123 113Q99 128 79 98Z','#c8b5f5','#a890d9',1.5)),path('M52 90Q45 111 37 122Q70 136 103 122Q95 111 88 90Z','#6aaf97','#ddf8cc',1.5)],
  front:[...collar('#73c89c','#abdb9e','#ebf8c2'),...belt('#5d9f87','#f9daa2'),ellipse(63,26,5,5,'#ffd7e7','#d695bb',1),ellipse(70,21,5,5,'#f7e3a7','#d8b86b',1),ellipse(77,26,5,5,'#ffd7e7','#d695bb',1),star(22,58,'#fff0b6'),star(118,82,'#fff0b6')]
 }
});
export const COSTUME_IDS=Object.freeze(Object.keys(COSTUMES));
export function costumeId(value){return typeof value==='string'&&Object.hasOwn(COSTUMES,value)?value:'classic';}
export function costumeGesture(value){return COSTUMES[costumeId(value)].gesture;}
function build(doc,[tag,attrs,children=[]]){
 const node=doc.createElementNS(NS,tag);
 for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value));
 for(const part of children)node.append(build(doc,part));
 return node;
}
export function mountCostume(root,value){
 const id=costumeId(value),art=root.querySelector('.velia-mascot-art');
 if(!art)return;
 if(root.dataset.petCostume===id&&(id==='classic'||art.querySelector('.velia-costume-front')))return;
 root.dataset.petCostume=id;
 art.querySelectorAll('.velia-costume-layer').forEach(node=>node.remove());
 if(id==='classic')return;
 const doc=root.ownerDocument,look=COSTUMES[id];
 for(const layer of ['back','front']){
  if(!look[layer].length)continue;
  const svg=doc.createElementNS(NS,'svg');
  svg.setAttribute('viewBox','0 0 140 140');svg.setAttribute('class','velia-costume-layer velia-costume-'+layer);
  svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
  for(const part of look[layer])svg.append(build(doc,part));
  art.append(svg);
 }
}

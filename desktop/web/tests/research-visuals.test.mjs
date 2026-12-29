import test from 'node:test';
import assert from 'node:assert/strict';
import {wantsResearchVisuals,textOnlyResearch,chatResearchFigures,reportResearchFigures,briefResearchFigures} from '../research-visuals.mjs';
import {chatSpecialty,researchReportView} from '../features.mjs';
const sources=[{title:'Paper A',url:'https://example.org/a'},{title:'Paper B',url:'https://example.org/b'}];
const table=[['Group','Change (%)','Sources'],['Group A','-2.5%','[1]'],['Group B','4%','[2]']];
test('research question remains an ordinary chat, with automatic cited bar figure',()=>{
 const prompt='Что говорят научные исследования об эффекте?';
 assert.equal(chatSpecialty(prompt),null);assert(wantsResearchVisuals(prompt));
 const [chart]=chatResearchFigures({prompt,sources,tables:[table]});
 assert.equal(chart.type,'bar');assert.equal(chart.title,'Change (%)');
 assert.deepEqual(chart.rows.map(r=>[r.value,r.suffix,r.refs]),[[-2.5,'%',[1]],[4,'%',[2]]]);
 assert.equal(chart.basis,'answer'); // values from answer, not independently verified.
});
test('opt-out, unrelated chat and absent sources never create research visuals',()=>{
 for(const prompt of ['Только текст: научные исследования','Research, no charts','Что говорят исследования, без графиков','Привет'])assert.deepEqual(chatResearchFigures({prompt,sources,tables:[table]}),[]);
 assert(textOnlyResearch('исследования, без иллюстраций'));
 assert.deepEqual(chatResearchFigures({prompt:'research',tables:[table]}),[]);
});
test('refuse missing or swapped metrics, incompatible units, estimates and bad links',()=>{
 const figures=rows=>chatResearchFigures({prompt:'research',sources,tables:[rows]});
 assert.deepEqual(figures([['G','Change','Other'],['A','1','[1]'],['B','2','[2]']]),[]);
 assert.deepEqual(figures([['G','Change','Source'],['A','1%','[1]'],['B','2','[2]']]),[]);
 assert.deepEqual(figures([['G','Change','Source'],['A','~1','[1]'],['B','2','[2]']]),[]);
 assert.deepEqual(figures([['G','Change','Source'],['A','1 2','[1]'],['B','2','[2]']]),[]);
 assert.deepEqual(figures([['G','Change','Source'],['A','1','[1]'],['B','2','[9]']]),[]);
 assert.deepEqual(chatResearchFigures({prompt:'research',sources:[sources[0],{title:'bad',url:'javascript:alert(1)'}],tables:[table]}),[]);
});
test('evidence map only uses source references present in visible response, not code or headings',()=>{
 const answer='Some finding is stated in the first source. [1]\nAnother source reports a different finding. [2]\n```\nAn invented code statement. [1]\n```\n# A heading that is not evidence. [1]';
 const [map]=chatResearchFigures({prompt:'research',answer,sources});
 assert.equal(map.type,'evidence');assert.deepEqual(map.rows.map(r=>r.refs),[[1],[2]]);
 assert.deepEqual(chatResearchFigures({prompt:'research',answer:'An uncited assertion about results.',sources}),[]);
});
test('center figures use publication years and linked quotes only, suppress retracted conclusion',()=>{
 const item={report:{mission:{goal:'Research'},evidence:{citations:[
 {source_id:'a',title:'A',url:sources[0].url,published_year:2020},
 {source_id:'b',title:'B',url:sources[1].url,published_year:2022},
 {source_id:'c',title:'C',url:'https://example.org/c',published_year:2024,retraction_status:'retracted'},
 {source_id:'d',title:'D',url:'https://example.org/d',published_year:2023,possible_duplicate:true}],
 claim_evidence:[{statement:'First finding',source_ids:['a'],spans:[{source_id:'a',quote:'A cited excerpt for first.'}]},{statement:'Second finding',source_ids:['b'],spans:[{source_id:'b',quote:'Another excerpt for second.'}]}]}}};
 const figures=reportResearchFigures(researchReportView(item));
 assert.deepEqual(figures.map(x=>x.type),['bar','evidence']);assert.deepEqual(figures[0].rows.map(x=>[x.label,x.value]),[['2020',1],['2022',1]]);
 assert.equal(figures[1].rows.length,2);assert.equal(figures[0].sources.length,2);
 item.report.conclusion={stale_retraction:true};assert.deepEqual(reportResearchFigures(researchReportView(item)),[]);
});
test('quick research brief preserves only links from its supplied source list',()=>{
 const [map]=briefResearchFigures({sources,claims:[{text:'A finding',refs:[sources[0]]},{text:'B finding',refs:[sources[1]]},{text:'Unlinked',refs:[{url:'https://example.org/c'}]}]});
 assert.deepEqual(map.rows.map(r=>r.refs),[[1],[2]]);
});

test('do not guess decimal or thousands separators, and keep unambiguous values',()=>{
 const input=(first,second='800')=>chatResearchFigures({prompt:'scientific studies',sources,tables:[[['Study','Participants','Source'],['A',first,'[1]'],['B',second,'[2]']]]});
 for(const value of ['1,234','1.234','1 234','-12.345','12,345%','999999999999.123456'])assert.deepEqual(input(value),[],value);
 assert.deepEqual(input('1234')[0].rows.map(r=>r.value),[1234,800]);
 assert.deepEqual(input('0,123','2,5')[0].rows.map(r=>r.value),[0.123,2.5]);
});

test('full cited findings and qualifiers survive SVG rendering and accessible description',async()=>{
 const {renderResearchFigure}=await import('../research-visuals.mjs');
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.textContent='';}
  setAttribute(k,v){this.attrs[k]=v;}
  append(e){this.children.push(e);}
  querySelector(tag){return this.children.find(e=>e.tag===tag);}
 }
 const doc={createElementNS:(_ns,tag)=>new Element(tag)};
 const claim='The intervention lowered costs in the short follow-up period in a preliminary uncontrolled analysis, but the controlled comparison did not confirm this.';
 const second='The second study had a considerably smaller sample and did not reproduce the observed effect.';
 const [map]=chatResearchFigures({prompt:'scientific studies',sources,answer:claim+' [1]\n'+second+' [2]'});
 assert.equal(map.rows[0].label,claim);
 const {svg}=renderResearchFigure(doc,map,'en');
 assert(svg.querySelector('desc').textContent.includes(claim));
 const findingLines=svg.children.filter(e=>e.tag==='text'&&e.attrs.x==='30').map(e=>e.textContent).join(' ');
 assert.equal(findingLines,claim+' '+second);
 assert(!findingLines.includes('…'));
 assert.deepEqual(chatResearchFigures({prompt:'scientific studies',sources,answer:'Long finding '+ 'x'.repeat(361)+' [1]\n'+second+' [2]'}),[]);
});

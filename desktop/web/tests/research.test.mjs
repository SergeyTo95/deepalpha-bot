import test from 'node:test';
import assert from 'node:assert/strict';
import {chatSpecialty,researchReportView,researchReportJSON} from '../features.mjs';
test('research report preserves limitations and does not invent citations',()=>{
 const view=researchReportView({report:{mission:{goal:'Test'},conclusion:{summary:'Uncertain',boundary:'Abstracts only'},limitations:['No full text'],open_questions:['Replication?']}});
 assert.equal(view.summary,'Uncertain');assert.deepEqual(view.limitations,['No full text']);assert.equal(view.boundary,'Abstracts only');assert.deepEqual(view.sources,[]);
});
test('report source links reject executable URLs and embedded credentials',()=>{
 const view=researchReportView({report:{evidence:{citations:[{title:'Safe',url:'https://example.org/paper'},{url:'javascript:alert(1)'},{url:'https://secret:token@example.org/'},{url:'/relative'}]}}});
 assert.equal(view.sources[0].url,'https://example.org/paper');for(const source of view.sources.slice(1))assert.equal(source.url,null);
});

test('export preserves the exact saved report, Unicode and evidence limitations',()=>{const report={mission:{goal:'Проверка'},limitations:['Abstract only'],evidence:{citations:[]}};assert.deepEqual(JSON.parse(researchReportJSON({report})),report);});
test('source assessments cannot introduce references absent from the report',()=>{const view=researchReportView({report:{evidence:{citations:[{source_id:'s1',title:'Paper'}],assessments:[{source_id:'s1',notes:'Limited sample'},{source_id:'invented',notes:'False'}]}}});assert.equal(view.assessments.length,1);assert.equal(view.assessments[0].source,'Paper');});

test('specialist routing distinguishes an action, attached evidence and a normal question',()=>{
  assert.equal(chatSpecialty('Проведи подробное исследование цен на жильё'), 'research');
  assert.equal(chatSpecialty('Сравни эти пять исследований', [{name:'paper.pdf'}]), 'research_document');
  assert.equal(chatSpecialty('Почему исследование не считается доказательством?'), null);
  assert.equal(chatSpecialty('Сколько я заработал за неделю?', [{name:'shifts.csv'}]), null);
  assert.equal(chatSpecialty('Посмотри файл', [{name:'медицинское заключение.pdf'}]), 'medical_document');
  assert.equal(chatSpecialty('Разбери выписку из больницы'), 'medical_document');
  assert.equal(chatSpecialty('Переведи выписку из банка'), null);
  assert.equal(chatSpecialty('Проанализируй КТ брюшной полости'), 'medical_scan');
  assert.equal(chatSpecialty('Открой дневник симптомов'), 'journal');
  assert.equal(chatSpecialty('Сравни два лабораторных показателя'), 'lab');
  assert.equal(chatSpecialty('А теперь объясни проще'), null);
});

test('report shows only explicitly linked findings and flags retracted sources',()=>{
 const item={report:{conclusion:{stale_retraction:true},evidence:{
  citations:[{source_id:'a',title:'A',retraction_status:'no_indexed_retraction'},
   {source_id:'b',title:'B',possible_duplicate:true,retraction_status:'retracted'}],
  excluded_sources:[{source_id:'c',title:'C',retraction_status:'retracted'}],
  assessments:[{source_id:'a',stance:'challenges'}],
  claim_evidence:[
   {statement:'Retained',verdict:'conflicting',source_ids:['a','a'],spans:[{source_id:'a',quote:'A short verified excerpt.'},{source_id:'invented',quote:'An invented quote.'}]},
   {statement:'Invalid',source_ids:['a','missing']},
   {statement:'Withdrawn',source_ids:['a','b']},
  ],
 }}};
 const view=researchReportView(item);
 assert.equal(view.staleRetraction,true);
 assert.equal(view.checkable.length,1);
 assert.equal(view.checkable[0].refs.length,1);
 assert.equal(view.checkable[0].refs[0].quote,'A short verified excerpt.');
 assert.equal(view.checkable[0].refs[0].stance,'challenges');
 assert.equal(view.sources[1].possibleDuplicate,true);
 assert.deepEqual(view.excludedSources.map(x=>x.id),['c']);
});

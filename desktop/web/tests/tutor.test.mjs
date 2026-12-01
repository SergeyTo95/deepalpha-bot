import assert from 'node:assert/strict';
import {test} from 'node:test';
import {tutorCommand,tutorIntent,tutorJSON,tutorMessages} from '../tutor.mjs';
import {materialExcerpts} from "../tutor-materials.mjs";

test('tutor command keeps the desired topic and ordinary questions in chat',()=>{
  assert.equal(tutorCommand('Велия, научи меня решать задачи по производным'),'решать задачи по производным');
  assert.equal(tutorCommand('Хочу изучить турецкий для бытовых разговоров'),'турецкий для бытовых разговоров');
  assert.equal(tutorCommand('Что такое производная?'),null);
});

test('learning checkpoints reject truncated and non-object model output',()=>{
  assert.deepEqual(tutorJSON('```json\n{"questions":[]}\n```'),{questions:[]});
  assert.throws(()=>tutorJSON('{"questions":['),/неполный урок/);
  assert.throws(()=>tutorJSON('[]'),/неполный урок/);
});

test('study intent and model messages preserve independent course languages',()=>{
  assert.deepEqual(tutorIntent('Velia, teach me derivatives'),{goal:'derivatives',language:'en'});
  assert.deepEqual(tutorIntent('Quiero aprender álgebra'),{goal:'álgebra',language:'es'});
  assert.equal(tutorIntent('How does differentiation work?'),null);
  const data={format:'materials',language:'es',exercise_language:'de',source_language:'en',
    material:{excerpts:[{page:19,text:'A derivative is a rate of change.'}]}};
  const [instruction,context]=tutorMessages('activity',data);
  assert.match(instruction.content,/Use es for explanations/);
  assert.match(instruction.content,/Use de for diagnostic prompts and exercises/);
  assert.match(instruction.content,/"references"/);
  assert.deepEqual(JSON.parse(context.content),data);
});

test('study excerpts keep the original page and stay within the model budget',()=>{
  const text='Introductory notes. '.repeat(130);
  const source={sections:[{page:2,text},{page:18,text:text+'An eigenvector has a direction preserved by the transformation.'}]};
  const excerpts=materialExcerpts(source,'eigenvector');
  assert.ok(excerpts.some(row=>row.page===18&&row.text.includes('An eigenvector')));
  assert.ok(excerpts.reduce((n,row)=>n+row.text.length,0)<=9600);
});

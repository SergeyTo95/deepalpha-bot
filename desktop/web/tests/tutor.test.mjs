import assert from 'node:assert/strict';
import {test} from 'node:test';
import {tutorCommand,tutorJSON} from '../tutor.mjs';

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

import assert from 'node:assert/strict';
import {test} from 'node:test';
import {parseSecretaryDraft, secretaryCommand} from '../secretary.mjs';

test('only explicit secretary chat commands open the workspace',()=>{
  assert.deepEqual(secretaryCommand('Велия, открой секретаря!'),{source:''});
  assert.deepEqual(secretaryCommand('Секретарь: Марина пришлёт договор.'),{source:'Марина пришлёт договор.'});
  assert.equal(secretaryCommand('Зачем бизнесу секретарь?'),null);
});

test('secretary accepts only exact source quotes and grounded assignees',()=>{
  const source='Марина пришлёт договор завтра.';
  const good={title:'Получить договор',quote:'Марина пришлёт договор',owner:'Дмитрий',next_action:'Проверить статус',due_at:'2026-01-01'};
  const dubious={title:'Отправить счёт',quote:'Неподтверждённое обещание'};
  const result=parseSecretaryDraft(JSON.stringify({summary:'Сводка',items:[good,dubious]}),source);
  assert.deepEqual(result.items,[{title:good.title,quote:good.quote,owner:'',next_action:good.next_action}]);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {navigationIntent,companyShortcut} from '../intelligence-home.mjs';
test('explicit navigation only',()=>{for(const [input,target] of [['Велия, открой финансы!','finance'],['Покажи мой день','today'],['open research','research'],['открой питание','nutrition'],['открой баланс','balance']])assert.equal(navigationIntent(input),target);});
test('do not hijack real requests or inherited contexts',()=>{for(const input of ['Расскажи про финансы','Покажи финансы за прошлый месяц','Что такое здоровье?','открой сайт','открой студию','открой тарифы и купи токены','open finance and send money','напомни завтра'])assert.equal(navigationIntent(input),null);});

test('ordinary chat has explicit links to the relevant company pane',()=>{
 for(const [input,pane] of [
  ['Велия, поставить задачу в компании','assign'],
  ['Как сдать результат задачи в компании?','submit'],
  ['Покажи результаты на проверке в компании','review'],
  ['Велия, что у меня сегодня по работе?','workday'],
  ['Покажи мои задачи в компании','workday'],
  ['Что ждёт решения в компании?','decisions'],
  ['Покажи ответы по моим задачам','answers'],
  ['Велия: открой раздел Компания.','home'],
  ['Velia, show company decisions','decisions'],
 ])assert.equal(companyShortcut(input)?.section,pane,input);
});
test('company shortcut leaves general, side-effect, mixed and multi-line requests alone',()=>{
 for(const input of ['Что у меня сегодня?','Мои задачи','Отправь ответы по моим задачам',
  'Поставить задачу в компании: отправь договор Саше','Сдать результат задачи в компании и закрой её','Покажи задачи и перенеси сроки','Что ждёт решения в компании? Найди новости.',
  'Открой центр решений\nИ согласуй сроки','',42])assert.equal(companyShortcut(input),null);
});

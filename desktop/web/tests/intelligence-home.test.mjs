import test from 'node:test';
import assert from 'node:assert/strict';
import {navigationIntent} from '../intelligence-home.mjs';
test('explicit navigation only',()=>{for(const [input,target] of [['Велия, открой финансы!','finance'],['Покажи мой день','today'],['open research','research'],['открой питание','nutrition'],['открой баланс','balance']])assert.equal(navigationIntent(input),target);});
test('do not hijack real requests or inherited contexts',()=>{for(const input of ['Расскажи про финансы','Покажи финансы за прошлый месяц','Что такое здоровье?','открой сайт','открой студию','открой тарифы и купи токены','open finance and send money','напомни завтра'])assert.equal(navigationIntent(input),null);});

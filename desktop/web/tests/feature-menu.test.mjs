import test from 'node:test';
import assert from 'node:assert/strict';
import {MENU_GROUPS,menuIds,menuMatches,normalizeMenu,findNavigator,navigatorEntries} from '../feature-menu.mjs';
test('catalog covers all existing sections including IT Studio, Finance and nutrition exactly once',()=>{
 const expected='studio projects it-studio shared company tutor research medical agents agentix work finance deepalpha autopilot secretary pulse notes map profile guardian memory plugins balance voice nutrition'.split(' ').sort();
 assert.deepEqual(menuIds().sort(),expected);
 assert.equal(new Set(menuIds()).size,25);
 assert.equal(MENU_GROUPS.length,5);
});
test('search normalizes ё, whitespace and supports category and keyword matching',()=>{
 assert.equal(normalizeMenu('  УЧЁБА  '),'учеба');
 assert(menuMatches('учеба язык','Учёба','обучение языки'));
 assert(menuMatches('USDA','Питание','usda nutrition'));
 assert(menuMatches('google sheets','Подключения','google gmail drive sheets'));
 assert(!menuMatches('финансовый центр','Работа','заработок'));
});

test('IT Studio lives in Workspace and is found by coding or GitHub',()=>{
 const group=MENU_GROUPS.find(g=>g.id==='workspace');
 const row=group.sections.flatMap(s=>s.items).find(x=>x[0]==='it-studio');
 assert.ok(row);
 assert.ok(menuMatches('написание кода',row[1]));
 assert.ok(menuMatches('github coding',row[1]));
});
test('finance belongs to workspace and is searchable',()=>{const group=MENU_GROUPS.find(g=>g.id==='workspace');const row=group.sections.flatMap(s=>s.items).find(x=>x[0]==='finance');assert.ok(row);assert.ok(menuMatches('финансы бюджет',row[1]));});

test('DeepAlpha appears under workspace finance and matches Russian or English search',()=>{
 const group=MENU_GROUPS.find(g=>g.id==='workspace');
 const row=group.sections.find(s=>s.items.some(x=>x[0]==='finance')).items.find(x=>x[0]==='deepalpha');
 assert.ok(row&&menuMatches('корреляция крипта',row[1]));
 assert.ok(menuMatches('deepalpha risk',row[1]));
});

test('company belongs to workspace and searches by employees and invitations',()=>{
 const group=MENU_GROUPS.find(g=>g.id==='workspace');
 const row=group.sections.flatMap(s=>s.items).find(x=>x[0]==='company');
 assert.ok(row&&menuMatches('сотрудники приглашения',row[1]));
});

test('navigator uses the live menu, including newly registered names',()=>{
 const entries=navigatorEntries([{id:'medical',label:'Здоровье'},{id:'company',label:'Компания'},{id:'warehouse',label:'Склад заказов'}]);
 assert.equal(findNavigator('здоровье',entries).rows[0].id,'medical');
 assert.equal(findNavigator('Велия, где раздел Склад заказов?',entries).rows[0].id,'warehouse');
 assert.equal(findNavigator('пригласить сотрудника',entries,{search:true}).rows[0].id,'company');
 assert.equal(findNavigator('где раздел?',entries).browse,true);
 assert.equal(findNavigator('склад заказов',entries.filter(x=>x.id!=='warehouse')),null);
});

test('navigator leaves substantive chat requests alone and does not invent destinations',()=>{
 const entries=navigatorEntries([{id:'medical',label:'Здоровье'},{id:'company',label:'Компания'},{id:'finance',label:'Финансы'}]);
 for(const q of ['Влияет ли сон на здоровье?','Создай новую компанию','Открой финансы и оплати счёт','Я болею, что делать?','Велия, здоровье\nдальше'])assert.equal(findNavigator(q,entries),null);
 assert.deepEqual(findNavigator('где телепорт?',entries).rows,[]);
 assert.equal(findNavigator('где раздел телепорта?',entries).clarify,true);
});

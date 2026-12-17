import test from 'node:test';
import assert from 'node:assert/strict';
import {MENU_GROUPS,menuIds,menuMatches,normalizeMenu} from '../feature-menu.mjs';
test('catalog covers all existing sections including Finance and nutrition exactly once',()=>{
 const expected='studio projects shared company tutor research medical agents agentix work finance deepalpha autopilot secretary pulse notes map profile guardian memory plugins balance voice nutrition'.split(' ').sort();
 assert.deepEqual(menuIds().sort(),expected);
 assert.equal(new Set(menuIds()).size,24);
 assert.equal(MENU_GROUPS.length,5);
});
test('search normalizes ё, whitespace and supports category and keyword matching',()=>{
 assert.equal(normalizeMenu('  УЧЁБА  '),'учеба');
 assert(menuMatches('учеба язык','Учёба','обучение языки'));
 assert(menuMatches('USDA','Питание','usda nutrition'));
 assert(menuMatches('google sheets','Подключения','google gmail drive sheets'));
 assert(!menuMatches('финансовый центр','Работа','заработок'));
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

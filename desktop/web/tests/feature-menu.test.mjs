import test from 'node:test';
import assert from 'node:assert/strict';
import {MENU_GROUPS,menuIds,menuMatches,normalizeMenu} from '../feature-menu.mjs';
test('catalog covers all existing sections including Finance and nutrition exactly once',()=>{
 const expected='studio projects shared tutor research medical agents agentix work finance autopilot secretary pulse notes map profile guardian memory plugins balance voice nutrition'.split(' ').sort();
 assert.deepEqual(menuIds().sort(),expected);
 assert.equal(new Set(menuIds()).size,22);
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

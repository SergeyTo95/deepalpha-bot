import test from 'node:test';
import assert from 'node:assert/strict';
import {MENU_GROUPS,menuIds,menuMatches,normalizeMenu} from '../feature-menu.mjs';
test('catalog covers all existing 20 sections and nutrition exactly once',()=>{
 const expected='studio projects shared tutor research medical agents agentix work autopilot secretary pulse notes map profile guardian memory plugins balance voice nutrition'.split(' ').sort();
 assert.deepEqual(menuIds().sort(),expected);
 assert.equal(new Set(menuIds()).size,21);
 assert.equal(MENU_GROUPS.length,5);
});
test('search normalizes ё, whitespace and supports category and keyword matching',()=>{
 assert.equal(normalizeMenu('  УЧЁБА  '),'учеба');
 assert(menuMatches('учеба язык','Учёба','обучение языки'));
 assert(menuMatches('USDA','Питание','usda nutrition'));
 assert(menuMatches('google sheets','Подключения','google gmail drive sheets'));
 assert(!menuMatches('финансовый центр','Работа','заработок'));
});

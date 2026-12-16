import {test} from 'node:test';
import assert from 'node:assert/strict';
import {researcherIntent} from '../researcher-intent.mjs';
test('recognizes deliberate text and voice commands in Russian and English',()=>{
 for(const t of ['Исследователь, где найти первоисточник?','исследователь где найти первоисточник?',
  'Researcher: где найти первоисточник?','Изучи открытые источники: где найти первоисточник?',
  'изучи открытые источники где найти первоисточник?','Велия, исследователь — где найти первоисточник?']){
  assert.deepEqual(researcherIntent(t),{topic:'где найти первоисточник?'},t);
 }
});
test('plain search, navigation, ordinary statements, and competing actions are not intercepted',()=>{
 for(const t of ['найди свежие источники','что значит исследователь','открой исследователя','open researcher',
  'Исследователь','Исследователь написал книгу о птицах','Researcher found a rare bird','DeepAlpha сравни BTC и ETH',
  'Исследователь: DeepAlpha сравни BTC и ETH','Исследователь, напомни завтра','Исследователь: создай отчёт']){
  assert.equal(researcherIntent(t),null,t);
 }
});
test('rejects blank, punctuation-only, controls and oversized topics without trimming content inside',()=>{
 for(const t of ['Исследователь:', 'Исследователь:   ', 'Исследователь: ???','Исследователь: тема\u202eподмена',
  'Исследователь: '+'а'.repeat(281)])assert.equal(researcherIntent(t),null);
 assert.equal(researcherIntent('Исследователь: '+'а'.repeat(280)).topic.length,280);
 assert.deepEqual(researcherIntent('Researcher:   battery    recycling   '),{topic:'battery    recycling'});
});

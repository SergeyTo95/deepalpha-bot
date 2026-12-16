import test from 'node:test';
import assert from 'node:assert/strict';
import {readSettlementRule,mountSettlementRuleCard} from '../deepalpha-settlement.mjs';

test('strict versus inclusive conditions and percents are distinct',()=>{
 for(const [words,operator,included] of [['above','>',false],['at least','≥',true],['less than','<',false],['no more than','≤',true],['не менее','≥',true],['below','<',false]]){
  const x=readSettlementRule('The market settles yes if verified turnout is '+words+' 51.5%.');
  assert.equal(x.threshold?.operator,operator,words);
  assert.equal(x.threshold.included,included);
  assert.equal(x.threshold.amount,'51.5');
  assert.equal(x.threshold.unit,'%');
 }
 assert.equal(readSettlementRule('Market settles yes when the number is greater than 120.').threshold.amount,'120');
 assert.equal(readSettlementRule('Market settles yes when the number is > 120.').threshold.amount,'120');
});
test('multiple, conditional, negated or scaled thresholds are not inferred',()=>{
 for(const terms of ['above 52% and below 55%','above 52% unless withdrawals happen','not above 50%',
   'more than 10 million votes','between 51% and 55%','1–5 percent']){
   assert.equal(readSettlementRule('The market resolves yes when full certified turnout is '+terms).threshold,null,terms);
 }
});
test('deadline copies the named zone, never infers a missing one',()=>{
 const value='Resolution if certified by 2026-12-22 23:59 ET.';
 assert.equal(readSettlementRule(value).deadline.zone,'ET');
 assert.equal(readSettlementRule(value.replace(' ET','')).deadline,null);
 assert.equal(readSettlementRule('If certified by December 22, 2026 at 11:59 pm EST.').deadline.zone,'EST');
 assert.equal(readSettlementRule('before 2026-12-22T23:59Z or by 2026-12-23T23:59Z').deadline,null);
});
test('regulation and qualification use separate evidence, ambiguous when both mentioned',()=>{
 assert.equal(readSettlementRule('The result considers 90 minutes plus stoppage time only.').football.kind,'regulation');
 assert.equal(readSettlementRule('The question is whether the club qualifies for the next round.').football.kind,'qualification');
 assert.equal(readSettlementRule('The market follows 90 minutes only if a team advances to the next round.').football,null);
 assert.equal(readSettlementRule('Football game takes place at the ground.').football,null);
});
test('card only renders plain strings and does not claim verification',()=>{
 class Node{constructor(tag){this.tag=tag;this.children=[];}append(...xs){this.children.push(...xs);}}
 const target=new Node('div');
 target.ownerDocument={createElement:tag=>new Node(tag)};
 const result=mountSettlementRuleCard(target,'<script>boom</script> when certified turnout is at least 51%.');
 assert.equal(target.children[0],result);
 assert.equal(result.children[0].textContent,'Чтение условий исхода');
 assert.match(result.children[1].textContent,/не подтверждает официальные правила/u);
 assert.equal(result.children[2].children[0].children[1].textContent,'≥ 51% (равенство включено)');
});

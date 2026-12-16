import test from 'node:test';
import assert from 'node:assert/strict';
import {readSettlementRule,mountSettlementRuleCard,previewSettlementText,mountSettlementPaste} from '../deepalpha-settlement.mjs';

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

test('pasted rules preserve literal YES and fail closed on ambiguous windows',()=>{
 const s='This market will resolve to “Yes” if turnout is at least 51% by 2028-01-07T18:15Z. Otherwise it will resolve to “No”.';
 const p=previewSettlementText(s);assert.equal(p.original,s);assert.equal(p.yes,s);
 assert.equal(p.parsed.threshold.included,true);assert.equal(p.parsed.deadline.clause,'by 2028-01-07T18:15Z');
 const q='This market will resolve to Yes if Club A qualifies for the next round. Elsewhere it mentions 90 minutes only.';
 assert.equal(previewSettlementText(q).mixedFootball,true);
 assert.equal(previewSettlementText(q+'\nThis market will resolve to Yes if Club A plays on Sunday.').yes,null);
 assert.equal(previewSettlementText('It resolves only if confirmed by January 7, 2028 at 6:00.').parsed.deadline,null);
 assert.equal(previewSettlementText('Rules: '+'a'.repeat(1600)),null);
 for(const ru of ['Рынок будет рассчитан как «Да», если показатель выше 51 процента.','«Да»: если показатель выше 51 процента.'])
  assert.equal(previewSettlementText(ru).yes,ru);
});

test('pasted rules UI needs explicit transfer; stale and busy preview cannot apply',()=>{
 class N {constructor(tag){this.tag=tag;this.children=[];this.value='';this.events={};this.style={};}
  append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
  addEventListener(name,fn){this.events[name]=fn;}setAttribute(){}}
 const root=new N('form');root.ownerDocument={createElement:tag=>new N(tag)};
 let calls=[];const view=mountSettlementPaste(root,{onUse:value=>calls.push(value)});
 const [summary,,label,actions,,result]=root.children[0].children;
 const field=label.children[1],[check,apply]=actions.children;
 const q='This market will resolve to Yes if Club A qualifies for the next round. Elsewhere it mentions 90 minutes only.';
 assert.equal(summary.textContent,'Вставить условия рынка');assert.equal(apply.disabled,true);
 field.value=q;check.onclick();assert.equal(calls.length,0);assert.equal(result.children[1].textContent,q);
 assert.ok(result.children.some(n=>n.textContent?.includes('победа за 90 минут и выход в следующий этап')));
 view.setBusy(true);assert.equal(apply.disabled,true);apply.onclick();assert.deepEqual(calls,[]);view.setBusy(false);
 apply.onclick();assert.deepEqual(calls,[q]);
 field.value='Updated text';field.events.input();apply.onclick();assert.deepEqual(calls,[q]);
 view.reset();assert.equal(field.value,'');assert.equal(apply.disabled,true);
});

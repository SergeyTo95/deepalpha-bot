import test from 'node:test';
import assert from 'node:assert/strict';
import {TEAMS,teamPlan} from '../agentix-teams.mjs';
const base={goal:'Подготовь план',model:'velia-flash',timeZone:'UTC',requestId:'retry'};
test('five teams use two text calls, approval and optional export only',()=>{assert.equal(TEAMS.length,5);for(const t of TEAMS){const m=teamPlan({...base,id:t.id,format:'pdf'});assert.deepEqual(m.plan.steps.map(s=>s.tool),['text.draft','text.draft','review','document.export']);assert.equal(m.plan.steps[2].arguments.source_step,'s2');assert.equal(m.plan.steps[3].arguments.source_step,'s2');assert.equal(m.request_id,'retry');assert.equal(m.model,'velia-flash');assert.ok(m.plan.steps.filter(s=>s.tool==='text.draft').every(s=>s.arguments.instruction.length<=2000));}});
test('invalid input and no implicit tool grants',()=>{for(const patch of [{id:'missing'},{model:'external'},{format:'exe'},{goal:' '},{goal:'a'.repeat(5001)}])assert.throws(()=>teamPlan({...base,id:'product',...patch}));assert.deepEqual(teamPlan({...base,id:'product'}).plan.steps.map(s=>s.tool),['text.draft','text.draft','review']);});

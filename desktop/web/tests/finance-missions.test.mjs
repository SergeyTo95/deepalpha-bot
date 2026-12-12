import test from 'node:test';
import assert from 'node:assert/strict';
import {financeMission} from '../finance-missions.mjs';
const input={role:'cfo',goal:'Составить отчёт',model:'velia-flash',timeZone:'UTC',requestId:'123'};
test('manual workflow no private ledger by default',()=>{const m=financeMission(input);assert.deepEqual(m.plan.steps.map(s=>s.tool),['text.draft','text.draft','review','document.export']);assert.equal(m.plan.steps[3].arguments.source_step,'s2');});
test('explicit ledger read',()=>{const m=financeMission({...input,includeLedger:true,model:'velia-pro'});assert.equal(m.plan.steps[0].tool,'finance.report');assert.equal(m.plan.steps[4].arguments.source_step,'s3');assert.equal(m.model,'velia-pro');});
test('invalid roles/models rejected',()=>{assert.throws(()=>financeMission({...input,role:'trade'}));assert.throws(()=>financeMission({...input,model:'unknown'}));});

import test from 'node:test';
import assert from 'node:assert/strict';
import {workPlan,WORK_TEMPLATES} from '../workbench.mjs';
const base={template:'proposal',goal:'Подготовь документ',format:'docx',model:'velia-flash',timeZone:'UTC',requestId:'test'};
test('all templates use only draft review export tools and stable request id',()=>{for(const [template,spec] of Object.entries(WORK_TEMPLATES)){const m=workPlan({...base,template,format:spec.format});assert.equal(m.request_id,'test');assert.deepEqual(m.plan.steps.map(s=>s.tool),['text.draft','text.draft','review','document.export']);assert.equal(m.plan.steps[2].arguments.source_step,'s2');assert.equal(m.plan.steps[3].arguments.source_step,'s2');assert.equal(m.plan.steps[3].arguments.format,spec.format);}});
test('single draft option uses matching approved source',()=>{const m=workPlan({...base,review:false});assert.equal(m.plan.steps.length,3);assert.equal(m.plan.steps[1].arguments.source_step,'s1');assert.equal(m.plan.steps[2].arguments.source_step,'s1');});
test('reject invalid model format and input',()=>{for(const patch of [{model:'external'},{format:'exe'},{goal:' '},{goal:'a'.repeat(5001)},{template:'unknown'},{review:'yes'}])assert.throws(()=>workPlan({...base,...patch}));});

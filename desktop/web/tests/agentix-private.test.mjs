import test from 'node:test';
import assert from 'node:assert/strict';
import {privateVersion,privateSpec,readPrivateAgent} from '../agentix-private.mjs';
import {buildAgentixPlan} from '../agentix-catalog.mjs';
const input={title:'Мой агент',description:'Описание',instruction:'Подготовь сводку'};
test('private template uses fixed tools and version',()=>{const s=privateSpec(privateVersion(input,2)),m=buildAgentixPlan(s,{goal:'Тест',model:'velia-flash',timeZone:'UTC',requestId:'test',format:'docx'});assert.equal(s.version,'2.0.0');assert.deepEqual(m.plan.steps.map(s=>s.tool),['text.draft','text.draft','review','document.export']);});
test('reject invalid private configuration and provenance',()=>{for(const patch of [{title:''},{instruction:'x'.repeat(1501)},{source:'https://evil.example/'},{license:'MIT'}])assert.throws(()=>privateVersion({...input,...patch},1));});
test('read notebook version history, reject malformed records',()=>{const entry={id:'agentix-agent:00000000-0000-4000-8000-000000000000',kind:'note',tags:['Agentix · помощник'],content:JSON.stringify({schema:1,versions:[privateVersion(input,1),privateVersion(input,2)]})};assert.equal(readPrivateAgent(entry).versions.length,2);assert.equal(readPrivateAgent({...entry,content:'bad'}),null);assert.equal(readPrivateAgent({...entry,content:JSON.stringify({schema:1,versions:[privateVersion(input,1),privateVersion(input,3)]})}),null);});

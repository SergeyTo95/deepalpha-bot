import assert from 'node:assert/strict';
import {test} from 'node:test';
import {commandSelection,specialistCommands,teamIntent} from '../velia-team.mjs';
import {wantsSecretaryDraft} from '../secretary-drafts.mjs';
import {researcherIntent} from '../researcher-intent.mjs';
import {coordinatorIntent} from '../project-coordinator.mjs';
import {tutorResumeIntent} from '../tutor.mjs';
import {deepAlphaIntent} from '../intelligence-home.mjs';
import {wantsFileComparison} from '../file-compare.mjs';

test('Team help routes only deliberate standalone commands',()=>{
  for(const value of ['Команда Велии','Велия, покажи команду Велии!','Кто в команде Велии?','Show the Velia team','Познакомь с командой Велии']) assert.equal(teamIntent(value),true,value);
  for(const value of ['Расскажи, как улучшить команду Велии','Команда Велии создала проект','Команда Велии\nКто здесь?','Открой мои проекты']) assert.equal(teamIntent(value),false,value);
});

test('Visible examples enter the real existing specialist parsers',()=>{
  const examples=Object.fromEntries(specialistCommands.map(s=>[s.id,s.command]));
  assert.equal(wantsSecretaryDraft(examples.secretary),true);
  assert.ok(researcherIntent(examples.researcher)?.topic);
  assert.equal(coordinatorIntent(examples.coordinator)?.title,'VELIA');
  assert.equal(tutorResumeIntent(examples.tutor)?.resume,true);
  assert.ok(deepAlphaIntent(examples.deepalpha)?.marketQuery);
  assert.equal(wantsFileComparison(examples.pdf,[{type:'application/pdf',name:'a.pdf'},{type:'application/pdf',name:'b.pdf'}]),true);
  assert.equal(wantsFileComparison(examples.pdf,[]),false);
});

test('Example highlights the replaceable text rather than the specialist command',()=>{
  for(const s of specialistCommands){
    const [from,to]=commandSelection(s.command,s.edit);
    assert.equal(s.command.slice(from,to),s.edit||'');
    if(!s.edit)assert.equal(from,s.command.length);
  }
});

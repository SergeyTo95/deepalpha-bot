import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createVoiceAgentSession} from '../voice-agent-session.mjs';
const rig=()=>{const events=[],spoken=[];let resumed=0;const agent=createVoiceAgentSession({
  render:state=>events.push(state),listenAgain:()=>resumed++,speakResult:text=>spoken.push(text)});
  return {agent,events,spoken,resumed:()=>resumed};
};
test('entry listens; speech is only a draft until a deliberate action',async()=>{
  const {agent,events,spoken}=rig();let calls=0;
  agent.open({lookup:async question=>{calls++;assert.equal(question,'Ищи новости');return 'Готово';}});
  assert.equal(events.at(-1).phase,'listening');
  assert.equal(agent.capture('  Ищи новости  '),true);
  assert.equal(events.at(-1).phase,'review');assert.equal(calls,0);
  await agent.lookup();assert.equal(calls,1);assert.equal(events.at(-1).text,'Готово');assert.deepEqual(spoken,['Готово']);
  await agent.lookup();assert.equal(calls,1);
});
test('stop aborts lookup and suppresses late results across reopened sessions',async()=>{
  const {agent,events,spoken}=rig();let complete,signal;
  agent.open({lookup:(_,s)=>{signal=s;return new Promise(resolve=>{complete=resolve;});}});
  agent.capture('Первая');const running=agent.lookup();agent.cancel();
  assert.equal(signal.aborted,true);agent.open({});complete('Старый ответ');await running;
  assert.equal(events.at(-1).phase,'listening');assert.deepEqual(spoken,[]);
});
test('browser handoff is explicit, and failed handoff preserves the draft',()=>{
  const {agent,events}=rig();const requested=[];
  agent.open({handoff:text=>{requested.push(text);return requested.length===2;}});
  agent.capture('Открой GitHub');assert.deepEqual(requested,[]);
  agent.handoff();assert.equal(events.at(-1).phase,'review');agent.handoff();
  assert.deepEqual(requested,['Открой GitHub','Открой GitHub']);assert.equal(agent.active(),false);
});
test('retry and duplicate clicks do not resubmit a request',async()=>{
  const {agent,resumed,events}=rig();let calls=0,complete;
  agent.open({lookup:()=>{calls++;return new Promise(resolve=>{complete=resolve;});}});
  agent.capture('Раз');agent.retry();assert.equal(resumed(),1);
  await agent.lookup();assert.equal(calls,0);
  agent.capture('Два');const p=agent.lookup();await agent.lookup();assert.equal(calls,1);
  complete('Результат');await p;assert.equal(events.at(-1).phase,'done');
});

test('results keep links on screen and speak only the short summary',async()=>{
  const {agent,events,spoken}=rig();
  const sources=[{title:'Документация',url:'https://example.org/docs'}];
  agent.open({lookup:async()=>({text:'Вот источники',spoken:'Нашла документацию',sources})});
  agent.capture('документация');await agent.lookup();
  assert.deepEqual(events.at(-1).sources,sources);
  assert.deepEqual(spoken,['Нашла документацию']);
});
test('an overlong spoken request cannot silently become a truncated public search',async()=>{
  const {agent,events}=rig();let calls=0;
  agent.open({lookup:async()=>{calls++;},handoff:()=>true});
  agent.capture('я'.repeat(401));await agent.lookup();
  assert.equal(events.at(-1).canLookup,false);
  assert.equal(events.at(-1).canHandoff,true);assert.equal(calls,0);
});

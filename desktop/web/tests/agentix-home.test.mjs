import test from 'node:test';
import assert from 'node:assert/strict';
import {openAgentixCatalog} from '../agentix.mjs';
import {readFileSync} from 'node:fs';

test('catalog CTA expands, focuses and scrolls to the actual catalog',()=>{
  const events=[];
  const panel={open:false,scrollIntoView(options){assert.equal(this.open,true);events.push(['scroll',options]);}};
  const summary={focus(options){assert.equal(panel.open,true);events.push(['focus',options]);}};
  openAgentixCatalog(panel,summary);
  assert.equal(panel.open,true);
  assert.deepEqual(events,[['focus',{preventScroll:true}],['scroll',{block:'start',behavior:'auto'}]]);
});

test('Agentix redesign retains native details, private library and existing callbacks',()=>{
  const source=readFileSync(new URL('../agentix.mjs',import.meta.url),'utf8');
  const catalog=readFileSync(new URL('../agentix-catalog.mjs',import.meta.url),'utf8');
  for(const name of ['mountAgentixTeams','mountBusinessBuilder','mountAgentixDeveloper','mountAgentixCatalog'])assert.ok(source.includes(name+'('));
  assert.ok(source.includes("cta.addEventListener('click',()=>openAgentixCatalog(catalogPanel,catalogSummary))"));
  assert.ok(source.includes('library,onSelect:revealCatalog'));
  assert.ok(catalog.includes('mountPrivateAgents(library,'));
  assert.ok(catalog.includes('onSelect(a);'));
  assert.ok(catalog.includes('client.create(payload,signal)'));
});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {deepAlphaIntent,navigationIntent} from '../intelligence-home.mjs';
import {reportLabel} from '../deepalpha-risk.mjs';

test('explicit DeepAlpha commands only navigate or prefill, never call a provider',()=>{
  assert.equal(navigationIntent('Открой DeepAlpha'), 'deepalpha');
  assert.deepEqual(deepAlphaIntent('Велия, DeepAlpha сравни BTC и ETH за 90 дней!'),{assets:['BTC','ETH'],days:90});
  assert.deepEqual(deepAlphaIntent('DeepAlpha compare sol vs ton'),{assets:['SOL','TON'],days:30});
  for(const phrase of ['Сравни BTC и ETH','DeepAlpha купи BTC','DeepAlpha сравни BTC и BTC',
    'DeepAlpha сравни BTC и DOGE','DeepAlpha сравни BTC и ETH за 365 дней','Объясни: DeepAlpha сравни BTC и ETH']){
    assert.equal(deepAlphaIntent(phrase),null);
  }
});

test('saved report label identifies pairs, period and UTC date',()=>{
 assert.match(reportLabel({report:{assets:['SOL','BTC'],days:30,as_of:'2026-12-15T00:00:00Z'}}),/SOL \/ BTC · 30 дн\. · 15/);
});

test('the gateway exposes every static dependency needed for app boot',async()=>{
  const {readFile}=await import('node:fs/promises');
  const route=await readFile(new URL('../../web_routes.py',import.meta.url),'utf8');
  const visited=new Set();
  async function visit(name){
    if(visited.has(name))return;
    visited.add(name);
    assert.ok(route.includes('"'+name+'"'),name+' is not on the gateway allowlist');
    const source=await readFile(new URL('../'+name,import.meta.url),'utf8');
    for(const match of source.matchAll(/(?:from\s*|(?<!\.)import\s*)["']\.\/([a-z0-9-]+\.mjs)["']/g))await visit(match[1]);
  }
  await visit('app.mjs');
});

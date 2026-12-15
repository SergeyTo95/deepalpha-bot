import {test} from 'node:test';
import assert from 'node:assert/strict';
import {deepAlphaIntent,navigationIntent} from '../intelligence-home.mjs';
import {reportLabel} from '../deepalpha-risk.mjs';

test('explicit DeepAlpha commands only navigate or prefill, never call a provider',()=>{
  assert.equal(navigationIntent('Открой DeepAlpha'), 'deepalpha');
  assert.deepEqual(deepAlphaIntent('Велия, DeepAlpha сравни BTC и ETH за 90 дней!'),{assets:['BTC','ETH'],days:90});
  assert.deepEqual(deepAlphaIntent('DeepAlpha compare sol vs ton'),{assets:['SOL','TON'],days:30});
  for(const phrase of ['Сравни BTC и ETH','DeepAlpha купи BTC','DeepAlpha сравни BTC и BTC',
    'DeepAlpha сравни BTC и DOGE','DeepAlpha сравни BTC и ETH за 366 дней','Объясни: DeepAlpha сравни BTC и ETH']){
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

test('stress summary explains insufficient data rather than converting it into zero',async()=>{
 const {stressSummary}=await import('../deepalpha-risk.mjs');
 assert.equal(stressSummary({version:1}),null);
 const result=stressSummary({stress:{version:1,reference_asset:'BTC',regimes:[
  {id:'down',correlation:null,days:3},{id:'calm',correlation:0.23,days:42}],
  joint_drop:{count:2,sample_days:90},block_scenario:{status:'short_series',min_days:180}},
  quality:[{asset:'BTC',state:'unverified'}]});
 assert.match(result.rows[1],/данных недостаточно/);
 assert.match(result.rows[2],/2 из 90/);
 assert.match(result.description[0],/180/);
 assert.match(result.quality[0],/не удалось проверить/);
});

test('longer periods are prefill-only DeepAlpha commands',()=>{
 assert.equal(deepAlphaIntent('DeepAlpha сравни BTC и ETH за 365 дней').days,365);
 assert.equal(deepAlphaIntent('DeepAlpha compare BTC vs ETH over 180 days').days,180);
});

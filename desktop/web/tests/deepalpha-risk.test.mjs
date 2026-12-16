import {test} from 'node:test';
import assert from 'node:assert/strict';
import {deepAlphaIntent,navigationIntent} from '../intelligence-home.mjs';
import {reportLabel} from '../deepalpha-risk.mjs';

test('explicit DeepAlpha commands only navigate or prefill, never call a provider',()=>{
  assert.equal(navigationIntent('Открой DeepAlpha'), 'deepalpha');
  assert.deepEqual(deepAlphaIntent('Велия, DeepAlpha разбери https://polymarket.com/event/an-event?x=y'),{url:'https://polymarket.com/event/an-event'});
  for(const phrase of ['Сравни BTC и ETH','DeepAlpha купи BTC','DeepAlpha сравни BTC и ETH','DeepAlpha https://polymarket.com.example.org/event/x','DeepAlpha https://polymarket.com/settings']){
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

test('forecast request uses the authenticated same-origin route',async()=>{
 const {requestDeepAlpha}=await import('../deepalpha-forecast.mjs');
 const reply=await requestDeepAlpha({question:'Will it happen?'},{fetcher:async(url,opts)=>{
   assert.equal(url,'/web-api/v1/deepalpha/forecast');
   assert.equal(opts.credentials,'same-origin');
   assert.equal(opts.headers['X-Velia-Request'],'1');
   return {ok:true,json:async()=>({ok:true,forecast:{yes:68}})};
 }});
 assert.equal(reply.forecast.yes,68);
});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {forecastComparison,marketReference} from '../deepalpha-forecast.mjs';

test('only canonical Polymarket event URLs without credentials or tracking',()=>{
 assert.equal(marketReference('https://www.polymarket.com/ru/event/a/b/?tracking=x#frag'),'https://polymarket.com/ru/event/a/b');
 for(const link of ['https://polymarket.com.invalid/event/a','https://a@polymarket.com/event/a','https://polymarket.com:8443/event/a','http://polymarket.com/event/a','https://polymarket.com/profile/a'])assert.equal(marketReference(link),'');
});
test('converts local time including daylight saving and rejects nonexistent dates',()=>{
 const module=new URL('../deepalpha-forecast.mjs',import.meta.url).href;
 const r=spawnSync(process.execPath,['--input-type=module','-e',`import {deadlineToUtc as f} from ${JSON.stringify(module)}; console.log(JSON.stringify([f('2030-01-02T00:30'),f('2030-07-02T00:30'),f('2026-03-08T02:30'),f('2030-02-30T03:00')]))`],{env:{...process.env,TZ:'America/New_York'},encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);assert.deepEqual(JSON.parse(r.stdout),['2030-01-02T05:30','2030-07-02T04:30','','']);
});
test('shows user quote independently, never a forecast number on conflict',()=>{
 assert.deepEqual(forecastComparison({yes:60,range:{low:48,high:73},status:'estimated'},0),{estimate:'60%',range:'48% – 73%',market:'0%',state:null});
 assert.equal(forecastComparison({yes:60,range:{low:65,high:75}},null).range,null);
 const conflict=forecastComparison({yes:60,range:{low:50,high:70},status:'conflicting_evidence'},100);
 assert.equal(conflict.estimate,null);assert.equal(conflict.range,null);assert.equal(conflict.market,'100%');assert.match(conflict.state,/расходятся/);
 assert.match(forecastComparison({status:'resolved'},null).state,/уже определился/);
 assert.equal(forecastComparison({yes:null},false).market,null);
});

test('DeepAlpha chat can prefill a topic without calling search',async()=>{
 const {deepAlphaIntent}=await import('../intelligence-home.mjs');
 assert.deepEqual(deepAlphaIntent('DeepAlpha новости про решение ЕЦБ'),{topic:'решение ЕЦБ'});
 assert.deepEqual(deepAlphaIntent('Велия, DeepAlpha разбери https://polymarket.com/event/sample'),{url:'https://polymarket.com/event/sample'});
 assert.equal(deepAlphaIntent('Новости про решение ЕЦБ'),null);
});

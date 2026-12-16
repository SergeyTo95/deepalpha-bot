import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {forecastComparison,marketReference,marketReferenceKind,forecastPriceLimits} from '../deepalpha-forecast.mjs';

test('only canonical Polymarket event URLs without credentials or tracking',()=>{
 assert.equal(marketReference('https://www.polymarket.com/ru/event/a/b/?tracking=x#frag'),'https://polymarket.com/ru/event/a/b');
 for(const link of ['https://polymarket.com.invalid/event/a','https://a@polymarket.com/event/a','https://polymarket.com:8443/event/a','http://polymarket.com/event/a','https://polymarket.com/profile/a'])assert.equal(marketReference(link),'');
});
test('converts local time including daylight saving and rejects nonexistent dates',()=>{
 const module=new URL('../deepalpha-forecast.mjs',import.meta.url).href;
 const r=spawnSync(process.execPath,['--input-type=module','-e',`import {deadlineToUtc as f} from ${JSON.stringify(module)}; console.log(JSON.stringify([f('2030-01-02T00:30'),f('2030-07-02T00:30'),f('2026-03-08T02:30'),f('2030-02-30T03:00'),f('2026-11-01T01:30')]))`],{env:{...process.env,TZ:'America/New_York'},encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);assert.deepEqual(JSON.parse(r.stdout),['2030-01-02T05:30','2030-07-02T04:30','','','']);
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

test('keeps an exact child path and treats a parent event as unverified',()=>{
 assert.equal(marketReferenceKind('https://polymarket.com/event/a'),'event');
 assert.equal(marketReferenceKind('https://polymarket.com/es/event/a/b'),'market');
 assert.equal(marketReference('https://polymarket.com/event/a/qualify'),'https://polymarket.com/event/a/qualify');
 assert.equal(marketReference('https://polymarket.com/event/a/regular-time'),'https://polymarket.com/event/a/regular-time');
 assert.equal(marketReferenceKind('https://polymarket.com/market/b'),'market');
 assert.equal(marketReferenceKind('https://evil.polymarket.com/event/a/b'),'');
});
test('price ceilings use the cautious ends of the range, not the inverse of a chart quote',()=>{
 const forecast={yes:65,status:'estimated',range:{low:55,high:75}};
 assert.deepEqual(forecastPriceLimits(forecast),{yes:55,no:25});
 for(const f of [{...forecast,status:'conflicting_evidence'}, {...forecast,range:null}, {...forecast,range:{low:65,high:75}},
   {...forecast,range:{low:10,high:150}}, {...forecast,status:undefined}])assert.equal(forecastPriceLimits(f),null);
});
test('bare exact link and spoken-style market prompts open the forecast instead of news',async()=>{
 const {deepAlphaIntent}=await import('../intelligence-home.mjs');
 assert.deepEqual(deepAlphaIntent('https://polymarket.com/event/game/qualify?ref=1'),{url:'https://polymarket.com/event/game/qualify'});
 assert.deepEqual(deepAlphaIntent('Велия, DeepAlpha прогноз на футбол: А против Б сегодня'),{marketQuery:'футбол: А против Б сегодня'});
 assert.equal(deepAlphaIntent('Сегодня футбол команды А и Б'),null);
});

test('explicit spoken market selection routes to market finder, not news or ordinary chat',async()=>{
 const {deepAlphaIntent}=await import('../intelligence-home.mjs');
 assert.deepEqual(deepAlphaIntent('Велия, Дип Альфа прогноз на сегодня Арсенал против Ливерпуля'),{marketQuery:'сегодня Арсенал против Ливерпуля'});
 assert.deepEqual(deepAlphaIntent('Найди на Полимаркете выборы в Польше'),{marketQuery:'выборы в Польше'});
 assert.equal(deepAlphaIntent('сегодня Арсенал против Ливерпуля'),null);
});

test('marketSlug identifies a distinct outcome even when Polymarket uses an event link',async()=>{
 const {deepAlphaIntent}=await import('../intelligence-home.mjs');
 const link='https://polymarket.com/event/epl-season?marketSlug=top-two-arsenal';
 assert.equal(marketReference(link+'&outcomeIndex=0&utm_source=example'),link);
 assert.equal(marketReferenceKind(link),'market');
 assert.equal(marketReference(link+'&marketSlug=wrong'),'');
 assert.equal(marketReference('https://polymarket.com/event/epl-season/top-two-arsenal?marketSlug=wrong'),'');
 assert.deepEqual(deepAlphaIntent('Deep Alpha разбери '+link+'&tracking=x'),{url:link});
});

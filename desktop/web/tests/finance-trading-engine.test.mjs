import test from 'node:test';
import assert from 'node:assert/strict';
import {backtest,validateSeries,parseCandlesCsv,committeePlan,STRATEGIES,compareStrategies} from '../finance-trading-engine.mjs';
const now=240*3600;
const rows=Array.from({length:240},(_,i)=>({time:i*3600,open:100+i,high:101+i,low:99+i,close:100+i,volume:10}));
const input={candles:rows,interval:60,strategy:'trend',capital:10000,feeBps:10,slippageBps:10};
test('all twelve strategies run with bounded entry and holdout',()=>{for(const strategy of Object.keys(STRATEGIES)){const r=backtest({...input,strategy},now);assert.equal(r.testBars,72);assert.equal(r.liveTrading,false);assert.ok(r.test.maxEntryExposurePercent<=20+1e-9);assert.ok(Number.isFinite(r.test.endingCapital));}});
test('no fill on first test bar using same-bar signal',()=>{const r=backtest(input,now);assert.equal(r.test.trades[0].time,169*3600);assert.equal(r.test.trades[0].side,'buy');});
test('reject gap, unclosed, invalid OHLC and risk overrides',()=>{assert.throws(()=>validateSeries(rows.filter((_,i)=>i!==20),60,now));assert.throws(()=>validateSeries(rows,60,now-1));assert.throws(()=>backtest({...input,candles:rows.map((r,i)=>i? r:{...r,high:1})},now));assert.throws(()=>backtest({...input,entryPercent:21},now));assert.throws(()=>backtest({...input,stopPercent:11},now));});
test('fees and slippage reduce result for rising series',()=>{const a=backtest({...input,feeBps:0,slippageBps:0},now),b=backtest(input,now);assert.ok(b.test.endingCapital<a.test.endingCapital);});
test('gap after entry can exceed stop and blocks reentry',()=>{const shock=rows.map((r,i)=>i<170?r:{...r,open:20,high:21,low:19,close:20});const r=backtest({...input,candles:shock},now);assert.ok(r.test.riskStopTriggered);assert.ok(r.test.maxDrawdownPercent>10);assert.equal(r.test.trades.length,2);assert.equal(r.test.trades[1].reason,'risk_stop');});
test('CSV strict headers and numbers',()=>{assert.equal(parseCandlesCsv('time,open,high,low,close,volume\n0,1,2,1,2,3')[0].time,0);assert.throws(()=>parseCandlesCsv('price\n1'));});
test('committee only existing review and export tools',()=>{const m=committeePlan({goal:'Проверить гипотезу',model:'velia-flash',timeZone:'UTC',requestId:'id'});assert.deepEqual(m.plan.steps.map(s=>s.tool),['text.draft','text.draft','review','document.export']);assert.throws(()=>committeePlan({...m,model:'unknown',timeZone:'UTC',requestId:'id'}));});

test('twelve distinct executable rules',()=>assert.equal(Object.keys(STRATEGIES).length,12));

test('comparison uses identical holdout and preserves catalog order',()=>{const r=compareStrategies(input,now);assert.deepEqual(r.map(x=>x.strategy),Object.keys(STRATEGIES));for(const x of r){assert.equal(x.testBars,72);assert.equal(x.splitTime,168*3600);assert.equal(x.benchmark,r[0].benchmark);assert.ok(Number.isFinite(x.testReturn));assert.equal(x.testReturn,backtest({...input,strategy:x.strategy},now).test.returnPercent);}});

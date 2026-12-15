import test from 'node:test';
import assert from 'node:assert/strict';
import {parsePortfolioCsv,portfolioWeights} from '../deepalpha-portfolio.mjs';
const day=86400000,date=i=>new Date(Date.UTC(2024,0,1)+i*day).toISOString().slice(0,10);
const rows=Array.from({length:121},(_,i)=>date(i)+','+(100+i)+',33.5,12');
const csv='date,BTC,ETH,SOL\n'+rows.join('\n');
test('portfolio parses aligned unquoted daily closes',()=>{
 const parsed=parsePortfolioCsv(csv);
 assert.deepEqual(parsed.assets,['BTC','ETH','SOL']);
 assert.equal(parsed.prices.length,121);
 assert.deepEqual(parsed.prices[0],[100,33.5,12]);
});
test('portfolio rejects gaps, repeated assets and directives as cells',()=>{
 assert.throws(()=>parsePortfolioCsv(csv.replace('ETH','BTC')),/тикеров/);
 assert.throws(()=>parsePortfolioCsv(csv.replace(date(17),date(16))),/пропусков/);
 assert.throws(()=>parsePortfolioCsv(csv.replace('33.5','=1+1')),/цены/);
 assert.throws(()=>parsePortfolioCsv(csv.replace(date(120),'2099-01-01')),/даты/);
});
test('portfolio weights are numeric, explicit and sum to one',()=>{
 assert.deepEqual(portfolioWeights('',3),[1/3,1/3,1/3]);
 assert.deepEqual(portfolioWeights('50 25,5 24,5',3),[.5,.255,.245]);
 assert.throws(()=>portfolioWeights('40 30 20',3),/100%/);
 assert.throws(()=>portfolioWeights('100 0 true',3),/порядке/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {overviewValues} from '../finance-overview.mjs';
test('currency rows kept separate and project totals ignored',()=>{
 const result=overviewValues({rows:[{project:null,currency:'USD',available:'100',revenue:'20',expense:'10',operating_cash_flow:'10',result:'plus'},{project:'a',currency:'USD',available:'100'},{project:null,currency:'EUR',result:'no_data',revenue:'0',expense:'0'}]});
 assert.equal(result.length,2);assert.equal(result[0].income,'20');assert.equal(result[1].income,null);assert.equal(result[1].available,null);
});
test('empty report never invents a balance',()=>assert.deepEqual(overviewValues(null),[]));

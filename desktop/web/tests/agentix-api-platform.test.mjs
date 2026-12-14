import test from 'node:test';
import assert from 'node:assert/strict';
import {apiExample,API_READ_ENDPOINTS} from '../agentix-api-platform.mjs';
import {readFileSync} from 'node:fs';

test('Agentix API examples use only same-origin documented read endpoints',()=>{
  assert.deepEqual(API_READ_ENDPOINTS,['account','usage','capabilities']);
  assert.ok(apiExample('https://velyoncore.ai','account').includes('https://velyoncore.ai/api/v1/account'));
  assert.ok(apiExample('https://velyoncore.ai').includes('$AGENTIX_API_KEY'));
  assert.throws(()=>apiExample('https://velyoncore.ai','chat/completions'));
  assert.throws(()=>apiExample('http://velyoncore.ai'));
});
test('API credential UI does not persist keys or place them in URLs',()=>{
  const source=readFileSync(new URL('../agentix-api-platform.mjs',import.meta.url),'utf8');
  for(const forbidden of ['localStorage','sessionStorage','console.log','indexedDB'])assert.ok(!source.includes(forbidden));
  assert.ok(source.includes("value.type='password'"));
  assert.ok(source.includes("credentials:'omit'"));
  assert.ok(source.includes("addEventListener('abort',clearInputs"));
});

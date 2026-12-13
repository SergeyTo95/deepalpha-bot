import test from 'node:test';
import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {submissionId} from '../agentix-developer.mjs';
test('retry ID is stable for immutable signed content and isolated by owner',async()=>{const receipt={payload:{owner:'a'.repeat(64),manifest_sha256:'b'.repeat(64)}};const first=await submissionId(receipt,webcrypto);assert.equal(first,await submissionId(receipt,webcrypto));assert.match(first,/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/);assert.notEqual(first,await submissionId({payload:{...receipt.payload,owner:'c'.repeat(64)}},webcrypto));assert.notEqual(first,await submissionId({payload:{...receipt.payload,manifest_sha256:'d'.repeat(64)}},webcrypto));await assert.rejects(()=>submissionId({},webcrypto));});

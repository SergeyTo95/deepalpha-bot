import test from 'node:test';
import assert from 'node:assert/strict';
import {artifactText,parseArtifactTable,formatArtifactTable} from '../artifacts.mjs';
test('plain table editable without losing data or alignment',()=>{const t='| Name | Cost |\n| :--- | ---: |\n| A | 10 |';const p=parseArtifactTable(t);assert.deepEqual(p.rows,[['Name','Cost'],['A','10']]);assert.equal(formatArtifactTable(p.rows,p.separator),t);});
test('reject surrounding text, irregular tables and ambiguous escaping',()=>{for(const t of ['Intro\n| A |\n| --- |','| A | B |\n| --- |','| A |\n| --- |\n| x\\|y |','| A |\n| --- |\n| A | B |'])assert.equal(parseArtifactTable(t),null);});
test('reject invalid cells and oversized or blank text',()=>{assert.throws(()=>formatArtifactTable([['a|b']],['---']));assert.throws(()=>formatArtifactTable([['a\nb']],['---']));assert.throws(()=>artifactText(' '));assert.throws(()=>artifactText('a'.repeat(50001)));});

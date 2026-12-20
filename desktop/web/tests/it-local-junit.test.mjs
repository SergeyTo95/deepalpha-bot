import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readLocalJunit,localJunitMatch} from '../it-local-junit.mjs';
const good='a'.repeat(40),old='b'.repeat(40);
const node=(localName,attrs={},children=[])=>({localName,children,namespaceURI:null,
 getAttribute:k=>attrs[k]??null,hasAttribute:k=>Object.hasOwn(attrs,k)});
const tc=(...children)=>node('testcase',{},children);
const parser=root=>({parseFromString:()=>({documentElement:root,getElementsByTagName:()=>[]})});
const read=root=>readLocalJunit('<testsuite/>',parser(root));
test('JUnit counts cases across suites and separates stale evidence',()=>{
 const root=node('testsuites',{commit_sha:good},[node('testsuite',{},[tc(),tc(node('failure')),tc(node('skipped'))]),tc(node('error'))]);
 const r=read(root);
 assert.deepEqual(r.counts,{passed:1,failed:1,skipped:1,errors:1,unknown:0,total:4});
 assert.equal(localJunitMatch(r,good.toUpperCase()),'matches');
 assert.equal(localJunitMatch(r,old),'different');
 assert.equal(localJunitMatch(r,good.slice(0,12)),'unconfirmed');
});
test('commit properties are supported; inconsistent declarations and conflicting revisions are never trusted',()=>{
 const prop=value=>node('properties',{},[node('property',{name:'velia.commit_sha',value})]);
 const r=read(node('testsuite',{tests:'100'},[prop(good),tc()]));
 assert.equal(r.revision,good);assert.equal(r.inconsistent,true);
 assert.equal(localJunitMatch(read(node('testsuite',{commit_sha:good},[prop(old),tc()])),good),'conflicting');
 assert.equal(localJunitMatch(read(node('testsuite',{},[tc()])),good),'unconfirmed');
});
test('unknown statuses, empty reports and document declarations do not produce a passing report',()=>{
 const r=read(node('testsuite',{},[node('testcase',{status:'unexpected'})]));
 assert.equal(r.counts.passed,0);assert.equal(r.counts.unknown,1);
 assert.throws(()=>read(node('testsuite',{tests:'10'})),/invalid_junit/);
 assert.throws(()=>readLocalJunit('<!DOCTYPE testsuite><testsuite/>',{parseFromString(){assert.fail('must not parse declarations');}}),/invalid_junit/);
});

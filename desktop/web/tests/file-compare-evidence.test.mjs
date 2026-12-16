import {test} from 'node:test';
import assert from 'node:assert/strict';
import {FILE_COMPARE_LIMITS as L,parseFileCompare} from '../file-compare-evidence.mjs';
const docs=[
 {id:'d1',name:'a.pdf',pages:[{page:1,text:'Terms: 45 calendar days.'},{page:4,text:'Интервал:\n45 дней.'}]},
 {id:'d2',name:'b.pdf',pages:[{page:5,text:'Terms: 60 calendar days.'}]},
 {id:'d3',name:'c.pdf',pages:[{page:1,text:'Archive copy.'}]},
];
const a={docId:'d1',page:1,quote:'45 calendar days.'}, b={docId:'d2',page:5,quote:'60 calendar days.'};
const body=(refs=[a,b],text='The periods differ.')=>({claims:[{text,refs}],caveats:[]});
const parse=(o,c=docs)=>parseFileCompare(JSON.stringify(o),c);
test('checks exact references, drops duplicate citations and identifies uncovered document',()=>{
 assert.deepEqual(parse(body([a,b,a])),{claims:[{text:'The periods differ.',refs:[a,b]}],caveats:[],uncoveredDocIds:['d3']});
 assert.deepEqual(parse(body([{docId:'d1',page:4,quote:'Интервал:\n45 дней.'},b])).uncoveredDocIds,['d3']);
});
test('rejects invented or edited quote, document ID, page and one-sided evidence',()=>{
 for(const refs of [
  [a,{...b,quote:'60 business days.'}], [a,{...b,quote:'60 Calendar days.'}],
  [a,{...b,docId:'attach-1'}], [a,{...b,page:1}], [a,{...b,page:'5'}], [a,a],
  [a,{docId:'d1',page:4,quote:'45 дней.'}], [a], [a,{...b,extra:'drop me'}],
  [{docId:'d1',page:4,quote:'Интервал: 45 дней.'},b],
 ])assert.equal(parse(body(refs)),null);
});
test('fails whole result if one claim is invalid, or strict shape is absent',()=>{
 const valid=body(),invalid=body([{...a,page:53},b]).claims[0];
 for(const o of [{...valid,summary:'Not requested'},
  {...valid,claims:[...valid.claims,invalid]}, {...valid,caveats:['A\nnote']},
  {...valid,claims:[{...valid.claims[0],text:'Hidden bidi\u202e text'}]},
 ])assert.equal(parse(o),null);
 assert.equal(parseFileCompare('markdown:'+JSON.stringify(valid),docs),null);
});
test('can honestly return no comparison; caveats stay separate',()=>{
 assert.equal(parse({claims:[],caveats:[]}),null);
 assert.deepEqual(parse({claims:[],caveats:['Insufficient extracted text.','Insufficient extracted text.']}),
  {claims:[],caveats:['Insufficient extracted text.'],uncoveredDocIds:['d1','d2','d3']});
});
test('bounds size and count and rejects ambiguous catalogs',()=>{
 assert.equal(parseFileCompare(' '.repeat(L.rawChars+1),docs),null);
 assert.equal(parse(body([a,b],'x'.repeat(L.claimChars+1))),null);
 assert.equal(parse(body(),[docs[0],docs[0]]),null);
 const dupPage={...docs[0],pages:[...docs[0].pages,docs[0].pages[0]]};
 assert.equal(parse(body(),[dupPage,docs[1]]),null);
});

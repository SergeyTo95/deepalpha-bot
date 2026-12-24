import {test} from 'node:test';
import assert from 'node:assert/strict';
import {personalDocumentFile,wantsPersonalDocument,personalDocumentReview,documentDraftText,readPersonalDocuments} from '../document-tools.mjs';
test('routes explicit review/form requests, not generic travel or shopping',()=>{
 assert.ok(wantsPersonalDocument('Велия, проверь мой страховой полис'));
 assert.ok(wantsPersonalDocument('помоги заполнить анкету'));
 assert.ok(wantsPersonalDocument('review this invoice'));
 assert.equal(wantsPersonalDocument('найди цену страховки в Италии'),false);
 assert.equal(wantsPersonalDocument('составь маршрут из Лондона в Париж'),false);
 assert.equal(personalDocumentFile({name:'file.mp3',type:'audio/mpeg',size:1}),false);
});
test('exact document quotes, blank field values, missing and ambiguous marked',()=>{
 const sections=[{ref:'p. 1',text:'Total: 80 EUR. Amount due: 95 EUR.'},{ref:'p. 2',text:'Insured party: Smith. Coverage: fire; Exclusion: flood.'},{ref:'p. 3',text:'Name: _____\nSignature: ___'}];
 const result=personalDocumentReview([{name:'a.pdf',sections}]);
 assert.ok(result.ambiguousTopics.includes('amount'));
 assert.ok(result.missingTopics.includes('date'));
 assert.ok(result.excerpts.some(x=>x.topic==='coverage'));
 assert.ok(result.excerpts.every(x=>sections.find(s=>s.ref===x.ref).text.includes(x.quote)));
 assert.equal(result.fields.length,2);
 assert.ok(result.fields.every(f=>f.value===''));
 const draft=documentDraftText(result.fields,'Questions',result.excerpts);
 assert.match(draft,/not submitted/);assert.match(draft,/to complete/);assert.match(draft,/Total: 80 EUR/);
});
test('text extracted entirely from File without network',async()=>{
 const f=new File(['Invoice\nTotal: 20 USD\nDue date: 2030-01-01'],'invoice.txt',{type:'text/plain'});
 const old=globalThis.fetch;
 globalThis.fetch=()=>{throw Error('network forbidden')};
 try{
  const docs=await readPersonalDocuments([f],new AbortController().signal);
  assert.equal(docs[0].sections[1].ref,'¶ 2');
  assert.equal(personalDocumentReview(docs).excerpts[0].quote,'Total: 20 USD');
 }finally{globalThis.fetch=old;}
});

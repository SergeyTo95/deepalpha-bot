import test from 'node:test';
import assert from 'node:assert/strict';
import {medicalLabCandidates,formatMedicalRows,pdfTextLines,readMedicalPDF,draftMedicalConsult,MEDICAL_SOURCES} from '../medical-consult.mjs';
const line=(text,page=2)=>({page,text});

test('lab rows preserve source, exact units and printed reference; never invent a range',()=>{
 const rows=medicalLabCandidates([line('Гемоглобин  13,4  g/dL  12–15.5'),line('CRP  <5  mg/L'),line('Invalid  5  mg/L  unknown'),line('Leukocytes 4.5 mg/L 2–9'),line('Wrong\t5\tmg/L\t2–3\textra'),line('Other  3  mg/dL  1–4',0)]);
 assert.equal(rows.length,2);assert.equal(rows[0].text,'Гемоглобин  13,4  g/dL  12–15.5');assert.equal(rows[1].reference,'');
 assert.match(formatMedicalRows(rows),/Стр\. 2 · CRP: <5 mg\/L · Референс из бланка: не найден/u);
});
test('PDF items separate rows geometrically and preserve source page',()=>{
 const item=(str,x,y,width=24)=>({str,transform:[10,0,0,10,x,y],width});
 assert.deepEqual(pdfTextLines([item('CRP',20,80),item(' ',44,80,106),item('5',150,80),item('mg/L',200,80),item('2–9',262,80),item('Next',20,61)],3),
   [line('CRP  5  mg/L  2–9',3),line('Next',3)]);
});
test('local PDF reader only sends byte data to parser, reports scanned pages, and releases the worker',async()=>{
 let released=0;const controller=new AbortController();
 const load=async()=>({GlobalWorkerOptions:{},getDocument(options){
   assert.ok(options.data instanceof Uint8Array);assert.equal(options.url,undefined);assert.equal(options.isEvalSupported,false);
   return {destroy:async()=>{released++;},promise:Promise.resolve({numPages:2,getPage:async p=>({cleanup(){},getTextContent:async()=>({items:p===2?[]:[{str:'CRP  5  mg/L',transform:[10,0,0,10,20,50],width:40}]})})})};
 }});
 const bytes=new TextEncoder().encode('%PDF-1.7');
 const data=await readMedicalPDF({name:'report.pdf',size:bytes.length,arrayBuffer:async()=>bytes.buffer},controller.signal,load);
 assert.deepEqual(data.unreadable,[2]);assert.equal(data.rows[0].page,1);assert.equal(released,1);
 await assert.rejects(()=>readMedicalPDF({name:'report.pdf',size:9,arrayBuffer:async()=>new Uint8Array(9).buffer},controller.signal,load),/не похож/);
});
test('consultation is a draft with clinician verification and selected rows only',()=>{
 const selected=medicalLabCandidates([line('CRP  5  mg/L  <7')]);
 assert.throws(()=>draftMedicalConsult('  '));
 const prompt=draftMedicalConsult('Что обсудить на приёме?',selected);
 for(const bit of ['Не ставь диагноз','не назначай','местной экстренной','обязательно нужно проверить','Стр. 2','Референс из бланка: <7'])assert.ok(prompt.includes(bit),bit);
 assert.ok(Object.values(MEDICAL_SOURCES).every(url=>!new URL(url).search));
});

test('only selected public review excerpts are appended, with a reconstructed PubMed link',async()=>{
 const {medicalEvidenceSelection}=await import('../medical-consult.mjs');
 const records=[{pmid:'123456',kind:'systematic review',title:'Synthetic review',excerpt:'Synthetic excerpt',url:'https://not-trusted.invalid/foo'},
 {pmid:'https://wrong.example',kind:'meta-analysis',title:'Invalid',excerpt:'not included'},
 {pmid:'234567',kind:'RCT',title:'Not selected',excerpt:'not included'}];
 const filtered=medicalEvidenceSelection(records);
 assert.equal(filtered.length,1);
 assert.equal(filtered[0].url,'https://pubmed.ncbi.nlm.nih.gov/123456/');
 const draft=draftMedicalConsult('Что обсудить?',[],records);
 assert.match(draft,/только указанные PMID/u);
 assert.match(draft,/https:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/123456\//);
 assert.doesNotMatch(draft,/not-trusted|Invalid|Not selected/);
});

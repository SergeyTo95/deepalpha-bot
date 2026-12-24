import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validOcrSelection,recognizeDocumentPages} from '../document-ocr.mjs';
import {readComparePages} from '../file-compare.mjs';

test('OCR only recognizes 1–3 explicit missing PDF pages with allowlisted language',()=>{
 assert.equal(validOcrSelection([1,3],[1,2,3,4],'rus'),true);
 for(const [pages,language] of [[[1,1],'eng'],[[1,2,3,4],'eng'],[[8],'eng'],[[1],'../../bad'],[[0],'tur'],[[],'eng']])assert.equal(validOcrSelection(pages,[1,2,3,4],language),false);
});
test('all-scan PDF can enter local review, not model comparison',async()=>{
 const file=new File(['%PDF-synthetic'],'scan.pdf',{type:'application/pdf'});
 let released=0;
 const load=async()=>({GlobalWorkerOptions:{},getDocument:()=>({promise:Promise.resolve({numPages:1,getPage:async()=>({getTextContent:async()=>({items:[]}),cleanup(){}})}),destroy:async()=>{released++;}})});
 const signal=new AbortController().signal;
 const [doc]=await readComparePages([file],{signal,load,allowNoText:true});assert.deepEqual(doc.missing,[1]);assert.deepEqual(doc.pages,[]);
 await assert.rejects(readComparePages([file],{signal,load}),/OCR/);assert.equal(released,2);
});
test('abort terminates owned worker even while OCR engine initializes',async()=>{
 const file=new File(['%PDF-synthetic'],'scan.pdf',{type:'application/pdf'});
 const controller=new AbortController();let released=0,terminated=0;
 const loadPdf=async()=>({GlobalWorkerOptions:{},getDocument:()=>({promise:Promise.resolve({numPages:1}),destroy:async()=>{released++;}})});
 class Worker extends EventTarget{postMessage(packet){assert.equal(packet.action,'load');assert.equal(packet.payload.options.corePath,'/web/document-ocr-core.wasm.js');controller.abort();}terminate(){terminated++;}}
 await assert.rejects(recognizeDocumentPages(file,[1],[1],'eng',{signal:controller.signal,loadPdf,createWorker:()=>new Worker()}),{name:'AbortError'});
 assert.ok(terminated>=1);assert.ok(released>=1);
});

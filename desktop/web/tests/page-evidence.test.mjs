import * as assert from 'node:assert/strict';
import test from 'node:test';
import {parseEvidence,locateText,ocrParagraphs,locateScan} from '../page-evidence.mjs';
import {scanPageEvidence} from '../local-page-ocr.mjs';

test('takes structured model quotes as candidates, not positions or proof',()=>{
 const value=parseEvidence('Тариф платный.\n**Источник A (снимок):** «Обратная доставка 49 лир»\nИсточник B (текст): "Обратная доставка 29 лир"\nИсточник C (текст): «неизвестная страница»');
 assert.equal(value.anchors.length,2);
 assert.deepEqual(value.anchors[0],{source:0,kind:'image',quote:'Обратная доставка 49 лир'});
 assert.deepEqual(value.anchors[1],{source:1,kind:'text',quote:'Обратная доставка 29 лир'});
 assert.equal(value.answer,'Тариф платный.\nИсточник C (текст): «неизвестная страница»');
 assert.deepEqual(parseEvidence('Источник A (снимок): «x»').anchors,[]);
});
test('text highlight honors boundaries, exact amounts, whitespace and ambiguity',()=>{
 assert.equal(locateText('Цена\n  доставки: 49 лир','Цена доставки: 49 лир').quote,'Цена\n  доставки: 49 лир');
 assert.equal(locateText('Цена доставки: 49 лир','Цена доставки: 29 лир'),null);
 assert.equal(locateText('Цена доставки: 49.99 лир','Цена доставки: 49'),null);
 assert.equal(locateText('Возврат платный\nВозврат платный','Возврат платный'),null);
 assert.equal(locateText('Перевозврат платный','Возврат платный'),null);
 assert.equal(locateText('Café (тариф A)', 'Cafe\u0301 (тариф A)').quote,'Café (тариф A)');
});
function data(lines,confidence=96){
 return [{paragraphs:[{lines:lines.map((line,i)=>({words:line.split(' ').map((text,j)=>({
  text,confidence,bbox:{x0:10+30*j,y0:12+20*i,x1:30+30*j,y1:29+20*i}
 }))}))}]}];
}
test('screenshot evidence uses real OCR coordinates and only decorates matched words',()=>{
 const lines=ocrParagraphs(data(['Note Обратная доставка','49 лир Fee']),250,100);
 assert.deepEqual(locateScan(lines,'Обратная доставка 49 лир'),[
  {x0:40,y0:12,x1:90,y1:29},{x0:10,y0:32,x1:60,y1:49},
 ]);
 assert.equal(locateScan(lines,'Обратная доставка 79 лир'),null);
 assert.deepEqual(ocrParagraphs(data(['Out of bounds']),4,4),[]);
});
test('no screenshot box for low confidence, duplicates or separate paragraphs',()=>{
 const words=['Return shipping costs','49 TL'];
 assert.equal(locateScan(ocrParagraphs(data(words,62),250,100),'Return shipping costs 49 TL'),null);
 assert.equal(locateScan(ocrParagraphs([...data(words),...data(words)],250,100),'Return shipping costs 49 TL'),null);
 assert.equal(locateScan(ocrParagraphs([...data(words.slice(0,1)),...data(words.slice(1))],250,100),'Return shipping costs 49 TL'),null);
});
test('worker pins same-origin paths, transmits only the reviewed JPEG and terminates',async()=>{
 const log=[];let closed=0;
 const workerFactory=path=>{
  assert.equal(path,'/web/page-ocr-v1/worker.min.js');
  return {
   postMessage(packet, transfer){
    log.push([packet,transfer.length]);
    queueMicrotask(()=>this.onmessage({data:{...packet,status:'resolve',data:{blocks:[1]}}}));
   },
   terminate(){closed++;}
  };
 };
 const image=new Blob(['synthetic review'],{type:'image/jpeg'});
 assert.deepEqual(await scanPageEvidence(image,{language:'tur',origin:'https://velia.example',workerFactory}),[1]);
 assert.equal(closed,1);
 assert.deepEqual(log.map(([packet])=>packet.action),['load','loadLanguage','initialize','setParameters','recognize']);
 assert.equal(log[0][0].payload.options.corePath,'https://velia.example/web/page-ocr-v1/');
 assert.equal(log[1][0].payload.options.langPath,'https://velia.example/web/page-ocr-v1/');
 assert.equal(log[1][0].payload.langs,'tur');
 assert.equal(log.at(-1)[1],1);
});
test('abort kills a pending OCR initialization and rejects without guessing a rectangle',async()=>{
 const stop=new AbortController();let terminated=false;
 const task=scanPageEvidence(new Blob(['x'],{type:'image/jpeg'}),{origin:'https://velia.example',signal:stop.signal,
   workerFactory:()=>({postMessage(){},terminate(){terminated=true;}})});
 stop.abort();
 await assert.rejects(task,{name:'AbortError'});assert.equal(terminated,true);
});

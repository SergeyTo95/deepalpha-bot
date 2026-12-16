import test from 'node:test';
import assert from 'node:assert/strict';
import {checkComparisonFiles,isComparisonDigest,readComparePages,restoreComparisonPdf,runFileComparison,wantsFileComparison} from '../file-compare.mjs';

const files=[new File(['%PDF- example'], 'A.pdf',{type:'application/pdf'}),new File(['%PDF- example'],'B.pdf',{type:'application/pdf'})];
const query='Разбери эти три файла, сравни варианты и собери отчёт.';
const text=['The warranty lasts twenty four months.','The warranty lasts two months.'];
const valid={claims:[{text:'Warranty periods differ.',refs:[
 {docId:'d1',page:1,quote:text[0]}, {docId:'d2',page:2,quote:text[1]},
]}],caveats:[]};
function fixture(data){
 let opened=0,destroyed=0;
 return {stats:()=>({opened,destroyed}),load:async()=>({GlobalWorkerOptions:{},getDocument(){
  const d=data[opened++];
  return {promise:Promise.resolve({numPages:d.length,getPage:async(p)=>({
   getTextContent:async()=>({items:d[p-1].map(str=>({str}))}),cleanup(){},
  })}),destroy:async()=>destroyed++};
 }})};
}
function sse(report){
 return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(report)}}]})+
 '\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
}
test('bounded explicit PDF comparison keeps ordinary prompts and formats separate',()=>{
 assert.equal(wantsFileComparison(query,files),true);
 assert.equal(wantsFileComparison('Сравни PDF в фоне',files),false);
 assert.equal(wantsFileComparison('Спросить про PDF',files),false);
 assert.equal(wantsFileComparison('Сравни поезд с автобусом',[]),false);
 assert.throws(()=>checkComparisonFiles([files[0]],query),/2 или 3/);
 assert.throws(()=>checkComparisonFiles([...files,...files],query),/2 или 3/);
});
test('one model request receives exact PDF page numbers, no filenames, no web search',async()=>{
 const f=fixture([[[text[0]]], [[],[text[1]]]]),calls=[];
 const result=await runFileComparison({text:query,files,model:'velia-flash',load:f.load,signal:new AbortController().signal,
  request:async(path,data)=>{calls.push([path,data]);return sse(valid);}});
 assert.equal(calls.length,1);assert.equal(calls[0][0],'missions/plan');assert.equal(calls[0][1].web_search,false);
 const pack=JSON.parse(calls[0][1].messages.at(-1).content);
 assert.deepEqual(pack.documents[1],{id:'d2',pages:[{page:2,text:text[1]}],missing:[1]});
 assert.ok(!Object.hasOwn(pack.documents[0],'name'));assert.deepEqual(result.docs[1].missing,[1]);
 assert.deepEqual(f.stats(),{opened:2,destroyed:2});
});
test('no model request for a scan or over-limit PDF; a forged reference suppresses result',async()=>{
 let calls=0;
 const request=async()=>{calls++;const fake=structuredClone(valid);fake.claims[0].refs[0].page=7;return sse(fake);};
 for(const [f,expected] of [[fixture([[[]],[[text[1]]]]),/OCR/],[fixture([Array.from({length:13},()=>[text[0]])]),/12 страниц/]]){
  await assert.rejects(runFileComparison({text:query,files,model:'velia-flash',request,load:f.load}),expected);
  assert.deepEqual(f.stats(),{opened:1,destroyed:1});
 }
 assert.equal(calls,0);
 await assert.rejects(runFileComparison({text:query,files,model:'velia-flash',request,
  load:fixture([[[text[0]]],[[],[text[1]]]]).load}),/Не удалось сверить/);
 assert.equal(calls,1);
});
test('an aborted extraction releases the PDF worker without dispatching inference',async()=>{
 const controller=new AbortController();let destroyed=0;
 const load=async()=>({GlobalWorkerOptions:{},getDocument(){return {promise:Promise.resolve({numPages:1,
  getPage:async()=>{controller.abort();return {getTextContent:async()=>({items:[{str:text[0]}]})};},
 }),destroy:async()=>destroyed++};}});
 await assert.rejects(readComparePages(files,{signal:controller.signal,load}),{name:'AbortError'});
 assert.equal(destroyed,1);
});

test('only byte-identical originals restore old links, even if renamed; fingerprint stays local',async()=>{
 const f=fixture([[[text[0]]], [[],[text[1]]]]),calls=[];
 const result=await runFileComparison({text:query,files,model:'velia-flash',load:f.load,
  request:async(path,body)=>{calls.push(body);return sse(valid);}});
 const d=result.docs[0].fingerprint;assert.ok(isComparisonDigest(d));
 assert.equal(JSON.stringify(calls[0]).includes(d),false);
 const same=new File([files[0]],'renamed.pdf',{type:''});
 assert.equal((await restoreComparisonPdf(same,d)).type,'application/pdf');
 const edited=new File(['%PDF- different'],'A.pdf',{type:'application/pdf'});
 await assert.rejects(restoreComparisonPdf(edited,d),/другой PDF/);
 await assert.rejects(restoreComparisonPdf(same,null),/отпечаток/);
});

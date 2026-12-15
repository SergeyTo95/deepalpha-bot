import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {randomUUID} from 'node:crypto';
const script=readFileSync(new URL('../velia-sw.js',import.meta.url),'utf8');
const manifest=JSON.parse(readFileSync(new URL('../manifest.webmanifest',import.meta.url)));
const source='https://velia.example';
const alice='a'.repeat(24),bob='b'.repeat(24);
function fixture(){
 const handlers={};let account=alice,dbValue=null,replies=[],seen=[];
 const self={location:{origin:source},addEventListener:(name,fn)=>{handlers[name]=fn;}};
 const runtime=vm.createContext({self,Date,URL,Blob,Response,AbortSignal,crypto:{randomUUID},fetch:async(path)=>{
  seen.push(path);
  assert.equal(path,'/web-api/v1/notification-session');
  return new Response(JSON.stringify({account}),{status:account?200:401});
 }});
 vm.runInContext(script,runtime);
 runtime.inbox=async change=>{const [next,result]=change(dbValue);dbValue=next;return result;};
 vm.runInContext('shareTransaction=inbox;',runtime);
 async function incoming({mode='navigate',path=manifest.share_target.action,title='Title',text='Text from browser',image}={}){
  const part=new FormData();part.set('title',title);part.set('text',text);
  if(image)part.append('image',image,'snapshot.png');
  const request=new Request(source+path,{method:'POST',body:part});let promise;
  handlers.fetch({request:{mode,method:request.method,url:request.url,body:request.body,headers:request.headers},respondWith:r=>promise=r});
  return promise&&await promise;
 }
 async function message(data,origin=source){
  let pending;
  handlers.message({data,source:{url:origin},ports:[{postMessage:v=>replies.push(v)}],waitUntil:p=>pending=p});
  if(pending)await pending;
  return replies.pop();
 }
 return {incoming,message,seen,get value(){return dbValue;},set account(x){account=x;}};
}
test('installed Android share config matches the local fetch handler and never affects other traffic',async()=>{
 assert.equal(manifest.share_target.method,'POST');
 assert.equal(manifest.share_target.enctype,'multipart/form-data');
 assert.deepEqual(manifest.share_target.params.files[0].accept,['image/jpeg','image/png','image/webp']);
 const f=fixture();
 assert.equal(await f.incoming({path:'/other'}),undefined);
 assert.equal(await f.incoming({mode:'cors'}),undefined);
 assert.deepEqual(f.seen,[]);
});
test('local screenshot is owner-bound, accessed once and never sent as part of the identity check',async()=>{
 const f=fixture(),response=await f.incoming({image:new Blob(['snapshot fixture'],{type:'image/png'})});
 assert.equal(response.status,303);const loc=new URL(response.headers.get('Location'));
 assert.equal(loc.origin,source);assert.equal(loc.search,'');assert.equal(f.value.image.type,'image/png');
 const token=loc.hash.split('=')[1];
 assert.equal(await f.message({type:'TAKE_SHARE',owner:alice,token},'https://different.example'),undefined);
 f.account=bob;
 assert.equal((await f.message({type:'TAKE_SHARE',owner:bob,token})).ok,false);
 assert.equal((await f.message({type:'TAKE_SHARE',owner:alice,token})).ok,false);
 f.account=alice;
 const result=await f.message({type:'TAKE_SHARE',owner:alice,token});
 assert.equal(result.ok,true);assert.equal(await result.payload.image.text(),'snapshot fixture');
 assert.equal((await f.message({type:'TAKE_SHARE',owner:alice,token})).ok,false);
 assert.ok(f.seen.every(x=>x==='/web-api/v1/notification-session'));
});
test('guest, oversized and unsupported shares leave no staged image',async()=>{
 const f=fixture();
 f.account=null;assert.match((await f.incoming()).headers.get('Location'),/=signin$/);assert.equal(f.value,null);
 f.account=alice;
 assert.match((await f.incoming({image:new Blob(['invalid'],{type:'image/svg+xml'})})).headers.get('Location'),/=unavailable$/);
 assert.match((await f.incoming({image:new Blob([new Uint8Array(11*1024*1024)],{type:'image/png'})})).headers.get('Location'),/=unavailable$/);
 assert.equal(f.value,null);
});

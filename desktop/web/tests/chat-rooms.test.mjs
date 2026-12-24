import {test} from 'node:test';
import assert from 'node:assert/strict';
import {familyRoot,childChats,organizeChats,applyCloudBranches,localFamilyContext} from '../chat-rooms.mjs';
const make=(id,title,options={})=>({id,title,updated:1,messages:[],...options});
test('groups roots with children, refuses cross-mode and orphan links',()=>{
 const a=make('a','Business',{remote:true}),b=make('b','Finance',{remote:true,parentId:'a'}),c=make('c','Room',{roomMode:true,parentId:'a'}),d=make('d','Orphan',{remote:true,parentId:'missing'});
 const chats=[b,a,c,d];assert.equal(familyRoot(chats,b),a);assert.equal(familyRoot(chats,c),c);assert.deepEqual(childChats(chats,a),[b]);
 assert.deepEqual(organizeChats(chats,chats.map(chat=>({chat}))).map(i=>[i.chat.id,i.depth]),[['a',0],['b',1],['c',0],['d',0]]);
});
test('cloud reconciliation clears stale cloud parent only, local rooms survive',()=>{
 const a=make('a','Root',{remote:true}),b=make('b','Child',{remote:true,parentId:'old'}),c=make('c','Main room',{roomMode:true}),d=make('d','Research',{roomMode:true,parentId:'c'});
 const chats=[a,b,c,d];applyCloudBranches(chats,[{parent_id:'a',child_id:'b',anchor_id:'msg1'}]);assert.equal(b.parentId,'a');assert.equal(b.roomAnchor,'msg1');assert.equal(d.parentId,'c');
 applyCloudBranches(chats,[]);assert.equal(b.parentId,undefined);assert.equal(d.parentId,'c');
});
test('local overview only same family, exact anchor preferred, bounded and no failed text',()=>{
 const a=make('a','Main',{roomMode:true,messages:[{role:'user',content:'Anchor decision: launch',sentAt:1},{role:'user',content:'Other',sentAt:2}]}),b=make('b','Finance',{roomMode:true,parentId:'a',roomAnchor:1,messages:[{role:'assistant',content:'Budget 1000 EUR'},{role:'assistant',content:'DO NOT INCLUDE',failed:true}]}),c=make('c','Research',{roomMode:true,parentId:'a',messages:[{role:'assistant',content:'Competitor research'}]}),d=make('d','Unrelated',{roomMode:true,messages:[{role:'assistant',content:'PRIVATE UNRELATED'}]});
 const chats=[a,b,c,d];const result=localFamilyContext(chats,a,'budget');assert.match(result,/Budget 1000 EUR/);assert.match(result,/Competitor research/);assert.doesNotMatch(result,/PRIVATE UNRELATED|DO NOT INCLUDE/);assert.ok(result.length<=4800);
 assert.match(localFamilyContext(chats,b,'launch'),/Anchor decision/);assert.doesNotMatch(localFamilyContext(chats,b,'launch'),/Competitor research/);
 assert.equal(localFamilyContext(chats,d,'budget'),'');
});
test('all eight rooms have a bounded source label',()=>{
 const root=make('root','Main',{roomMode:true});const children=Array.from({length:8},(_,i)=>make('r'+i,'Room '+i,{roomMode:true,parentId:'root',messages:[{role:'assistant',content:'Fact '+i+' '+ 'x'.repeat(9000)}]}));
 const data=localFamilyContext([root,...children],root,'facts');assert.ok(data.length<=4800);for(let i=0;i<8;i++)assert.match(data,new RegExp('Room '+i));
});

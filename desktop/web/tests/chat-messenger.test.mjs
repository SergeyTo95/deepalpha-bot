import test from 'node:test';
import assert from 'node:assert/strict';
import {splitChatReaction,findChatQuote,asksForChatReaction} from '../chat-messenger.mjs';
const phrase='Добавить первый проект на рабочем экране';
const person=(content,rest={})=>({role:'user',content,...rest});
const velia=(content,rest={})=>({role:'assistant',content,...rest});
test('only a standalone approved reaction before real prose is extracted',()=>{
 assert.deepEqual(splitChatReaction('🎉\r\n\r\nПоздравляю!'),{body:'Поздравляю!',reaction:'🎉'});
 for(const raw of ['🎉 Готово','👍','🚩\n\nПредупреждение','👍\n\n  ','👍 👍\n\nДва эмодзи','```\n👍\n\nпример\n```']){
   assert.deepEqual(splitChatReaction(raw),{body:raw,reaction:null});
 }
});
test('clickable quote requires one exact earlier owner in this conversation',()=>{
 const block='«'+phrase+'»';
 const previous=[person('Моя просьба: '+phrase+'.'),velia('Обсудим позже.')];
 assert.deepEqual(findChatQuote([block],previous,2),{index:0,role:'user',displayed:block,quote:phrase});
 assert.equal(findChatQuote([block],[person(phrase),velia(phrase)],2),null);
 assert.equal(findChatQuote(['«'+phrase+'!»'],previous,2),null);
 assert.equal(findChatQuote([block],[velia('> '+block),velia('```text\n'+phrase+'\n```'),person(phrase,{pending:true}),person(phrase)],3),null);
 assert.equal(findChatQuote([block],[velia('Мой совет: '+phrase+'.')],1).role,'assistant');
});

test('a lone emoji attaches only for an explicit request to react to this message',()=>{
 for(const request of ['Поставь какой нибудь смайлик на это мое сообщение','Велия, добавь реакцию к этому сообщению','Отреагируй на это сообщение','Please react to this message','Bu mesaja bir emoji koy']) {
  assert.ok(asksForChatReaction(request),request);
 }
 for(const request of ['Ответь одним эмодзи','Ты можешь ставить эмодзи на сообщения?','Не ставь смайлик на это мое сообщение','Поставь смайлик в конце ответа']){
  assert.equal(asksForChatReaction(request),false,request);
 }
 assert.deepEqual(splitChatReaction('😂',{allowStandalone:true}),{body:'',reaction:'😂'});
 assert.deepEqual(splitChatReaction('👍🏽',{allowStandalone:true}),{body:'',reaction:'👍🏽'});
 assert.deepEqual(splitChatReaction('👍👍',{allowStandalone:true}),{body:'👍👍',reaction:null});
 assert.deepEqual(splitChatReaction('😂'),{body:'😂',reaction:null});
});

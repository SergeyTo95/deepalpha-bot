// Presentation only: no model call, network write, or cross-chat lookup.
const REACT=new Set(['👍','🙌','❤️','🎉','🙂','😊','😂','😄','🙏']);
const clean=value=>String(value||'').normalize('NFC').replace(/\s+/gu,' ').trim();
function userOrAssistant(turn){
 return turn&&['user','assistant'].includes(turn.role)&&!turn.pending&&!turn.failed&&!turn.stopped&&typeof turn.content==='string';
}
const SINGLE_REACTION=/^\p{Extended_Pictographic}\uFE0F?\p{Emoji_Modifier}?(?:\u200D\p{Extended_Pictographic}\uFE0F?\p{Emoji_Modifier}?){0,3}$/u;
export function asksForChatReaction(prompt){
 const q=clean(prompt).toLocaleLowerCase('ru').replaceAll('ё','е');
 if(!q||q.length>240)return false;
 return /^(?:велия[, ]+|пожалуйста[, ]+)*(?:поставь|добавь|прикрепи)\s.{0,70}(?:реакци[юя]|эмодзи|смайл(?:ик)?).{0,45}(?:на|к)\s+(?:(?:это|этому|этой|мо[еейю]|мое|текущее|данное|сообщение)\s+){0,4}(?:сообщени[еюи]|реплик[еуи])(?:[.!? ]|$)/u.test(q)
  || /^(?:велия[, ]+|пожалуйста[, ]+)*отреагируй\s+(?:эмодзи\s+|смайликом\s+)?на\s+(?:это\s+|мое\s+){1,2}(?:сообщение|реплику)(?:[.!? ]|$)/u.test(q)
  || /^(?:please[, ]+)?(?:react to this message|(?:add|put|leave)\b.{0,55}(?:reaction|emoji)\b.{0,35}(?:to|on) (?:this|my current) message)\b/u.test(q)
  || /^(?:lütfen[, ]+)?(?:bu|şu) mesaj(?:a|ıma)\b.{0,45}(?:emoji|tepki)\b.{0,30}(?:ekle|koy|ver)\b/u.test(q);
}
export function splitChatReaction(text,{allowStandalone=false}={}){
 if(typeof text!=='string')return {body:text,reaction:null};
 if(allowStandalone&&SINGLE_REACTION.test(text.trim()))return {body:'',reaction:text.trim()};
 const first=text.match(/^([^\r\n]{1,8})\r?\n[ \t]*\r?\n([\s\S]+)$/u);
 if(!first||!REACT.has(first[1].trim())||!first[2].trim())return {body:text,reaction:null};
 return {body:first[2],reaction:first[1].trim()};
}
function assistantQuoteSource(text){
 let fenced=false;
 return splitChatReaction(text).body.split('\n').filter(line=>{
  if(/^\s*```/.test(line)){fenced=!fenced;return false;}
  return !fenced&&!/^\s*>/.test(line);
 }).join('\n');
}
export function findChatQuote(blocks,turns,index){
 for(const line of blocks){
  const displayed=clean(line);
  const part=displayed.match(/^«([^«»]{20,160})»$/u)?.[1];
  if(!part)continue;
  const hits=[];
  for(let i=index-1;i>=Math.max(0,index-24);i--){
   const turn=turns[i];
   if(!userOrAssistant(turn))continue;
   // A previous citation, fenced code, or generated card is not the original statement.
   const source=turn.role==='assistant'?assistantQuoteSource(turn.content):turn.content;
   if(clean(source).includes(part))hits.push(i);
   if(hits.length>1)break;
  }
  if(hits.length===1)return {index:hits[0],role:turns[hits[0]].role,displayed,quote:part};
 }
 return null;
}
export function attachChatQuote(content,turns,index,{jump}){
 const nodes=[...content.querySelectorAll(':scope > blockquote')];
 if(!nodes.length)return;
 const result=findChatQuote(nodes.map(x=>x.textContent),turns,index);
 if(!result)return;
 const source=nodes.find(x=>clean(x.textContent)===result.displayed);
 if(!source)return;
 const doc=content.ownerDocument, button=doc.createElement('button'),author=doc.createElement('strong'),quote=doc.createElement('span');
 button.type='button';button.className='message-turn-quote';
 author.textContent=result.role==='user'?'Вы':'Велия';quote.textContent=result.quote;
 button.title='Перейти к исходной реплике';
 button.append(author,quote);button.onclick=()=>jump(result.index);
 source.replaceWith(button);
}

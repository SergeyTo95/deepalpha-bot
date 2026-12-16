/** Explicit local command parser only; regular search stays on the ordinary path. */
const MAX_TOPIC=280;
const BAD=/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const COMPETING=/^(?:deepalpha|дипальфа|secretary|секретарь|(?:открой|запусти|напомни|запомни|сохрани|создай|отправь|позвони|запланируй|open|launch|remind|remember|save|create|send|call|schedule)(?=$|[\s,:;.!?]))/iu;
const THIRD_PERSON=/^(?:(?:уже\s+)?(?:написал[аи]?|исследовал[аи]?|наш[её]л|нашла|рассказал[аи]?|опубликовал[аи]?|работает|сообщил[аи]?|проверил[аи]?|published|wrote|found|works|reported)(?=$|[\s,:;.!?]))/iu;
export function researcherIntent(text){
 if(typeof text!=='string'||text.length>360||BAD.test(text))return null;
 const prompt=text.trim().replace(/^(?:велия|velia)(?:\s*[,:\u2013\u2014-]\s*|\s+)/iu,'');
 const explicit=prompt.match(/^(?:исследователь|researcher|изучи\s+открытые\s+источники|study\s+open\s+sources)(?:\s*([,:;\u2013\u2014-])\s*|\s+)(.+)$/iu);
 if(!explicit)return null;
 const topic=explicit[2].trim();
 if(!topic||topic.length>MAX_TOPIC||!/[\p{L}\p{N}]/u.test(topic)||COMPETING.test(topic)||(!explicit[1]&&THIRD_PERSON.test(topic)))return null;
 return {topic};
}

// A model quote is only a candidate. Positions always come from local text or OCR.
export const EVIDENCE_INSTRUCTION='\n\nЕсли конкретный ответ прямо подтверждает видимый фрагмент, в конце добавь отдельной строкой не больше двух коротких ДОСЛОВНЫХ цитат, от 8 до 180 символов. Для каждой используй формат «Источник A (текст): » или «Источник A (снимок): », затем кавычки «» вокруг цитаты. Для второй страницы используй B. Не помещай переводы или пересказы в кавычки, не восстанавливай неразборчивый текст и не придумывай цитаты. Если подтверждения нет, не добавляй строку источника. Структуру метки сохрани и при ответе на другом языке.';
const quoteText=s=>String(s||'').normalize('NFC').trim();
const normalize=s=>quoteText(s).replace(/\s+/gu,' ');
const validQuote=s=>s.length>=8&&s.length<=180&&(s.match(/[\p{L}\p{N}]/gu)?.length||0)>=5;
const escapeRE=s=>s.replace(/[.*+?^${}()|[\]\\]/gu,'\\$&');
export function parseEvidence(response) {
  const anchors=[],answer=[],seen=new Set();
  for(const line of String(response||'').split('\n')){
    const clean=line.trim().replace(/^(?:[-*] |\d+\. )/u,'').replaceAll('**','');
    const match=/^Источник ([AB]) \((текст|снимок)\):\s*(?:«([^»]+)»|"([^"]+)")\s*[.!]?$/u.exec(clean);
    if(!match){answer.push(line);continue;}
    const quote=normalize(match[3]??match[4]),source=match[1]==='A'?0:1,kind=match[2]==='снимок'?'image':'text';
    const key=source+'|'+kind+'|'+quote;
    if(anchors.length<2&&validQuote(quote)&&!seen.has(key)){
      anchors.push({source,kind,quote});seen.add(key);
    }
  }
  return {answer:answer.join('\n').trim(),anchors};
}
export function locateText(source,quote){
  const needle=normalize(quote),hay=String(source||'').normalize('NFC').slice(0,4500);
  if(!validQuote(needle))return null;
  const pattern=needle.split(' ').map(escapeRE).join('\\s+');
  const matches=hay.matchAll(new RegExp('(?=('+pattern+'))','gu'));
  const first=matches.next().value;
  if(!first||!matches.next().done)return null;
  const start=first.index,end=start+first[1].length;
  // Do not mark an isolated fragment from inside an identifier or a larger amount.
  if(/[\p{L}\p{N}]/u.test(hay[start-1]||'')&&/[\p{L}\p{N}]/u.test(hay[start]||''))return null;
  if(/[\p{L}\p{N}]/u.test(hay[end]||'')&&/[\p{L}\p{N}]/u.test(hay[end-1]||''))return null;
  if(/\p{N}$/u.test(first[1])&&/^[.,]\p{N}/u.test(hay.slice(end)))return null;
  if(/^\p{N}/u.test(first[1])&&/\p{N}[.,]$/u.test(hay.slice(0,start)))return null;
  return {before:hay.slice(Math.max(0,start-100),start),quote:hay.slice(start,end),after:hay.slice(end,end+100)};
}

function validBox(box,width,height){
  return [box?.x0,box?.x1,box?.y0,box?.y1].every(Number.isFinite)&&box.x0>=0&&box.y0>=0&&
    box.x1<=width&&box.y1<=height&&box.x1>box.x0&&box.y1>box.y0;
}
export function ocrParagraphs(blocks,width,height) {
  const paragraphs=[];
  for(const block of (Array.isArray(blocks)?blocks:[]).slice(0,100)){
    for(const p of (Array.isArray(block?.paragraphs)?block.paragraphs:[]).slice(0,100)){
      const lines=(Array.isArray(p?.lines)?p.lines:[]).slice(0,100).map(line=>{
        const words=(Array.isArray(line?.words)?line.words:[]).slice(0,150).flatMap(word=>{
          const text=normalize(word?.text);
          if(!validBox(word?.bbox,width,height)||!text)return [];
          return [{text,bbox:word.bbox,confidence:Number.isFinite(word.confidence)?word.confidence:0}];
        });
        return words.length?words:null;
      });
      if(lines.some(Boolean))paragraphs.push(lines);
      if(paragraphs.length>=120)return paragraphs;
    }
  }
  return paragraphs;
}
export function locateScan(paragraphs,quote){
  const needle=normalize(quote);
  if(!validQuote(needle))return null;
  const wanted=needle.split(' '),found=[];
  for(const lines of paragraphs){
    for(let li=0;li<lines.length;li++){
      const first=lines[li];
      if(!first)continue;
      for(let wi=0;wi<first.length;wi++){
        if(first[wi].text!==wanted[0])continue;
        const words=[];let line=li,word=wi;
        for(let i=0;i<wanted.length;i++){
          const item=lines[line]?.[word];
          if(!item||line-li>2||item.text!==wanted[i])break;
          words.push({...item,line});word++;
          if(word===lines[line].length){line++;word=0;}
        }
        if(words.length===wanted.length)found.push(words);
        if(found.length>1)return null;
      }
    }
  }
  if(found.length!==1||found[0].some(word=>word.confidence<80))return null;
  const boxes=new Map();
  for(const {bbox,line} of found[0]){
    const last=boxes.get(line);
    boxes.set(line,last?{
      x0:Math.min(last.x0,bbox.x0),y0:Math.min(last.y0,bbox.y0),x1:Math.max(last.x1,bbox.x1),y1:Math.max(last.y1,bbox.y1),
    }:{...bbox});
  }
  return [...boxes.values()];
}

import {validateZip} from './table-tools.mjs';

const MAX_TEXT = 180000;
const textTypes = new Set(['text/plain','application/vnd.openxmlformats-officedocument.wordprocessingml.document']);

export const canExtractLocalText = file => textTypes.has(file.type) && !/\.csv$/iu.test(file.name);

export async function localDocumentText(file) {
  if (!canExtractLocalText(file)) throw Error('Поддерживаются текстовые файлы и DOCX.');
  let text;
  if (file.type === 'text/plain') {
    if (file.size > MAX_TEXT * 4) throw Error('Файл слишком большой для обработки текста на этом устройстве.');
    text = await file.text();
  } else {
    const {unzipSync} = await import('/web/productivity-index.mjs');
    const bytes = await file.arrayBuffer();
    validateZip(bytes);
    const archive = unzipSync(new Uint8Array(bytes), {
      filter: item => item.name === 'word/document.xml' && item.originalSize <= 4 * 1024 * 1024,
    });
    if (!archive['word/document.xml']) throw Error('В документе нет доступного текста.');
    const xml = new DOMParser().parseFromString(new TextDecoder().decode(archive['word/document.xml']), 'application/xml');
    if (xml.querySelector('parsererror')) throw Error('Не удалось прочитать DOCX.');
    const paragraphs = xml.getElementsByTagNameNS('http://schemas.openxmlformats.org/wordprocessingml/2006/main','p');
    text = Array.from(paragraphs, paragraph =>
      Array.from(paragraph.getElementsByTagNameNS(paragraph.namespaceURI,'t'), node => node.textContent).join('')
    ).join('\n');
  }
  if (!text.trim()) throw Error('В документе нет текста.');
  if (text.length > MAX_TEXT) throw Error('В документе больше 180 000 знаков.');
  return text;
}

export function redactContactData(text) {
  let emails = 0;
  let phones = 0;
  const masked = text.replace(/[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.[\p{L}]{2,63}/gu, () => {
    emails++;
    return '[почта скрыта]';
  }).replace(/(?<![\p{L}\p{N}])\+?\d[\d ().-]{8,22}\d(?![\p{L}\p{N}])/gu, value => {
    const length = value.replace(/\D/gu,'').length;
    if (length < 10 || length > 15 || (!value.startsWith('+') && !/[ ()-]/u.test(value))) return value;
    if (/^\d{4}-\d{2}-\d{2}$/u.test(value)) return value;
    phones++;
    return '[телефон скрыт]';
  });
  return {masked, emails, phones};
}

// Personal documents are reviewed on-device. No model, provider or web
// search sees the user's original, extracted text, or draft.
export const personalDocumentFile = file => !!file && file.size > 0 &&
  (canExtractLocalText(file) || (file.type === 'application/pdf' && /\.pdf$/iu.test(file.name)));

export function wantsPersonalDocument(text) {
  const s=String(text||'').trim();
  return /^(?:(?:велия|velia)[,\s]+)?(?:разбери|проверь|проанализируй|заполни|помоги заполнить|подготовь черновик|review|check|analy[sz]e|fill (?:in|out)|help (?:me )?fill|draft)\s+.{0,120}(?:договор|сч[её]т|страхов|полис|анкет|форм[уы]|личн.{0,15}документ|contract|invoice|insurance|policy|application form|questionnaire|personal document)/iu.test(s);
}

const topics = [
 ['amount', /(?:итого|к оплате|стоимость|размер платежа|сумма|total|amount due|premium|price|deductible|франшиза)/iu],
 ['date', /(?:срок|дата|действует до|оплатить до|deadline|due date|valid until|expires|expiry|effective date|renewal)/iu],
 ['parties', /(?:сторон[ыа]|заказчик|исполнитель|продавец|покупатель|плательщик|контрагент|buyer|seller|customer|supplier|insured party|provider|contracting parties)/iu],
 ['terms', /(?:обязан|ответствен|услови|неустой|штраф|расторж|возврат|termination|cancellation|penalt|liability|obligation|refund|notice period)/iu],
 ['coverage', /(?:покрыти|исключени|страхов|лимит|coverage|exclusion|insured|claim|policy limit|страховой случай|заявлени)/iu],
 ['fields', /(?:имя|фамили|адрес|подпис|телефон|паспорт|номер|дата рождения|name|address|signature|phone|passport|date of birth|account number)/iu],
];
const unsafe=/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu;
const clean = value => String(value||'').replace(unsafe,'').trim();

// Quote exactly from the readable, normalized line or paragraph, never
// infer a legal obligation/total/date from a number or prescribe an action.
export function personalDocumentReview(documents) {
  const excerpts=[], fields=[], seen=new Set(), fieldSeen=new Set();
  const counts=new Map();
  for (const doc of documents.slice(0,4)) {
    for (const section of doc.sections||[]) {
      const raw=clean(section.text);
      const pieces=raw.split(/\n+|(?<=[.!?;])\s+(?=\p{L})/u).filter(Boolean);
      for (const piece of pieces) {
        for (const [topic,pattern] of topics) {
          const match=pattern.exec(piece);
          if (!match||excerpts.length>=30||(counts.get(topic)||0)>=6) continue;
          const start=Math.max(0,match.index-75),end=Math.min(piece.length,start+280);
          const quote=piece.slice(start,end).trim();
          const key=JSON.stringify([doc.name,section.ref,quote,topic]);
          if (!quote||seen.has(key)) continue;
          seen.add(key);counts.set(topic,(counts.get(topic)||0)+1);
          excerpts.push({topic,name:doc.name,ref:section.ref,quote,clipped:start>0||end<piece.length});
        }
        const m=piece.match(/^([^:\n]{2,90}):\s*(?:[_\.\- ]{2,}|\[\s*\])?\s*$/u)||
          piece.match(/^([^:\n]{2,90}?)\s+_{3,}\s*$/u);
        if(m&&fields.length<20){
          const label=clean(m[1]);const key=JSON.stringify([doc.name,label]);
          if(label&&!fieldSeen.has(key)){fieldSeen.add(key);fields.push({name:doc.name,ref:section.ref,label,value:''});}
        }
      }
    }
  }
  return {excerpts,fields,missingTopics:topics.map(([k])=>k).filter(k=>!counts.get(k)),ambiguousTopics:['amount','date'].filter(k=>counts.get(k)>1)};
}
export function documentDraftText(fields,note='',excerpts=[]) {
  return ['WORKING DRAFT / ЧЕРНОВИК — not submitted / не отправлено',
    ...fields.map(f=>`${clean(f.label)} [${clean(f.name)} · ${clean(f.ref)}]: ${clean(f.value)||'[to complete / заполнить]'}`),
    '',clean(note),'','Source excerpts / Фрагменты оригинала:',...excerpts.map(e=>`[${clean(e.name)} · ${clean(e.ref)}] ${clean(e.quote)}`)].join('\n');
}
export async function readPersonalDocuments(files,signal) {
  if(!files.length||files.length>4||!files.every(personalDocumentFile)) throw Error('PDF, DOCX, TXT / MD (1–4).');
  const result=[];
  for(const file of files){
    signal.throwIfAborted();
    if(file.type==='application/pdf'){
      if(file.size>8*1024*1024)throw Error('PDF: максимум / max 8 MB.');
      const {readComparePages}=await import('./file-compare.mjs');
      const [doc]=await readComparePages([file],{signal,allowNoText:true});
      result.push({name:file.name,sections:doc.pages.map(p=>({ref:'p. '+p.page,text:p.text})),missing:doc.missing});
    }else{
      const text=await localDocumentText(file);signal.throwIfAborted();
      result.push({name:file.name,sections:text.split(/\r?\n/).map((line,i)=>({ref:'¶ '+(i+1),text:line})).filter(s=>s.text.trim()),missing:[]});
    }
  }
  return result;
}

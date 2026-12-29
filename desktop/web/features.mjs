import {mountResearchVisuals,reportResearchFigures,textOnlyResearch} from './research-visuals.mjs';
import {mountDietPlanner} from './diet-planner.mjs';
import {personalSchedulePayload,scheduledReview,calendarScheduleSpec,calendarScheduleLabel} from './autoloop.mjs';
import {mountMedicalConsult,formatMedicalRows} from './medical-consult.mjs';
import {sectionLabel,uiText,uiLocale} from './site-locale.mjs';
import {mountVeliaTeam,teamTitle} from './velia-team.mjs';
import {mountPullRequestReview} from "./pr-review.mjs";
import {mountProjectTests, openProjectCloudShell} from './project-tools.mjs';
import {mountMissionList} from './mission-ui.mjs';
import {mountSecretary} from './secretary.mjs';
import {mountProjectChecks} from './project-checks.mjs';
import {mountAttachChat,mountProjectChatLinks,mountSharedRooms} from './collaboration.mjs';
import {mountTutor} from './tutor.mjs';
import {tutorCopy,tutorLocale} from './tutor-copy.mjs';
import {MISSION_LABELS} from './missions.mjs';
import {mountPulse} from './pulse-ui.mjs';
import {pulseAttention} from './pulse.mjs';
import {mountToday} from './intelligence-home.mjs';
import {mountWorkbench} from './workbench.mjs';
import {mountPlaceCard} from './place-card.mjs';
import {NotebookMaterials} from './notebook-materials.mjs';
import {mountVisits} from './visit-ui.mjs';
import {mountNotebook} from './notebook-ui.mjs';
import {mountMemory} from './memory-ui.mjs';
import {memoryDraft} from './memory.mjs';
import {mountMap} from './map.mjs';
import {renderMarkdown, apiError} from './core.mjs';
import {mountWork} from './work.mjs';
import {mountFinanceCenter} from './finance-center.mjs';
import {mountAgentix} from './agentix.mjs';
import {mountDeveloperCenter} from './agentix-developer-center.mjs';
import {mountTronCheckout} from './tron-checkout.mjs';
import {mountFigma} from './figma.mjs';
import {mountLetsFGPlugin} from './travel-plugin.mjs';
import {mountConnections,mountGithubRepositories} from './connections.mjs';
import {mountTokenPurchase} from './token-purchase.mjs';
import {mountBalanceOverview} from './balance-overview.mjs';
import {mountSandboxBilling} from './sandbox-billing.mjs';

export const SECTIONS = Object.freeze([
  ['studio', 'Studio'], ['projects', 'Проекты'], ['it-studio','IT-студия'], ['shared','Совместные'], ['company','Компания'], ['tutor','Учёба'], ['research', 'Исследования'],
  ['medical', 'Медицинский центр'], ['agents', 'Мои агенты'], ['agentix', 'Agentix'],
  ['work', 'Работа и заработок'], ['finance', 'Финансы'], ['deepalpha', 'DeepAlpha'], ['autopilot', 'Задачи'], ['secretary','Секретарь'], ['pulse','Пульс'], ['notes','Заметки'], ['map','Мои места'], ['profile', 'Персонализация'], ['guardian','Безопасность'],
  ['memory','Память'], ['plugins', 'Подключения и плагины'], ['balance', 'Баланс и использование'], ['voice', 'Голос'],
]);
export function mediaPath(value) {
  try {
    const u = new URL(value, location.origin);
    // Only existing signed mobile media routes, never a model supplied host.
    const match = u.pathname.match(/^\/api\/mobile\/(images|videos|music)\/([A-Za-z0-9_-]+)\/content$/);
    const ref = u.pathname.match(/^\/api\/mobile\/studio\/assets\/([A-Za-z0-9_-]+)\/content$/);
    if (!match && !ref) return null;
    if ([...u.searchParams.keys()].some(k => !['user_id', 'expires', 'signature'].includes(k))) return null;
    return '/web-api/v1/features/' + (match ? 'media/' + match[1] + '/' + match[2] : 'studio-assets/' + ref[1]) + '/content' + u.search;
  } catch { return null; }
}
export async function featureRequest(path, {method = 'GET', data, file, digest, key, signal, chatModel, analysisMode} = {}) {
  const headers = method === 'GET' ? {} : {'X-Velia-Request': '1'};
  let body;
  if (file) {
    if (method === 'PUT') {body = file; headers['Content-Type'] = 'application/octet-stream'; headers['X-Velia-Chunk-SHA256'] = digest;}
    else {body = new FormData(); body.append('file', file);}
  } else if (method !== 'GET') {headers['Content-Type'] = 'application/json'; body = JSON.stringify(data || {});}
  if (key) headers['Idempotency-Key'] = key;
  if (file && chatModel) {
    const mode = {'velia-flash':'flash','velia-quantum':'quantum','velia-pro':'pro'}[chatModel];
    if (typeof mode !== 'string') throw new Error('Выбранная модель недоступна.');
    headers['X-Velia-Chat-Mode'] = mode;
    if(analysisMode&&analysisMode!=='auto')headers['X-Velia-Image-Analysis']=analysisMode;
  }
  const controller = new AbortController();
  const abort = () => controller.abort(signal?.reason);
  if (signal?.aborted) abort(); else signal?.addEventListener('abort', abort, {once:true});
  let timedOut = false;
  const timer = setTimeout(() => {timedOut = true; controller.abort();}, file ? 180000 : 60000);
  try {
    const response = await fetch('/web-api/v1/features/' + path, {method, headers, body, credentials:'same-origin', signal:controller.signal});
    let result;
    try { result = await response.json(); } catch {
      if (signal?.aborted) throw new DOMException('Cancelled','AbortError');
      const error = new Error('Сервис не смог ответить. Попробуй ещё раз чуть позже.');
      error.status = response.status; throw error;
    }
    if (!response.ok || result.ok === false) {
      const messages = {401:'Войди в VELIA, чтобы продолжить.',402:'Недостаточно токенов. Проверь баланс.',
        403:'Это действие недоступно для твоего аккаунта.',404:'Материал не найден. Обнови список.',
        409:'Данные уже изменились. Обнови раздел и повтори действие.',413:'Файл слишком большой. Выбери файл меньшего размера.',
        429:'Слишком много запросов. Подожди немного и повтори.',503:'Раздел временно недоступен. Попробуй позже.'};
      if(result.error==='notebook_material_quota')throw Object.assign(new Error('Хранилище материалов заполнено: до 50 МБ и 100 файлов. Удали ненужные материалы.'),{status:413});
      if(result.error?.startsWith('pulse_')){const {pulseErrors}=await import('./pulse.mjs');throw Object.assign(new Error(pulseErrors[result.error]||'Не удалось сохранить изменение в Пульсе.'),{status:response.status});}
      const fileErrors = ['selected_model_files_unavailable','image_has_no_readable_text','document_has_no_readable_text','attachment_ocr_unavailable',
        'attachment_ocr_timeout','attachment_ocr_failed','document_ocr_too_many_pages'];
      const error = new Error([...fileErrors,'plan_upgrade_required','plan_access_unavailable'].includes(result.error) ? apiError(result.error)
        : messages[response.status] || 'Не удалось выполнить действие. Проверь введённые данные и повтори.');
      error.code = result.error; error.status = response.status; throw error;
    }
    return result;
  } catch(error) {
    if (timedOut) throw new Error('Ответ занимает слишком много времени. Обнови раздел: действие могло уже выполниться.');
    if (error.name === 'TypeError') throw new Error('Нет связи с VELIA. Проверь интернет и повтори.');
    throw error;
  } finally {clearTimeout(timer); signal?.removeEventListener('abort', abort);}

}
export function researchReportView(item) {
  const report=item?.report || {};
  const objects=value=>Array.isArray(value)?value.filter(x=>x&&typeof x==='object'&&!Array.isArray(x)):[];
  const citations=objects(report.evidence?.citations).slice(0,24);
  const excluded=objects(report.evidence?.excluded_sources).slice(0,20);
  const assessmentRows=objects(report.evidence?.assessments).slice(0,24);
  const statuses=new Set(['retracted','no_indexed_retraction','unknown']);
  const sourceView=source=>{
    let url=null;
    try{const parsed=new URL(source.url);if(['https:','http:'].includes(parsed.protocol)&&!parsed.username&&!parsed.password)url=parsed.href;}catch{}
    return {id:source.source_id,title:source.title || source.doi || 'Source',year:source.published_year || '',url,
      retraction:statuses.has(source.retraction_status)?source.retraction_status:'unknown',possibleDuplicate:source.possible_duplicate===true};
  };
  const sources=citations.map(sourceView);
  const excludedSources=excluded.map(sourceView).filter(x=>x.retraction==='retracted'&&!sources.some(s=>s.id===x.id));
  const refs=new Map(sources.filter(s=>typeof s.id==='string'&&s.id).map(s=>[s.id,s]));
  const assessmentMap=new Map(assessmentRows.filter(a=>refs.has(a.source_id)).map(a=>[a.source_id,a]));
  const seenQuotes=new Map();
  const checkable=[];
  for(const claim of objects(report.evidence?.claim_evidence).slice(0,12)){
    if(typeof claim.statement!=='string'||!claim.statement.trim()||!Array.isArray(claim.source_ids)||!claim.source_ids.length||
      claim.source_ids.some(id=>!refs.has(id)||refs.get(id).retraction==='retracted'))continue;
    const claimRefs=[...new Set(claim.source_ids)].slice(0,12).map(id=>{
      const span=objects(claim.spans).find(x=>x.source_id===id&&typeof x.quote==='string');
      let quote=span?.quote.trim()||'';
      if(quote.length>240||quote.split(/\s+/u).length>20||seenQuotes.has(id)&&seenQuotes.get(id)!==quote)quote='';
      if(quote)seenQuotes.set(id,quote);
      return {source:refs.get(id),stance:assessmentMap.get(id)?.stance,quote};
    });
    checkable.push({statement:claim.statement,verdict:claim.verdict,rationale:typeof claim.rationale==='string'?claim.rationale:'',
      refs:claimRefs});
  }
  return {goal:report.mission?.goal || '',summary:report.conclusion?.summary || '',
    limitations:report.limitations || [],questions:report.open_questions || [],
    boundary:report.conclusion?.boundary || '',
    findings:Array.isArray(report.conclusion?.claim_findings)?report.conclusion.claim_findings:[],
    assessments:assessmentRows.filter(a=>refs.has(a.source_id)).map(a=>({...a,source:refs.get(a.source_id).title})),
    sources,excludedSources,checkable,staleRetraction:report.conclusion?.stale_retraction===true};
}
const MEDICAL_VAULT_KEY='velia-medical-encrypted-v1';
const vaultEncode=bytes=>{let value='';for(const byte of new Uint8Array(bytes))value+=String.fromCharCode(byte);return btoa(value);};
const vaultDecode=value=>Uint8Array.from(atob(value),char=>char.charCodeAt(0));
async function medicalVaultKey(password,salt){
 if(typeof password!=='string'||password.length<12||password.length>1024)throw new Error('Пароль: от 12 до 1024 символов. Используй уникальную длинную фразу.');
 const material=await crypto.subtle.importKey('raw',new TextEncoder().encode(password),'PBKDF2',false,['deriveKey']);
 return crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},material,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
export function normalizeMedicalNotes(notes){
 if(!notes || typeof notes!=='object' || Array.isArray(notes))throw new Error('Некорректная карточка к приёму.');const result={};for(const key of ['goal','medications','questions']){const value=notes[key] ?? '';if(typeof value!=='string'||value.length>4000)throw new Error('Некорректное поле карточки к приёму.');result[key]=value;}return result;
}
export async function encryptMedicalDiary(data,password){
 const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12)),key=await medicalVaultKey(password,salt),plain=new TextEncoder().encode(JSON.stringify(data));if(plain.length>512000)throw new Error('Дневник слишком большой.');
 const encrypted=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:new TextEncoder().encode('VELIA-MEDICAL-V1')},key,plain);
 return JSON.stringify({version:1,salt:vaultEncode(salt),iv:vaultEncode(iv),ciphertext:vaultEncode(encrypted)});
}
export async function decryptMedicalDiary(encoded,password){
 if(typeof encoded!=='string'||encoded.length>750000)throw new Error('Некорректное хранилище.');const value=JSON.parse(encoded);if(value.version!==1)throw new Error('Неизвестный формат хранилища.');const salt=vaultDecode(value.salt),iv=vaultDecode(value.iv);if(salt.length!==16||iv.length!==12)throw new Error('Некорректное хранилище.');
 const key=await medicalVaultKey(password,salt);let plain;try{plain=await crypto.subtle.decrypt({name:'AES-GCM',iv,additionalData:new TextEncoder().encode('VELIA-MEDICAL-V1')},key,vaultDecode(value.ciphertext));}catch{throw new Error('Неверный пароль или повреждённая сохранённая копия.');}
 const data=JSON.parse(new TextDecoder().decode(plain));if(data.version!==1||!Array.isArray(data.entries)||data.entries.length>200)throw new Error('Некорректный дневник.');return {...data,entries:data.entries.map(symptomEntry),...(data.notes===undefined?{}:{notes:normalizeMedicalNotes(data.notes)})};
}
export function symptomEntry(data){
  const text=(value,limit)=>String(value || '').trim().slice(0,limit);
  const date=text(data.date,10),parsed=new Date(date+'T00:00:00Z');
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0,10)!==date)throw new Error('Укажи корректную дату.');
  const symptom=text(data.symptom,500);if(!symptom)throw new Error('Опиши симптом.');
  const raw=String(data.intensity ?? '').trim(),intensity=raw===''?null:Number(raw);if(intensity!==null&&(!Number.isInteger(intensity)||intensity<0||intensity>10))throw new Error('Выраженность: целое число от 0 до 10 либо пустое поле.');
  return {date,symptom,intensity,duration:text(data.duration,200),context:text(data.context,1000)};
}
export function medicalVisitCard(entries,notes={},labRows=[]){
  const lines=['VELIA · Карточка к приёму','Записано пользователем; без диагноза и медицинской интерпретации.'];
  for(const [label,key] of [['Цель визита','goal'],['Принимаемые препараты — со слов пользователя','medications'],['Вопросы врачу','questions']]){const value=String(notes[key] || '').trim().slice(0,4000);if(value)lines.push('',label+':',value);}
  lines.push('','Дневник симптомов:');
  for(const entry of [...entries].sort((a,b)=>a.date.localeCompare(b.date))){lines.push(`${entry.date} · ${entry.symptom}`,`Выраженность: ${entry.intensity===null?'не указана':entry.intensity+'/10'}; длительность: ${entry.duration || 'не указана'}`);if(entry.context)lines.push('Обстоятельства: '+entry.context);}
  if(!entries.length)lines.push('Записей нет.');if(labRows.length)lines.push('','Выбранные строки бланка (сверены пользователем):',formatMedicalRows(labRows));return lines.join('\n');
}
function downloadMedicalText(parent,text,filename,type='text/plain;charset=utf-8'){const url=URL.createObjectURL(new Blob([text],{type}));const link=node('a');link.href=url;link.download=filename;parent.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
export function compareMedicalValues(data){
  const parse=value=>{const text=String(value ?? '').trim().replace(',','.');if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(text))throw new Error('Введи числовые значения без знаков < или >.');const number=Number(text);if(!Number.isFinite(number))throw new Error('Значение слишком большое.');return number;};
  const unit1=String(data.unit1 || '').trim(),unit2=String(data.unit2 || '').trim();
  if(!unit1 || unit1!==unit2)throw new Error('Единицы должны совпадать. Автоматическое преобразование единиц не выполняется.');
  const date=value=>{const text=String(value || '');if(!/^\d{4}-\d{2}-\d{2}$/.test(text))throw new Error('Укажи даты обоих анализов.');const parsed=new Date(text+'T00:00:00Z');if(!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0,10)!==text)throw new Error('Некорректная дата анализа.');return text;};
  const firstDate=date(data.date1),secondDate=date(data.date2);if(secondDate<=firstDate)throw new Error('Вторая дата должна быть позже первой.');
  const first=parse(data.value1),second=parse(data.value2),change=second-first;const percent=first===0?null:change/Math.abs(first)*100;
  if(!Number.isFinite(change) || (percent!==null&&!Number.isFinite(percent)))throw new Error('Изменение слишком большое для расчёта.');
  return {indicator:String(data.indicator || '').trim(),first_date:firstDate,second_date:secondDate,first,second,unit:unit1,change,percent};
}
export function mountMedicalNavigation(parent, initial){
 const ru=(document.documentElement.lang || navigator.language || '').startsWith('ru'),labels=ru?['Заключения','Дневник и приём','Динамика анализов','Диета','КТ']:['Documents','Diary & visit','Lab trends','Diet','CT'];
 const keys=['documents','journal','lab','diet','ct'],bar=node('div',undefined,'medical-tabs'),panels={},buttons=[];bar.setAttribute('role','tablist');bar.setAttribute('aria-label',ru?'Инструменты медицинского центра':'Medical center tools');parent.append(bar);
 const select=index=>{keys.forEach((key,i)=>{panels[key].hidden=i!==index;buttons[i].setAttribute('aria-selected',String(i===index));buttons[i].tabIndex=i===index?0:-1;});};
 keys.forEach((key,index)=>{const panel=node('section',undefined,'medical-panel'),tab=button(labels[index],()=>select(index));panel.id='medical-panel-'+key;tab.id='medical-tab-'+key;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',tab.id);tab.setAttribute('role','tab');tab.setAttribute('aria-controls',panel.id);tab.onkeydown=event=>{const target=event.key==='ArrowRight'?(index+1)%keys.length:event.key==='ArrowLeft'?(index+keys.length-1)%keys.length:event.key==='Home'?0:event.key==='End'?keys.length-1:null;if(target!==null){event.preventDefault();select(target);buttons[target].focus();}};panels[key]=panel;buttons.push(tab);bar.append(tab);parent.append(panel);});select(Math.max(0,keys.indexOf(initial)));return panels;
}
export function chatSpecialty(text, files = []) {
  const value = String(text || '').toLowerCase().trim();
  const attachment = files.map(file=>String(file.name || '').toLowerCase()).join(' ');
  if (!files.length && /^(?:открой|покажи|веди|начни|добавь запись в|хочу вести)\s+(?:мой\s+)?дневник\s+симптом|^(?:open|start|show) (?:my |the )?symptom diary/.test(value)) return 'journal';
  if (!files.length && /^(?:сравни|покажи|посчитай|рассчитай)\s+(?:динамику\s+|два\s+|изменение\s+)?(?:лабораторн[а-я]+\s+показател|показатели\s+анализ)|^(?:compare|calculate) (?:my |the )?(?:lab values|lab results|lab trends)/.test(value)) return 'lab';
  if (!files.length && /^(?:загруз[а-я]+|проанализируй|разбери|проверь|открой)\s+(?:мой\s+|мое\s+|мои\s+)?(?:кт(?:\s|$)|dicom|nifti)|^(?:upload|analy[sz]e|open) (?:my |the |a )?(?:ct scan|dicom|nifti)/.test(value)) return 'medical_scan';
  if (/(?:медицинск[а-я]*\s+(?:заключен|документ|отч[её]т)|заключени[ея]\s+(?:врача|кт|мрт|узи)|выписк[ауи]\s+из\s+(?:больницы|клиники)|мои\s+анализы|результат[а-я]*\s+(?:моих\s+)?(?:анализов\s+крови|анализов|обследования)|medical (?:report|document|records?)|(?:my|attached) (?:lab results|blood test|medical report))/.test(value)
      || (files.length && /(?:медицинск|выписка|анализы крови|medical|blood[_ -]?test|lab[_ -]?result)/.test(attachment))) return 'medical_document';
  if (/^(?:пожалуйста[, ]+)?(?:(?:проведи|сделай|начни|запусти|подготовь)\s+(?:подробное\s+|углубл[её]нное\s+|глубокое\s+|новое\s+)?исследовани|исследуй\s|(?:найди и )?сравни\s+.{0,40}(?:стать[ие]|исследовани|публикаци)|(?:start|run|conduct|do) (?:a |an )?(?:deep |detailed )?research\b|research\s|compare\s+.{0,50}(?:papers|studies|publications)\b)/.test(value)) return files.length?'research_document':'research';
  return null;
}
export function medicalDocumentPrompt(mode){
 const tasks={summary:'Объясни содержание медицинского заключения простым языком. Отдели написанное врачом от своих пояснений.',compare:'Сравни прикреплённые медицинские заключения по датам. Не сравнивай показатели с разными единицами или условиями как одинаковые. Если даты, единицы или референсные диапазоны отсутствуют, укажи это.',visit:'Подготовь краткое резюме прикреплённых заключений и вопросы для обсуждения с врачом.'};
 if(!tasks[mode])throw new Error('Unknown medical document task');
 return tasks[mode]+' Используй только данные файлов, не придумывай показатели. Приводи название файла и страницу, только если она известна. Отметь неразборчивые места и недостаток данных. Не ставь окончательный диагноз и не назначай лечение. Ответь на языке пользователя.';
}
export function medicalUploadFormat(file){
  if(!file || !Number.isFinite(file.size) || file.size<=0)throw new Error('Выбери непустой файл исследования.');
  if(/\.zip$/i.test(file.name))return 'dicom_zip';
  if(/\.nii\.gz$/i.test(file.name))return 'nifti_gz';
  if(/\.nii$/i.test(file.name))return 'nifti';
  throw new Error('Поддерживаются DICOM ZIP, .nii и .nii.gz. Фото и PDF здесь не анализируются.');
}
export function medicalFindings(result){
  if(result?.score_semantics!=='model_score_not_calibrated_probability')return [];
  return (Array.isArray(result.findings)?result.findings:[]).filter(x=>typeof x.score==='number'&&Number.isFinite(x.score)&&x.score>=0&&x.score<=1).map(x=>({organ:String(x.organ || ''),finding:String(x.finding || ''),score:x.score.toFixed(3)}));
}
export function filterMedicalFindings(findings,query){const term=String(query || '').trim().toLocaleLowerCase();return findings.filter(item=>!term || (item.organ+' '+item.finding).toLocaleLowerCase().includes(term));}
function renderMedicalResult(item){
  const box=node('section',undefined,'medical-result');
  box.append(node('h3','Результат анализа'),node('p','Оценка модели не является вероятностью заболевания или подтверждённым диагнозом. Результат требует проверки врачом.','feature-notice'));
  const findings=medicalFindings(item.result);
  if(!findings.length){box.append(node('p',item.status==='completed'?'Нет находок для отображения. Это не подтверждает отсутствие заболевания.':'Результат пока не готов. Обнови статус после завершения обработки.'));return box;}
  const search=node('input');search.type='search';search.placeholder='Найти орган или находку';search.setAttribute('aria-label','Поиск по результатам');box.append(search);
  const table=node('table'),thead=node('thead'),head=node('tr'),tbody=node('tbody');for(const label of ['Орган','Находка','Оценка модели']){const cell=node('th',label);cell.scope='col';head.append(cell);}thead.append(head);table.append(thead,tbody);const count=node('p');count.setAttribute('role','status');
  const refresh=()=>{const filtered=filterMedicalFindings(findings,search.value);tbody.replaceChildren();for(const finding of filtered){const row=node('tr');for(const value of [finding.organ,finding.finding,finding.score])row.append(node('td',value));tbody.append(row);}count.textContent='Показано: '+filtered.length+' из '+findings.length;};search.oninput=refresh;refresh();box.append(count,table);
  box.append(button('Скачать результат · JSON',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(item.result,null,2)],{type:'application/json;charset=utf-8'}));const link=node('a');link.href=url;link.download='VELIA-medical-result.json';box.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}));return box;
}
export function researchReportJSON(item){return JSON.stringify(item?.report || {},null,2);}
export function renderResearchReport(item) {
  const view=researchReportView(item),box=node('article',undefined,'feature-card research-report');
  const ru=(document.documentElement.lang || navigator.language || '').startsWith('ru');
  box.append(node('h3',view.goal || (ru?'Отчёт исследования':'Research report')));
  const caution=ru?'Исходный вывод скрыт: один из использованных источников отозван. Нужен новый анализ.':'The original conclusion is hidden: a cited source has been retracted. A new analysis is needed.';
  box.append(node('h4',ru?'Вывод':'Conclusion'),display(view.staleRetraction?caution:view.summary));
  const sourceRow=(source,stance,quote)=>{
    const row=node('li',undefined,'research-source-row');
    row.append(node('strong',source.title+(source.year?' · '+source.year:'')));
    const states={retracted:ru?'Отозвана. Не использовать как доказательство.':'Retracted. Do not use as evidence.',
      no_indexed_retraction:ru?'В индексе отметка об отзыве не найдена':'No retraction found in the index',
      unknown:ru?'Статус отзыва не подтверждён':'Retraction status unverified'};
    const stances={supports:ru?'Поддерживает':'Supports',challenges:ru?'Оспаривает':'Challenges',
      mixed:ru?'Смешанные данные':'Mixed',context:ru?'Контекст':'Context',uncertain:ru?'Неясно':'Uncertain'};
    const status=[states[source.retraction],source.possibleDuplicate?(ru?'Возможный дубль':'Possible duplicate'):'',
      source.retraction!=='retracted'&&Object.hasOwn(stances,stance)?stances[stance]:''].filter(Boolean).join(' · ');
    row.append(node('p',status,'field-hint'));
    if(quote){
      const snippet=node('blockquote',quote);
      row.append(node('p',ru?'Фрагмент доступной аннотации (не полный текст)':'Excerpt from the available abstract (not full text)','field-hint'),snippet);
    }else if(stance!==undefined)row.append(node('p',ru?'Проверенного фрагмента нет.':'No verified excerpt available.','field-hint'));
    if(source.url){const link=node('a',ru?'Открыть источник':'Open source');link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';row.append(link);}
    return row;
  };
  const why=node('details',undefined,'research-details research-evidence');
  why.append(node('summary',ru?'На чём основано':'What the findings are based on'));
  if(!view.checkable.length)why.append(node('p',ru?'В этом отчёте нет проверяемых привязок к отдельным выводам. Общий список источников не подтверждает каждый вывод.':'This report has no verifiable links for individual findings. A source list alone does not verify each finding.'));
  else{
    why.append(node('p',ru?'Здесь выводы по литературе. Привязка к источнику не доказывает, что интерпретация верна.':'These are literature findings. A source link does not prove the interpretation is correct.','field-hint'));
    const verdicts={supported:ru?'Есть поддержка':'Supported',contradicted:ru?'Противоречит данным':'Contradicted',
      conflicting:ru?'Данные расходятся':'Conflicting',insufficient:ru?'Недостаточно данных':'Insufficient'};
    for(const claim of view.checkable){
      const block=node('details',undefined,'research-claim');
      block.append(node('summary',claim.statement));
      if(Object.hasOwn(verdicts,claim.verdict))block.append(node('p',verdicts[claim.verdict],'research-verdict'));
      if(claim.rationale)block.append(node('p',claim.rationale));
      const list=node('ul',undefined,'research-source-list');
      for(const {source,stance,quote} of claim.refs)list.append(sourceRow(source,stance??'uncertain',quote));
      block.append(list);why.append(block);
    }
  }
  box.append(why);
  if(!textOnlyResearch(view.goal))mountResearchVisuals(box,reportResearchFigures(view),{language:uiLocale()});
  const details=node('details',undefined,'research-details');
  details.append(node('summary',ru?'Ограничения и подробности':'Limitations and details'));
  for(const [title,value] of [[ru?'Ограничения':'Limitations',view.limitations],[ru?'Открытые вопросы':'Open questions',view.questions],[ru?'Границы выводов':'Evidence boundary',view.boundary]]){details.append(node('h4',title),display(value));}
  if(view.findings.length)details.append(node('h4',ru?'Выводы реестра утверждений':'Claim ledger findings'),display(view.findings));
  if(view.assessments.length){details.append(node('h4',ru?'Оценка источников':'Source assessment'));for(const assessment of view.assessments){const entry=node('div');entry.append(node('strong',assessment.source),node('p',assessment.notes));details.append(entry);}}
  details.append(node('h4',ru?'Источники':'Sources'));
  if(!view.sources.length)details.append(node('p',ru?'Источники не приложены. Выводы требуют проверки.':'No sources attached. Conclusions need verification.'));
  else{const list=node('ul',undefined,'research-source-list');for(const source of view.sources)list.append(sourceRow(source));details.append(list);}
  if(view.excludedSources.length){
    details.append(node('h4',ru?'Исключённые источники':'Excluded sources'));
    const list=node('ul',undefined,'research-source-list');
    for(const source of view.excludedSources)list.append(sourceRow(source));
    details.append(list);
  }
  box.append(details);
  const readable=button(ru?'Скачать отчёт':'Download report',()=>{
    const list=value=>Array.isArray(value)?value:value?[value]:[];
    const text=value=>typeof value==='object'&&value!==null ? Object.entries(value).filter(([k])=>!hiddenKeys.has(k)).map(([k,v])=>(labels[k]||k.replaceAll('_',' '))+': '+(typeof v==='object'?JSON.stringify(v):String(v))).join('; ') : String(value);
    const lines=['# '+(view.goal || 'VELIA Research'), '', '## '+(ru?'Вывод':'Conclusion'), (view.staleRetraction?caution:view.summary),
      '', '## '+(ru?'Ограничения':'Limitations'), ...list(view.limitations).map(v=>'- '+text(v)),
      '', '## '+(ru?'Открытые вопросы':'Open questions'), ...list(view.questions).map(v=>'- '+text(v)),
      '', view.boundary, '', '## '+(ru?'Подробные выводы':'Detailed findings'), ...view.findings.map(v=>'- '+text(v)),
      '', '## '+(ru?'Оценка источников':'Source assessments'), ...view.assessments.map(v=>'- '+v.source+': '+(v.notes||'')),
      '', '## '+(ru?'На чём основано':'What the findings are based on'),
      ...view.checkable.flatMap(c=>['- '+c.statement,...c.refs.map(r=>'  - '+r.source.title+(r.source.url?' — '+r.source.url:'')+(r.quote?' · '+(ru?'Аннотация: ':'Abstract: ')+r.quote:''))]),
      '', '## '+(ru?'Источники':'Sources'),
      ...[...view.sources,...view.excludedSources].map(v=>'- '+v.title+(v.year?' ('+v.year+')':'')+(v.retraction==='retracted'?(ru?' [отозвана]':' [retracted]'):'')+(v.url?' — '+v.url:''))];
    const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/markdown;charset=utf-8'}));
    const link=node('a');link.href=url;link.download='VELIA-research-report.md';box.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });box.append(readable);
  const download=button(ru?'Скачать отчёт · JSON':'Download report · JSON',()=>{const url=URL.createObjectURL(new Blob([researchReportJSON(item)],{type:'application/json;charset=utf-8'}));const link=node('a');link.href=url;link.download='VELIA-research-report.json';box.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);});box.append(download);
  return box;
}
export function researchArticlePanel(isCurrent=()=>true) {
  const ru=(document.documentElement.lang||navigator.language||'').startsWith('ru');
  const panel=node('details',undefined,'research-details feature-card');
  const picker=node('input');picker.type='file';picker.accept='.html,.htm,text/html';picker.setAttribute('aria-label',ru?'Локальная HTML-страница':'Local HTML page');
  const status=node('p',undefined,'field-hint');status.setAttribute('role','status');
  const output=node('textarea');output.rows=8;output.readOnly=true;output.hidden=true;
  output.setAttribute('aria-label',ru?'Извлечённый текст':'Extracted text');
  const clear=button(ru?'Очистить':'Clear',()=>{revision++;picker.value='';output.value='';output.hidden=true;clear.hidden=true;status.textContent='';});clear.hidden=true;
  let revision=0;
  picker.onchange=async()=>{
    const file=picker.files?.[0], current=++revision;
    output.hidden=true;output.value='';clear.hidden=!file;status.textContent='';
    if(!file)return;
    try{
      if(!/\.html?$/iu.test(file.name)||!file.size||file.size>512*1024)throw Error('invalid-file');
      const {extractResearchArticle}=await import('./research-article.mjs');
      const article=extractResearchArticle(await file.text(),document);
      if(current!==revision||!isCurrent()||!panel.isConnected)return;
      if(!article){status.textContent=ru?'Основной текст не найден.':'No article text found.';return;}
      output.value=article.text;output.hidden=false;
      status.textContent=article.truncated?(ru?'Показаны первые 16 000 символов.':'Showing the first 16,000 characters.'):'';
    }catch{
      if(current===revision&&isCurrent()&&panel.isConnected)status.textContent=ru?'Не удалось извлечь текст. Выбери HTML-файл до 512 КБ без сложного оформления.':'Could not extract text. Choose a simpler HTML file up to 512 KB.';
    }
  };
  panel.append(node('summary',ru?'Извлечь текст статьи':'Extract article text'),
    node('p',ru?'Открой сохранённую HTML-страницу. Текст остаётся в этой вкладке, файл никуда не отправляется.':'Open a saved HTML page. The text stays in this tab; the file is not uploaded.','field-hint'),picker,status,output,clear);
  return panel;
}
const node = (tag, text, cls) => {const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n;};
const button = (text, action) => {const b = node('button', text); b.type = 'button'; b.onclick = action; return b;};
const labels = {claim:'Утверждение',confidence:'Уверенность',limitations:'Ограничения',open_questions:'Открытые вопросы',source_ids:'Источники',sources:'Источники',recommendations:'Рекомендации',reason:'Причина',message:'Сообщение',results:'Результаты',amount:'Сумма',balance:'Баланс',next_run_at:'Следующий запуск',last_run_at:'Последний запуск',timezone:'Часовой пояс',items:'Результаты',notes:'Описание',completed:'Выполнено',start:'Начало',end:'Окончание',goal:'Цель', title:'Название', name:'Имя', description:'Описание', instructions:'Инструкции', audience:'Аудитория', style:'Стиль', constraints:'Ограничения', status:'Статус', domain:'Направление', content:'Содержание', summary:'Результат', conclusion:'Вывод', text:'Текст', created_at:'Создано', updated_at:'Обновлено', preferred_name:'Как обращаться', about_me:'О себе', credits:'Токены', user_messages:'Сообщения сегодня', user_cost_usd:'Расход сегодня, $', enabled:'Включено', available:'Доступно', revision:'Версия', query:'Поисковый запрос', kind:'Тип', prompt:'Описание', duration_seconds:'Длительность, сек.', error_code:'Ошибка', rationale:'Обоснование',spec_mode_enabled:'Работать по плану',workflow_version:'Версия процесса'};
const statuses={draft:'Черновик',planned:'Запланировано',paused:'Приостановлено',active:'Активно',completed:'Завершено',failed:'Ошибка',pending:'Ожидает',running:'Выполняется',queued:'В очереди',ready:'Готово',awaiting_approval:'Ожидает подтверждения',cancelled:'Отменено',planning:'Планирую',executing:'Выполняется',claimed:'Готовится к выполнению',blocked:'Нужно уточнение',ready_for_review:'Готово к проверке'};
const descriptions = {'it-studio':'Репозитории, задачи, тесты и ревью кода в одном месте.',company:'Общие задачи, бронирования, сделки и команда. Личные чаты отдельно.','velia-team':'Один чат. Выбери помощника под свою задачу.',deepalpha:'Разбор событий по новостям и ИИ-прогнозы по Polymarket.',shared:'Обсуждай чаты и проекты с приглашёнными участниками.',secretary:'Разбирай входящие, проверяй обещания и следи за ответами по проектам.',memory:'Факты, решения и связи между проектами и людьми. Ты управляешь тем, что Велия помнит.',pulse:'Напоминания, следующие шаги и план дня.',notes:'Идеи, списки, избранное и сохранённые места.',map:'Места, адреса и маршруты для работы и поездок.',work:'Команда агентов, задания и управление рабочим бюджетом.',finance:'Личный бюджет, портфель, расчёты бизнеса и финансовые помощники.',studio:'Создавай изображения по описанию.',projects:'Собирай идеи, материалы и разработку вокруг своих проектов.',research:'История исследований из твоих диалогов.',medical:'История медицинских диалогов и сохранённых исследований.',agents:'Настраивай помощников под свои задачи.',agentix:'ИИ-помощники, команды и собственные приложения в одном месте.',autopilot:'Следи за выполнением поручений, открывай результаты и настраивай расписания.',profile:'Помоги Велии лучше понимать тебя.',guardian:'Подтверждённые входы, устройства и предупреждения о безопасности аккаунта. Переписки не анализируются.',plugins:'Выбирай инструменты, которые нужны в работе.',balance:'Следи за доступными токенами и использованием.',voice:'Настрой язык и голос для разговора с Велией.'};
const hiddenKeys = new Set(['id','user_id','project_id','session_id','generation_id','client_request_id','signature','provider','model','input_sha256','worker_status','workflow_version']);
function display(value, depth = 0) {
  const box = node('div', undefined, 'feature-detail');
  if (depth > 5 || value == null) return box;
  if (typeof value !== 'object') {box.textContent = typeof value === 'boolean' ? value ? 'Да' : 'Нет' : String(value); return box;}
  for (const [k, v] of Object.entries(value)) {
    if (hiddenKeys.has(k) || (k.endsWith('_url') && k!=='source_url') || k.endsWith('_hash') || v == null || v === '') continue;
    const row = node('div', undefined, 'feature-field');
    if (!Array.isArray(value)) row.append(node('strong', labels[k] || k.replaceAll('_',' ')));
    if(['url','source_url'].includes(k) && typeof v === 'string'){try{const u=new URL(v);if(['https:','http:'].includes(u.protocol)&&!u.username&&!u.password){const a=node('a',v);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';row.append(a);box.append(row);continue;}}catch{}}
    if (typeof v === 'string' && v.length > 100) {const t = node('div'); t.innerHTML = renderMarkdown(v); row.append(t);}
    else row.append(display(k === 'status' ? statuses[v] || v : v, depth + 1));
    box.append(row);
  }
  return box;
}

// Examples explain the existing workflow; they never execute or change a form.
const SECTION_EXAMPLES = Object.freeze({
  today: 'Загляни сюда утром: сначала проверь просроченное, потом выбери главное дело на сегодня.',
  pulse: 'В чате: «Напомни завтра в 10:00 позвонить мастеру». Сохранённое напоминание появится здесь.',
  notes: 'Создай список «В поездку»: паспорт, зарядка, билеты. Отмечай собранное по ходу.',
  workbench: 'Например: загрузи сводку продаж и попроси подготовить короткий отчёт для встречи.',
  research: 'В чате: «Сравни два способа утепления дома и укажи источники». Сохранённые исследования появятся здесь.',
  medical: 'В чате: «Помоги составить вопросы к врачу по результатам анализа». Велия не заменяет врача.',
  finance: 'Начни с одного месяца: внеси доходы и расходы, чтобы увидеть, куда ушли деньги.',
  company: 'Создай задачу «Подготовить смету», выбери участника и срок. Команда увидит её в задачах.',
  projects: 'Создай проект «Переезд», чтобы собирать связанные задачи, диалоги и материалы в одном месте.',
  shared: 'Для общего обсуждения проекта создай комнату и пригласи участника.',
  agents: 'Создай помощника для повторяющегося задания, например для еженедельного отчёта.',
  agentix: 'Опиши результат: «Нужен калькулятор сметы с количеством, ценой и итогом».',
  autopilot: 'После запуска поручения загляни сюда, чтобы увидеть статус и открыть результат.',
  secretary: 'Добавь заметки со встречи в проект. Проверь предложенные дела и сроки перед сохранением.',
  map: 'Сохрани адрес, который понадобится снова, например место следующей встречи.',
  memory: 'Сохрани то, что Велии стоит учитывать в будущем, например предпочтительный формат отчётов.',
  voice: 'Чтобы начать разговор, нажми микрофон в чате. Здесь можно настроить голос.',
});
export function setupFeatures({planAccess=()=>null,editSiteLanguage=()=>{},notebook,pulse,webPush,openPulseResource=()=>{},openMemorySource=()=>{},openSavedMiniApp=()=>{},previewFile=async()=>{},discussNote=()=>{},signedIn, openAuth, openIncomePlanner, toast, isBusy, voiceSettings, localAsr=()=>false, openConversation, prepareMedicalChat, openNutritionCenter, openTopic, prepareAgentixChat=()=>{}, prepareFigmaChat=()=>{}, prepareConnectionChat=()=>{}, missionClient=null,workModels=()=>[],collab,openLinkedChat,collectLocalHistory,closeInvite,secretaryAccount=()=>null,secretaryModel,tutorReminder,tutorLanguage,prepareMissionChat=()=>{}, remindMission,productEvent,taskState=()=>null, prepareTask=()=>{}, prepareTeamCommand=()=>{}, externalModelSettings=()=>{}, onUnauthorized = () => {}}) {
  const root = document.getElementById('feature-view'), nav = document.getElementById('feature-nav');
  let epoch = 0, section = null, controller = null, inlineBody = null, cleanup=()=>{};
  const close = () => {epoch++; cleanup();cleanup=()=>{};controller?.abort(); inlineBody?.remove(); inlineBody=null; root.replaceChildren(); root.hidden = true; section = null; nav.querySelectorAll('button').forEach(b=>b.removeAttribute('aria-current')); document.getElementById('conversation-scroll').hidden = false; document.querySelector('.composer-area').hidden = false;};
  const call = async (p, o = {}) => {
    try {return await featureRequest(p, {...o, signal: o.signal ?? controller?.signal});}
    catch(error) {if(error.status === 401) onUnauthorized(); throw error;}
  };
  const run = async (b, fn) => {const ticket = epoch; b.disabled = true; try {await fn();} catch (e) {if (e.name !== 'AbortError' && ticket === epoch) toast(e.message);} finally {if (ticket === epoch) b.disabled = false;}};
  async function rememberEntry(entry){
    const active=controller,account=notebook.account;
    try{
      const content=entry.kind==='list'?entry.items.map(i=>(i.done?'[x] ':'[ ] ')+i.text).join('\n'):entry.content;
      const sourceText=(entry.title+'\n'+content).trim().slice(0,4000),entries=await notebook.load();
      if(active.signal.aborted||notebook.account!==account)return;
      await open('memory',{entry:memoryDraft(sourceText,{kind:'note',id:entry.id,title:entry.title,quote:sourceText,role:'manual',at:entry.updated||Date.now()},entries)});
    }catch(error){if(!active.signal.aborted&&notebook.account===account)toast(error.message);}
  }
  function form(fields, label, submit, initial = {}) {
    const f = node('form', undefined, 'feature-form'), controls = {};
    for (const spec of fields) {
      const [key, title, type = 'text', options] = spec, l = node('label', undefined, type === 'checkbox' ? 'feature-check' : 'feature-input');
      const caption = node('span',title); l.append(caption);
      const input = node(type === 'textarea' ? 'textarea' : ['select','multi'].includes(type) ? 'select' : 'input');
      if(type === 'multi') input.multiple = true;
      if (!['textarea','select','multi'].includes(type)) input.type = type;
      if (options) for (const [value, text] of options) {const o = node('option', text); o.value = value; input.append(o);}
      if (type === 'checkbox' && key === 'spec_mode_enabled') {input.setAttribute('role','switch'); l.append(node('small','Цель → план → этапы → проверка результата. Для сложных задач; простые вопросы остаются быстрыми.','field-hint'));}
      if (type === 'checkbox') input.checked = !!initial[key]; else if(initial[key] !== undefined || !['select','multi'].includes(type)) input.value = initial[key] ?? '';
      if(type==='multi' && Array.isArray(initial[key])) for(const option of input.options) option.selected=initial[key].includes(option.value);
      input.name = key; input.maxLength = type === 'textarea' ? 8000 : 200; input.required = !['checkbox','file','multi'].includes(type) && !['preferred_name','description','about_me','audience','style','constraints','lyrics','notes'].includes(key);
      if (type === 'file') input.accept = '.zip,.nii,.gz';
      controls[key] = input; if(type==='checkbox') l.prepend(input); else l.append(input); if(type==='multi') l.append(node('small','На компьютере удерживай Ctrl или ⌘, чтобы выбрать несколько.', 'field-hint')); f.append(l);
    }
    const b = node('button', label, 'feature-primary'); b.type = 'submit'; f.append(b);
    f.onsubmit = e => {e.preventDefault(); run(b, async () => {
      const data = Object.fromEntries(Object.entries(controls).map(([k,c]) => [k, c.multiple ? [...c.selectedOptions].map(o=>o.value) : c.type === 'checkbox' ? c.checked : c.type === 'file' ? c.files[0] : c.type === 'number' ? Number(c.value) : c.value]));
      await submit(data); toast(label.startsWith('Сохранить') ? 'Изменения сохранены.' : label.startsWith('Создать') ? 'Создано.' : 'Действие выполнено.');
    });}; return f;
  }
  function actions(parent, items) {
    const bar = node('div', undefined, 'feature-actions');
    for (const [title, fn] of items) {const b = button(title, () => run(b, fn)); bar.append(b);} parent.append(bar);
  }
  async function collection(path, key, target, detail, offset = 0, response = null) {
    const ticket = epoch, result = await (response||call(path + (path.includes('?') ? '&' : '?') + 'offset=' + offset));
    if (ticket !== epoch) return;
    if (!offset) target.replaceChildren();
    const values = result[key] || [];
    if (!values.length && !offset) target.append(node('div', 'Здесь появятся твои материалы. Создай первый с помощью формы выше.', 'feature-empty'));
    for (const item of values) {
      item.id ||= item.mission_id || item.task_id || item.run_id;
      const card = node('article', undefined, 'feature-card');
      const title = item.passport?.title || item.title || item.name || item.goal || item.instruction || 'Открыть';
      card.append(node('h3', title));
      if (item.status) card.append(node('small', statuses[item.status] || item.status));
      if (detail) actions(card, [['Открыть', () => detail(item, card)]]); else card.append(display(item));
      target.append(card);
    }
    if (result.next_offset != null) {const more = button('Показать ещё', () => run(more, async () => {await collection(path,key,target,detail,result.next_offset); more.remove();})); target.append(more);}
  }
  let symptomEntries=[], medicalVisitRows=[];const visitNotes={goal:'',medications:'',questions:''};
  window.addEventListener('beforeunload',event=>{if(symptomEntries.length || Object.values(visitNotes).some(Boolean)){event.preventDefault();event.returnValue='';}});
  const permits=(feature)=>{const rights=planAccess();return rights?.enforced!==true||rights.actions?.[feature]===true;};
  function upgradeHint(parent,plan){parent.append(node('p','Эта возможность доступна с тарифа '+plan+'.','feature-notice'),button('Посмотреть тарифы',()=>open('balance')));}
  async function open(name, draft = {}) {
    if(name==='studio'){toast('Studio временно закрыта на техническое обслуживание.');return;}
    if (isBusy()) {toast('Дождись завершения ответа.'); return;}
    if (!signedIn() && name === 'work' && openIncomePlanner) {openIncomePlanner(); return;}
    if (!signedIn() && name !== 'voice' && name !== 'agentix' && name !== 'velia-team' && name !== 'company' && name !== 'profile') {openAuth(); return;}
    close(); section = name; controller = new AbortController(); const ticket = epoch;
    root.hidden = false; root.scrollTop = 0; document.getElementById('conversation-scroll').hidden = true; document.querySelector('.composer-area').hidden = true;
    document.getElementById('sidebar').classList.remove('open'); document.getElementById('scrim').hidden = true; document.getElementById('menu').setAttribute('aria-expanded','false'); nav.querySelectorAll('button').forEach(b=>{if(b.dataset.section===name)b.setAttribute('aria-current','page');});
    const head = node('div', undefined, 'feature-header'), heading=node('div');
    if(name==='agentix')head.classList.add('agentix-page-header');
    const studyLocale=name==='tutor'?tutorLocale(draft.resumeLanguage||(draft.resume?draft.language:undefined)):null;
    const study=studyLocale?tutorCopy(studyLocale):null;
    if(!study)heading.append(node('span',name==='agentix'?'VELIA / AGENTIX':'VELIA','feature-eyebrow'));
    const friendlyTitles={'velia-team':teamTitle,today:'Мой день',workbench:'Выполнить работу',shared:'Совместная работа',autopilot:'Задачи и поручения',medical:'Здоровье',agents:'ИИ-помощники',agentix:'Создание приложений',pulse:'Напоминания',map:'Места и маршруты',profile:'Мой профиль',plugins:'Подключения',balance:'Тариф и токены'};
    heading.append(node('h1',study?.title||(name==='deepalpha'&&draft.portfolio?'Анализ портфеля по CSV':sectionLabel(name,friendlyTitles[name]||SECTIONS.find(s=>s[0]===name)?.[1])||'VELIA')),
      node('p',study?.description||(name==='it-studio'&&uiLocale()!=='ru'?'Repositories, tasks, tests and code review.':name==='today'?'Дела, сроки и решения в одном месте.':name==='workbench'?'Документы, презентации, таблицы и отчёты.':name==='deepalpha'&&draft.portfolio?'Сравнение активов, стресс-тест и риск портфеля.':descriptions[name])));
    head.append(heading,button(study?.back||uiText('back'),close));
    if(study)head.lang=studyLocale;
    const example = name==='deepalpha' && draft.portfolio
      ? 'Загрузи CSV с позициями, чтобы разобрать концентрацию и сценарии риска.'
      : name==='deepalpha' ? 'Вставь ссылку на конкретный рынок Polymarket, чтобы разобрать условия и аргументы.'
      : SECTION_EXAMPLES[name];
    if(typeof example==='string'){
      const hint=node('details',undefined,'section-example');
      hint.append(node('summary',uiText('example')),node('p',example));
      heading.append(hint);
    }
    const title=heading.querySelector('h1');if(name==='profile')title.dataset.ui='profile';title.tabIndex=-1;root.append(head);title.focus({preventScroll:true});
    const body = node('div',undefined,'feature-body');body.dataset.feature=name;body.classList.add('velia-section'); root.append(body); const loading=node('p','Загрузка…','feature-empty'); loading.setAttribute('role','status'); body.append(loading);
    try {
      if(name==='it-studio'){
        const active=controller.signal,account=secretaryAccount();
        const {mountItStudio,mountRoleDraft,mountScreenshotTaskDraft}=await import('./it-studio.mjs');
        active.throwIfAborted();
        if(ticket!==epoch||!signedIn()||secretaryAccount()!==account)return;
        const scoped=(project,signal)=>({project,request:call,signal,element:node,button});
        await mountItStudio(body,{element:node,button,request:call,signal:active,locale:uiLocale(),selectedId:draft.repositoryId,
          mountGithub:(host,opts)=>mountGithubRepositories(host,{...opts,call,toast}),
          handlers:{
            work:(host,project,signal)=>development(host,project,{signal,mountRoleDraft,mountScreenshotTaskDraft}),
            tests:(host,project,signal)=>mountProjectTests(host,scoped(project,signal)),
            review:(host,project,signal)=>mountPullRequestReview(host,{...scoped(project,signal),confirmPublish:message=>confirm(message)}),
            shell:(host,project,signal)=>host.replaceChildren(node('p',uiLocale()==='ru'?'Откроется внешний редактор для публичного репозитория.':'Opens an external editor for the public repository.','feature-help'),
              button(uiLocale()==='ru'?'Открыть редактор Cloud Shell':'Open Cloud Shell editor',()=>openProjectCloudShell(host,scoped(project,signal)))),
          }});
        return;
      }
      if(name==='company'){
        if(!signedIn()){
          const demo=node('section',undefined,'feature-card');
          demo.append(node('h2','Сегодня в компании'),node('p','Пример: клининговая команда. Это демонстрация, записи не сохраняются.'));
          const examples=node('ul');
          for(const example of ['На сегодня: 2 выезда','Ждёт решения: клиент не подтвердил время','Готово: утренняя уборка принята'])examples.append(node('li',example));
          demo.append(examples,button('Войти, чтобы настроить свою компанию',openAuth));body.replaceChildren(demo);
          return;
        }
        const active=controller.signal,account=secretaryAccount();
        const {mountCompanyWorkspace}=await import('./company.mjs');
        active.throwIfAborted();
        if(ticket!==epoch||!signedIn()||secretaryAccount()!==account)return;
        mountCompanyWorkspace(body,{account,currentAccount:secretaryAccount,signal:active,
          isCurrent:()=>ticket===epoch&&signedIn(),onUnauthorized,entrySection:draft.companySection,notePlan:draft.companyPlan});
        return;
      }
      if(name==='velia-team'){
        mountVeliaTeam(body,{signedIn:signedIn(),choose:spec=>{
          if(ticket!==epoch||controller.signal.aborted||isBusy())return;
          close();prepareTeamCommand(spec);
        }});return;
      }
      if(name==='workbench'){body.replaceChildren();await mountWorkbench(body,{client:missionClient,models:workModels,signal:controller.signal,open,toast,productEvent});return;}
      if(name==='today'){body.replaceChildren();mountToday(body,{pulse,missions:missionClient,attention:pulseAttention,signal:controller.signal,open,openResource:openPulseResource,toast});return;}
      if(name==='deepalpha'){
        const active=controller.signal,account=secretaryAccount();
        const options={request:call,signal:active,account,draft,
          isCurrent:()=>ticket===epoch&&signedIn()&&secretaryAccount()===account};
        if(draft.portfolio){
          const {mountDeepAlphaPortfolio}=await import('./deepalpha-portfolio.mjs');
          active.throwIfAborted();body.replaceChildren();mountDeepAlphaPortfolio(body,options);
        }else{
          const {mountDeepAlphaForecast}=await import('./deepalpha-forecast.mjs');
          active.throwIfAborted();body.replaceChildren();mountDeepAlphaForecast(body,options);
        }
        return;
      }
      if(name==='finance'){body.replaceChildren();await mountFinanceCenter(body,{signal:controller.signal,toast,open,missionClient,backToChat:close});return;}
      if(name==='tutor'){
        body.replaceChildren();
        await mountTutor(body,{account:secretaryAccount(),currentAccount:secretaryAccount,modelRequest:secretaryModel,
          reminder:tutorReminder,preferredLanguage:tutorLanguage?.(),locale:studyLocale,signal:controller.signal,draft,toast,open});
        return;
      }
      if(name==='shared'){
        body.replaceChildren();
        await mountSharedRooms(body,{collab,selected:draft.roomId,invitation:draft.invitation,closeInvite,toast,
          signal:controller.signal,openProject:id=>open('projects',{projectId:id}),openRoom:id=>open('shared',{roomId:id})});
        return;
      }
      if(name==='secretary'){
        const account=secretaryAccount(), active=controller.signal;
        const {projects=[]}=await call('projects');
        active.throwIfAborted();
        if (secretaryAccount()!==account) return;
        body.replaceChildren();
        const id=projects.some(p=>p.id===draft.projectId)?draft.projectId:projects.length===1?projects[0].id:'';
        await mountSecretary(body,{signal:active,account,currentAccount:secretaryAccount,requestModel:secretaryModel,localAsr,
          toast,projects,id,itemId:draft.itemId,initialSource:draft.source,open,pulse});
        return;
      }
      if(name==='pulse'){body.replaceChildren();await mountPulse(body,{pulse,webPush,notebook,toast,signal:controller.signal,draft,missions:missionClient,productEvent,openResource:openPulseResource,openVisits:date=>open('map',{tab:'visits',date})});return;}
      if(name==='memory'){body.replaceChildren();await mountMemory(body,{notebook,toast,signal:controller.signal,draft,openSource:openMemorySource,discuss:discussNote});return;}
      if (name === 'notes') {body.replaceChildren();await mountNotebook(body,{notebook,toast,signal:controller.signal,draft,discuss:discussNote,openMiniApp:entry=>openSavedMiniApp(entry).catch(e=>toast(e.message)),remember:rememberEntry,remind:entry=>open('pulse',{title:entry.title,resource:{kind:['place','visit','material'].includes(entry.kind)?entry.kind:'note',id:entry.id}}),openMaterial:async entry=>{try{const file=await new NotebookMaterials(notebook).read(entry.id);if(!controller.signal.aborted)await previewFile(file);}catch(error){if(!controller.signal.aborted)toast(error.message);}},openPlace:entry=>open('map',{placeId:entry.id}),openMap:entry=>open('map',entry.kind==='visit'?{title:entry.title,address:entry.address,lat:entry.lat,lon:entry.lon}:entry)});return;}
      if (name === 'map') {body.replaceChildren();if(draft.placeId){await mountPlaceCard(body,{notebook,placeId:draft.placeId,signal:controller.signal,toast,previewFile,open,remind:entry=>open('pulse',{title:entry.title,resource:{kind:'place',id:entry.id}}),discuss:discussNote});return;}const tabs=node('div',undefined,'feature-actions');tabs.append(button('Места',()=>open('map')),button('Выезды',()=>open('map',{tab:'visits'})));body.append(tabs);const content=node('div');body.append(content);if(draft.tab==='visits')await mountVisits(content,{notebook,toast,signal:controller.signal,draft,discuss:discussNote,remind:entry=>open('pulse',{title:entry.task||entry.title,timezone:entry.timezone,schedule:{kind:'once',date:entry.date,time:entry.time},resource:{kind:'visit',id:entry.id}}),openMap:entry=>open('map',entry.kind==='visit'?{title:entry.title,address:entry.address,lat:entry.lat,lon:entry.lon}:entry)});else await mountMap(content,{notebook,toast,signal:controller.signal,draft,openPlace:place=>open('map',{placeId:place.id})});return;}
      if (name === 'voice') {body.replaceChildren(); voiceSettings(body); return;}
      if (name === 'agentix') {
        mountAgentix(body,{
          onHandoff:prepareAgentixChat,
          client:missionClient,models:workModels,signal:controller.signal,open,openAuth,toast,notebook,currentAccount:secretaryAccount,
          isAuthenticated:signedIn,
          onList:async()=> (await call('projects')).projects || [],
          onStatus:async()=>call('developer/factory/status'),
          onSave:async(passport,previous)=>{
            if(!signedIn())throw new Error('Войди в Velia, чтобы сохранить проект.');
            if(previous?.id){
              if(!/^[0-9a-f-]{36}$/i.test(previous.id))throw new Error('Некорректный идентификатор проекта.');
              const result=await call('projects/'+previous.id,{method:'PATCH',data:{passport,expected_revision:previous.revision}});
              return result.project;
            }
            const result=await call('projects',{method:'POST',data:{passport},key:'agentix:'+crypto.randomUUID()});
            return result.project;
          }
        });
        if(signedIn()){
          const account=secretaryAccount(), active=controller.signal;
          mountDeveloperCenter(body,{request:call,isCurrent:()=>ticket===epoch&&signedIn()&&!active.aborted&&secretaryAccount()===account});
        }
        return;
      }
      if (name === 'guardian') {
        body.replaceChildren();
        body.append(node('p','События безопасности аккаунта. Анонимные сканеры не приписываются конкретному пользователю.','feature-notice'));
        const controls=node('div',undefined,'feature-actions'), list=node('div');
        const all=button('Все',()=>{unreadOnly=false;paint();});
        const unread=button('Непрочитанные',()=>{unreadOnly=true;paint();});
        const refreshButton=button('Обновить',()=>run(refreshButton,refresh));
        const readAll=button('Прочитать всё',()=>run(readAll,async()=>{await call('guardian/events/read',{method:'POST',data:{}});await refresh();}));
        const count=node('p','', 'feature-notice');
        controls.append(all,unread,refreshButton,readAll);
        body.append(controls,count,list);
        let unreadOnly=false,events=[],unreadCount=0;
        function paint(){
          all.setAttribute('aria-pressed',String(!unreadOnly));
          unread.setAttribute('aria-pressed',String(unreadOnly));
          count.textContent='Непрочитанных уведомлений: '+unreadCount;
          readAll.hidden=unreadCount===0;
          list.replaceChildren();
          const labels={web_login:'Новый вход через браузер',mobile_login:'Подключено новое устройство',refresh_replay:'Повторное использование токена — сеанс отозван',device_mismatch:'Несовпадение устройства — сеанс отозван',session_revoked:'Сеанс завершён',agent_access_warning:'Предупреждение об автоматизации'};
          const shown=unreadOnly?events.filter(e=>!e.read):events;
          if(!shown.length){list.append(node('div','Уведомлений пока нет.','feature-empty'));return;}
          for(const item of shown){
            const card=node('article',undefined,'feature-card');
            card.append(node('h3',(item.severity==='critical'?'⚠ ':'')+(labels[item.kind]||'Событие безопасности')));
            const details=[item.source,item.detail].filter(Boolean).join(' · ');
            if(details)card.append(node('p',details));
            card.append(node('small',(item.created_at||'').slice(0,16).replace('T',' ')+' UTC'));
            if(!item.read)actions(card,[['Отметить прочитанным',async()=>{await call('guardian/events/read',{method:'POST',data:{event_id:item.id}});await refresh();}]]);
            list.append(card);
          }
        }
        async function refresh(){
          const data=await call('guardian/events');
          if(ticket!==epoch)return;
          events=Array.isArray(data.events)?data.events:[];
          unreadCount=Number(data.unread)||0;
          paint();
        }
        await refresh();
        return;
      }
      if (name === 'profile') {
        body.replaceChildren();
        const preferences = node('div');
        const language = node('label',undefined,'feature-card profile-site-language');
        const languageText=node('span',uiText('language'));languageText.dataset.ui='language';
        const picker=node('select');picker.dataset.siteLanguage='';picker.dataset.uiLabel='language';picker.setAttribute('aria-label',uiText('language'));
        language.append(languageText,picker);editSiteLanguage(picker);
        body.append(language);
        if(!signedIn()){
          const signIn=button(uiText('signin'),()=>openAuth());signIn.dataset.ui='signin';body.append(signIn);
          return;
        }
        body.append(preferences);
        const advanced=node('details',undefined,'feature-advanced');advanced.append(node('summary','Дополнительные модели ИИ'));const models=node('div');advanced.append(models);body.append(advanced);
        let modelsLoaded=false;advanced.ontoggle=()=>{if(advanced.open&&!modelsLoaded){modelsLoaded=true;void externalModelSettings(models,controller.signal);}};
        const r = await call('profile');
        if (ticket !== epoch) return;
        preferences.replaceChildren(form([['preferred_name','Как обращаться'],['about_me','О себе','textarea']],
          'Сохранить', d=>call('profile',{method:'PATCH',data:d}), r.profile));
      } else if (name === 'plugins') {
        body.replaceChildren();
        const intro=node('p','Подключи сервисы и давай задания в общем чате. Доступ проверяется автоматически при работе.','connections-intro');
        const connections=node('div',undefined,'connections-list');
        body.append(intro,connections);
        mountConnections(connections,{call,toast,signal:controller.signal});
        mountFigma(connections,{toast,signal:controller.signal});
        void mountLetsFGPlugin(connections,{client:missionClient,toast,signal:controller.signal});
        const r = await call('plugins'); if (ticket !== epoch) return;
        if(Object.keys(r.plugins || {}).length)body.append(node('h2','Инструменты чата'));
        const names = {weather:'Погода',web_search:'Поиск в интернете',research:'Исследования',image_generation:'Изображения',file_analyst:'Анализ файлов',deepalpha_markets:'DeepAlpha'};
        for (const [key,v] of Object.entries(r.plugins || {})) {const l=node('label',names[key] || key,'feature-toggle'), c=node('input'); c.type='checkbox'; c.checked=v.enabled; c.disabled=!v.available; c.onchange=()=>run(c,async()=>{try{await call('plugins',{method:'PATCH',data:{plugins:{[key]:c.checked}}});}catch(e){c.checked=!c.checked;throw e;}}); l.append(c); if(!v.available) l.append(node('small','Сейчас недоступно')); body.append(l);
          if(!v.available && key==='research'){
            const destination=key==='research'?'research':'studio';
            const ru=(document.documentElement.lang || navigator.language || '').startsWith('ru');
            body.append(node('small',ru?'Этот переключатель относится к плагину чата. Доступность отдельного раздела проверяется отдельно.':'This switch controls a chat plugin. The dedicated section has separate availability.'));
            body.append(button(ru?(destination==='research'?'Открыть исследования':'Открыть Studio'):(destination==='research'?'Open Research':'Open Studio'),()=>open(destination)));
          }
        }
      } else if (name === 'balance') {
        productEvent?.('billing_viewed','billing');
        const results = await Promise.allSettled([call('economy/me'),call('usage'),call('economy/catalog'),call('economy/creem/catalog'),call('economy/creem/account')]);
        if(ticket!==epoch)return;
        body.replaceChildren();
        const liveBalance=node('div'),livePurchases=node('div');body.append(liveBalance);
        mountBalanceOverview(liveBalance, {
          account:results[0].status==='fulfilled'?results[0].value.account:null,
          usage:results[1].status==='fulfilled'?results[1].value.usage:null,
        });
        if(results[3].status==='fulfilled'&&results[3].value?.can_test_billing===true){
          mountSandboxBilling(body,{request:call,autoOpen:draft.testBilling===true,
            onModeChange:active=>{liveBalance.hidden=active;livePurchases.hidden=active;},
            isCurrent:()=>ticket===epoch&&section==='balance'&&signedIn()});
        }
        body.append(livePurchases);
        mountTokenPurchase(livePurchases,results[2].status==='fulfilled'?results[2].value:null, {
          billing:results[3].status==='fulfilled'?results[3].value:null,
          account:results[4].status==='fulfilled'?results[4].value:null,
          billingError:results[3].status==='rejected'?results[3].reason:null,
          accountError:results[4].status==='rejected'?results[4].reason:null,
          onRefresh:()=>{if(ticket===epoch && section==='balance')open('balance');},
          request:call,productEvent,isCurrent:()=>ticket===epoch && section==='balance' && signedIn(),
        });
        if(signedIn()){
          const account=secretaryAccount(), active=controller.signal;
          mountTronCheckout(livePurchases,{request:call,account,isCurrent:()=>ticket===epoch&&section==='balance'&&signedIn()&&!active.aborted&&secretaryAccount()===account,onPaid:()=>{if(ticket===epoch&&secretaryAccount()===account)open('balance');}});
        }
      }
      else if (name === 'research' || name === 'medical') {
        await topicHistory(name, body, ticket);
      } else if (name === 'projects') {
        if(draft.attachChat){
          const active=controller.signal;
          const {projects=[]}=await call('projects');
          active.throwIfAborted();body.replaceChildren();
          await mountAttachChat(body,{chat:draft.attachChat,projects,projectRequest:call,collab,
            signal:active,toast,openProject:id=>open('projects',{projectId:id})});
          return;
        }
        const fields=['title','goal','audience','style','constraints'].map(k=>[k,labels[k],k==='title'?'text':'textarea']);
        const createProject=node('details',undefined,'feature-advanced ux-create');createProject.append(node('summary','＋ Создать проект'),form(fields,'Создать проект',async d=>{await call('projects',{method:'POST',data:{passport:d},key:crypto.randomUUID()});createProject.open=false;await refresh();}));body.replaceChildren(createProject,node('h2','Мои проекты'));
        const list=node('div');body.append(list);
        const detail=async(p,card)=>{
          const r=await call('projects/'+p.id);if(ticket!==epoch)return;
          const editProject=node('details',undefined,'feature-advanced');editProject.append(node('summary','Настройки проекта'),form(fields,'Сохранить изменения',async d=>{await call('projects/'+p.id,{method:'PATCH',data:{passport:d,expected_revision:r.project.revision}});await detail(p,card);},r.project.passport));card.replaceChildren(node('h3',r.project.passport.title),editProject);
          const work=node('section',undefined,'feature-card'),resources=node('div'),resourcePath='project-resources?project_id='+encodeURIComponent(p.id);
          card.append(work,form([['kind','Тип','select',[['chat','Диалог'],['deepalpha','DeepAlpha'],['image','Изображения'],['video','Видео'],['music','Музыка']]],['title','Название'],['query','Запрос','textarea']],'Добавить ресурс',async d=>{await call('project-resources',{method:'POST',data:{...d,project_id:p.id},key:crypto.randomUUID()});await detail(p,card);}),resources);
          const materialsRequest=call(resourcePath);
          const linked=mountProjectChatLinks(work,{id:p.id,collab,openChat:openLinkedChat,localHistory:collectLocalHistory,
            openRoom:id=>open('shared',{roomId:id}),signal:controller.signal,toast});
          const mountChecks=mountProjectChecks(work,{projectId:p.id,selected:draft.projectId===p.id?draft.checkId:null,
            expanded:draft.handoff===true||Boolean(draft.checkId&&draft.projectId===p.id),signal:controller.signal,account:secretaryAccount(),toast});
          await Promise.all([collection(resourcePath,'resources',resources,undefined,0,materialsRequest),mountProjectTasks(),mountChecks,linked]);
          async function mountProjectTasks(){
            if(!missionClient)return;
            const signal=controller.signal;
            const results=await Promise.allSettled([missionClient.projectBrief(p.id,signal),materialsRequest,missionClient.poll()]);
            if(signal.aborted||ticket!==epoch||!work.isConnected)return;
            const [briefResult,materialResult,missionResult]=results;
            work.append(node('h3','Поручения проекта'));
            let brief=briefResult.value?.brief;
            if(!brief){work.append(node('p',briefResult.reason?.message||'Не удалось открыть решения проекта.','feature-notice'));return;}
            const decisions=form([['decisions','Подтверждённые решения','textarea']],'Сохранить решения',async data=>{
              brief=(await missionClient.saveProjectBrief(p.id,{decisions:data.decisions,revision:brief.revision},signal)).brief;
              await detail(p,card);
            },brief);
            decisions.querySelector('textarea').maxLength=1200;work.append(decisions);
            const context=node('fieldset'),selected=new Set(),selectedResources=new Set();
            context.append(node('legend','Что использовать в новом поручении'));
            const option=(label,description,key,set,checked)=>{
              const row=node('label',undefined,'project-context-row'),input=node('input');
              input.type='checkbox';input.checked=checked;if(checked)set.add(key);
              input.onchange=()=>{if(input.checked)set.add(key);else set.delete(key);};
              row.append(input,node('span',label));
              if(description)row.append(node('small',description));
              context.append(row);
            };
            for(const [key,label] of [...fields.slice(1),['decisions','Подтверждённые решения']]){
              const value=key==='decisions'?brief.decisions:r.project.passport[key];
              if(value)option(label,value.slice(0,240),key,selected,true);
            }
            const materials=materialResult.value?.resources||[];
            if(materials.length)context.append(node('p','Можно выбрать до трёх материалов. Велия использует названия и краткие описания.'));
            for(const material of materials)option(material.title,material.seed_query?.slice(0,100),material.id,selectedResources,false);
            if(materialResult.status==='rejected')context.append(node('p','Не удалось загрузить список материалов.','feature-notice'));
            context.append(button('Секретарь проекта',()=>open('secretary',{projectId:p.id})));
            context.append(button('Новое поручение',()=>{
              if(selectedResources.size>3){toast('Выбери до трёх материалов.');return;}
              prepareMissionChat({project_id:p.id,project_fields:[...selected],project_resource_ids:[...selectedResources]});
            }));
            work.append(context);
            const related=node('div');work.append(related);
            const draw=()=>{
              related.replaceChildren();
              for(const m of missionClient.list().filter(m=>m.project?.id===p.id)){
                const row=node('div',undefined,'feature-actions');
                row.append(button(m.title,()=>{productEvent?.('result_opened','mission');open('autopilot',{tab:'missions',missionId:m.id});}),node('small',MISSION_LABELS[m.status]||m.status));
                related.append(row);
              }
            };
            if(missionResult.status==='rejected')work.append(node('p','Не удалось обновить список поручений.','feature-notice'));
            draw();
            const unsubscribe=missionClient.subscribe(()=>{if(related.isConnected)draw();else unsubscribe();});
            signal.addEventListener('abort',unsubscribe,{once:true});
          }
        };
        const refresh=()=>collection('projects','projects',list,detail);
        try{
          const value=await call('projects');
          if(ticket!==epoch)return;
          const projects=value.projects||[];
          const selectedId=draft.projectId||(draft.handoff&&projects.length===1?projects[0].id:null);
          await collection('projects','projects',list,detail,0,Promise.resolve(value));
          if(selectedId&&ticket===epoch){const selected=node('article',undefined,'feature-card');list.prepend(selected);await detail({id:selectedId},selected);}
          else if(draft.handoff&&projects.length>1)list.prepend(node('p','Открой проект, для которого нужна проверка.'));
        }catch(e){if(e.name==='AbortError')throw e;if(ticket===epoch)list.replaceChildren(node('p','Не удалось загрузить материалы проектов. Подключённые репозитории можно открыть ниже.','feature-notice'));}
        if(ticket!==epoch)return;
        const repositories=node('details',undefined,'feature-advanced');
        repositories.append(node('summary','Репозитории и разработка'));
        const repositoryList=node('div');repositories.append(repositoryList);body.append(repositories);
        mountGithubRepositories(repositories,{call,toast,signal:controller.signal,onSelected:async()=>{loaded=false;await repositories.ontoggle();}});
        let loaded=false;
        repositories.ontoggle=async()=>{
          if(!repositories.open||loaded)return;
          loaded=true;repositoryList.replaceChildren(node('p','Загрузка репозиториев…'));
          try{
            const data=await call('developer/projects');if(ticket!==epoch)return;
            repositoryList.replaceChildren();
            if(!data.projects?.length)repositoryList.append(node('p','Подключённых репозиториев пока нет. Здесь появятся проекты, которым ты разрешишь доступ в GitHub.','feature-empty'));
            for(const project of data.projects||[]){
              const card=node('article',undefined,'feature-card');
              card.append(node('h3',project.repository_full_name||project.name||'Репозиторий'),node('p',project.selected_branch?'Ветка: '+project.selected_branch:'Выбери проект для разработки.'));
              const links=[['Открыть в IT-студии',()=>open('it-studio',{repositoryId:project.id})],['Открыть разработку',()=>development(card,project)]];
              const toolPanels=[];
              if(/^[-.a-z0-9_]+\/[-.a-z0-9_]+$/iu.test(project.repository_full_name||'')){
                const tools={project,request:call,signal:controller.signal,element:node,button};
                if(data.pr_review_enabled){
                  const reviewPanel=node('section');
                  links.push(['Проверить PR',()=>mountPullRequestReview(reviewPanel,{...tools,confirmPublish:message=>confirm(message)})]);
                  toolPanels.push(reviewPanel);
                }
                const testPanel=node('section');
                links.push(['Запустить тесты',()=>mountProjectTests(testPanel,tools)]);
                toolPanels.push(testPanel);
                if(project.private===false){
                  const shellPanel=node('section');
                  links.push(['Открыть в Cloud Shell',()=>openProjectCloudShell(shellPanel,tools)]);
                  toolPanels.push(shellPanel);
                }
              }
              actions(card,links);
              card.append(...toolPanels);
              repositoryList.append(card);
            }
          }catch(e){if(ticket===epoch&&e.name!=='AbortError'){loaded=false;repositoryList.replaceChildren(node('p',e.message,'feature-notice'));}}
        };
      } else if (name === 'work') {
        body.replaceChildren(); await mountWork(body,{signal:controller.signal,toast});
      } else if (name === 'agents') {
        const capabilities = await call('agents/capabilities'); if(ticket!==epoch)return;
        const agentFields=[['name','Название'],['description','Описание','textarea'],['instructions','Инструкции','textarea'],['capability_ids','Возможности агента','multi',(capabilities.capabilities||[]).map(c=>[c.id,c.name])],['spec_mode_enabled','Работать по плану','checkbox']];
        const createAgent=node('details',undefined,'feature-advanced ux-create');createAgent.append(node('summary','＋ Создать помощника'),form(agentFields, 'Создать агента',async d=>{await call('agents',{method:'POST',data:{...d,can_create_chats:true}});createAgent.open=false;await refresh();}));body.replaceChildren(button('Команда Велии',()=>open('velia-team')),createAgent,node('h2','Мои помощники'));
        const list=node('div');body.append(list);
        const refresh=()=>collection('agents','agents',list,async(a,card)=>{card.append(display(a));actions(card,[['Настроить',async()=>{const r=await call('agents/'+a.id);if(ticket!==epoch)return;const current=r.agent;card.replaceChildren(node('h3',current.name),form(agentFields,'Сохранить агента',async d=>{await call('agents/'+a.id,{method:'PATCH',data:d});await refresh();},{...current,capability_ids:(current.capabilities||[]).map(c=>c.id)}),button('Отмена',()=>refresh()));}],['Новый диалог',async()=>{const r=await call(`agents/${a.id}/conversations`,{method:'POST',data:{title:a.name}});close();await openConversation(r.conversation);}],['Удалить',async()=>{if(!confirm('Удалить этого агента?'))return;await call('agents/'+a.id,{method:'DELETE'});await refresh();}]]);});await refresh();
      } else if (name === 'autopilot') {
        await taskHub(body,draft);
      }
    } catch(e) {if(e.name!=='AbortError'&&ticket===epoch){const message=node('p',e.message,'feature-notice');message.setAttribute('role','alert');body.replaceChildren(message,button('Повторить',()=>open(name,draft)));}}
  }
  async function topicHistory(name,body,ticket) {
    const list=node('div',undefined,'research-list');
    const archive=node('div');
    const intro=node('section',undefined,'feature-card ux-intro');intro.append(node('h3',name==='research'?'Начать исследование':'Задать вопрос о здоровье'),node('p',name==='research'?'Опиши вопрос в общем чате. Здесь будут сохранённые исследования.':'Опиши вопрос или прикрепи медицинский документ в общем чате. ИИ может ошибаться и не заменяет врача.'));const go=button('Перейти в чат',close);go.classList.add('feature-primary');intro.append(go);body.replaceChildren(intro,node('h2','Мои материалы'),list,archive);
    if(name==='research')body.append(researchArticlePanel(()=>ticket===epoch));
    const linked=new Set();
    async function page(offset=0) {
      const data=await call(`chat-topics?kind=${name}&offset=${offset}`);
      if(ticket!==epoch)return;
      for(const entry of data.entries || []){
        if(entry.resource_id)linked.add(entry.resource_id);
        const title=entry.kind==='medical_document'?'Разбор медицинского документа':entry.kind==='medical_scan'?'КТ-исследование':entry.label || 'Исследование';
        const label=String(entry.created_at || '').slice(0,10);
        const row=node('article',undefined,'feature-card');
        row.append(node('h3',title),node('small',label));
        actions(row,[['Открыть в чате',()=>openTopic(entry)]]);
        list.append(row);
      }
      if(data.next_offset!==null && data.next_offset!==undefined){
        const more=button('Ещё диалоги',()=>run(more,async()=>{await page(data.next_offset);more.remove();}));
        list.append(more);
      }
      if(!offset && !data.entries?.length)list.append(node('p','Здесь появятся тематические диалоги из общего чата.','feature-empty'));
    }
    await page().catch(error=>{
      if(ticket===epoch)list.append(node('p',error.message,'feature-notice'));
    });
    if(ticket!==epoch)return;
    const old=node('details',undefined,'feature-details');
    const oldList=node('div');
    old.append(node('summary','Ранее сохранённые материалы'),oldList);
    archive.append(old);
    let loaded=false;
    old.ontoggle=async()=>{
      if(!old.open || loaded)return;
      loaded=true;
      const research=name==='research';
      const path=research?'research/missions':'medical/cases';
      const key=research?'missions':'cases';
      const append=async(offset=0)=>{
        const data=await call(path+'?offset='+offset);
        if(ticket!==epoch)return;
        for(const item of data[key] || []){
          const id=item.id || item.mission_id || item.case_id;
          if(!id || linked.has(id))continue;
          const row=node('article',undefined,'feature-card');
          row.append(node('h3',research?(item.goal || 'Исследование'):'КТ-исследование'));
          actions(row,[['Открыть в чате',()=>openTopic({kind:research?'research':'medical_scan',resource_id:id})]]);
          oldList.append(row);
        }
        if(data.next_offset!=null){
          const more=button('Ещё материалы',()=>run(more,async()=>{await append(data.next_offset);more.remove();}));
          oldList.append(more);
        }
      };
      try{
        await append();
        if(ticket===epoch && !oldList.childElementCount)oldList.append(node('p','Сохранённых материалов пока нет.','feature-empty'));
      }catch(error){
        loaded=false;
        if(ticket===epoch)oldList.replaceChildren(node('p',error.message,'feature-notice'));
      }
    };
  }
  async function mountTopic(target, {kind,resource_id,initial,onCreated,startResearch}) {
    close();
    controller=new AbortController();
    const ticket=epoch;
    const body=node('section',undefined,'feature-body');
    target.append(body);
    inlineBody=body;
    try{
      if(kind==='research')await mountResearch(body,resource_id,ticket,startResearch);
      else await mountMedical(body,resource_id,ticket,initial,onCreated);
    }catch(error){
      if(ticket===epoch && error.name!=='AbortError')body.replaceChildren(node('p',error.message,'feature-notice'));
    }
  }
  async function mountResearch(body,resourceId,ticket,startResearch) {
    body.classList.add('research-body');
    const capability=await call('research/status');
    if(ticket!==epoch)return;
    const researchState=capability.research || {};
    const detail=async (m,card)=>{
      const r=await call('research/missions/'+m.id);if(ticket!==epoch)return;m.goal=r.mission.goal;card.classList.add('research-mission');card.replaceChildren(node('h3',m.goal),node('span',statuses[r.mission.status] || r.mission.status,'research-badge'));const technical=node('details',undefined,'research-details');technical.append(node('summary','Параметры исследования'),display(r.mission));card.append(technical);
      const out=node('div');card.append(out);
      const progress=node('div',undefined,'feature-card');card.append(progress);
      const refreshRuns=async()=>{
        const data=await call(`research/missions/${m.id}/runs`);if(ticket!==epoch)return;
        progress.replaceChildren(node('h3','Ход исследования'));
        for(const run of data.runs || []){
          const row=node('div',undefined,'research-run');const meter=node('progress');meter.max=Math.max(1,Number(run.max_iterations)||1);meter.value=Math.min(meter.max,Math.max(0,Number(run.completed_iterations)||0));meter.setAttribute('aria-label','Завершённые итерации исследования');row.append(meter);row.append(node('p',(statuses[run.status] || run.status)+' · '+(run.completed_iterations || 0)+' / '+run.max_iterations+' этапов'));
          if(run.stop_reason){const reasons={user_cancelled:'Отменено пользователем',attempt_limit:'Исчерпан лимит повторных попыток',mission_not_active:'Исследование закрыто',evidence_sufficient:'Собрано достаточно доказательств',no_open_questions:'Открытых вопросов больше нет',no_new_evidence:'Новые доказательства не найдены',iteration_limit:'Достигнут лимит итераций',stage_failed:'Этап завершился ошибкой',internal_error:'Ошибка исполнения'};row.append(node('p','Причина остановки: '+(reasons[run.stop_reason] || 'Исполнение остановлено')));}
          if(['queued','running'].includes(run.status))actions(row,[['Остановить исследование',async()=>{await call(`research/runs/${run.id}/cancel`,{method:'POST',data:{}});await refreshRuns();}]]);
          progress.append(row);
        }
        start.disabled=!permits('research_autonomy') || researchState.director?.enabled!==true || ['blocked','cancelled','completed'].includes(r.mission.status) || (data.runs || []).some(item=>['queued','running'].includes(item.status));
        if(!(data.runs || []).length)progress.append(node('p','Исследование ещё не запущено.'));
        return data.runs || [];
      };
      actions(card,[['Обновить прогресс',()=>update()]]);
      const depth=node('select');depth.setAttribute('aria-label','Глубина исследования');for(const [value,title] of [[1,'Краткое · 1 итерация'],[2,'Стандартное · 2 итерации'],[3,'Углублённое · 3 итерации']]){if(value>(researchState.director?.max_iterations || 2))continue;const option=node('option',title);option.value=String(value);depth.append(option);}depth.value=String(Math.min(2,researchState.director?.max_iterations || 2));card.append(depth);
      const start=button('Начать исследование',async()=>{await run(start,async()=>{await call(`research/missions/${m.id}/runs`,{method:'POST',data:{max_iterations:Number(depth.value)}});});await update().catch(e=>{progress.replaceChildren(node('p',e.message));start.disabled=true;});});
      start.classList.add('feature-primary');start.disabled=true;card.append(start);if(!permits('research_autonomy'))upgradeHint(card,'Pro');
      card.append(node('p','Запуск включает поиск источников и анализ с выбранным лимитом итераций. Больше итераций может увеличить время и стоимость, но не гарантирует качество. Настроенный внешний AI-провайдер может списать оплату. Автоматический отчёт зависит от конфигурации; сохранённые отчёты доступны ниже.'));
      if(researchState.director?.enabled!==true)card.append(node('p','Автоматическое исследование отключено. Доступные ручные действия — ниже.'));
      const advanced=node('details',undefined,'research-details');advanced.append(node('summary','Источники и ручное управление'));card.append(advanced);
      actions(advanced,[['Найти литературу',async()=>{const r=await call(`research/missions/${m.id}/literature`,{method:'POST',data:{query:m.goal,max_results:12}});out.replaceChildren(display(r.literature));}],...(!permits('research_synthesis')?[]:[['Синтез',async()=>{const r=await call(`research/missions/${m.id}/synthesize`,{method:'POST',data:{max_sources:12}});out.replaceChildren(display(r.synthesis));}],['Сформировать отчёт',async()=>{const r=await call(`research/missions/${m.id}/reports`,{method:'POST'});out.replaceChildren(renderResearchReport(r.report));}]]),...['sources','evidence-claims','claims','reports','scientific-alerts'].map((k,i)=>[['Источники','Доказательства','Утверждения','Отчёты','Уведомления'][i],async()=>{const r=await call(`research/missions/${m.id}/${k}`);if(k==='reports')out.replaceChildren(...(r.reports || []).map(renderResearchReport));else out.replaceChildren(display(r[k==='scientific-alerts'?'alerts':k.replaceAll('-','_')]));}])]);
      if(!permits('research_synthesis'))upgradeHint(advanced,'Plus');
      let timer, reportKey;
      const update=async()=>{
        clearTimeout(timer);
        const active=await refreshRuns();
        const saved=await call(`research/missions/${m.id}/reports`);
        if(ticket!==epoch)return;
        const reports=saved.reports || [];
        const key=JSON.stringify(reports.map(report=>report.id || report.report_id || report));
        if(key!==reportKey){
          reportKey=key;
          out.replaceChildren(...(reports.length?reports.map(renderResearchReport):[node('p','Готовый отчёт появится здесь.','feature-help')]));
        }
        if(active?.some(item=>['queued','running'].includes(item.status)))timer=setTimeout(()=>update().catch(error=>{
          if(ticket===epoch)progress.append(node('p',error.message,'feature-notice'));
        }),5000);
        return active;
      };
      cleanup=()=>clearTimeout(timer);
      const runs=await update();
      if(startResearch && ticket===epoch && !start.disabled && runs?.length===0)await start.onclick();
    };
    await detail({id:resourceId},body);
  }
  async function mountMedical(body,resourceId,ticket,initial,onCreated) {
    const medicalCapability=await call('medical/status').catch(e=>{if(e.name==='AbortError')throw e;return {medical:{},availability_error:true};});if(ticket!==epoch)return;const medicalReady=medicalCapability.medical?.radar?.available===true;
    body.classList.add('medical-body');const intro=node('section',undefined,'medical-intro');intro.append(node('small','VELIA MEDICAL'),node('h2','Разобраться в анализах и подготовиться к приёму'),node('p','Консультация, документы и дневник помогают подготовиться к врачу, но не заменяют осмотр и диагноз.'));body.replaceChildren(intro);const medicalPanels=mountMedicalNavigation(body, resourceId ? 'ct' : initial);
    const documents=node('section',undefined,'feature-card');
    if(prepareMedicalChat)mountMedicalConsult(medicalPanels.documents,{node,button,signal:controller.signal,prepare:prepareMedicalChat,requestEvidence:(topic,signal)=>call('medical/evidence',{method:'POST',data:{topic},signal}),onRows:rows=>{medicalVisitRows=rows;},journal:()=>body.querySelector('#medical-tab-journal')?.click(),notify:toast,language:uiLocale()});
    documents.append(node('h3','Заключения и подготовка к врачу'),node('p','Прикрепи PDF или текст заключения к сообщению в этом чате. До 4 файлов, по 15 МБ. Для сканов извлечение текста может быть недоступно.'));
    if(prepareMedicalChat)actions(documents,[['Объяснить заключение',()=>prepareMedicalChat(medicalDocumentPrompt('summary'))],['Сравнить по датам',()=>prepareMedicalChat(medicalDocumentPrompt('compare'))],['Подготовиться к врачу',()=>prepareMedicalChat(medicalDocumentPrompt('visit'))]]);
    medicalPanels.documents.append(documents);
    if(prepareMedicalChat)mountDietPlanner(medicalPanels.diet,{node,button,prepare:prepareMedicalChat,preparePhoto:prepareMedicalChat,openNutrition:openNutritionCenter?()=>openNutritionCenter():null,notify:toast,signal:controller.signal,language:uiLocale()});
    const journal=node('section',undefined,'feature-card');journal.append(node('h3','Дневник симптомов'),node('p','Записи остаются только в памяти этой вкладки. Сохраняются при переходе между разделами, но исчезнут после обновления или закрытия страницы. Скачай дневник перед выходом. Ничего не отправляется AI или врачу.'));
    const journalForm=node('form',undefined,'feature-form'),journalInputs={};for(const [key,title,type] of [['date','Дата','date'],['symptom','Что беспокоило','text'],['intensity','Выраженность · 0–10, необязательно','number'],['duration','Как долго длилось','text'],['context','Обстоятельства и наблюдения','textarea']]){const label=node('label',undefined,'feature-input'),input=node(type==='textarea'?'textarea':'input');if(type!=='textarea')input.type=type;input.maxLength=key==='context'?1000:500;input.required=['date','symptom'].includes(key);if(key==='intensity'){input.min='0';input.max='10';input.step='1';}label.append(node('span',title),input);journalInputs[key]=input;journalForm.append(label);}
    const addEntry=node('button','Добавить запись','feature-primary');addEntry.type='submit';journalForm.append(addEntry);const journalList=node('div');journalList.setAttribute('aria-live','polite');
    const showJournal=()=>{journalList.replaceChildren(node('p','Записей: '+symptomEntries.length));symptomEntries.forEach((entry,index)=>{const row=node('article',undefined,'medical-journal-entry');row.append(node('strong',entry.date+' · '+entry.symptom),node('p',(entry.intensity===null?'Выраженность не указана':entry.intensity+'/10')+(entry.duration?' · '+entry.duration:'')),node('p',entry.context),button('Удалить запись',()=>{symptomEntries.splice(index,1);showJournal();}));journalList.append(row);});};
    journalForm.onsubmit=e=>{e.preventDefault();try{if(symptomEntries.length>=200)throw new Error('Лимит 200 записей. Скачай дневник перед очисткой.');symptomEntries.push(symptomEntry(Object.fromEntries(Object.entries(journalInputs).map(([key,input])=>[key,input.value]))));journalInputs.symptom.value='';journalInputs.context.value='';showJournal();}catch(error){toast(error.message);}};
    journal.append(journalForm,journalList);showJournal();actions(journal,[['Скачать дневник · JSON',()=>downloadMedicalText(journal,JSON.stringify({version:1,entries:symptomEntries},null,2),'VELIA-symptom-diary.json','application/json;charset=utf-8')],['Очистить дневник',()=>{if(!confirm('Удалить все записи из памяти вкладки? Сначала скачай дневник, если он нужен.'))return;symptomEntries=[];showJournal();}]]);
    const importFile=node('input');importFile.type='file';importFile.accept='.json,application/json';importFile.setAttribute('aria-label','Восстановить дневник JSON');importFile.onchange=async()=>{try{const file=importFile.files[0];if(!file)return;if(file.size>512000)throw new Error('Файл дневника слишком большой.');const parsed=JSON.parse(await file.text());if(parsed.version!==1 || !Array.isArray(parsed.entries)||parsed.entries.length+symptomEntries.length>200)throw new Error('Некорректный дневник или превышен лимит записей.');const restored=parsed.entries.map(symptomEntry);if(ticket!==epoch)return;symptomEntries.push(...restored);showJournal();}catch(error){toast(error.message);}finally{importFile.value='';}};journal.append(node('p','Восстановить скачанный дневник:'),importFile);medicalPanels.journal.append(journal);
    const visitInputs={};
    const vault=node('section',undefined,'feature-card');vault.append(node('h3','Сохранить дневник на этом устройстве'),node('p','Сохранение только по кнопке. Дневник и поля карточки к приёму шифруются паролем и остаются в браузере этого сайта. Одна сохранённая копия на браузер; следующий вход потребует пароль. Пароль не сохраняется и не восстанавливается. Очистка данных браузера удалит копию. При открытом дневнике данные доступны странице; шифрование не защищает от вредоносного кода или доступа к разблокированному устройству.'));
    const passwordLabel=node('label',undefined,'feature-input'),password=node('input');password.type='password';password.minLength=12;password.maxLength=1024;password.autocomplete='off';passwordLabel.append(node('span','Пароль сохранённого дневника'),password);vault.append(passwordLabel);const vaultStatus=node('p');vaultStatus.setAttribute('role','status');vault.append(vaultStatus);
    actions(vault,[['Сохранить с шифрованием',async()=>{try{if(localStorage.getItem(MEDICAL_VAULT_KEY)&&!confirm('Заменить сохранённую копию дневника текущими записями?'))return;const encrypted=await encryptMedicalDiary({version:1,entries:symptomEntries,notes:normalizeMedicalNotes(visitNotes)},password.value);if(ticket!==epoch)return;localStorage.setItem(MEDICAL_VAULT_KEY,encrypted);vaultStatus.textContent='Зашифрованная копия сохранена.';}finally{password.value='';}}],['Открыть сохранённый дневник',async()=>{try{const encrypted=localStorage.getItem(MEDICAL_VAULT_KEY);if(!encrypted)throw new Error('Сохранённой копии нет.');const restored=await decryptMedicalDiary(encrypted,password.value);if(ticket!==epoch)return;if((symptomEntries.length || Object.values(visitNotes).some(Boolean))&&!confirm('Заменить текущий дневник и карточку сохранёнными данными?'))return;symptomEntries=restored.entries;Object.assign(visitNotes,normalizeMedicalNotes(restored.notes || {}));for(const [key,input] of Object.entries(visitInputs))input.value=visitNotes[key];preview.textContent='';showJournal();vaultStatus.textContent='Дневник открыт в памяти вкладки.';}finally{password.value='';}}],['Удалить сохранённую копию',()=>{if(!confirm('Удалить зашифрованную копию из этого браузера? Текущие записи в памяти останутся.'))return;localStorage.removeItem(MEDICAL_VAULT_KEY);vaultStatus.textContent='Сохранённая копия удалена.'}]]);medicalPanels.journal.append(vault);
    const visit=node('section',undefined,'feature-card');visit.append(node('h3','Карточка к приёму'),node('p','Собери наблюдения и вопросы. Принимаемые препараты записываются с твоих слов; это не назначение лечения.'));for(const [key,title] of [['goal','Цель визита'],['medications','Что принимаешь · название, дозировка, как часто'],['questions','Что хочешь спросить врача']]){const label=node('label',undefined,'feature-input'),input=node('textarea');input.maxLength=4000;input.value=visitNotes[key];visitInputs[key]=input;input.oninput=()=>{visitNotes[key]=input.value;};label.append(node('span',title),input);visit.append(label);}const preview=node('pre',undefined,'medical-visit-preview');actions(visit,[['Показать карточку',()=>{preview.textContent=medicalVisitCard(symptomEntries,visitNotes,medicalVisitRows);} ],['Скачать карточку · TXT',()=>downloadMedicalText(visit,medicalVisitCard(symptomEntries,visitNotes,medicalVisitRows),'VELIA-doctor-visit.txt')],['Очистить карточку',()=>{if(!confirm('Очистить цель визита, препараты и вопросы?'))return;for(const key of Object.keys(visitNotes))visitNotes[key]='';visit.querySelectorAll('textarea').forEach(input=>{input.value='';});preview.textContent='';}]]);visit.append(preview);medicalPanels.journal.append(visit);
    const compare=node('section',undefined,'feature-card');compare.append(node('h3','Динамика лабораторного показателя'),node('p','Введи два результата одного показателя с одинаковыми единицами. Расчёт выполняется в браузере, данные не отправляются и не сохраняются автоматически. Условия сдачи и методы лабораторий могут различаться.'));
    const compareForm=node('form',undefined,'feature-form'),inputs={};for(const [key,title,type] of [['indicator','Название показателя','text'],['date1','Первый анализ · дата','date'],['value1','Первое значение','text'],['unit1','Единицы первого анализа','text'],['date2','Второй анализ · дата','date'],['value2','Второе значение','text'],['unit2','Единицы второго анализа','text']]){const label=node('label',undefined,'feature-input'),input=node('input');label.append(node('span',title));input.type=type;input.required=true;input.maxLength=120;if(key.startsWith('value'))input.inputMode='decimal';label.append(input);inputs[key]=input;compareForm.append(label);}
    const calculate=node('button','Сравнить значения','feature-primary');calculate.type='submit';const comparison=node('div');comparison.setAttribute('aria-live','polite');compareForm.append(calculate);compareForm.onsubmit=e=>{e.preventDefault();try{const result=compareMedicalValues(Object.fromEntries(Object.entries(inputs).map(([key,input])=>[key,input.value])));comparison.replaceChildren(node('h4',result.indicator),node('p',`${result.first_date}: ${result.first} ${result.unit} → ${result.second_date}: ${result.second} ${result.unit}`),node('p',`Изменение: ${Number(result.change.toPrecision(6))} ${result.unit}; ${result.percent===null?'процент не рассчитывается при исходном нуле':Number(result.percent.toPrecision(6))+'%'}`),node('p','Рост или снижение сами по себе не означают улучшение или ухудшение здоровья. Обсуди сравнение с врачом.'));comparison.append(button('Скачать сравнение · JSON',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify({...result,interpretation:'Numerical change only; not a diagnosis'},null,2)],{type:'application/json;charset=utf-8'}));const link=node('a');link.href=url;link.download='VELIA-lab-comparison.json';comparison.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}));}catch(error){comparison.replaceChildren(node('p',error.message,'feature-notice'));}};compare.append(compareForm,comparison);medicalPanels.lab.append(compare);
    const list=node('div');
    if(!resourceId){
      const create=form([['title','Название исследования'],['contrast_enhanced_confirmed','Подтверждаю наличие контраста','checkbox'],['abdomen_confirmed','Подтверждаю КТ брюшной полости','checkbox']], 'Создать исследование',async data=>{
        const {case:created}=await call('medical/cases',{method:'POST',data:{...data,modality:'ct',study_kind:'contrast_abdomen'}});
        if(ticket!==epoch)return;
        create.remove();
        if(onCreated)await onCreated(created.id);
        if(ticket===epoch)await detail(created,list);
      });
      create.querySelector('button').disabled=!medicalReady;
      medicalPanels.ct.append(create);
    }
    medicalPanels.ct.prepend(node('p',medicalReady?'Исследовательский анализатор КТ брюшной полости с контрастом. Готовность проверяется при обращении.':'Исследовательский анализатор КТ сейчас недоступен.','feature-notice'));medicalPanels.ct.append(list);
    const detail=async(c,card)=>{const r=await call('medical/cases/'+c.id);if(ticket!==epoch)return;card.classList.add('medical-case');card.replaceChildren(node('h3',r.case.title || 'КТ-исследование'));const stateNames={created:'Ожидает загрузки',draft:'Ожидает загрузки',uploading:'Загрузка файла',queued:'В очереди на анализ',running:'Анализ выполняется',completed:'Анализ завершён',failed:'Обработка не удалась'};card.append(node('p',stateNames[r.case.status] || statuses[r.case.status] || 'Статус неизвестен','research-badge'),renderMedicalResult(r.case));if(r.case.error)card.append(node('p','Ошибка обработки. Обнови статус; если ошибка сохраняется, повторную загрузку согласуй после проверки доступности сервиса.','feature-notice'));
      const uploadForm=form([['study','DICOM ZIP или NIfTI','file']],'Загрузить КТ',async d=>{const file=d.study;const format=medicalUploadFormat(file);const uploadSignal=controller.signal;const ensureUploadActive=()=>{if(ticket!==epoch || uploadSignal.aborted)throw new DOMException('Upload view closed','AbortError');};ensureUploadActive();const start=await call(`medical/cases/${c.id}/study/begin`,{method:'POST',data:{format,total_bytes:file.size},signal:uploadSignal});let offset=start.upload.received_bytes,index=start.upload.next_chunk;const progress=node('p');progress.setAttribute('role','status');card.append(progress);progress.textContent='Загрузка: '+Math.round(100*offset/file.size)+'%';while(offset<file.size){ensureUploadActive();const chunk=file.slice(offset,offset+8*1024*1024);const bytes=await chunk.arrayBuffer();const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');ensureUploadActive();await call(`medical/cases/${c.id}/study/chunks/${index}`,{method:'PUT',file:chunk,digest:hash,signal:uploadSignal});offset+=chunk.size;index++;progress.textContent='Загрузка: '+Math.round(100*offset/file.size)+'%';}ensureUploadActive();await call(`medical/cases/${c.id}/study/complete`,{method:'POST',signal:uploadSignal});ensureUploadActive();await detail(c,card);});uploadForm.querySelector('button').disabled=!medicalReady || ['queued','running','completed'].includes(r.case.status);card.append(uploadForm);
      actions(card,[['Обновить результат',()=>detail(c,card)],['Создать исследование по результату',async()=>{const v=await call(`medical/cases/${c.id}/research`,{method:'POST'});card.append(display(v.case));}]]);
    };
    if(resourceId)await detail({id:resourceId},list);
  }
  async function development(body, project,{signal=controller?.signal,mountRoleDraft=null,mountScreenshotTaskDraft=null}={}) {
    const ticket=epoch;
    const live=()=>ticket===epoch&&!signal?.aborted&&body.isConnected;
    const request=(path,opts={})=>call(path,{...opts,signal});
    const readiness=await request('developer/autopilot/status');
    if(!live())return;
    body.replaceChildren(node('h3',project.repository_full_name||project.name||'Разработка проекта'));
    body.append(node('p',readiness.worker_ready
      ? 'Настройки разработки включены. Работы создаются на паузе; запуск выполняется отдельно.'
      : 'Запуск разработки сейчас недоступен. Сохранённые работы появятся ниже, если доступ к ним открыт.','feature-notice'));
    body.append(node('p','Разработка использует отдельный API-бюджет. Результат — черновик PR для проверки. Автоматической публикации сайта нет.','feature-help'));
    const create=form([['name','Название работы'],['allowed_paths','Где можно менять код','textarea'],['max_steps','Максимум шагов','number'],['max_files','Максимум файлов','number']],
      'Создать работу',async data=>{
        await request('developer/autopilot/missions',{method:'POST',data:{...data,project_id:project.id,
          allowed_paths:data.allowed_paths.split('\n').map(x=>x.trim()).filter(Boolean),blocked_paths:[]}});
        await refresh();
      },{max_steps:5,max_files:5});
    create.querySelector('[type=submit]').disabled=!permits('it_autopilot')||!readiness.worker_ready&&!(readiness.enabled&&readiness.coding_enabled);
    if(!permits('it_autopilot'))upgradeHint(body,'Pro');
    create.elements.allowed_paths.placeholder='Например: src/ или services/chat.py — по одному пути на строку';
    create.elements.allowed_paths.closest('label').append(node('small','Укажи конкретные папки или файлы. Остальной код останется вне разрешённой области.'));
    const advanced=node('details',undefined,'feature-advanced');advanced.append(node('summary','Дополнительные ограничения'));
    create.insertBefore(advanced,create.querySelector('[type=submit]'));
    for(const name of ['max_steps','max_files'])advanced.append(create.elements[name].closest('label'));
    create.elements.max_steps.min=1;create.elements.max_steps.max=5;
    create.elements.max_files.min=1;create.elements.max_files.max=12;
    advanced.addEventListener('invalid',()=>{advanced.open=true;},true);
    body.append(create);
    actions(body,[['Обновить работы',()=>refresh()]]);
    const list=node('div');body.append(list);
    async function refresh(){
      const data=await request('developer/autopilot/missions');if(!live())return;
      list.replaceChildren();
      const missions=(data.missions||[]).filter(m=>String(m.project_id)===String(project.id));
      if(!missions.length)list.append(node('p','Работ пока нет. Создай работу, добавь задачу и запусти очередь, когда всё проверишь.','feature-empty'));
      for(const mission of missions){
        const id=mission.mission_id||mission.id,card=node('article',undefined,'feature-card');
        card.append(node('h3',mission.name||'Работа над проектом'),node('small',statuses[mission.status]||mission.status));
        const controls=node('div',undefined,'feature-actions');
        const active=mission.status==='active';
        const toggle=button(active?'Приостановить':'Запустить очередь',()=>run(toggle,async()=>{
          await request(`developer/autopilot/missions/${id}/${active?'pause':'activate'}`,{method:'POST'});await refresh();
        }));toggle.disabled=!active&&(!readiness.worker_ready||!permits('it_autopilot'));controls.append(toggle);card.append(controls);
        const taskForm=form([['instruction','Что нужно сделать','textarea']],'Добавить задачу',async data=>{
          if(!live())return;
          await request('developer/autopilot/missions/'+encodeURIComponent(id)+'/tasks',{method:'POST',data:{...data,priority:0,client_request_id:crypto.randomUUID()}});await refresh();
        });
        if(mountRoleDraft&&mission.status==='paused')mountRoleDraft(taskForm,{element:node,button,locale:uiLocale()});
        taskForm.querySelector('[type=submit]').disabled=!permits('it_autopilot');
        card.append(taskForm);
        if(mountScreenshotTaskDraft&&mission.status==='paused')mountScreenshotTaskDraft(card,taskForm,{element:node,button,locale:uiLocale(),signal});
        const tasks=await request(`developer/autopilot/missions/${id}/tasks`);if(!live())return;
        for(const task of tasks.tasks||[]){
          const row=node('div',undefined,'feature-card');row.append(node('p',task.instruction||task.title||'Задача'),node('small',statuses[task.status]||task.status));
          if(['queued','pending','running','claimed'].includes(task.status))actions(row,[['Отменить задачу',async()=>{await request(`developer/autopilot/tasks/${task.task_id||task.id}/cancel`,{method:'POST'});await refresh();}]]);
          card.append(row);
        }
        const runs=node('div');
        actions(card,[['Результаты и проверки',async()=>{
          const result=await request(`developer/autopilot/missions/${id}/runs`);if(!live())return;
          runs.replaceChildren();if(!result.runs?.length)runs.append(node('p','Запусков пока нет.'));
          for(const attempt of result.runs||[]){
            const runId=attempt.run_id||attempt.id,entry=node('article',undefined,'feature-card');
            entry.append(node('strong',statuses[attempt.status]||attempt.status));
            const pr=attempt.pull_request_url||attempt.result?.pull_request?.url;
            try{const url=new URL(pr);if(url.protocol==='https:'&&url.hostname==='github.com'&&url.pathname.startsWith('/'+project.repository_full_name+'/pull/')){
              const link=node('a','Открыть Pull Request');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';entry.append(link);
            }}catch{}
            const evidence=node('div');
            actions(entry,['ci','reviews','merge-policy'].map((key,index)=>[['Проверки CI','Ревью','Условия слияния'][index],async()=>{
              const value=await request(`developer/autopilot/runs/${runId}/${key}`);if(live())evidence.replaceChildren(display(value));
            }]));entry.append(evidence);runs.append(entry);
          }
        }]]);card.append(runs);list.append(card);
      }
    }
    await refresh();
  }
  async function taskHub(body,draft) {
    body.replaceChildren(button('Создать документ, таблицу или презентацию',()=>open('workbench')));
    const ticket=epoch,tabs=node('div',undefined,'feature-tabs task-tabs'),panel=node('div');body.append(tabs,panel);
    let version=0,unsubscribe=()=>{},missionView=null;
    cleanup=()=>{unsubscribe();missionView?.abort();};
    async function select(key){
      unsubscribe();unsubscribe=()=>{};missionView?.abort();
      const current=++version;tabs.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===key)));
      const mount=node('div');panel.replaceChildren(mount);
      if(key==='missions'){
        if(!missionClient)return;
        missionView=new AbortController();
        await mountMissionList(mount,{client:missionClient,signal:missionView.signal,toast,prepare:prepareMissionChat,selectedId:draft.missionId,saveArtifact:async value=>{const account=secretaryAccount();if(ticket!==epoch||!account||notebook.account!==account)throw new DOMException('Account changed','AbortError');return notebook.save({...value,kind:'note',tags:['Документ VELIA']});},remind:remindMission,openProject:id=>open('projects',{projectId:id}),openChat:source=>openPulseResource({kind:'chat',id:source.chat_id})});return;
      }
      if(key==='schedules'){
        mount.append(node('p','Загрузка…','feature-empty'));
        try{await schedules(mount,draft);}catch(e){if(e.name!=='AbortError'&&ticket===epoch&&current===version)mount.replaceChildren(node('p',e.message,'feature-notice'),button('Повторить',()=>select(key)));}
        return;
      }
      const state=taskState();
      if(!state){mount.append(node('p','Фоновые поручения сейчас недоступны для этого аккаунта. Расписания можно проверить в соседней вкладке.','feature-empty'));return;}
      const list=node('div');
      mount.append(button('Поставить задачу в чате',prepareTask),list);
      const render=()=>{
        if(ticket!==epoch||current!==version||!signedIn())return;
        list.replaceChildren();
        const waiting=job=>['queued','running'].includes(job.status)||!!job.user_action_required;
        const availability=state.status?.()||{loaded:true,failed:false};
        if(availability.failed)list.append(node('p','Не удалось обновить задачи. Показано последнее известное состояние.','feature-notice'),button('Повторить загрузку',()=>state.poll()));
        else if(!availability.loaded)list.append(node('p','Загрузка поручений…','feature-empty'));
        const jobs=state.list().filter(job=>!job.resumed&&(key==='active'?waiting(job):!waiting(job)));
        if(!jobs.length&&availability.loaded)list.append(node('p',key==='active'?'Сейчас нет выполняемых поручений. Поставь задачу в чате — здесь появится её состояние.':'Здесь появятся результаты завершённых поручений.','feature-empty'));
        for(const job of jobs){
          const card=node('article',undefined,'feature-card');
          const status=job.user_action_required?'Нужно действие в браузере':({queued:'В очереди',running:'Выполняется',completed:'Готово',error:'Не удалось выполнить',cancelled:'Отменено'})[job.status]||'Проверяю состояние';
          card.append(node('h3',job.title||'Поручение'),node('small',`${job.model==='pro'?'PRO':'Quantum'}${job.agent?' + Agent':''} · ${status}`));
          if(job.notes?.length)card.append(node('p','Уточнение: '+job.notes.at(-1)));
          if(job.error)card.append(node('p',apiError(job.error),'feature-notice'));
          actions(card,[[job.status==='completed'&&!job.user_action_required?'Открыть результат':'Открыть диалог',()=>{if(job.user_action_required)state.reveal?.(job.id);return openConversation({id:job.conversation_id});}],
            ...(['queued','running'].includes(job.status)?[['Отменить',()=>state.cancel(job)]]:[])]);
          list.append(card);
        }
      };
      unsubscribe=state.subscribe(render);render();
      // Reuse the chat's existing owner-scoped poller; no second polling loop.
      await state.poll();
    }
    for(const [key,title] of [['missions','Мои поручения'],['active','В работе'],['schedules','По расписанию'],['finished','Готовые']]){
      const b=button(title,()=>select(key));b.dataset.tab=key;tabs.append(b);
    }
    await select(draft.instruction?'schedules':draft.tab||'missions');
  }
  async function schedules(body,draft) {
    const [status,core]=await Promise.all([call('agent/schedules/status'),call('agent/status')]);
    const ready=!!status.enabled&&!!core.enabled;
    body.append(node('p',ready ? 'Планировщик включён. Новые расписания создаются на паузе — включи их, когда всё проверишь.' : 'Фоновые задачи сейчас отключены на сервере. Расписание нельзя запустить, пока исполнитель не включён.', 'feature-notice'));
    body.append(node('p','Выбери конкретное действие. Этот раздел пока не запускает произвольные браузерные поручения и не отправляет уведомления.', 'feature-help'));
    if(!ready)return;
    const available=new Set((core.tools||[]).filter(t=>t.enabled!==false).map(t=>t.name));
    const templates=[['velia.tasks.list','Обзор моих задач'],['velia.tasks.create_draft','Создать черновик задачи']].filter(([key])=>available.has(key));
    if(available.has('google.calendar.events.list')){const calendar=await call('agent/connectors/google-calendar/status');if(calendar.connected)templates.push(['google.calendar.events.list','События календаря на ближайшие 7 дней']);}
    const list=node('div');
    const monthly=status.supported_kinds?.includes('monthly')===true;
    const calendarConstraints=status.calendar_constraints===true;
    const cadenceOptions=[['daily','Ежедневно'],['weekly','Еженедельно'],...(monthly?[['monthly','Ежемесячно']]:[])];
    const weekdays=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'].map((t,i)=>[String(i),t]);
    const cadenceFields=(interval=false)=>[
      ['kind','Повторять','select',[...cadenceOptions,...(interval?[['interval_hours','Через интервал']]:[])]],
      ['time','Время','time'],
      ['weekday','День недели','select',weekdays],
      ...(calendarConstraints?[['weekdays','Другие дни недели (необязательно)','multi',weekdays]]:[]),
      ...(monthly?[
        ['monthlyMode','Правило месяца','select',[['date','Число или последний день'],['weekday','День недели по порядку']]],
        ['monthday','Число месяца','select',[...Array.from({length:31},(_,i)=>[String(i+1),String(i+1)]),['-1','Последний день']]],
        ['ordinal','Порядковый номер','select',[['1','Первый'],['2','Второй'],['3','Третий'],['4','Четвёртый'],['5','Пятый'],['-1','Последний']]],
      ]:[]),
      ...(calendarConstraints?[['until','Повторять до (включительно)','date'],['exclude_dates','Пропустить даты (ГГГГ-ММ-ДД через запятую)','textarea']]:[]),
      ...(interval?[['hours','Интервал, часов','number']]:[]),
      ['timezone','Часовой пояс IANA'],
    ];
    const setCadenceVisibility=f=>{
      const kind=f.elements.kind.value, ordinal=f.elements.monthlyMode?.value==='weekday';
      for(const [key,visible] of [['time',kind!=='interval_hours'],['weekday',kind==='weekly'||(kind==='monthly'&&ordinal)],['weekdays',kind==='weekly'],['monthlyMode',kind==='monthly'],['monthday',kind==='monthly'&&!ordinal],['ordinal',kind==='monthly'&&ordinal],['until',kind!=='interval_hours'],['exclude_dates',kind!=='interval_hours'],['hours',kind==='interval_hours']]){
        const input=f.elements[key];if(!input)continue;input.closest('label').hidden=!visible;input.disabled=!visible;
        if(key==='until'||key==='exclude_dates')input.required=false;
      }
    };
    const recurrenceDraft=d=>({...d,weekdays:d.kind==='weekly'&&d.weekdays?.length?[d.weekday,...d.weekdays]:undefined,until:d.kind==='interval_hours'?'':d.until,exclude_dates:d.kind==='interval_hours'?'':d.exclude_dates});
    if(calendarConstraints)body.append(node('p','Время сохраняется по указанному часовому поясу. При переводе часов отсутствующее время пропускается, повторяющееся выполняется один раз. Если числа или пятого дня в месяце нет, месяц пропускается.','feature-help'));
    const calendarAvailable=templates.some(([key])=>key==='google.calendar.events.list');
    if(!permits('scheduled_tasks'))upgradeHint(body,'Plus');
    if(permits('scheduled_tasks')&&draft.automation){
      const a=draft.automation,taskAvailable=templates.some(([key])=>key==='velia.tasks.list');
      const box=node('article',undefined,'feature-card');
      box.append(node('h3','Предложение расписания'),node('p','Это черновик. Сводка сохраняется в результатах расписания; ничего не отправляется и не меняется автоматически.'));
      if(a.unsupported.includes('mail'))box.append(node('p','Gmail пока нельзя читать автоматически по расписанию. Почта не будет включена.','feature-notice'));
      box.append(node('p','Результат содержит черновик плана: события с известным временем и ещё не выполненные задачи отдельно. Велия не назначает сроки самостоятельно.','feature-help'));
      if(a.tasks&&!taskAvailable)box.append(node('p','Список сохранённых черновиков задач сейчас недоступен.','feature-notice'));
      if(a.calendar&&!calendarAvailable)box.append(node('p','Google Календарь не подключён к планировщику.','feature-notice'),button('Открыть подключения',()=>open('plugins')));
      if((a.kind==='monthly'&&!monthly)||((a.until||a.exclude_dates?.length||a.weekdays?.length>1)&&!calendarConstraints)){
        box.append(node('p','Этот вариант расписания пока не поддерживается сервером. Черновик не будет упрощён без твоего согласия.','feature-notice'));
      }else if(a.tasks&&taskAvailable||a.calendar&&calendarAvailable){
        const fields=[['instruction','Название'],...cadenceFields()];
        if(taskAvailable)fields.push(['tasks','Сохранённые черновики задач (до 50)','checkbox']);
        if(calendarAvailable)fields.push(['calendar','Календарь на ближайшие 7 дней (до 20)','checkbox']);
        const f=form(fields,'Создать расписание на паузе',async d=>{
          const data=personalSchedulePayload(recurrenceDraft(d),{taskAvailable,calendarAvailable,calendarConstraints,monthly});
          await call('agent/schedules',{method:'POST',data});box.remove();await refresh();
        },{...a,weekday:String(a.weekdays?.[0]??a.weekday),weekdays:(a.weekdays||[]).slice(1).map(String),monthlyMode:a.ordinal!=null?'weekday':'date',monthday:String(a.monthday??1),ordinal:String(a.ordinal??1),exclude_dates:(a.exclude_dates||[]).join(', '),tasks:a.tasks&&taskAvailable,calendar:a.calendar&&calendarAvailable});
        const update=()=>setCadenceVisibility(f);
        f.elements.kind.onchange=update;if(f.elements.monthlyMode)f.elements.monthlyMode.onchange=update;update();box.append(f);
      }else box.append(node('p','Ни один из выбранных источников нельзя использовать автоматически. Расписание не создано.','feature-empty'));
      body.append(box);
    } else if(permits('scheduled_tasks')&&draft.secretaryCalendar&&!calendarAvailable) {
      body.append(node('p','Календарь недоступен для расписания. Проверь подключение Google в настройках.','feature-notice'),
        button('Открыть подключения',()=>open('plugins')));
    }
    if(!permits('scheduled_tasks')||draft.automation){ /* reviewed form or locked */ }
    else if(templates.length&&(!draft.secretaryCalendar||calendarAvailable)) {
      const f=form([['instruction','Название задачи'],['template','Что выполнять','select',templates],['notes','Описание черновика','textarea'],...cadenceFields(true)], 'Создать расписание',async d=>{
        const schedule=calendarScheduleSpec(recurrenceDraft(d),{calendarConstraints,monthly});
        const argumentsFor=d.template==='velia.tasks.create_draft'?{title:d.instruction,notes:d.notes}:d.template==='velia.tasks.list'?{limit:50}:{max_results:20};
        await call('agent/schedules',{method:'POST',data:{instruction:d.instruction,timezone:d.timezone,schedule,actions:[{tool_name:d.template,arguments:argumentsFor}]}});await refresh();
      },{instruction:draft.secretaryCalendar?'Брифинг к встречам':draft.instruction||'',template:draft.secretaryCalendar?'google.calendar.events.list':draft.instruction?'velia.tasks.create_draft':templates[0][0],time:'09:00',hours:24,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'});
      const kind=f.elements.kind,template=f.elements.template;
      const update=()=>{setCadenceVisibility(f);f.elements.notes.closest('label').hidden=template.value!=='velia.tasks.create_draft';f.elements.notes.disabled=template.value!=='velia.tasks.create_draft';};
      f.elements.hours.min=1;f.elements.hours.max=168;kind.onchange=update;template.onchange=update;if(f.elements.monthlyMode)f.elements.monthlyMode.onchange=update;update();body.append(f);
    } else body.append(node('p','Нет доступных действий для расписания.','feature-empty'));
    body.append(list);
    const when=(value,timezone)=>{if(!value)return '—';const raw=String(value);const date=new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(raw)?raw:raw+'Z');if(Number.isNaN(date.valueOf()))return '—';try{return date.toLocaleString(undefined,{timeZone:timezone});}catch{return date.toISOString();}};
    const detail=async(s,card)=>{
      const r=await call('agent/schedules/'+s.schedule_id),item=r.schedule;card.replaceChildren(node('h3',item.instruction),node('small',item.enabled?'Включено':'На паузе'),node('p',calendarScheduleLabel(item.schedule)+' · '+item.timezone),node('p','Следующий запуск: '+when(item.next_run_at,item.timezone)),node('p','Последний запуск: '+when(item.last_run_at,item.timezone)));
      if(item.error_code)card.append(node('p','Последний запуск завершился ошибкой: '+item.error_code,'feature-notice'));
      actions(card,[...(item.enabled||permits('scheduled_tasks')?[[item.enabled?'Приостановить':'Включить',async()=>{await call(`agent/schedules/${s.schedule_id}/${item.enabled?'disable':'enable'}`,{method:'POST'});await refresh();}]]:[]),['Обновить',()=>detail(s,card)],['Удалить расписание',async()=>{if(!confirm('Удалить расписание?'))return;await call('agent/schedules/'+s.schedule_id,{method:'DELETE'});await refresh();}]]);
      if(item.last_job_id){const out=node('div');card.append(out);await jobView(item.last_job_id,out,item.timezone);}
    };
    async function jobView(id,out,timezone){const r=await call('agent/jobs/'+id),job=r.job;out.replaceChildren(node('h4','Последний результат'),node('p',statuses[job.status]||job.status));
      const review=scheduledReview(job);
      if(review){
        const plan=node('article',undefined,'feature-card');
        plan.append(node('h4','Черновик плана для проверки'));
        if(review.events!==null){
          plan.append(node('strong','События календаря · ближайшие 7 дней'));
          for(const event of review.events){
            let when=event.start;
            if(/T/.test(when)){try{const dt=new Date(when);if(!Number.isNaN(+dt))when=dt.toLocaleString(undefined,{timeZone:timezone,dateStyle:'medium',timeStyle:'short'});}catch{}}
            plan.append(node('p',[when,event.title].filter(Boolean).join(' · ')));
          }
          if(!review.events.length)plan.append(node('p','Событий в полученной выборке нет.'));
        }
        if(review.tasks!==null){
          plan.append(node('strong','Не выполнено · сохранённые черновики задач'));
          for(const task of review.tasks)plan.append(node('p',task.title));
          if(!review.tasks.length)plan.append(node('p','В полученной выборке нет открытых черновиков.'));
        }
        if(review.missing.length)plan.append(node('p','Часть источников не вернула данные. Проверь статус запуска.','feature-notice'));
        if(review.limited.length)plan.append(node('p','Выборка ограничена. Могут быть дополнительные события или задачи.','feature-help'));
        out.append(plan);
      }
      for(const a of job.actions||[]){const item=node('div',undefined,'feature-card');if(!review||a.error_code)item.append(display(a.result||a.arguments));if(a.error_code)item.append(node('p',a.error_code,'feature-notice'));if(a.status==='awaiting_approval')actions(item,[['Подтвердить действие',async()=>{await call(`agent/jobs/${id}/actions/${a.action_id}/approve`,{method:'POST'});await jobView(id,out,timezone);}],['Отклонить',async()=>{await call(`agent/jobs/${id}/actions/${a.action_id}/reject`,{method:'POST'});await jobView(id,out,timezone);}]]);out.append(item);}
      if(job.status==='planned')actions(out,[['Выполнить подтверждённое',async()=>{await call(`agent/jobs/${id}/run`,{method:'POST'});await jobView(id,out,timezone);}]]);
    }
    async function refresh(){const r=await call('agent/schedules');list.replaceChildren();if(!r.schedules?.length)list.append(node('div','Расписаний пока нет. Создай первое с помощью формы выше.','feature-empty'));for(const item of r.schedules||[]){const card=node('article',undefined,'feature-card');list.append(card);await detail(item,card);}}
    await refresh();
  }
  const symbols=['<path d="m12 3 9 9-9 9-9-9z"/>','<rect x="3" y="5" width="18" height="15" rx="2"/><path d="M3 10h18M8 5V3"/>','<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>','<path d="M12 4v16M4 12h16"/>','<rect x="4" y="7" width="16" height="14" rx="4"/><path d="M12 3v4M8 12h1m6 0h1M8 17h8"/>','<path d="m12 3 8 4v6c0 4-8 8-8 8s-8-4-8-8V7zM9 12l2 2 4-4"/>','<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="6"/><path d="M12 9v3l2 2"/>','<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>','<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12h8m-4-4v8"/>','<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>','<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3"/>'];
  for (const [index,[key,title]] of SECTIONS.entries()) {if(key==='studio')continue;if(index===1||key==='profile')nav.append(node('span',index===1?'РАБОЧЕЕ ПРОСТРАНСТВО':'НАСТРОЙКИ','feature-nav-heading')); const b=button(key==='tutor'?tutorCopy(tutorLocale()).title:title,()=>open(key)); b.dataset.section=key;const originalIndex=SECTIONS.filter(([id])=>!['notes','map','pulse','memory','guardian','secretary','shared','company','tutor','finance','deepalpha','it-studio'].includes(id)).findIndex(([id])=>id===key);const icon=node('span',undefined,'feature-nav-icon');icon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'+(key==='it-studio' ? '<path d="m8 6-5 6 5 6m8-12 5 6-5 6M14 4l-4 16"/>' : key==='company' ? '<path d="M3 21h18M5 21V6h8v15m0-11h6v11M8 9h2m-2 4h2m-2 4h2m6-3h1m-1 3h1"/>' : key==='deepalpha' ? '<path d="M4 5v14h16M7 14l4-4 3 2 5-6"/>' : key==='finance' ? '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M15 15h3"/>' : key==='tutor' ? '<path d="M3 5h6a3 3 0 0 1 3 3v13a3 3 0 0 0-3-3H3zM21 5h-6a3 3 0 0 0-3 3v13a3 3 0 0 1 3-3h6z"/>' : key==='shared' ? '<circle cx="9" cy="7" r="3"/><path d="M3 19v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2M17 4a3 3 0 0 1 0 6m1 3a4 4 0 0 1 3 4v2"/>' : key==='secretary' ? '<rect x="3" y="5" width="18" height="15" rx="2"/><path d="M8 3v4M16 3v4M8 12h8M8 16h5"/>' : key==='memory' ? '<circle cx="6" cy="6" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="12" cy="18" r="3"/><path d="M9 6h6M7 9l4 6m6-6-4 6"/>' : key==='pulse' ? '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>' : key==='notes' ? '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>' : key==='map' ? '<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2zM9 3v16M15 5v16"/>' : key==='guardian' ? '<path d="M12 2l9 4v6c0 6-4 9-9 11-5-2-9-5-9-11V6zM8 12l3 3 5-6"/>' : key==='agentix' ? '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>' : symbols[originalIndex>5?originalIndex-1:originalIndex] || '<path d="M9 3h6v10a3 3 0 0 1-6 0zM5 11v2a7 7 0 0 0 14 0M12 20v2"/>')+'</svg>';icon.setAttribute('aria-hidden','true');b.prepend(icon);nav.append(b);}
  const clearMedicalData=()=>{symptomEntries=[];medicalVisitRows=[];for(const key of Object.keys(visitNotes))visitNotes[key]='';};
  return {mountTopic,close,open,clearMedicalData};
}

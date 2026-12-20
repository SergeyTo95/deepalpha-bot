const LIMIT=1024*1024;
const MAX_CASES=12000;
const suiteNames=new Set(['testsuite','testsuites']);
const commitKeys=new Set(['velia.commit_sha','git.commit.sha','git.commit','commit_sha']);
const sha=value=>typeof value==='string'&&/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/iu.test(value.trim())?value.trim().toLowerCase():'';
const invalid=()=>{throw new TypeError('invalid_junit');};
const children=node=>Array.from(node.children||[]);

export function readLocalJunit(text,parser=new DOMParser()){
 if(typeof text!=='string'||!text.trim()||text.length>LIMIT||new TextEncoder().encode(text).length>LIMIT||/<!\s*(?:DOCTYPE|ENTITY)\b/iu.test(text))return invalid();
 const doc=parser.parseFromString(text,'application/xml'), root=doc.documentElement;
 if(!root||doc.getElementsByTagName('parsererror').length||!suiteNames.has(root.localName)||root.namespaceURI)return invalid();
 const revisions=new Set(), counts={passed:0,failed:0,errors:0,skipped:0,unknown:0,total:0};
 let invalidRef=false, suites=0;
 const add=value=>{const valid=sha(value);if(valid)revisions.add(valid);else invalidRef=true;};
 const queue=[root];
 while(queue.length){
  const current=queue.pop();
  if(++suites>4000)return invalid();
  if(current.hasAttribute('commit_sha'))add(current.getAttribute('commit_sha'));
  for(const node of children(current)){
   if(node.namespaceURI)continue;
   if(suiteNames.has(node.localName)){queue.push(node);continue;}
   if(node.localName==='properties'){
    for(const prop of children(node))if(!prop.namespaceURI&&prop.localName==='property'&&commitKeys.has(prop.getAttribute('name')))add(prop.getAttribute('value')??prop.textContent);
   }else if(node.localName==='testcase'){
    if(++counts.total>MAX_CASES)return invalid();
    const markers=new Set(children(node).filter(e=>!e.namespaceURI).map(e=>e.localName));
    const status=(node.getAttribute('status')??'').trim().toLowerCase();
    const result=(node.getAttribute('result')??'').trim().toLowerCase();
    if(markers.has('error')||status==='error')counts.errors++;
    else if(markers.has('failure')||['failed','failure'].includes(status)||result==='failed')counts.failed++;
    else if(markers.has('skipped')||markers.has('disabled')||['notrun','skipped','disabled'].includes(status)||['skipped','suppressed'].includes(result))counts.skipped++;
    else if((status&&!['run','passed','pass','success','completed'].includes(status))||(result&&!['completed','passed','pass','success'].includes(result)))counts.unknown++;
    else counts.passed++;
   }
  }
 }
 if(!counts.total)return invalid();
 let inconsistent=false;
 for(const [key,value] of Object.entries({tests:counts.total,failures:counts.failed,errors:counts.errors,skipped:counts.skipped})){
  const declared=root.getAttribute(key);
  if(declared!==null&&(!/^\d+$/u.test(declared)||Number(declared)!==value))inconsistent=true;
 }
 return {counts,revision:revisions.size===1&&!invalidRef?[...revisions][0]:'',conflicting:revisions.size>1||invalidRef,inconsistent};
}
export function localJunitMatch(result,expected){
 const desired=sha(expected);
 if(result?.conflicting)return 'conflicting';
 if(!result?.revision||!desired)return 'unconfirmed';
 return result.revision===desired?'matches':'different';
}
export function mountLocalJunit(root,{element,button,locale,signal}){
 const t=(ru,en)=>locale==='ru'?ru:en;
 const file=element('input'), expected=element('input'), status=element('p',undefined,'field-hint');
 const output=element('div');status.setAttribute('role','status');
 file.type='file';file.accept='.xml,text/xml,application/xml';
 expected.type='text';expected.maxLength=64;expected.autocomplete='off';expected.spellcheck=false;
 expected.placeholder=t('Полный SHA из git rev-parse HEAD','Full SHA from git rev-parse HEAD');
 const field=(label,input)=>{const node=element('label',undefined,'feature-input');node.append(element('span',label),input);return node;};
 let revision=0,result=null;
 function show(){
  output.replaceChildren();if(!result)return;
  const text={
   matches:t('Коммит в файле совпадает с указанным.','The file commit matches the supplied commit.'),
   different:t('Коммиты не совпадают. Не засчитывается для этой версии.','Commit mismatch. Does not count for this revision.'),
   unconfirmed:t('Коммит не подтверждён: укажи полный SHA, а файл должен содержать SHA прогона.','Commit unconfirmed: supply a full SHA and a report with a run SHA.'),
   conflicting:t('В отчёте указаны разные или неверные коммиты. Результат не засчитывается.','Conflicting or invalid commit identifiers in the report. Result does not count.'),
  };
  const n=result.counts;
  output.append(element('p',text[localJunitMatch(result,expected.value)]),
   element('p',t('Всего: '+n.total+' · прошли: '+n.passed+' · провалены: '+n.failed+' · ошибки: '+n.errors+' · пропущены: '+n.skipped,
    'Total: '+n.total+' · passed: '+n.passed+' · failed: '+n.failed+' · errors: '+n.errors+' · skipped: '+n.skipped)));
  if(n.unknown||result.inconsistent)output.append(element('p',t('Часть статусов неизвестна или сводка не совпадает с тестами. Не считай отчёт успешным.',
    'Some statuses are unknown or totals disagree. Do not treat the report as passing.'),'feature-notice'));
  if(result.revision)output.append(element('p',t('Коммит отчёта: ','Report commit: ')+result.revision.slice(0,12),'field-hint'));
 }
 function clear(){++revision;result=null;file.value='';status.textContent='';output.replaceChildren();}
 expected.addEventListener('input',show);
 file.addEventListener('change',async()=>{
  const selected=file.files?.[0], stamp=++revision;
  file.value='';result=null;show();if(!selected)return;
  status.textContent=t('Читаю отчёт…','Reading report…');
  try{
   if(selected.size>LIMIT)invalid();
   const xml=await selected.text();
   if(signal.aborted||stamp!==revision)return;
   result=readLocalJunit(xml);status.textContent='';show();
  }catch{if(!signal.aborted&&stamp===revision)status.textContent=t('Нужен отчёт JUnit XML с тестами, до 1 МБ.','Choose a JUnit XML report with test cases, up to 1 MB.');}
 });
 signal.addEventListener('abort',()=>{clear();expected.value='';},{once:true});
 root.replaceChildren(element('p',t('Работает без GitHub Actions. XML остаётся в браузере. Это локальное свидетельство, а не подтверждение CI или разрешение на слияние.',
  'Works without GitHub Actions. The file stays in this browser. This is local evidence, not a trusted CI or merge approval.'),'feature-help'),
  field(t('Открыть JUnit XML','Open JUnit XML'),file),field(t('Ожидаемый коммит (SHA)','Expected commit SHA'),expected),
  button(t('Очистить отчёт','Clear report'),clear),status,output);
}

const sha = s=>typeof s==='string'&&/^[0-9a-f]{40}$/iu.test(s)?s.toLowerCase():'';
const positive=n=>Number.isSafeInteger(n)&&n>0;
const pending=new Set(['dispatching','requested','waiting','pending','queued','in_progress']);
export function testEvidence(pr,run){
 const current=sha(pr?.head_sha),tested=sha(run?.head_sha);
 if(!tested||!current)return 'unknown';
 if(tested!==current)return 'other';
 if(pending.has(run.status))return 'pending';
 if(run.status==='completed')return run.conclusion==='success'?'passed':'notPassed';
 return 'unknown';
}
export function reviewEvidence(pr,reviews){
 if(!sha(pr?.head_sha)||!sha(pr?.base_sha)||!Array.isArray(reviews))return {state:'unknown'};
 const candidate=reviews.find(r=>r?.pull_number===pr.number);
 if(!candidate)return {state:'unknown'};
 if(candidate.status==='stale'||sha(candidate.head_sha)!==sha(pr.head_sha)||sha(candidate.base_sha)!==sha(pr.base_sha))return {state:'other'};
 if(pending.has(candidate.status))return {state:'pending'};
 const data=candidate.report;
 if(!['completed','published'].includes(candidate.status)||!positive(data?.reviewed_files)||!Array.isArray(data.findings)||!Array.isArray(data.skipped))return {state:'unknown'};
 return {state:'checked',findings:data.findings.length,skipped:data.skipped.length};
}
export function mountMergeReadiness(host,{project,element,button,locale,request,signal,reviewEnabled}) {
 const t=(ru,en)=>locale==='ru'?ru:en;
 const status=element('p',undefined,'field-hint');status.setAttribute('role','status');
 const label=element('label',undefined,'feature-input'),pick=element('select'),result=element('div');
 label.append(element('span',t('Открытый PR','Open pull request')),pick);label.hidden=true;
 const refresh=button(t('Обновить проверки','Refresh checks'),()=>load());
 host.replaceChildren(element('p',t('Сверяет последний доступный тестовый запуск и отчёт Велии с версией PR. Полный список обязательных проверок смотри в GitHub.',
  'Compares the latest available test run and VELIA review with the PR revision. See GitHub for all required checks.'),'feature-help'),label,refresh,status,result);
 const root='developer/projects/'+encodeURIComponent(project.id);
 let pulls=[],run=null,reviews=null,selected='';
 const get=path=>request(root+path,{signal});
 function render(){
  result.replaceChildren();
  const pr=pulls.find(p=>String(p.number)===pick.value);if(!pr)return;
  selected=pick.value;
  const outcomes={
   passed:t('Тесты прошли на текущем коммите.','Tests passed on the current commit.'),
   other:t('Последний тестовый запуск относится к другому коммиту. Этот коммит ещё не подтверждён.','The last test run was for a different commit. This commit is not confirmed.'),
   pending:t('Тесты для текущего коммита в очереди или выполняются.','Tests for this commit are queued or running.'),
   notPassed:t('Тестовый запуск для текущего коммита не прошёл.','The test run for this commit did not pass.'),
   unknown:t('Нет доступного результата тестов с подтверждённым коммитом.','No test result with a verified commit is available.'),
  };
  const evidence=reviewEvidence(pr,reviews);
  const review={
   checked:t('В отчёте Велии: '+evidence.findings+' замечаний, пропущено файлов: '+evidence.skipped+'.',
    'VELIA review: '+evidence.findings+' findings, '+evidence.skipped+' files skipped.'),
   other:t('Последний отчёт Велии относится к другой версии PR.','The last VELIA review belongs to a different PR revision.'),
   pending:t('Отчёт Велии по текущей версии ещё готовится.','VELIA review is in progress for this revision.'),
   unknown:reviewEnabled?t('Нет подтверждённого отчёта Велии для этой версии.','No VELIA review is confirmed for this revision.'):
    t('Ревью Велии недоступно. Замечания можно посмотреть в GitHub.','VELIA review is unavailable. Check GitHub for comments.'),
  };
  const head=sha(pr.head_sha);
  result.append(element('h4',head?t('Коммит ','Commit ')+head.slice(0,9):t('Коммит не подтверждён','Commit unconfirmed')),
   element('p',outcomes[testEvidence(pr,run)]),element('p',review[evidence.state]));
  const pieces=project.repository_full_name.split('/');
  if(pieces.length===2&&pieces.every(p=>/^[a-z0-9_.-]+$/iu.test(p)&&p!=='.'&&p!=='..')){
   const link=element('a',t('Все проверки в GitHub','All checks on GitHub'),'mission-file');
   link.href='https://github.com/'+pieces.map(encodeURIComponent).join('/')+'/pull/'+pr.number;
   link.target='_blank';link.rel='noopener noreferrer';result.append(link);
  }
 }
 pick.addEventListener('change',render);
 async function load(){
  if(signal.aborted||refresh.disabled)return;
  refresh.disabled=true;label.hidden=true;result.replaceChildren();status.textContent=t('Сверяю данные…','Checking evidence…');
  try{
   const [prs,tests,notes]=await Promise.allSettled([get('/pull-requests'),get('/test-runs'),reviewEnabled?get('/pr-reviews'):Promise.resolve(null)]);
   if(signal.aborted)return;
   if(prs.status!=='fulfilled'||!Array.isArray(prs.value?.pulls)){
    status.textContent=t('Не удалось загрузить открытые PR.','Could not load open pull requests.');return;
   }
   const seen=new Set();
   pulls=prs.value.pulls.slice(0,50).filter(p=>positive(p?.number)&&!seen.has(p.number)&&seen.add(p.number));
   run=tests.status==='fulfilled'?tests.value?.run:null;
   reviews=notes.status==='fulfilled'?notes.value?.reviews:null;
   if(!pulls.length){status.textContent=t('Открытых PR нет.','No open pull requests.');return;}
   pick.replaceChildren(...pulls.map(p=>{
    const option=element('option','#'+p.number+' '+String(p.title??'').slice(0,130));option.value=String(p.number);return option;
   }));
   pick.value=pulls.some(p=>String(p.number)===selected)?selected:String(pulls[0].number);
   label.hidden=false;status.textContent=tests.status==='rejected'||notes.status==='rejected'?t('Некоторые данные недоступны.','Some results are unavailable.'):'';
   render();
  }finally{if(!signal.aborted)refresh.disabled=false;}
 }
 return load();
}

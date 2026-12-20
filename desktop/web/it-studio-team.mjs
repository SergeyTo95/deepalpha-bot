/** Observe VELIA's existing Software Factory without starting an agent or changing GitHub. */
const copy = {
 architect:['Архитектор','Architect'], planner:['Планировщик','Planner'], designer:['Дизайнер','Designer'],
 backend:['Бэкенд','Backend'], frontend:['Фронтенд','Frontend'], android:['Разработчик Android','Android developer'],
 qa:['Тестировщик','QA'], security:['Безопасность','Security'], devops:['Инфраструктура','DevOps'],
 fullstack:['Фулстек','Full stack'], reviewer:['Ревьюер','Reviewer'],
};
const states = {
 running:['В работе','Running'], queued:['В очереди','Queued'], pending:['Ожидает','Pending'],
 blocked:['Заблокирован','Blocked'], review_ready:['Готов к ревью','Ready for review'], ready_for_review:['Готов к ревью','Ready for review'],
 failed:['Ошибка','Failed'], stopping:['Останавливается','Stopping'], stop_requested:['Запрошена остановка','Stop requested'],
 canceled:['Остановлен','Stopped'], cancelled:['Остановлен','Stopped'], stopped:['Остановлен','Stopped'],
 completed:['Завершён','Completed'], validating:['Проверяется','Validating'],
};
const validId = value => typeof value === 'string' && /^[a-zA-Z0-9_-]{1,100}$/u.test(value);
const array = value => Array.isArray(value) ? value : [];
export function studioWorkspaces(items, projectId) {
 const seen = new Set();
 return array(items).filter(item => {
  if (!validId(projectId) || !validId(item?.workspace_id) || seen.has(item.workspace_id)
      || !array(item.repositories).some(repository => repository?.project_id === projectId)) return false;
  seen.add(item.workspace_id); return true;
 }).slice(0,15);
}
export function studioExecutions(items, workspaceId, projectId) {
 return array(items).filter(item => validId(item?.execution_id) && item.workspace_id === workspaceId
  && validId(workspaceId) && validId(projectId)
  && array(item.plan?.tasks).some(task => task?.project_id === projectId)).slice(0,5);
}
export function mountStudioTeam(root,{element,button,locale,request,signal,projectId}) {
 const lang=locale==='ru'?0:1, t=(ru,en)=>lang?en:ru;
 const status=element('p',undefined,'field-hint'), label=element('label',undefined,'feature-input');
 const select=element('select'), body=element('div'), executionStatus=element('p',undefined,'field-hint'), executions=element('ul');
 status.setAttribute('role','status');executionStatus.setAttribute('role','status');
 label.append(element('span',t('Рабочая область','Workspace')),select);
 const loadRuns=button(t('Показать недавние запуски','Show recent runs'),()=>showExecutions());
 const refresh=button(t('Обновить состояние','Refresh status'),()=>load());
 const workspace=element('section');workspace.hidden=true;workspace.append(label,loadRuns,executionStatus,executions);
 root.replaceChildren(element('p',t('Кто может помочь и что уже выполняется. Здесь ничего не запускается и не расходуются токены.',
  'See the available roles and existing runs. This view does not start jobs or spend tokens.'),'feature-help'),refresh,status,body,workspace);
 let generation=0, runGeneration=0, choices=[];
 const clearRuns=()=>{++runGeneration; executions.replaceChildren(); executionStatus.textContent=''; loadRuns.disabled=false;};
 select.addEventListener('change',clearRuns);
 async function showExecutions(){
  const id=select.value, seq=++runGeneration;
  if(signal.aborted||!choices.some(item=>item.workspace_id===id))return;
  loadRuns.disabled=true;executions.replaceChildren();executionStatus.textContent=t('Загружаю…','Loading…');
  try{
   const data=await request('developer/factory/workspaces/'+encodeURIComponent(id)+'/executions?limit=5',{signal});
   if(signal.aborted||seq!==runGeneration)return;
   const rows=studioExecutions(data?.executions,id,projectId);
   executionStatus.textContent=rows.length?'':t('В последних пяти запусках этой области нет задач для репозитория.',
    'None of the latest five runs in this workspace had tasks for this repository.');
   for(const row of rows){
    const taskCount=row.plan.tasks.filter(task=>task?.project_id===projectId).length;
    const date=typeof row.updated_at==='string'?new Date(row.updated_at):null;
    const line=element('li');
    const state=Object.hasOwn(states,row.status)?states[row.status][lang]:t('Неизвестное состояние','Unknown status');
    line.append(element('strong',state),element('p',t('Задач для репозитория: ','Repository tasks: ')+taskCount
     +(date && Number.isFinite(date.valueOf())?' · '+new Intl.DateTimeFormat(lang?'en':'ru',{dateStyle:'short',timeStyle:'short'}).format(date):'')));
    executions.append(line);
   }
  }catch(error){
   if(!signal.aborted&&seq===runGeneration)executionStatus.textContent=t('Не удалось загрузить запуски. Повтори запрос.','Could not load runs. Try again.');
  }finally{if(!signal.aborted&&seq===runGeneration)loadRuns.disabled=false;}
 }
 async function load(){
  if(signal.aborted)return;
  const seq=++generation;
  refresh.disabled=true;workspace.hidden=true;choices=[];clearRuns();body.replaceChildren();
  status.textContent=t('Проверяю состояние команды…','Checking team status…');
  try{
   const [team, state]=await Promise.all([request('developer/factory/team',{signal}),request('developer/factory/status',{signal})]);
   if(signal.aborted||seq!==generation)return;
   const live=state?.enabled===true && team?.enabled===true && state?.rollout?.live_execution===true
    && state?.workspace_capabilities?.multi_repo_execution_enabled===true
    && state?.developer_enabled===true && state?.autopilot_enabled===true;
   status.textContent=live?t('Запуск командных задач разрешён для аккаунта.',
    'Your account is eligible to run team tasks.'):t('Запуск командных задач для аккаунта недоступен. Роли можно посмотреть.',
    'Team runs are not available for this account. You can still see the roles.');
   const roles=element('details'), list=element('ul'), seen=new Set();
   for(const item of array(team?.roles).slice(0,24)){
    if(!Object.hasOwn(copy,item?.id)||seen.has(item.id))continue;
    seen.add(item.id);
    const description=item.writes_code===true?t('Роль может готовить код','Can prepare code'):
     t('Роль без изменения кода','Does not edit code');
    list.append(element('li',copy[item.id][lang]+' · '+description));
   }
   if(seen.size){roles.append(element('summary',t('Роли команды','Team roles')),list);body.append(roles);}
   if(state?.enabled!==true)return;
   try{
    const response=await request('developer/factory/workspaces?limit=15',{signal});
    if(signal.aborted||seq!==generation)return;
    choices=studioWorkspaces(response?.workspaces,projectId);
    if(!choices.length){body.append(element('p',t('Для этого репозитория пока нет рабочей области в последних 15 областях.',
      'This repository is not in any of the latest 15 workspaces.'),'field-hint'));return;}
    select.replaceChildren();
    for(const item of choices){
     const option=element('option',String(item.title||item.workspace_id).slice(0,160));option.value=item.workspace_id;select.append(option);
    }
    workspace.hidden=false;
   }catch(error){
    if(!signal.aborted&&seq===generation)body.append(element('p',t('Рабочие области недоступны.','Workspaces are unavailable.'),'field-hint'));
   }
  }catch(error){
   if(!signal.aborted&&seq===generation)status.textContent=t('Состояние команды не подтверждено. Попробуй обновить.',
    'Team status could not be confirmed. Try refreshing.');
  }finally{if(!signal.aborted&&seq===generation)refresh.disabled=false;}
 }
 void load();
}

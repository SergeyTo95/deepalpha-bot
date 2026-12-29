// Provider-neutral, local-only publication planning. No provider SDK, upload, billing,
// credentials, background jobs, or publication side effects in this version.
const google=Object.freeze({
 id:'google-ai-studio',name:'Google AI Studio',mode:'manual-handoff',
 directPublish:false,requiresAccount:true,freeEligibility:'provider-determined',
 homepage:'https://aistudio.google.com/',documentation:'https://aistudio.google.com/docs/aistudio-deploying',
});
const manual=Object.freeze({
 id:'manual',name:'Manual hosting',mode:'manual-handoff',
 directPublish:false,requiresAccount:true,freeEligibility:'unknown',
});
export const PUBLICATION_PROVIDERS=Object.freeze([google,manual]);
const clean=(s,max)=>typeof s==='string'?s.trim().slice(0,max):'';
const kinds=new Set(['website','webapp']);
const validRepo=s=>typeof s==='string'&&/^[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/u.test(s)&&s.split('/').every(p=>p!=='.'&&p!=='..');
export function createPublicationPlan(input,project){
 const provider=PUBLICATION_PROVIDERS.find(p=>p.id===input?.provider);
 const goal=clean(input?.goal,1200),name=clean(input?.name,100);
 if(!provider||!kinds.has(input?.kind)||name.length<2||goal.length<10)return null;
 const source=project&&validRepo(project.repository_full_name)?{
  repository:project.repository_full_name,branch:clean(project.selected_branch,200)||null,
  // A selected branch is not an immutable revision.
  revision:null,
 }:null;
 return {
  schemaVersion:1,status:'draft',provider:provider.id,mode:provider.mode,
  name,goal,kind:input.kind,source,
  requirements:{database:input.kind==='webapp'&&input.database===true,authentication:input.kind==='webapp'&&input.authentication===true},
  policy:{account:'user-owned',billing:'no-paid-upgrade-without-approval',publication:'explicit-approval-required',credentials:'never-in-export'},
  stages:['plan','build','test','preview','review','confirm','provider-handoff','verify-live'],
 };
}
export function publicationBrief(plan,locale){
 if(!plan||plan.schemaVersion!==1||plan.status!=='draft')return '';
 const ru=locale==='ru',t=(a,b)=>ru?a:b;
 const adapter=PUBLICATION_PROVIDERS.find(p=>p.id===plan.provider);
 if(!adapter)return '';
 const lines=[
  t('Задача: подготовить приложение к публикации','Task: prepare an application for publication'),
  t('Название: ','Name: ')+plan.name,
  t('Цель: ','Goal: ')+plan.goal,
  t('Тип: ','Type: ')+(plan.kind==='website'?t('сайт','website'):t('веб-приложение','web application')),
  t('Хостинг: ','Hosting: ')+adapter.name,
  t('База данных: ','Database: ')+(plan.requirements.database?t('нужна','required'):t('не запрошена','not requested')),
  t('Авторизация: ','Authentication: ')+(plan.requirements.authentication?t('нужна','required'):t('не запрошена','not requested')),
 ];
 if(plan.source)lines.push(t('Разрешённый репозиторий: ','Authorized repository: ')+plan.source.repository,
  t('Ветка (не проверенный коммит): ','Branch (not a verified commit): ')+(plan.source.branch||t('не выбрана','not selected')));
 lines.push(
  t('1. Составь план, уточни требования и подготовь код в разрешённом проекте.','1. Plan, clarify requirements and prepare code in the authorized project.'),
  t('2. Проверь сборку, тесты, мобильный интерфейс и сценарии входа/хранения данных, если нужны. Зафиксируй точный SHA и реальные результаты; непроверенное пометь.','2. Check the build, tests, mobile layout and requested authentication/data flows. Record the exact SHA and real results; label unverified checks.'),
  t('3. Подготовь предпросмотр, инструкцию запуска, список необходимых переменных без значений, способы проверки и отката. Проверь права на код, зависимости и отсутствие секретов/личных данных в пакете.','3. Prepare a preview, run instructions, variable names without values, verification and rollback steps. Review code/dependency rights and ensure the package contains no secrets or personal data.'),
  t('4. Не передавай исходники, не подключай аккаунт и не публикуй без отдельного подтверждения. Не подключай платный тариф автоматически.','4. Do not transfer source, connect an account or publish without separate approval. Never automatically enable paid billing.'),
 );
 if(adapter.id===google.id)lines.push(t(
  'Google: перед публикацией проверь доступность Starter Tier в аккаунте пользователя, текущие квоты и совместимость приложения (Cloud Run, поддерживаемая БД и вход). Не обещай бесплатный доступ. Не используй неподтверждённый API; сейчас только ручной переход в AI Studio.',
  'Google: before publishing, verify Starter Tier eligibility in the user account, current quotas and app compatibility (Cloud Run, supported database and sign-in). Do not promise free access. Do not use an unverified API; currently only a manual AI Studio handoff.'));
 lines.push(t('5. После отдельного разрешения и реальной публикации проверь рабочий URL, HTTPS, основные сценарии и доступы. Не называй черновик опубликованным.','5. After separate approval and real publication, verify the live URL, HTTPS, key flows and access controls. Never call a draft published.'));
 return lines.join('\n');
}
export function mountPublication(host,{element,button,locale,signal,project}){
 const t=(ru,en)=>locale==='ru'?ru:en;
 const name=element('input'),goal=element('textarea'),kind=element('select'),provider=element('select');
 const database=element('input'),authentication=element('input'),options=element('div');
 const status=element('p',undefined,'field-hint'),output=element('textarea'),result=element('div');
 name.maxLength=100;name.type='text';name.autocomplete='off';goal.maxLength=1200;goal.rows=4;
 goal.placeholder=t('Например: сайт-портфолио со страницей контактов','Example: portfolio site with a contact page');
 for(const [value,label] of [['website',t('Сайт','Website')],['webapp',t('Веб-приложение','Web application')]]){
  const o=element('option',label);o.value=value;kind.append(o);
 }
 for(const p of PUBLICATION_PROVIDERS){
  const o=element('option',p.id==='manual'?t('Другой хостинг','Other hosting'):p.name);o.value=p.id;provider.append(o);
 }
 database.type=authentication.type='checkbox';output.readOnly=true;output.rows=10;status.setAttribute('role','status');
 function field(label,control){const n=element('label',undefined,'feature-input');n.append(element('span',label),control);return n;}
 options.append(field(t('База данных','Database'),database),field(t('Авторизация','Authentication'),authentication));
 const providerHelp=element('p',undefined,'feature-help'),actions=element('div',undefined,'feature-actions');
 const link=element('a',t('Открыть Google AI Studio','Open Google AI Studio'),'mission-file');
 link.href=google.homepage;link.target='_blank';link.rel='noopener noreferrer';
 const docs=element('a',t('Условия и квоты Google','Google terms and quotas'),'mission-file');
 docs.href=google.documentation;docs.target='_blank';docs.rel='noopener noreferrer';
 actions.append(link,docs);
 let plan=null;
 const reset=()=>{plan=null;output.value='';result.hidden=true;status.textContent='';};
 function refresh(){
  options.hidden=kind.value!=='webapp';
  actions.hidden=provider.value!==google.id;
  providerHelp.textContent=provider.value===google.id?t(
   'Пока только подготовка: прямой деплой из Велии недоступен. Google определяет право на бесплатный тариф в твоём аккаунте. Переход не передаёт код и не создаёт приложение.',
   'Preparation only: direct deployment from VELIA is unavailable. Google determines free-tier eligibility for your account. Opening the link transfers no code and creates no app.'
  ):t('Подготовь пакет для выбранного хостинга. Публикация и стоимость проверяются отдельно.','Prepare a handoff for your host. Publication and pricing are verified separately.');
  reset();
 }
 const generate=button(t('Подготовить задачу','Prepare task'),()=>{
  if(signal.aborted)return;
  reset();
  plan=createPublicationPlan({name:name.value,goal:goal.value,kind:kind.value,provider:provider.value,database:database.checked,authentication:authentication.checked},project);
  if(!plan){status.textContent=t('Укажи название и цель приложения (от 10 символов).','Enter a name and a goal of at least 10 characters.');return;}
  output.value=publicationBrief(plan,locale);result.hidden=false;
  status.textContent=t('Черновик готов. Код, тесты и публикация ещё не выполнены.','Draft ready. Code, tests and deployment have not been completed.');
 });
 const copy=button(t('Скопировать задачу','Copy task'),async()=>{
  if(signal.aborted||!plan)return;
  const snapshot=plan;
  try{await navigator.clipboard.writeText(output.value);
   if(!signal.aborted&&plan===snapshot)status.textContent=t('Задача скопирована. Вставь её в задачи IT-студии или диалог с агентом.','Task copied. Paste it into IT Studio tasks or an Agent conversation.');
  }catch{if(!signal.aborted&&plan===snapshot){output.focus();output.select();status.textContent=t('Выделил текст для ручного копирования.','Text selected for manual copying.');}}
 });
 result.append(field(t('Черновик задачи','Task draft'),output),copy);
 for(const control of [name,goal,kind,provider,database,authentication])control.addEventListener('input',refresh);
 for(const control of [kind,provider,database,authentication])control.addEventListener('change',refresh);
 kind.value='website';provider.value=google.id;refresh();
 signal.addEventListener('abort',()=>{reset();name.value='';goal.value='';},{once:true});
 if(project?.repository_full_name&&validRepo(project.repository_full_name))name.value=project.repository_full_name.split('/')[1];
 host.replaceChildren(element('p',t('Идея → план → код → тесты → предпросмотр → подтверждение → публикация → проверка ссылки.','Idea → plan → code → tests → preview → approval → publish → verify link.'),'feature-help'),
  element('p',t('Не вводи ключи, пароли и личные данные. Черновик остаётся в браузере и не запускает модели.','Never enter keys, passwords or personal data. This draft stays in your browser and does not call AI models.'),'field-hint'),
  field(t('Название','Name'),name),field(t('Что создать?','What to build?'),goal),field(t('Тип','Type'),kind),options,field(t('Хостинг','Hosting'),provider),
  providerHelp,generate,status,result,actions);
}

import {mountLocalJunit} from './it-local-junit.mjs';
import {mountMergeReadiness} from './it-merge-readiness.mjs';
import {mountScreenshotDraft} from './it-screenshot-draft.mjs';
import {mountStudioPreview} from './it-studio-preview.mjs';
import {mountStudioTeam} from './it-studio-team.mjs';
import {mountDiffCompare} from './it-diff-compare.mjs';
import {mountPublication} from './it-publication.mjs';
/** Studio composes existing repository tools. No new runner, credentials, or background jobs. */
const text = {
 ru: {pick:'Репозиторий', empty:'Добавь репозиторий, которому ты разрешил доступ в GitHub.', choose:'Выбери репозиторий',
   loading:'Загружаю…', reload:'Обновить репозитории', flow:'Задачи → тесты → ревью → решение о слиянии.',
   permissions:'Открытие студии не меняет код, не запускает агентов и не публикует изменения.',
   branch:'Ветка', noBranch:'Ветка не выбрана', work:'Задачи', team:'ИИ-команда', preview:'Предпросмотр', publication:'Публикация', tests:'Тесты', review:'Ревью PR', readiness:'Готово к слиянию?', compare:'Сравнение изменений', shell:'Cloud Shell',
   loadError:'Не удалось загрузить раздел. Проверь подключение и повтори.', retry:'Повторить',
   roleHelp:'Это шаблоны задач для текущего агента. Они не запускают отдельные модели.',
   roleTitle:'Подготовить задачу по роли', role:'Роль', goal:'Что должно измениться', criteria:'Как проверить результат',
   insert:'Подставить в поле задачи', ready:'Черновик подставлен. Проверь его перед добавлением.',
   tooShort:'Укажи и цель, и критерий проверки.',
   planning:'Планировщик', coding:'Разработчик', checking:'Ревьюер'},
 en: {pick:'Repository',empty:'Add a repository you have authorized in GitHub.',choose:'Select a repository',
   loading:'Loading…',reload:'Refresh repositories',flow:'Tasks → tests → review → merge decision.',
   permissions:'Opening the studio does not change code, start agents, or publish updates.',
   branch:'Branch',noBranch:'No branch selected',work:'Tasks',team:'AI team',preview:'Preview',publication:'Publish',tests:'Tests',review:'PR review',readiness:'Ready to merge?',compare:'Compare changes',shell:'Cloud Shell',
   loadError:'Could not load this section. Check the connection and retry.',retry:'Retry',
   roleHelp:'These are task templates for the current agent. They do not start separate models.',
   roleTitle:'Draft a task by role',role:'Role',goal:'What should change',criteria:'How to verify the result',
   insert:'Fill task field',ready:'Draft filled in. Review it before adding the task.',
   tooShort:'Enter both a goal and a verification criterion.',
   planning:'Planner',coding:'Developer',checking:'Reviewer'},
};
const T=locale=>text[locale==='ru'?'ru':'en'];
const recipes={
 ru:{
  planning:'Предложи короткий план и назови затронутые файлы, риски и проверки. Не меняй файлы и не публикуй результат.',
  coding:'Сделай минимальное изменение в разрешённых путях. Добавь или обнови уместные тесты. Укажи, что реально проверено. Не сливай и не публикуй релиз.',
  checking:'Проверь изменения относительно критериев. Перечисли замечания с файлами и пропущенными проверками. Не исправляй и не сливай изменения.',
 },
 en:{
  planning:'Propose a short plan with files, risks and checks. Do not edit files or publish the result.',
  coding:'Make the smallest change within allowed paths. Add or update relevant tests. State what you actually verified. Do not merge or deploy.',
  checking:'Review the changes against the criteria. List findings by file and identify missing checks. Do not edit or merge.',
 },
};
const clean=(s,max)=>typeof s==='string'?s.trim().slice(0,max):'';
export function roleBrief(locale,role,goal,criteria){
 const lang=locale==='ru'?'ru':'en',t=T(lang);
 if(!Object.hasOwn(recipes[lang],role))return '';
 const g=clean(goal,600),c=clean(criteria,600);
 if(g.length<8||c.length<8)return '';
 return [t.role+': '+t[role],t.goal+': '+g,t.criteria+': '+c,recipes[lang][role]].join('\n');
}
export function repositoryKey(p){
 const id=String(p?.id??'');
 return /^[a-zA-Z0-9_-]{1,100}$/u.test(id)?id:'';
}
export function visibleStudioTools(p,reviewEnabled){
 const result=['work'];
 if(!/^[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/u.test(p?.repository_full_name||''))return result;
 result.push('tests');
 if(reviewEnabled===true)result.push('review');
 result.push('readiness','compare','team','preview','publication');
 if(p.private===false)result.push('shell');
 return result;
}
export function mountRoleDraft(form,{element,button,locale}){
 const t=T(locale),input=form.elements.instruction;
 const details=element('details',undefined,'feature-advanced'),goal=element('input'),criteria=element('input'),role=element('select');
 const status=element('p',undefined,'field-hint');status.setAttribute('role','status');
 role.setAttribute('aria-label',t.role);
 for(const control of [goal,criteria]){control.type='text';control.maxLength=600;control.autocomplete='off';}
 for(const key of ['planning','coding','checking']){
  const option=element('option',t[key]);option.value=key;role.append(option);
 }
 role.value='coding';
 function label(title,control){const n=element('label',undefined,'feature-input');n.append(element('span',title),control);return n;}
 details.append(element('summary',t.roleTitle),element('p',t.roleHelp,'field-hint'),label(t.role,role),label(t.goal,goal),label(t.criteria,criteria),
  button(t.insert,()=>{
   const draft=roleBrief(locale,role.value,goal.value,criteria.value);
   if(!draft){status.textContent=t.tooShort;return;}
   // Append, rather than silently discarding an existing instruction.
   const before=input.value.trim(),combined=before?before+'\n\n'+draft:draft;
   if(combined.length>input.maxLength){status.textContent=locale==='ru'?'Черновик не помещается. Сократи текст задачи.':'Shorten the task to fit the draft.';return;}
   input.value=combined;input.focus();status.textContent=t.ready;
  }),status);
 details.addEventListener('keydown',event=>{
  if(event.key==='Enter'&&[goal,criteria].includes(event.target))event.preventDefault();
 });
 form.prepend(details);
}
export function mountScreenshotTaskDraft(card,form,{element,button,locale,signal}){
 const t=(ru,en)=>locale==='ru'?ru:en;
 const details=element('details',undefined,'feature-advanced'),host=element('div');
 details.append(element('summary',t('Из скриншота в задачу','Turn a screenshot into a task')),host);
 card.insertBefore(details,form);
 let panel,observer;
 const close=()=>{panel?.destroy();panel=null;observer?.disconnect();observer=null;signal.removeEventListener('abort',close);};
 details.addEventListener('toggle',()=>{
  if(signal.aborted||!details.isConnected||!details.open){close();return;}
  if(panel)return;
  signal.addEventListener('abort',close,{once:true});
  panel=mountScreenshotDraft(host,{element,button,locale,signal,onDraft:draft=>{
   if(!details.isConnected||signal.aborted)return false;
   const input=form.elements.instruction,before=input.value.trim(),combined=before?before+'\n\n'+draft:draft;
   if(combined.length>input.maxLength && input.maxLength>=0)return false;
   input.value=combined;input.focus();return true;
  }});
  observer=new MutationObserver(()=>{if(!details.isConnected)close();});
  observer.observe(card.ownerDocument.body,{childList:true,subtree:true});
 });
}
export async function mountItStudio(root,{element,button,signal,request,mountGithub,handlers,locale,selectedId}){
 const t=T(locale), pick=element('select'), label=element('label',undefined,'feature-input'), tools=element('div');
 const intro=element('section',undefined,'feature-card'), chooser=element('section',undefined,'feature-card');
 const status=element('p',undefined,'feature-help');status.setAttribute('role','status');
 pick.setAttribute('aria-label',t.pick);label.append(element('span',t.pick),pick);intro.append(element('p',t.flow),element('p',t.permissions,'feature-help'));
 const junit=element('details',undefined,'feature-advanced'),junitBody=element('div');
 junit.append(element('summary',locale==='ru'?'Локальные тесты · JUnit':'Local tests · JUnit'),junitBody);
 mountLocalJunit(junitBody,{element,button,locale,signal});
 intro.append(junit);
 const publish=element('details',undefined,'feature-advanced'),publishBody=element('div');
 publish.append(element('summary',locale==='ru'?'Создать сайт или приложение':'Create a website or app'),publishBody);
 publish.addEventListener('toggle',()=>{if(publish.open&&!publishBody.childNodes.length&&!signal.aborted)mountPublication(publishBody,{element,button,locale,signal});});
 intro.append(publish);
 chooser.append(label,status,button(t.reload,()=>load()));
 root.replaceChildren(intro,chooser,tools);
 let projects=[],review=false,activeId='',wantId=String(selectedId??''),activeController=null,loadStamp=0;
 const closeProject=()=>{activeController?.abort();activeController=null;activeId='';};
 signal.addEventListener('abort',closeProject,{once:true});
 mountGithub(chooser,{signal,onSelected:()=>load()});
 pick.onchange=()=>{wantId=pick.value;show(pick.value);};
 async function load(){
  if(signal.aborted)return;
  const stamp=++loadStamp;pick.disabled=true;status.textContent=t.loading;
  try{
   const list=await request('developer/projects',{signal});
   if(signal.aborted||stamp!==loadStamp)return;
   const seen=new Set();projects=(Array.isArray(list.projects)?list.projects:[]).slice(0,100).filter(p=>{
    const id=repositoryKey(p);if(!id||seen.has(id))return false;seen.add(id);return true;
   });
   review=list.pr_review_enabled===true;
   const initial=element('option',t.choose);initial.value='';pick.replaceChildren(initial);
   for(const p of projects){const opt=element('option',clean(p.repository_full_name,180)||clean(p.name,120)||repositoryKey(p));opt.value=repositoryKey(p);pick.append(opt);}
   pick.value=projects.some(p=>repositoryKey(p)===wantId)?wantId:projects.length===1?repositoryKey(projects[0]):'';
   pick.disabled=!projects.length;status.textContent=projects.length?'':t.empty;
   closeProject();show(pick.value);
  }catch(error){
   if(signal.aborted||stamp!==loadStamp)return;
   pick.disabled=!projects.length;status.textContent=t.loadError;
  }
 }
 function show(id){
  if(signal.aborted||(id&&id===activeId))return;
  closeProject();tools.replaceChildren();
  const p=projects.find(item=>repositoryKey(item)===id);if(!p)return;
  activeId=id;
  const local=new AbortController();activeController=local;
  const privateSignal=local.signal;
  const nav=element('div',undefined,'feature-actions'),panes=element('div');
  nav.setAttribute('role','group');nav.setAttribute('aria-label',t.flow);
  const identity=element('section',undefined,'feature-card');
  identity.append(element('h2',clean(p.repository_full_name,180)||clean(p.name,120)||id),
    element('p',p.selected_branch?t.branch+': '+clean(p.selected_branch,200):t.noBranch),nav,panes);
  tools.append(identity);
  let picked=null;
  const entries=visibleStudioTools(p,review).map(key=>{
   const region=element('section');region.hidden=true;region.setAttribute('aria-label',t[key]);
   const entry={key,region,loaded:false};entry.button=button(t[key],()=>open(entry));
   entry.button.setAttribute('aria-pressed','false');nav.append(entry.button);panes.append(region);return entry;
  });
  async function open(entry){
   if(privateSignal.aborted||picked===entry.key)return;
   picked=entry.key;
   for(const part of entries){part.region.hidden=part!==entry;part.button.setAttribute('aria-pressed',String(part===entry));}
   if(entry.loaded)return;
   entry.loaded=true;await render(entry);
  }
  async function render(entry){
   if(privateSignal.aborted)return;
   entry.region.replaceChildren(element('p',t.loading,'feature-help'));
   try{
    if(entry.key==='compare')mountDiffCompare(entry.region,{element,button,locale});
    else if(entry.key==='readiness')await mountMergeReadiness(entry.region,{project:p,element,button,locale,request,signal:privateSignal,reviewEnabled:review});
    else if(entry.key==='preview')mountStudioPreview(entry.region,{element,button,locale,signal:privateSignal});
    else if(entry.key==='publication')mountPublication(entry.region,{element,button,locale,signal:privateSignal,project:p});
    else if(entry.key==='team')mountStudioTeam(entry.region,{element,button,locale,request,signal:privateSignal,projectId:id});
    else await handlers[entry.key](entry.region,p,privateSignal);
   }
   catch(error){
    if(privateSignal.aborted)return;
    const message=element('p',t.loadError,'feature-notice');message.setAttribute('role','alert');
    entry.region.replaceChildren(message,button(t.retry,()=>render(entry)));
   }
  }
  void open(entries[0]);
 }
 await load();
}

const ID=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/u;
const prefix=/^(?:велия[ ,]+)?(?:координатор|coordinator)(?=$|[ ,:–—-])[ ,:–—-]*/iu;
const query=/^(?:где (?:мы )?остановились|что (?:уже )?сделано|что осталось|что дальше|покажи статус|дай сводку|сводка|статус|project status)(?=$|[ ,:–—-])[ ,:–—-]*/iu;
const project=/^(?:по проекту|по проекте|проекта|проект|project)(?=$|[ ,:–—-])[ ,:–—-]*/iu;
export function coordinatorIntent(text){
  if(typeof text!=='string'||/[\x00-\x1f]/u.test(text.trim())||text.length>240)return null;
  const source=text.trim().replace(/[?!.]+$/u,'').trim();
  const head=source.match(prefix);if(!head)return null;
  const rest=source.slice(head[0].length);
  if(!rest)return {title:''};
  const ask=rest.match(query), body=ask?rest.slice(ask[0].length):rest;
  const qualifier=body.match(project);
  if(!qualifier&&(!ask||body))return null;
  let title=qualifier?body.slice(qualifier[0].length):'';
  for(const [a,b] of [['«','»'],['"','"'],['“','”'],["'","'"]]){
    if(title.startsWith(a)&&title.endsWith(b)&&title.length>1){title=title.slice(1,-1).trim();break;}
  }
  return {title};
}
const fold=value=>value.normalize('NFKC').toLowerCase().replace(/\s+/gu,' ').trim();
export function selectProject(candidates,title,partial=false){
  const seen=new Set();
  const projects=(Array.isArray(candidates)?candidates:[]).filter(p=>ID.test(p?.id)&&typeof p?.title==='string'&&p.title.trim()&&!seen.has(p.id)&&seen.add(p.id));
  const exact=title?projects.filter(p=>fold(p.title)===fold(title)):projects;
  if(exact.length===1&&!partial)return {id:exact[0].id};
  const visible=exact.length?exact:projects;
  return {projects:visible.slice(0,8),more:partial||visible.length>8,missed:!!title&&!exact.length};
}
export async function coordinatorRead(path,{account,request,signal}){
  const result=await request('/coordinator'+path,{signal});signal?.throwIfAborted();
  if(!account||result?.account!==account||result.ok!==true)throw Error('Сводка недоступна для текущего аккаунта.');
  return result;
}
const status={awaiting_approval:'Ждёт подтверждения',waiting_input:'Нужны данные',uncertain:'Нужно уточнить результат',interrupted:'Прервано',failed:'Не удалось выполнить',running:'В работе',planning:'Готовится план',queued:'В очереди',paused:'На паузе',pausing:'Останавливается',draft:'Черновик',needs_refresh:'Проверь состояние поручения',open:'Открыто',needs_check:'Нужна проверка',completed:'Готово',done:'Готово'};
const date=new Intl.DateTimeFormat('ru',{dateStyle:'medium',timeStyle:'short'});
const when=value=>Number.isInteger(value)&&value>0&&value<4102444800?date.format(new Date(value*1000)):'';
const label=item=>[status[item.status],item.owner&&'Ответственный: '+item.owner,when(item.due_at)&&'Срок: '+when(item.due_at)].filter(Boolean).join(' · ');
export function overviewText(value){
  return ['Сводка: '+value.project.title,value.project.goal&&'Цель: '+value.project.goal,
    value.decisions&&'Решения: '+value.decisions,
    'Открытые дела: '+value.open_count,...value.open.map(item=>item.title+' · '+label(item)),
    'Недавно завершено: '+value.done_count,...value.done.map(item=>item.title)].filter(Boolean).join('\n');
}
export function mountCoordinator(root,{view,choose,refresh,openProject,openWork}){
  const element=(tag,text,cls)=>{const el=document.createElement(tag);if(text)el.textContent=text;if(cls)el.className=cls;return el;};
  const button=(title,action)=>{const b=element('button',title);b.type='button';b.onclick=action;return b;};
  const card=element('section',null,'coordinator-overview');card.setAttribute('aria-label','Координатор проекта');
  const actions=element('div',null,'feature-actions');
  if(!view.overview){
    card.append(element('h3',view.missed?'Точного совпадения нет':view.projects.length?'Выбери проект':'Нет доступных проектов'));
    for(const item of view.projects)actions.append(button(item.title,()=>choose(item.id)));
    if(view.more)card.append(element('p','Здесь показана только часть списка. Остальное в разделе «Проекты».'));
    actions.append(button('Открыть проекты',()=>openProject()));
  }else{
    const v=view.overview;
    card.append(element('h3',v.project.title),element('p',when(v.as_of)?'По записям проекта на '+when(v.as_of):'По записям проекта','coordinator-meta'));
    if(v.project.goal)card.append(element('h4','Цель'),element('p',v.project.goal));
    if(v.decisions)card.append(element('h4','Записанные решения'),element('p',v.decisions));
    const section=(title,rows,count,empty,finished=false)=>{
      card.append(element('h4',title+' · '+count));
      if(!rows.length){card.append(element('p',empty,'coordinator-meta'));return;}
      const list=element('ul');
      for(const item of rows){
        const entry=element('li');
        entry.append(button(item.title,()=>openWork(v.project.id,item)),element('div',finished?when(item.at):label(item),'coordinator-meta'));
        if(!finished&&item.next)entry.append(element('div','Следующий шаг по записи: '+item.next,'coordinator-meta'));
        list.append(entry);
      }
      card.append(list);
      if(count>rows.length)card.append(element('p','Показано '+rows.length+' из '+count+'.','coordinator-meta'));
    };
    section('Открытые дела',v.open,v.open_count,'Открытых дел в доступных записях нет.');
    section('Недавно завершено',v.done,v.done_count,'Завершённые дела пока не записаны.',true);
    card.append(element('p',v.includes_project_tasks?'Поручения и задачи Секретаря этого проекта.':'Показаны только поручения: задачи Секретаря недоступны.','coordinator-meta'));
    actions.append(button('Открыть проект',()=>openProject(v.project.id)),button('Обновить сводку',()=>refresh(v.project.id)));
  }
  card.append(actions);root.replaceChildren(card);
}

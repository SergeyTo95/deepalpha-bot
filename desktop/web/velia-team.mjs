export const teamTitle='Команда Велии';
export const specialistCommands=Object.freeze([
  Object.freeze({id:'secretary',name:'Секретарь',description:'Разбирает задачи и сроки. Сохранение только после подтверждения.',
    command:'Секретарь, мне завтра подготовить отчёт.',edit:'мне завтра подготовить отчёт.'}),
  Object.freeze({id:'researcher',name:'Исследователь',description:'Ищет открытые источники и показывает цитаты.',
    command:'Исследователь, как деревья охлаждают городские улицы?',edit:'как деревья охлаждают городские улицы?'}),
  Object.freeze({id:'coordinator',name:'Координатор',description:'Показывает решения и дела по сохранённому проекту.',
    command:'Координатор, где остановились по проекту «VELIA»?',edit:'VELIA'}),
  Object.freeze({id:'tutor',name:'Репетитор',description:'Возвращает к сохранённому занятию.',
    command:'Репетитор, продолжи урок'}),
  Object.freeze({id:'deepalpha',name:'DeepAlpha',description:'Открывает форму анализа рынка Polymarket. Без ставок.',
    command:'DeepAlpha, найди рынок по выборам в США',edit:'по выборам в США'}),
  Object.freeze({id:'pdf',name:'Сравнение PDF',description:'Сопоставляет документы и указывает страницы. Сначала приложи 2–3 PDF.',
    command:'Сравни прикреплённые PDF: в чём отличаются условия?',edit:'в чём отличаются условия?'}),
]);
export function teamIntent(value){
  if(typeof value!=='string'||value.length>100||/[\x00-\x1f]/u.test(value.trim()))return false;
  const plain=value.normalize('NFKC').trim().toLowerCase().replace(/^(?:велия|velia)[, ]+/u,'').replace(/[!?\.]+$/u,'').trim();
  return /^(?:(?:покажи|открой|познакомь с) )?команд(?:а|у|ой) велии$/u.test(plain)
    || /^(?:кто в команде велии|(?:show|open) (?:the )?velia team|velia team)$/u.test(plain);
}
export function commandSelection(command,edit){
  const start=edit?command.indexOf(edit):-1;
  return start>=0?[start,start+edit.length]:[command.length,command.length];
}
export function mountVeliaTeam(root,{choose,signedIn}){
  const make=(tag,content,cls)=>{const n=document.createElement(tag);if(content)n.textContent=content;if(cls)n.className=cls;return n;};
  const grid=make('div',null,'velia-team-grid');
  for(const specialist of specialistCommands){
    const card=make('article',null,'feature-card velia-team-card');
    card.append(make('h2',specialist.name),make('p',specialist.description));
    const sample=make('p',specialist.command,'velia-team-example');sample.dir='auto';
    const action=make('button','Вставить команду');action.type='button';
    action.setAttribute('aria-label','Вставить команду: '+specialist.name);
    action.onclick=()=>choose(specialist);
    card.append(sample,action);grid.append(card);
  }
  const intro=make('p',signedIn
    ? 'Выбери пример: он появится в поле чата. Можно отредактировать его перед отправкой.'
    : 'Примеры можно посмотреть без входа. Чтобы запустить помощника, войди в аккаунт.','field-hint');
  root.replaceChildren(intro,grid);
}

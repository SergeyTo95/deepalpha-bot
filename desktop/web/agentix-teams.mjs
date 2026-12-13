// Two sequential role-conditioned calls on the selected VELIA model.
// Uses existing Mission limits; no third-party runtimes or external action grants.
export const TEAMS=Object.freeze([
 {id:'product',title:'Команда развития продукта',description:'Стратегия продукта, гипотезы и проверка плана.',roles:['Продакт-менеджер','Бизнес-рецензент'],draft:'Сформулируй проблему, аудиторию, ценность, гипотезы, требования, приоритеты и критерии успеха.',review:'Проверь реализуемость, зависимости, риски, допущения, проверяемость гипотез. Предложи конкретные эксперименты и критерии принятия решения.'},
 {id:'engineering',title:'Команда разработки',description:'Технический проект, архитектура и проверка качества.',roles:['Архитектор ПО','QA и security-рецензент'],draft:'Подготовь архитектуру, контракты, этапы реализации, зависимости, ограничения и тесты для поставленной задачи.',review:'Проверь архитектуру на ошибки, доступность, безопасность, границы доверия, тестируемость, восстановление и обратимость миграций. Не утверждай, что код запущен или проверен фактически.'},
 {id:'finance',title:'Финансовая команда',description:'Анализ предоставленных финансовых данных и рисков.',roles:['Финансовый аналитик','Риск-аналитик'],draft:'Разбери предоставленные финансовые данные, единицы, валюты, периоды, допущения и сценарии. Покажи расчёты и пробелы.',review:'Проверь арифметику, согласованность валют и дат, чувствительность, концентрацию и ограничения. Отдельно обозначь неизвестное. Не давай гарантий доходности и не совершай сделки.'},
 {id:'research',title:'Исследовательская команда',description:'Синтез предоставленных источников и критическая оценка.',roles:['Аналитик исследований','Научный рецензент'],draft:'Систематизируй только предоставленные источники, методы, результаты, ограничения и открытые вопросы. Сохрани реальные ссылки.',review:'Проверь качество доказательств, соответствие источникам, различие корреляции и причинности, противоречия и неопределённость. Не выдумывай публикации и внешние проверки.'},
 {id:'marketing',title:'Маркетинговая команда',description:'Позиционирование, тексты и проверка достоверности.',roles:['Маркетинговый стратег','Редактор'],draft:'Определи аудиторию, потребности, позиционирование, сообщения, каналы и варианты контента из предоставленных данных.',review:'Проверь ясность, соответствие аудитории, доказуемость обещаний и отсутствие манипуляций. Верни полный улучшенный материал и критерии проверки гипотез.'}
].map(x=>Object.freeze({...x,roles:Object.freeze(x.roles)})));
const MODELS=['velia-flash','velia-quantum','velia-pro'],FORMATS=['none','docx','pdf','xlsx','pptx'];
export function teamPlan({id,goal,model,format='none',timeZone,requestId}){
 const t=TEAMS.find(x=>x.id===id);
 if(!t||typeof goal!=='string'||!goal.trim()||goal.trim().length>5000||!MODELS.includes(model)||!FORMATS.includes(format)||typeof timeZone!=='string'||!timeZone.trim()||timeZone.length>80||typeof requestId!=='string'||!requestId.trim()||requestId.length>100)throw Error('Проверь команду, задачу и параметры.');
 const safety=' Используй только цель, предоставленные данные и результаты разрешённых шагов. Не выдумывай факты, цены, ссылки, совершённые действия. Не запрашивай секреты. Не выполняй внешние операции.';
 const layout=format==='xlsx'?' Верни простые Markdown-таблицы.':format==='pptx'?' Используй заголовки Markdown и короткие тезисы.':'';
 const steps=[
 {id:'s1',title:t.roles[0]+': подготовить черновик',tool:'text.draft',arguments:{instruction:t.draft+safety+layout}},
 {id:'s2',title:t.roles[1]+': проверить и улучшить',tool:'text.draft',arguments:{instruction:'Рассмотри предыдущий черновик относительно исходной задачи. '+t.review+' Верни полный исправленный результат, а не только замечания.'+safety+layout}},
 {id:'s3',title:'Согласовать результат',tool:'review',arguments:{source_step:'s2'}}
 ];
 if(format!=='none')steps.push({id:'s4',title:'Создать '+format.toUpperCase(),tool:'document.export',arguments:{source_step:'s2',format,title:t.title}});
 return {goal:goal.trim(),model,time_zone:timeZone,request_id:requestId,plan:{title:'Agentix Teams: '+t.title,steps}};
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n;};
function label(text,input){const l=el('label',text);l.append(input);return l;}
export function mountAgentixTeams(root,{client,models=()=>[],currentAccount=()=>null,isAuthenticated=()=>false,signal,open,openAuth,toast=()=>{}}={}){
 const account=currentAccount(),valid=()=>!signal?.aborted&&root.isConnected&&currentAccount()===account;
 root.append(el('summary','Agentix Teams · команды помощников'));
 const body=el('section',undefined,'feature-card workbench-form');root.append(body);
 body.append(el('h3','Работа в команде'),el('p','Две последовательные роли на одной выбранной модели: сначала черновик, затем проверка и улучшение. Это не независимые агенты с отдельными моделями и не внешняя экспертиза.','field-hint'));
 const team=el('select'),description=el('p','','field-hint'),steps=el('ol'),goal=el('textarea'),model=el('select'),format=el('select'),status=el('p','','field-hint');
 status.setAttribute('role','status');goal.rows=5;goal.maxLength=5000;
 for(const t of TEAMS){const o=el('option',t.title);o.value=t.id;team.append(o);}
 const labels={'velia-flash':'Flash','velia-quantum':'Quantum','velia-pro':'PRO'};
 const available=MODELS.filter(id=>models().includes(id));
 for(const id of available){const o=el('option',labels[id]);o.value=id;model.append(o);}
 for(const id of FORMATS){const o=el('option',id==='none'?'Текст':id.toUpperCase());o.value=id;format.append(o);}
 function draw(){const t=TEAMS.find(x=>x.id===team.value)||TEAMS[0];description.textContent=t.description;steps.replaceChildren(...[...t.roles,'Согласование пользователем',...(format.value==='none'?[]:['Экспорт '+format.value.toUpperCase()])].map(x=>el('li',x)));}
 team.onchange=format.onchange=draw;body.append(label('Команда',team),description,steps);
 if(!isAuthenticated()||!account){body.append(button('Войти',()=>openAuth?.()));draw();return;}
 let ready=false,busy=false,attempt=null,checking=false;
 const submit=button('Сохранить командное поручение',async()=>{
   if(busy||!ready||!valid())return;
   if(!isAuthenticated()||!models().includes(model.value)){toast('Модель или аккаунт недоступны.');return;}
   try{
     const data={id:team.value,goal:goal.value,model:model.value,format:format.value,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'};
     const fingerprint=JSON.stringify(data);if(attempt?.fingerprint!==fingerprint)attempt={fingerprint,id:crypto.randomUUID()};
     const payload=teamPlan({...data,requestId:attempt.id});busy=true;submit.disabled=true;
     const m=await client.create(payload,signal);if(valid()){toast('Командный план сохранён. Запусти его вручную.');open('autopilot',{tab:'missions',missionId:m.id});}
   }catch(e){if(valid())status.textContent=e.message;}finally{busy=false;if(valid())submit.disabled=!ready;}
 });submit.className='feature-primary';submit.disabled=true;
 body.append(label('Задача',goal),label('Модель для обеих ролей',model),label('Формат',format),el('p','Два вызова модели. Точная стоимость токенов заранее не рассчитана. Сохранение плана не запускает генерацию.','field-hint'),submit,status);draw();
 async function check(){if(!valid()||checking||ready)return;if(!client||!available.length){status.textContent='Нет доступной модели или системы поручений.';return;}
 checking=true;status.textContent='Проверяю доступность…';
 try{const catalog=await client.catalog();if(!valid())return;ready=catalog.available===true&&['text.draft','review','document.export'].every(id=>catalog.tools?.some(t=>t.name===id));status.textContent=ready?'':'Командные поручения недоступны.';submit.disabled=!ready;}catch(e){if(valid())status.textContent=e.message;}finally{checking=false;}}
 root.addEventListener('toggle',()=>{if(root.open)void check();});
}

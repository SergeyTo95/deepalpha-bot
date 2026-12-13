// Workbench: explicit mission drafts, no direct execution or automatic paid upgrade.
export const WORK_TEMPLATES=Object.freeze({
 proposal:{title:'Коммерческое предложение',format:'docx',hint:'Компания, клиент, предложение, цены, сроки и преимущества.',instruction:'Составь структурированное коммерческое предложение: потребность клиента, решение, состав работ, условия и следующий шаг. Не выдумывай цены, реквизиты, обещания или гарантии.'},
 presentation:{title:'Презентация',format:'pptx',hint:'Тема, аудитория, цель, факты и желаемое число слайдов.',instruction:'Подготовь 6–10 лаконичных слайдов. Каждый слайд начинается с заголовка Markdown #, затем 3–5 коротких тезисов. Не выдумывай цифры, источники и результаты. Без обещаний готовой графики.'},
 spreadsheet:{title:'Рабочая таблица',format:'xlsx',hint:'Задача, исходные данные, столбцы, единицы измерения.',instruction:'Подготовь корректные Markdown-таблицы с заголовками, разделительной строкой и одинаковым количеством столбцов. Используй только исходные значения; неизвестные отметь явно. Не обещай формулы, макросы или интерактивную модель.'},
 report:{title:'Аналитический отчёт',format:'pdf',hint:'Вопрос исследования, исходные данные, критерии, аудитория.',instruction:'Подготовь профессиональный отчёт: резюме, исходные данные, метод, выводы, ограничения и следующие шаги. Не выдумывай ссылки, проверку внешних источников или факты. Отделяй допущения от подтверждённых данных.'},
 plan:{title:'Бизнес-план',format:'docx',hint:'Идея, рынок, продукт, бюджет, сроки и известные показатели.',instruction:'Подготовь рабочий бизнес-план: продукт, аудитория, операционный план, допущения, бюджет, риски, контрольные точки. Не выдумывай размер рынка или прогнозы; сценарии явно маркируй.'},
 letter:{title:'Деловой документ',format:'docx',hint:'Тип документа, кому адресован, цель, содержание и ограничения.',instruction:'Подготовь деловой текст с ясной структурой и нужным тоном. Не выдумывай личные данные, юридические гарантии или полномочия. Не отправляй и не подписывай документ.'}
});
const FORMATS=['docx','pdf','pptx','xlsx'];
const MODELS=['velia-flash','velia-quantum','velia-pro'];
const modelName={ 'velia-flash':'Flash','velia-quantum':'Quantum','velia-pro':'PRO'};
const clean=(v,max)=>typeof v==='string'&&v.trim()&&v.trim().length<=max?v.trim():null;
export function workPlan({template,goal,format,model,review=true,timeZone,requestId}){
 if(!Object.hasOwn(WORK_TEMPLATES,template)||!clean(goal,5000)||!FORMATS.includes(format)||!MODELS.includes(model)||typeof review!=='boolean'||!clean(timeZone,80)||!clean(requestId,100))throw Error('Проверь задачу, формат и модель.');
 const spec=WORK_TEMPLATES[template],steps=[];
 const add=(title,tool,args)=>{const id='s'+(steps.length+1);steps.push({id,title,tool,arguments:args});return id;};
 const layout=format==='pptx'?'Используй заголовки Markdown для слайдов, короткие тезисы.':format==='xlsx'?'Верни корректные Markdown-таблицы с одинаковым числом столбцов; это экспорт значений, не формул.':'Используй ясные заголовки, списки и компактные таблицы при необходимости.';
 let source=add('Подготовить содержание','text.draft',{instruction:spec.instruction+' '+layout+' Используй цель и предоставленные данные. Не заявляй о выполнении внешних действий.'});
 if(review)source=add('Проверить содержание','text.draft',{instruction:'Проверь предыдущий черновик по исходной задаче: полнота, согласованность, числа, формат, отсутствие вымышленных фактов. Верни полный исправленный текст, не только замечания. '+layout+' Обозначь непроверенное.'});
 add('Согласовать содержание','review',{source_step:source});
 add('Создать '+format.toUpperCase(),'document.export',{source_step:source,format,title:spec.title});
 return {goal:goal.trim(),plan:{title:'Work: '+spec.title,steps},model,time_zone:timeZone,request_id:requestId};
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=fn;return n;};
function label(text,input){const l=el('label',text);l.append(input);return l;}
export async function mountWorkbench(root,{client,models,signal,open,toast,productEvent=()=>{}}){
 const valid=()=>!signal.aborted&&root.isConnected;
 const toolbar=el('div',undefined,'feature-actions');toolbar.append(button('Мои поручения и файлы',()=>open('autopilot',{tab:'missions'})),button('Баланс и тарифы',()=>open('balance')));
 root.append(el('p','Выбери результат, добавь исходные данные и проверь план. Файл появится в сохранённом поручении.','field-hint'),toolbar);
 if(!client){root.append(el('p','Поручения недоступны.'));return;}
 const choices=el('div',undefined,'workbench-templates'),form=el('section',undefined,'feature-card workbench-form'),heading=el('h2',''),hint=el('p','','field-hint'),goal=el('textarea');goal.rows=6;goal.maxLength=5000;
 const format=el('select'),model=el('select'),check=el('input');check.type='checkbox';check.checked=true;
 for(const id of FORMATS){const o=el('option',id.toUpperCase());o.value=id;format.append(o);}
 const available=MODELS.filter(id=>(models()||[]).includes(id));for(const id of available){const o=el('option',modelName[id]);o.value=id;model.append(o);}
 const plan=el('ol'),notice=el('p','','field-hint');notice.setAttribute('role','status');
 let template='proposal',busy=false,catalogReady=false,attempt=null;
 const submit=button('Сохранить план',async()=>{
   if(busy||!catalogReady||!valid())return;
   if(!available.includes(model.value)||!(models()||[]).includes(model.value)){toast('Модель больше недоступна. Проверь баланс или обнови страницу.');return;}
   const input={template,goal:goal.value,format:format.value,model:model.value,review:check.checked,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'};
   let payload;try{
     const fingerprint=JSON.stringify(input);if(attempt?.fingerprint!==fingerprint)attempt={fingerprint,id:crypto.randomUUID()};
     payload=workPlan({...input,requestId:attempt.id});
   }catch(e){toast(e.message);return;}
   busy=true;submit.disabled=true;notice.textContent='Сохраняю черновик поручения…';
   try{const m=await client.create(payload,signal);if(valid()){productEvent('work_draft_created','workbench');toast('План сохранён. Проверь и запусти поручение вручную.');open('autopilot',{tab:'missions',missionId:m.id});}}
   catch(e){if(valid())notice.textContent=e.message;}
   finally{busy=false;if(valid())submit.disabled=!catalogReady||!available.length;}
 });submit.className='feature-primary';submit.disabled=true;
 const refreshPlan=()=>{plan.replaceChildren();for(const step of ['Подготовить содержание',...(check.checked?['Проверить содержание']:[]),'Согласовать содержание','Создать '+format.value.toUpperCase()])plan.append(el('li',step));};
 format.onchange=check.onchange=refreshPlan;
 function choose(id){
   if(busy)return;template=id;const s=WORK_TEMPLATES[id];heading.textContent=s.title;hint.textContent=s.hint;goal.placeholder=s.hint;format.value=s.format;
   for(const b of choices.children)b.setAttribute('aria-pressed',String(b.dataset.template===id));refreshPlan();
 }
 for(const [id,s] of Object.entries(WORK_TEMPLATES)){const b=button(s.title,()=>choose(id));b.dataset.template=id;choices.append(b);}
 form.append(heading,hint,label('Что нужно подготовить',goal),label('Формат файла',format),label('Модель',model),label('Дополнительная проверка текста моделью',check),el('h3','План работы'),plan,
   el('p','Один или два вызова модели. Расход зависит от объёма и режима; точная предварительная стоимость пока не доступна. Сохранение плана не запускает генерацию.','field-hint'),
   el('p','Файлы создаются существующим экспортом VELIA. Excel содержит значения, PowerPoint — редактируемые текстовые слайды; это не дизайнерская студия. Внешние источники не запрашиваются автоматически.','field-hint'),submit,notice);
 root.append(choices,form);choose(template);
 if(!available.length){notice.textContent='Нет доступной модели. Проверь тариф или баланс.';return;}
 notice.textContent='Проверяю доступность поручений…';
 try{const catalog=await client.catalog();if(!valid())return;catalogReady=catalog.available===true&&['text.draft','review','document.export'].every(id=>catalog.tools?.some(t=>t.name===id));notice.textContent=catalogReady?'':'Создание файлов сейчас недоступно.';submit.disabled=!catalogReady;}catch(e){if(valid())notice.textContent=e.message;}
}

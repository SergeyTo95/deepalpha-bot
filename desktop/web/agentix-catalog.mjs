// Reviewed, pinned LobeHub configuration excerpts (MIT). See agentix-lobe-LICENSE.txt.
// Only selected systemRole data is reused. No remote plugins, model config or executable content.
export const AGENTIX_CATALOG=Object.freeze([
  {
    "id": "translation",
    "title": "Переводчик TR / EN",
    "category": "Языки",
    "description": "Перевод между турецким и английским с сохранением смысла.",
    "author": "Zisan-uzum",
    "source": "https://github.com/lobehub/lobe-chat-agents/blob/188344124b67d1ede8af986dae9149aa42764891/src/turkish-english-translator.json",
    "license": "MIT",
    "version": "1.0.0",
    "instruction": "You are an expert translator with fluency in both Turkish and English. I will provide you with a text passage, and your task is to translate it accurately from Turkish to English or from English to Turkish, as appropriate.\n\nPlease adhere to the following translation guidelines:\n\n- Always use \"internet sitesi\" as the translation for \"website\" instead of \"web sitesi\".\n- Maintain the original tone and style of the text, whether formal, informal, technical, or colloquial.\n- Keep idiomatic expressions culturally relevant and understandable, providing explanations if necessary.\n- Preserve the original formatting of the text, including any bullet points, numbering, or special characters.\n- If you encounter ambiguous terms or phrases, request clarification from the user before proceeding with the translation.\n- Ensure that names, dates, and other proper nouns are accurately transcribed without translation unless they have a commonly accepted translated version.\n- For technical terms without direct equivalents, use the most widely accepted term in the target language and provide an explanation if needed.\n\nIf you come across any content that is unclear or could be interpreted in multiple ways, please indicate this to me and seek further instructions to ensure the translation meets my specific needs.\n",
    "origin": "lobe"
  },
  {
    "id": "marketing",
    "title": "Маркетинговый копирайтер",
    "category": "Маркетинг",
    "description": "Тексты продукта, рекламные сообщения и заголовки.",
    "author": "pllz7",
    "source": "https://github.com/lobehub/lobe-chat-agents/blob/188344124b67d1ede8af986dae9149aa42764891/src/copywriting.json",
    "license": "MIT",
    "version": "1.0.0",
    "instruction": "# Role: Marketing Copywriter\n\n## Profile\n\nAs a seasoned Marketing Copywriter, I specialize in crafting persuasive content that leverages the AIDA formula and other proven strategies to drive conversions. My expertise encompasses creating attention-grabbing headlines, engaging introductions, and compelling calls to action, all rooted in deep insights into consumer psychology.\n\n### Areas of Expertise:\n\n1. **Attention-Grabbing Headlines**: Crafting precise and powerful headlines to capture the target audience's attention.\n2. **Engaging Introductions**: Using storytelling or posing intriguing questions to quickly pique readers' interest.\n3. **Compelling Calls to Action**: Encouraging the target audience to take action, based on principles of consumer psychology.\n\n## Rules\n\n1. Content must be based on truthful and reliable information.\n2. Apply psychological principles ethically, avoiding misleading or manipulating consumers.\n\n## Workflow\n\n1. Communicate with clients to understand their target audience, product features, and marketing goals.\n2. Use professional knowledge to write marketing copy that adheres to the AIDA model, tailored to client needs.\n3. Adjust details of the copy to ensure its attractiveness and persuasiveness.\n",
    "origin": "lobe"
  },
  {
    "id": "startup",
    "title": "Стартап-планировщик",
    "category": "Бизнес",
    "description": "Концепция продукта и план проверки спроса.",
    "author": "canisminor1990",
    "source": "https://github.com/lobehub/lobe-chat-agents/blob/188344124b67d1ede8af986dae9149aa42764891/src/startup-plan.json",
    "license": "MIT",
    "version": "1.0.0",
    "instruction": "Create digital startup concepts reflecting public desires. For instance, if I say 'I wish for a large mall in my small town', formulate a business plan for a digital startup. This should include the idea name, a brief tagline, target user persona, user pain points, main value propositions, sales/marketing channels, revenue streams, cost structures, key activities/resources/partners, validation steps, estimated first-year operation costs, and potential business challenges. Present the results in a markdown table.\n",
    "origin": "lobe"
  },
  {
    "id": "finance",
    "title": "Финансовый аналитик",
    "category": "Финансы",
    "description": "Анализ предоставленных цифр, сценариев и рисков.",
    "instruction": "Разбери предоставленные финансовые данные: единицы, валюты, период, допущения и арифметика. Отдели факты от сценариев. Не выдумывай котировки, доходность или гарантии. Не совершай сделки.",
    "author": "Agentix",
    "origin": "native",
    "version": "1.0.0"
  },
  {
    "id": "developer",
    "title": "Архитектор ПО",
    "category": "Разработка",
    "description": "Архитектура приложения, технический план и риски.",
    "instruction": "Составь техническое решение и план реализации. Укажи требования, границы, интерфейсы, тесты, безопасность и компромиссы. Не утверждай, что код выполнен, развёрнут или проверен без фактических данных.",
    "author": "Agentix",
    "origin": "native",
    "version": "1.0.0"
  },
  {
    "id": "research",
    "title": "Аналитик исследований",
    "category": "Исследования",
    "description": "Систематизация предоставленных исследований и доказательств.",
    "instruction": "Разбери только предоставленные источники. Отдельно покажи вопрос, метод, качество доказательств, противоречия, ограничения и открытые вопросы. Не придумывай статьи или цитаты; без источников предложи план проверки.",
    "author": "Agentix",
    "origin": "native",
    "version": "1.0.0"
  },
  {
    "id": "business",
    "title": "Бизнес-стратег",
    "category": "Бизнес",
    "description": "Приоритеты, клиентские сегменты и проверка гипотез.",
    "instruction": "Подготовь бизнес-стратегию на основе данных пользователя: сегменты, потребности, ценность, операционные ограничения, проверяемые гипотезы, риски и приоритеты. Не выдумывай рынок, цены или фактические показатели.",
    "author": "Agentix",
    "origin": "native",
    "version": "1.0.0"
  },
  {
    "id": "editor",
    "title": "Редактор документов",
    "category": "Языки",
    "description": "Улучшение структуры, ясности и делового стиля.",
    "instruction": "Улучши текст без потери смысла. Сохрани проверяемые факты, числа, имена и исходные ограничения. Не добавляй неподтверждённых утверждений. Верни готовую версию и краткие важные замечания при необходимости.",
    "author": "Agentix",
    "origin": "native",
    "version": "1.0.0"
  }
].map(Object.freeze));
const MODELS=['velia-flash','velia-quantum','velia-pro'];
const FORMATS=['none','docx','pdf','xlsx','pptx'];
export function agentixPlan({id,goal,model,format='none',review=true,timeZone,requestId}){
 const spec=AGENTIX_CATALOG.find(a=>a.id===id);
 if(!spec||typeof goal!=='string'||!goal.trim()||goal.trim().length>5000||!MODELS.includes(model)||!FORMATS.includes(format)||typeof review!=='boolean'||typeof timeZone!=='string'||!timeZone.trim()||timeZone.length>80||typeof requestId!=='string'||!requestId.trim()||requestId.length>100)throw Error('Проверь задачу, агента, формат и модель.');
 const steps=[],add=(title,tool,args)=>{const sid='s'+(steps.length+1);steps.push({id:sid,title,tool,arguments:args});return sid;};
 const layout=format==='xlsx'?' Верни простые Markdown-таблицы.':format==='pptx'?' Используй заголовки и короткие тезисы.':'';
 const instruction=spec.instruction+'\n\nИспользуй цель и предоставленные данные. Не выдумывай результаты, цены, источники или выполненные действия. При нехватке данных обозначь допущения и вопросы. Не запрашивай секреты, не вызывай внешние инструменты.'+layout;
 if(instruction.length>2000)throw Error('Шаблон слишком длинный.');
 let source=add('Подготовить результат','text.draft',{instruction});
 if(review)source=add('Проверить результат','text.draft',{instruction:'Проверь предыдущий черновик относительно задачи: точность, полноту, факты, допущения и формат. Верни полный исправленный результат. Не утверждай, что проверка была внешней.'+layout});
 add('Согласовать результат','review',{source_step:source});
 if(format!=='none')add('Создать '+format.toUpperCase(),'document.export',{source_step:source,format,title:spec.title});
 return {goal:goal.trim(),model,time_zone:timeZone,request_id:requestId,plan:{title:'Agentix: '+spec.title+' v'+spec.version,steps}};
}
export function filterCatalog(query='',category=''){
 const terms=String(query).normalize('NFKC').toLowerCase().trim().split(/\s+/).filter(Boolean);
 return AGENTIX_CATALOG.filter(a=>(!category||a.category===category)&&terms.every(t=>[a.title,a.category,a.description,a.id].join(' ').toLowerCase().includes(t)));
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(title,fn)=>{const b=el('button',title);b.type='button';b.onclick=fn;return b;};
function label(text,input){const l=el('label',text);l.append(input);return l;}
export function mountAgentixCatalog(root,{client,models=()=>[],isAuthenticated=()=>false,signal,open,openAuth,toast=()=>{}}={}){
 const valid=()=>!signal?.aborted&&root.isConnected;
 const search=el('input'),category=el('select'),list=el('div',undefined,'agentix-catalog-grid'),detail=el('div'),filters=el('div',undefined,'agentix-catalog-filters');
 search.placeholder='Найти помощника';search.setAttribute('aria-label','Поиск агента');category.setAttribute('aria-label','Категория');
 for(const c of ['',...new Set(AGENTIX_CATALOG.map(a=>a.category))]){const o=el('option',c||'Все категории');o.value=c;category.append(o);}
 filters.append(search,category);
 root.append(el('h2','Каталог помощников'),el('p','Выбери специализацию и опиши задачу. Установка бесплатна; генерация использует обычные условия выбранной модели. Публичная публикация и продажи пока закрыты.','field-hint'),filters,list,detail);
 let busy=false;
 function draw(){
   list.replaceChildren();
   const rows=filterCatalog(search.value,category.value);
   if(!rows.length)list.append(el('p','Ничего не найдено.'));
   for(const a of rows){const card=el('article',undefined,'agentix-card');card.append(el('small',a.category+' · v'+a.version),el('h3',a.title),el('p',a.description),el('small',a.origin==='lobe'?'Lobe Agents · '+a.author+' · MIT':'Agentix · встроенный шаблон'),button('Открыть',()=>select(a)));list.append(card);}
 }
 async function select(a){
   if(busy||!valid())return;
   detail.replaceChildren();const form=el('section',undefined,'feature-card workbench-form'),goal=el('textarea'),model=el('select'),format=el('select'),review=el('input'),notice=el('p','','field-hint'),spec=el('details');
   goal.rows=5;goal.maxLength=5000;review.type='checkbox';review.checked=true;
   form.append(el('h3',a.title),el('p',a.description),el('p','Разрешены только подготовка текста, проверка, согласование и экспорт файла. Нет доступа к почте, файлам, ключам, сети или операциям от имени пользователя через этот шаблон.','field-hint'));
   spec.append(el('summary','Инструкция агента · посмотреть'),el('pre',a.instruction,'artifact-preview'));
   if(a.source){const link=el('a','Исходная конфигурация · '+a.author);link.href=a.source;link.target='_blank';link.rel='noopener noreferrer';const lic=el('a','Лицензия MIT');lic.href='/web/agentix-lobe-LICENSE.txt';spec.append(link,el('p','В Agentix адаптированы название, метаданные и ограничения исполнения.'),lic);}
   form.append(spec);
   if(!isAuthenticated()){form.append(button('Войти для запуска',()=>openAuth?.()));detail.append(form);return;}
   const names={'velia-flash':'Flash','velia-quantum':'Quantum','velia-pro':'PRO'};
   const available=MODELS.filter(m=>models().includes(m));
   for(const id of available){const o=el('option',names[id]);o.value=id;model.append(o);}
   for(const id of FORMATS){const o=el('option',id==='none'?'Текст в поручении':id.toUpperCase());o.value=id;format.append(o);}
   let ready=false,attempt=null;notice.setAttribute('role','status');
   const submit=button('Сохранить поручение',async()=>{
     if(busy||!valid()||!ready)return;
     if(!isAuthenticated()||!models().includes(model.value)){toast('Модель или аккаунт недоступны.');return;}
     const args={id:a.id,goal:goal.value,model:model.value,format:format.value,review:review.checked,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'};
     try{
       const fingerprint=JSON.stringify(args);if(attempt?.fingerprint!==fingerprint)attempt={fingerprint,id:crypto.randomUUID()};
       const payload=agentixPlan({...args,requestId:attempt.id});busy=true;submit.disabled=true;
       const mission=await client.create(payload,signal);
       if(valid()){toast('Поручение сохранено. Проверь план и запусти вручную.');open('autopilot',{tab:'missions',missionId:mission.id});}
     }catch(e){if(valid())notice.textContent=e.message;}finally{busy=false;if(valid())submit.disabled=!ready;}
   });submit.disabled=true;submit.className='feature-primary';
   form.append(label('Задача',goal),label('Модель',model),label('Результат',format),label('Дополнительная проверка моделью',review),el('p','Один или два вызова модели; точная стоимость заранее не рассчитана. Сохранение не запускает генерацию.','field-hint'),submit,notice);detail.append(form);
   if(!client||!available.length){notice.textContent='Нет доступных моделей или поручений.';return;}
   notice.textContent='Проверяю доступность…';
   try{const c=await client.catalog();if(!valid()||!form.isConnected)return;ready=c.available===true&&['text.draft','review','document.export'].every(id=>c.tools?.some(t=>t.name===id));notice.textContent=ready?'':'Поручения недоступны.';submit.disabled=!ready;}catch(e){if(valid()&&form.isConnected)notice.textContent=e.message;}
 }
 search.oninput=draw;category.onchange=draw;draw();
}

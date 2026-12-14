import {mountBusinessBuilder} from './agentix-business-builder.mjs';
import {mountAgentixCatalog} from './agentix-catalog.mjs';
import {mountAgentixDeveloper} from './agentix-developer.mjs';
import {mountAgentixTeams} from './agentix-teams.mjs';
import {mountAgentixApiPlatform} from './agentix-api-platform.mjs';
/**
 * Agentix: informational preview only. No project provisioning, API tokens,
 * remote calls, billable operations or integration activation are exposed here.
 */
export const AGENTIX_MODES = Object.freeze([
  {title:'Agentix API',tag:'Разработчикам',summary:'Единая точка интеграции интеллектуальных возможностей в серверные продукты.',
   detail:'Диалоги, работа с данными, мультимодальные сценарии, выполнение разрешённых задач и асинхронные операции через версионированные контракты.',
   points:['REST API и потоковые ответы','Изолированные проекты и ключи','Контроль расхода и журнал событий']},
  {title:'Agentix Embed',tag:'Сайтам и платформам',summary:'Готовый ассистент внутри интерфейса сайта, SaaS или пользовательского кабинета.',
   detail:'Визуальная интеграция с настройкой бренда, языков, базы знаний, поведения и доступных пользователю действий.',
   points:['Встраиваемый Web SDK','Velia или White Label','Пользовательские роли и разрешения']},
  {title:'Agentix Agents',tag:'Процессам и командам',summary:'Интеллектуальные агенты для реальных рабочих процессов.',
   detail:'Работа с разрешёнными инструментами компании, подтверждениями значимых действий и отслеживанием выполнения задач.',
   points:['Задачи, расписания и webhooks','Интеграции с бизнес-системами','Политики действий и аудит']}
]);
export const AGENTIX_LAYERS = Object.freeze([
  ['01','Интеграция','API · SDK · Embed · Webhooks'],
  ['02','Доступ','Организации · проекты · роли · права'],
  ['03','Оркестрация','Диалог · память · маршрутизация · агенты'],
  ['04','Velyon Core','Flash · Quantum · PRO · Voice · Vision'],
  ['05','Исполнение','Инструменты · знания · задачи · подтверждения'],
  ['06','Контроль','Квоты · аудит · стоимость · наблюдаемость']
]);
export const AGENTIX_DELIVERY = Object.freeze([
  ['01','Основа','Контракты доступа, изоляция организаций и проектов, план управления и безопасность.'],
  ['02','Подключение','API для диалогов и агентов, SDK, изоляция данных и тестовая среда.'],
  ['03','Инструменты','Базы знаний, действия в SaaS, разрешения, webhooks и управление сессиями.'],
  ['04','Коммерческий запуск','Учёт использования, биллинг, кабинеты, метрики, SLA и массовые интеграции.']
]);
const el=(tag,text,cls)=>{
  const n=document.createElement(tag);
  if(text!==undefined&&text!==null)n.textContent=String(text);
  if(cls)n.className=cls;
  return n;
};
function card(title,description,items=[],tag) {
  const section=el('article',null,'agentix-card');
  if(tag)section.append(el('small',tag,'agentix-kicker'));
  section.append(el('h3',title),el('p',description));
  if(items.length){const list=el('ul');for(const item of items)list.append(el('li',item));section.append(list);}
  return section;
}
// Native, keyboard-accessible navigation; no new dependencies.
const ICON_PATHS=Object.freeze({
  catalog:['M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z'],
  teams:['M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2','M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8','M22 21v-2a4 4 0 0 0-3-3.9','M16 3.2a4 4 0 0 1 0 7.6'],
  library:['m12 2 10 5-10 5L2 7z','m2 12 10 5 10-5','m2 17 10 5 10-5'],
  builder:['M12 5v14M5 12h14','M4 4h16v16H4z'],
  developer:['m8 6-6 6 6 6m8-12 6 6-6 6','m14 4-4 16'],
  info:['M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20','M12 11v6m0-10h.01'],
  arrow:['m9 18 6-6-6-6'],
  forward:['M4 12h15m-6-6 6 6-6 6']
});
function glyph(name,cls='agentix-glyph'){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');
  svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.65');
  svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
  svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');svg.setAttribute('class',cls);
  for(const d of ICON_PATHS[name]||[]){const p=document.createElementNS(ns,'path');p.setAttribute('d',d);svg.append(p);}
  return svg;
}
function tile(details,name,title,description){
  details.classList.add('agentix-entry');
  let summary=details.querySelector('summary');
  if(!summary){summary=el('summary');details.prepend(summary);}
  summary.className='agentix-entry-summary';
  const icon=el('span',null,'agentix-entry-icon');icon.append(glyph(name));
  const copy=el('span',null,'agentix-entry-copy');
  copy.append(el('strong',title),el('small',description));
  summary.replaceChildren(icon,copy,glyph('arrow','agentix-entry-arrow'));
  return summary;
}
export function openAgentixCatalog(panel,summary){
  panel.open=true;
  summary.focus({preventScroll:true});
  panel.scrollIntoView({block:'start',behavior:'auto'});
}
export function mountAgentix(root,{onHandoff,onSave,onList,onStatus,isAuthenticated,client,models,signal,open,openAuth,toast,notebook,currentAccount}={}) {
  root.replaceChildren();
  root.classList.add('agentix-page');
  const hero=el('section',null,'agentix-hero agentix-home-hero');
  const mark=el('span',null,'agentix-hero-mark');mark.append(glyph('library'));
  const copy=el('div',null,'agentix-hero-copy');
  copy.append(el('span','VELIA PLATFORM · VELYON CORE','agentix-overline'),el('h2','Agentix'),el('p','Маркетплейс помощников и конструктор приложений'));
  const introRow=el('div',null,'agentix-hero-intro');introRow.append(copy,mark);hero.append(introRow);
  hero.append(el('p','Выберите готового ИИ-помощника или создайте своё решение.','agentix-hero-description'));
  const benefits=el('div',null,'agentix-hero-features');
  for(const [name,label] of [['catalog','Каталог'],['builder','Конструктор'],['library','Velyon Core']]){
    const item=el('span');item.append(glyph(name),el('span',label));benefits.append(item);
  }
  hero.append(benefits);
  const cta=el('button',null,'agentix-hero-cta');cta.type='button';
  cta.append(glyph('catalog'),el('span','Открыть каталог'),glyph('forward'));
  hero.append(cta);root.append(hero);
  const teams=el('details',null,'feature-advanced');root.append(teams);
  mountAgentixTeams(teams,{client,models,currentAccount,isAuthenticated,signal,open,openAuth,toast});
  tile(teams,'teams','Команды помощников','Объединяйте ИИ для сложных задач');
  const library=el('details',null,'feature-advanced');root.append(library);
  tile(library,'library','Мои помощники','Создавайте и сохраняйте своих агентов');
  const builder=el('details',null,'feature-advanced');root.append(builder);
  tile(builder,'builder','Создать приложение','Конструктор SaaS и цифровых продуктов');
  mountBusinessBuilder(builder,{onHandoff,onSave,onList,onStatus,isAuthenticated});
  const catalogPanel=el('details',null,'feature-advanced');root.append(catalogPanel);
  const catalogSummary=tile(catalogPanel,'catalog','Каталог помощников','Готовые агенты по специализациям');
  const catalog=el('section',null,'agentix-block agentix-catalog-content');catalogPanel.append(catalog);
  const revealCatalog=()=>{catalogPanel.open=true;};
  cta.addEventListener('click',()=>openAgentixCatalog(catalogPanel,catalogSummary));
  mountAgentixCatalog(catalog,{client,models,isAuthenticated,signal,open,openAuth,toast,notebook,currentAccount,library,onSelect:revealCatalog});
  const api=el('details',null,'feature-advanced');root.append(api);
  tile(api,'developer','Agentix API','API-ключи, проекты, статистика и документация');
  mountAgentixApiPlatform(api,{isAuthenticated,currentAccount,openAuth,signal});
  const developer=el('details',null,'feature-advanced');root.append(developer);
  mountAgentixDeveloper(developer,{notebook,currentAccount,signal,openAuth,toast});
  tile(developer,'developer','Кабинет разработчика','Версии, безопасность и модерация');

  const architectureInfo=el('details',null,'feature-advanced');tile(architectureInfo,'info','О платформе','Архитектура, интеграции и безопасность');root.append(architectureInfo);
  const intro=el('section',null,'agentix-block');
  intro.append(el('h2','Что такое Agentix'),el('p','Agentix превращает Velyon Core в технологический слой для разработчиков и компаний. Пользователи получают интеллектуального помощника непосредственно в привычном продукте, а его владелец управляет доступом, функциональностью, данными и расходами.'));
  const metrics=el('div',null,'agentix-benefits');
  for(const [title,body] of [['Для SaaS','Встраиваемый интеллект с доступом к разрешённым функциям продукта.'],['Для бизнеса','Агенты, которые помогают сотрудникам и выполняют согласованные процессы.'],['Для разработчиков','Версионированные API, SDK и предсказуемые контракты.']]){
    metrics.append(card(title,body));
  }
  intro.append(metrics);architectureInfo.append(intro);

  const modes=el('section',null,'agentix-block');
  modes.append(el('h2','Три способа подключения'),el('p','Выберите формат интеграции под архитектуру вашего продукта.','agentix-muted'));
  const modeGrid=el('div',null,'agentix-grid');
  for(const mode of AGENTIX_MODES)modeGrid.append(card(mode.title,mode.summary+' '+mode.detail,mode.points,mode.tag));
  modes.append(modeGrid);architectureInfo.append(modes);

  const architecture=el('section',null,'agentix-block');
  architecture.append(el('h2','Архитектура платформы'),el('p','Шесть логических слоёв отделяют пользовательские продукты от выполнения задач и управления инфраструктурой.','agentix-muted'));
  const layers=el('ol',null,'agentix-layers');
  for(const [num,title,details] of AGENTIX_LAYERS){
    const row=el('li',null,'agentix-layer');
    row.append(el('span',num,'agentix-layer-index'));
    const copy=el('div');copy.append(el('strong',title),el('span',details));row.append(copy);layers.append(row);
  }
  architecture.append(layers);architectureInfo.append(architecture);

  const useCases=el('section',null,'agentix-block');
  useCases.append(el('h2','Где используется Agentix'));
  const cases=el('div',null,'agentix-grid');
  for(const [title,body] of [
    ['CRM и продажи','Подготовка сводок, анализ сделок, работа с клиентскими карточками при наличии разрешений.'],
    ['Электронная коммерция','Подбор товаров, консультации, помощь с заказами и поддержкой.'],
    ['Образование','Персональные объяснения, сценарии обучения и сопровождение учеников.'],
    ['Корпоративные системы','Поиск по знаниям, составление документов, автоматизация внутренних операций.'],
    ['Сервисы разработчиков','Помощник в интерфейсе продукта, интеграции с репозиториями, документацией и задачами.'],
    ['Устройства и робототехника','Интерфейсы взаимодействия и управляющие сценарии с независимыми ограничителями безопасности.']
  ])cases.append(card(title,body));
  useCases.append(cases);architectureInfo.append(useCases);

  const safeguards=el('section',null,'agentix-block');
  safeguards.append(el('h2','Контроль, доверие, безопасность'));
  safeguards.append(card('Организация контролирует свой контур','Проектные границы и права определяют, какие данные и действия доступны каждому подключению.',[
    'Раздельные организации, проекты, среды и API-ключи',
    'Минимальные разрешения, роли, авторизация и серверная проверка каждого действия',
    'Подтверждения значимых операций и ограничение внешних эффектов',
    'Раздельный учёт запросов, квот, стоимости и аудита',
    'Политики хранения данных и настройки конфиденциальности'
  ]));
  architectureInfo.append(safeguards);

  const roadmap=el('section',null,'agentix-block');
  roadmap.append(el('h2','Этапы развития'));
  const timeline=el('ol',null,'agentix-roadmap');
  for(const [num,title,description] of AGENTIX_DELIVERY){
    const item=el('li');item.append(el('span',num,'agentix-layer-index'));
    const copy=el('div');copy.append(el('strong',title),el('p',description));item.append(copy);timeline.append(item);
  }
  roadmap.append(timeline);architectureInfo.append(roadmap);

  const note=el('section',null,'agentix-note');
  note.append(el('strong','Границы текущей версии'),el('p','Каталог сохраняет черновики поручений. Кабинет разработчика готовит подписанные приватные заявки. Коммерческие API-ключи, вызовы моделей через API, публичная публикация, продажи и выплаты пока не открыты.'));
  root.append(note);
}

// Purchase preparation only. No client callback or redirect can grant credits.
import {mountSubscriptionPlans} from './subscription-plans.mjs';
export function tokenPackages(catalog) {
  if (catalog?.ok !== true || !Array.isArray(catalog.topups)) return [];
  const seen = new Set();
  return catalog.topups.flatMap(pack => {
    const credits = pack?.credits, price = pack?.store_price_usd;
    if (!Number.isSafeInteger(credits) || credits <= 0 || seen.has(credits) ||
        typeof price !== 'number' || !Number.isFinite(price) || price <= 0 || price > 100000) return [];
    seen.add(credits);
    return [{credits, price, currency:'USD'}];
  }).sort((a,b) => a.credits - b.credits);
}

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

const featureNames = {
  chat:'Чат Flash',voice:'Голос',vision_documents:'Фото и документы',agent:'Agent',
  medical_nutrition_finance:'Здоровье, диета и финансы',travel:'Путешествия',
  integrations:'Интеграции',research_it:'Исследования и IT Studio',deepalpha:'DeepAlpha',
  subchats_mini_agents:'Подчаты и мини-агенты',scheduled_tasks:'Задания по расписанию',quantum_pro:'Quantum / PRO',
};
const featureNamesEn = {
  chat:'Flash chat',voice:'Voice',vision_documents:'Photos and documents',agent:'Agent',
  medical_nutrition_finance:'Health, nutrition and finance',travel:'Travel',
  integrations:'Integrations',research_it:'Research and IT Studio',deepalpha:'DeepAlpha',
  subchats_mini_agents:'Subchats and mini-agents',scheduled_tasks:'Scheduled tasks',quantum_pro:'Quantum / PRO',
};
const levelsEn={standard:'Available',basic:'Basic',full:'Full',deep:'Deep',advanced:'Advanced',
  priority:'Priority',credits:'Usage credits',unavailable:'—'};
const isRussian=()=> (document.documentElement?.lang||'ru').startsWith('ru');
const levels={standard:'Доступно',basic:'Базовый',full:'Полный',deep:'Глубокий',advanced:'Расширенный',
  priority:'Приоритетный',credits:'За токены',unavailable:'—'};
export function mountPlanDesign(root,catalog) {
  const plans=catalog?.plan_design;
  if(!Array.isArray(plans)||plans.length!==4||!['free','plus','pro','max'].every((key,i)=>
    plans[i]?.plan_code===key&&((plans[i]?.status==='preview'&&plans[i]?.enforced===false)||(plans[i]?.status==='active'&&plans[i]?.enforced===true))&&
    Object.keys(featureNames).every(id=>Object.hasOwn(levels,plans[i]?.features?.[id]))))return null;
  const details=element('details',undefined,'feature-card feature-advanced');
  const ru=isRussian();
  details.append(element('summary',ru?'Модели Велии':'VELIA models'));
  const active=plans.every(p=>p.enforced===true);
  details.append(element('p',ru?(active?'Доступ по тарифам включён для Quantum / PRO, фоновых задач, расширенных исследований, IT-работ, записи Google / Shopify и новостного DeepAlpha. Остальные отличия внедряются отдельно; состояние дробного бюджета отображается ниже.':'Новая система тарифов подготовлена. Пока действует текущий доступ: дробное списание и новый дневной бюджет ещё не включены.'):(active?'Plan access applies to Quantum / PRO, background tasks, advanced research, IT work, Google / Shopify write actions and DeepAlpha news. Other limits may use separate rules.':'New plan rules are in preview. Current access and usage rules remain unchanged.'),'field-hint'));
  const scroll=element('div');scroll.style.overflowX='auto';
  const table=element('table');table.style.minWidth='580px';table.style.width='100%';
  const head=element('thead'),header=element('tr');
  for(const name of [ru?'Возможности':'Features','Free','Plus','Pro','Max'])header.append(element('th',name));
  head.append(header);table.append(head);
  const body=element('tbody');
  for(const [id,label] of Object.entries(ru?featureNames:featureNamesEn)){
    const row=element('tr');row.append(element('th',label));
    for(const plan of plans)row.append(element('td',(ru?levels:levelsEn)[plan.features[id]]));
    body.append(row);
  }
  table.append(body);scroll.append(table);details.append(scroll);
  const meter=plans[0].flash_text_daily_active===true;
  details.append(element('p',ru?((meter?'Текстовый Flash на Free: до 5 токенов в сутки без накопления. Остальные инструменты сохраняют прежние правила. ':'Планируемый Free: до 5 токенов в сутки без накопления. ')+'Покупные и начисленные по оплаченной подписке остатки сохраняются; баланс компании отдельный.'):((meter?'Free Flash text: up to 5 credits daily, no carryover. Other tools use separate rules. ':'Planned Free: up to 5 credits daily, no carryover. ')+'Unused purchased and subscription credits carry over. Company credits are separate.'),'field-hint'));
  root.append(details);return details;
}

// The amounts are supplied by the authenticated economy catalog, not inferred
// from the selected model or used to authorize charges in the browser.
const plansOwn=Object.freeze(['free','plus','pro','max']);
const discountOwn=Object.freeze({free:0,plus:30,pro:50,max:50});
const previewOwn=Object.freeze({free:'0.05',plus:'0.03',pro:'0.02',max:'0.02'});
export function ownModelTariff(catalog) {
  const t=catalog?.byok_tariff;
  const verified=catalog?.ok===true&&
    ((t?.status==='preview'&&t.enforced===false)||(t?.status==='active'&&t.enforced===true))&&
    plansOwn.every(code=>t.reply_credits?.[code]===previewOwn[code]&&t.discounts?.[code]===discountOwn[code]);
  return {verified,active:verified&&t.enforced===true,prices:verified?t.reply_credits:previewOwn,discounts:discountOwn};
}
export function mountOwnModelTariff(root,catalog) {
  const ru=isRussian(), tariff=ownModelTariff(catalog);
  const details=element('details',undefined,'feature-card feature-advanced own-model-tariff');
  details.append(element('summary',ru?'Свои модели':'Your own models'));
  const status=element('p',tariff.active
    ?(ru?'За успешный текстовый ответ':'Per successful text reply')
    :(ru?'Планируемый тариф · списания не подтверждены':'Planned pricing · billing not confirmed'),'own-model-tariff-status');
  details.append(status);
  details.append(element('p',ru?'Модель оплачивается напрямую в OpenRouter. Отдельный тариф Велии покрывает только её сервис.':'Pay OpenRouter directly for the model. This separate VELIA tariff covers its service only.','field-hint'));
  const list=element('dl',undefined,'own-model-tariff-list');
  const amount=price=>new Intl.NumberFormat(ru?'ru-RU':'en',{minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(price));
  for(const code of plansOwn) {
    const row=element('div',undefined,'own-model-tariff-row');
    const title=element('dt',code[0].toUpperCase()+code.slice(1));
    const discount=tariff.discounts[code];
    if(discount)title.append(element('small',(ru?'от ':'at least ')+discount+'%'+(ru?' скидки':' off'),'own-model-discount'));
    const price=element('dd',amount(tariff.prices[code])+(ru?' токена':' credits'));
    row.append(title,price);list.append(row);
  }
  details.append(list);
  details.append(element('p',ru?'Свои модели сейчас доступны только в текстовом чате. Для голоса, файлов и Agent выбери модели Велии. Сторонние платные API не входят в скидку.':'Own models currently support text chat only. For voice, files and Agent, choose VELIA models. Discounts exclude third-party paid APIs.','field-hint'));
  root.append(details);
  return details;
}

export function mountTokenPurchase(root, catalog, options={}) {
  mountSubscriptionPlans(root, options);
  if(!mountPlanDesign(root,catalog)){
    const ru=isRussian(), details=element('details',undefined,'feature-card feature-advanced');
    details.append(element('summary',ru?'Модели Велии':'VELIA models'),element('p',ru?'Не удалось загрузить возможности тарифов. Обнови раздел.':'Could not load plan features. Refresh this section.','field-hint'));
    root.append(details);
  }
  mountOwnModelTariff(root,catalog);
  const section = element('section', undefined, 'feature-card token-purchase');
  const title = element('h3', 'Купить токены');
  section.append(title, element('p', 'Токены VELIA — внутренний баланс для платных возможностей сервиса. Это не криптовалюта; обмен на деньги не предусмотрен.'));
  section.append(element('p', 'Оплата картой через Creem готовится к запуску.', 'field-hint'));
  const packs = tokenPackages(catalog);
  if (packs.length) {
    const group = element('fieldset', undefined, 'token-packages');
    group.append(element('legend', 'Выбери пакет'));
    const total = element('p', undefined, 'token-total');
    total.setAttribute('aria-live', 'polite');
    const money = price => new Intl.NumberFormat('ru-RU', {style:'currency',currency:'USD'}).format(price);
    const choose = pack => {total.textContent = `${pack.credits.toLocaleString('ru-RU')} токенов · ${money(pack.price)}`;};
    packs.forEach((pack,index) => {
      const label = element('label', undefined, 'token-package');
      const input = element('input');
      input.type = 'radio'; input.name = 'velia-token-package'; input.value = String(pack.credits); input.checked = index === 0;
      input.addEventListener('change', () => {choose(pack);options.productEvent?.('topup_interest','billing');});
      label.append(input, element('strong', `${pack.credits.toLocaleString('ru-RU')} токенов`), element('span', money(pack.price)));
      group.append(label);
    });
    choose(packs[0]);
    section.append(group,total,element('p','Цены — из действующего каталога VELIA. Итоговая сумма с применимыми налогами будет показана перед оплатой.','field-hint'));
  } else {
    section.append(element('p','Пакеты сейчас недоступны. Обнови раздел немного позже.','field-hint'));
  }
  const button = element('button','Оплата картой — скоро','feature-primary');
  button.type = 'button'; button.disabled = true;
  // Deliberately ignore billing_enabled: the existing catalog flag enables
  // Google Play, not Creem. Card acceptance requires a separate server release.
  section.append(button,element('p','Разовое пополнение картой пока недоступно. Подписки выше доступны при активном платёжном подключении. Выбор пакета не создаёт заказ.','field-hint'));
  const help = element('details');
  help.append(element('summary','Как будет проходить покупка'));
  const steps = element('ol');
  for (const text of ['Выбери пакет токенов.','Оплати картой на защищённой странице оплаты.','После подтверждения платежа токены появятся на балансе VELIA.']) steps.append(element('li',text));
  help.append(steps);
  section.append(help);
  root.append(section);
  return section;
}

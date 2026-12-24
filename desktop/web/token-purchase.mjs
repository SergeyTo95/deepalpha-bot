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
const levels={standard:'Доступно',basic:'Базовый',full:'Полный',deep:'Глубокий',advanced:'Расширенный',
  priority:'Приоритетный',credits:'За токены',unavailable:'—'};
export function mountPlanDesign(root,catalog) {
  const plans=catalog?.plan_design;
  if(!Array.isArray(plans)||plans.length!==4||!['free','plus','pro','max'].every((key,i)=>
    plans[i]?.plan_code===key&&((plans[i]?.status==='preview'&&plans[i]?.enforced===false)||(plans[i]?.status==='active'&&plans[i]?.enforced===true))&&
    Object.keys(featureNames).every(id=>Object.hasOwn(levels,plans[i]?.features?.[id]))))return null;
  const details=element('details',undefined,'feature-card feature-advanced');
  details.append(element('summary','Сравнение возможностей тарифов'));
  const active=plans.every(p=>p.enforced===true);
  details.append(element('p',active?'Доступ по тарифам включён для Quantum / PRO, фоновых задач, расширенных исследований, IT-работ, записи Google / Shopify и новостного DeepAlpha. Остальные отличия внедряются отдельно; состояние дробного бюджета отображается ниже.':'Новая система тарифов подготовлена. Пока действует текущий доступ: дробное списание и новый дневной бюджет ещё не включены.','field-hint'));
  const scroll=element('div');scroll.style.overflowX='auto';
  const table=element('table');table.style.minWidth='580px';table.style.width='100%';
  const head=element('thead'),header=element('tr');
  for(const name of ['Возможности','Free','Plus','Pro','Max'])header.append(element('th',name));
  head.append(header);table.append(head);
  const body=element('tbody');
  for(const [id,label] of Object.entries(featureNames)){
    const row=element('tr');row.append(element('th',label));
    for(const plan of plans)row.append(element('td',levels[plan.features[id]]));
    body.append(row);
  }
  table.append(body);scroll.append(table);details.append(scroll);
  const meter=plans[0].flash_text_daily_active===true;
  details.append(element('p',(meter?'Текстовый Flash на Free: до 5 токенов в сутки без накопления. Остальные инструменты сохраняют прежние правила. ':'Планируемый Free: до 5 токенов в сутки без накопления. ')+'Покупные и начисленные по оплаченной подписке остатки сохраняются; баланс компании отдельный.','field-hint'));
  root.append(details);return details;
}

export function mountTokenPurchase(root, catalog, options={}) {
  mountSubscriptionPlans(root, options);
  mountPlanDesign(root,catalog);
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

const PLANS = Object.freeze({free:'Free',plus:'Plus',pro:'Pro',max:'Max'});
const PLAN_USE = {
  free:'Повседневные вопросы и черновики с Flash.',
  plus:'Регулярная работа над документами и поручениями.',
  pro:'Больше месячного бюджета для исследований и работы с файлами.',
  max:'Самый большой месячный бюджет для частых объёмных задач.',
};
const integer = value => Number.isSafeInteger(value) && value>=0 ? value : null;
const exact = value => typeof value==='string' && /^(0|[1-9][0-9]{0,11})\.[0-9]{2}$/.test(value) ? value : null;
function meterView(account){
  const m=account?.credit_meter;
  if(m?.mode!=='flash_text_only')return null;
  if(m.status==='unavailable')return {unavailable:true};
  if(m.owner_exempt===true)return {owner:true};
  if(m.enforced!==true)return null;
  const paid=exact(m.paid_available_credits),remaining=exact(m.daily_remaining_credits),limit=exact(m.daily_limit_credits);
  if(remaining!==null&&limit==='5.00'&&/^\d{4}-\d{2}-\d{2}$/.test(m.day_utc||'')&&Number(remaining)<=5)
    return {remaining,limit,paid,day:m.day_utc,voice:exact(m.voice_reply_credits),agent:m.agent_meter===true};
  if(m.paid_enforced===true&&paid!==null)return {paid,voice:exact(m.voice_reply_credits),agent:m.agent_meter===true};
  return {unavailable:true};
}
const format = value => value===null ? '—' : new Intl.NumberFormat('ru-RU').format(value);
function expiry(value) {
  if(typeof value!=='string' || !/^\d{4}-\d{2}-\d{2}T/.test(value))return null;
  const date=new Date(value.replace(/(\.\d{3})\d+/,'$1')+(/[zZ]$|[+-]\d\d:\d\d$/.test(value)?'':'Z'));
  return Number.isFinite(date.getTime()) ? date : null;
}
export function balanceOverview(account, usage, {now=Date.now()}={}) {
  const code=Object.hasOwn(PLANS,account?.plan_code)?account.plan_code:'free';
  const until=code==='free'?null:expiry(account?.subscription_until);
  const meter=meterView(account);
  return {code,plan:PLANS[code],meter,credits:meter?.paid??format(integer(account?.credits)),
    status:code==='free'?'Бесплатный доступ':until?(until.getTime()>now?'Доступ до '+new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',year:'numeric'}).format(until):'Период подписки завершён'):'Данные периода уточняются',
    messages:format(integer(usage?.user_messages)),hasUsage:integer(usage?.user_messages)!==null,
    hasBalance:integer(account?.credits)!==null};
}
function node(tag,text,css) {
  const item=document.createElement(tag);
  if(text!==undefined)item.textContent=text;
  if(css)item.className=css;
  return item;
}
export function mountBalanceOverview(root,{account=null,usage=null,now=Date.now()}={}) {
  const view=balanceOverview(account,usage,{now});
  const section=node('section',undefined,'balance-overview');section.setAttribute('aria-label','Баланс и текущий тариф');
  const hero=node('article',undefined,'balance-hero');
  const amount=node('div',undefined,'balance-amount');
  amount.append(node('span','БАЛАНС VELIA','balance-eyebrow'),node('p',view.credits,'balance-number'),
    node('span','токенов доступно','balance-unit'),node('p',view.hasBalance?'Твой запас для задач с Велией.':'Не удалось загрузить баланс. Попробуй обновить раздел.','balance-caption'));
  const plan=node('div',undefined,'balance-plan');
  const badge=node('span',view.plan,'balance-plan-badge balance-plan-'+view.code);
  plan.append(node('span','ТЕКУЩИЙ ТАРИФ','balance-eyebrow'),badge,node('p',view.status,'balance-plan-status'),
    node('p',PLAN_USE[view.code],'balance-caption'));
  const link=node('a','Посмотреть тарифы ↓','balance-plan-link');link.href='#velia-memberships';plan.append(link);
  hero.append(amount,plan);section.append(hero);
  if(view.meter){
    const m=view.meter, card=node('article',undefined,'feature-card');
    if(m.owner)card.append(node('p','Владелец: бюджет Flash не ограничивает аккаунт.'));
    else if(m.unavailable)card.append(node('p','Не удалось проверить дробный баланс. Обнови раздел.'));
    else if(m.remaining!==undefined)card.append(node('strong',m.remaining+' / '+m.limit+' токенов на сегодня'),
      node('p','Дневной бюджет подключенных функций Flash обновляется в 00:00 UTC, остаток не переносится. Покупные токены не расходуются из этого бюджета.'));
    else card.append(node('strong','Дробное списание текстового Flash'),
      node('p','Списание по измеренной стоимости успешного ответа. Неиспользованные покупные токены сохраняются.'));
    if(!m.owner&&!m.unavailable){
      if(m.voice)card.append(node('p','Голосовой Flash: '+m.voice+' токена за подготовленный успешный ответ; аудиофрагменты отдельно не тарифицируются.','balance-caption'));
      if(m.agent)card.append(node('p','Agent: учёт измеренных облачных вызовов моделей по общему балансу; неопределённая стоимость локальных операций не списывается.','balance-caption'));
      card.append(node('p','Остальные инструменты пока используют прежние правила.','balance-caption'));
    }
    section.append(card);
  }

  if(view.hasUsage) {
    const activity=node('article',undefined,'balance-activity');
    const value=node('div',undefined,'balance-activity-value');value.append(node('strong',view.messages),node('span','учтено ответов сегодня'));
    const context=node('p','Показаны ответы из доступной статистики аккаунта.','balance-caption');
    activity.append(value,context);section.append(activity);
  }
  const help=node('details',undefined,'feature-card');
  help.append(node('summary','Сколько расходуют разные задачи'),
    node('p','Примеры на главной, демонстрационная игра и калькулятор из галереи используют 0 токенов.'),
    node('p','Для платных задач расход зависит от инструмента и объёма. Токен VELIA — единица внутреннего баланса, а не токен модели. До подтверждения серверного расчёта точную стоимость задачи показать нельзя.'));
  section.append(help);root.append(section);return section;
}

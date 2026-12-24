import {MISSION_LABELS,missionError,activeMission} from './missions.mjs';
import {mountGameExport,gamePreviewLink} from './game-preview.mjs';
import {financeReport} from './finance.mjs';
import {openArtifact} from './artifacts.mjs';
import {mountHotelGallery,mountPlaceGallery} from './hotel-gallery.mjs';
import {loadMapLibrary} from './map.mjs';
import {mountOfferImport,offerAmount} from './shopping-offers.mjs';
const node=(tag,text,className)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;};
const button=(text,action)=>{const e=node('button',text);e.type='button';e.onclick=action;return e;};
const active=activeMission;
const roleNames={finance:'Финансы',records:'Память и записи',workspace:'Рабочие сервисы',research:'Исследователь',travel:'Путешествия',writer:'Автор',builder:'Создатель файлов и игр',review:'Согласование'};
const checkNames={ground_search_only:'Расписание, цены и доступность проверь на сайте оператора.',semantic_review:'Смысл и факты нужно проверить.',unknown_source:'В тексте есть ссылка на неизвестный шаг.',missing_source_links:'В тексте не указаны ссылки на полученные результаты.',no_search_results:'Поиск не вернул источников.',flight_search_only:'Цены и наличие мест нужно проверить у продавца.',hotel_search_only:'Цены и наличие номеров нужно проверить у продавца.',trip_search_only:'Это план поездки, не единая бронь. Перепроверь цены, даты и условия у каждого продавца.'};
const stepStates={pending:'Ожидает',running:'Выполняется',completed:'Готово',awaiting_approval:'Нужно подтверждение',failed:'Не выполнен',uncertain:'Результат не подтверждён'};
function supervisionPanel(m){
  const s=m.supervision;if(!s)return null;
  const box=node('details');box.append(node('summary','Команда и ход работы'));
  box.append(node('p','Координатор распределяет шаги последовательно. Роли используют существующие инструменты и выбранную модель, без запуска отдельной команды моделей.','notebook-hint'));
  const roles=(s.roles||[]).map(r=>roleNames[r]).filter(Boolean);
  if(roles.length)box.append(node('p','Команда · '+roles.join(' · ')));
  if(!m.needs_plan)box.append(node('p','Шаги с моделью: '+s.model_steps_done+' из '+s.model_steps+' · Поиск: '+s.search_steps));
  if(s.history_available)box.append(node('small','Запусков шагов: '+s.dispatches+'. Это не число API-запросов и не стоимость. Оплата по действующим правилам модели.'));
  box.append(node('p','Автопроверка структуры и подтверждений не расходует токены. Она не подтверждает истинность текста.','notebook-hint'));
  const history=node('ol');
  for(const e of (s.history||[]).slice(-20).reverse()){
    const step=e.step&&m.steps.find(x=>x.id===e.step),status=e.step?stepStates[e.status]:MISSION_LABELS[e.status];
    if(!status||!Number.isFinite(e.at))continue;
    history.append(node('li',new Date(e.at*1000).toLocaleString()+' · '+(step?step.title+' · ':'')+status));
  }
  if(s.history?.length)box.append(node('strong','Последние события'),history);
  else box.append(node('small','История появится при следующем изменении состояния.'));
  return box;
}
const meetingBrief = {
  title: 'Брифинг к встречам',
  goal: 'Проверь мой Google Календарь на завтра по часовому поясу устройства. ' +
    'Для каждой встречи подготовь короткий брифинг: время, цель по календарю, вопросы для обсуждения и что нужно подготовить. ' +
    'Отдельно отметь, где информации не хватает. Если встреч нет, скажи об этом. Только прочитай календарь и подготовь текст.',
};
export function shoppingCard(data,{onPriceReminder}={}){
  const box=node('section',undefined,'feature-card travel-card');
  box.append(travelHeading(travelText('Товары и цены','Products and prices'),'🛒'));
  const p=data.parameters||{};
  box.append(node('strong',[p.product,p.market].filter(Boolean).join(' · ')));
  box.append(node('p',travelText('Цены из фрагментов поиска, не проверенные предложения. Точную модификацию, цену, доставку и наличие проверь у продавца.','Prices from search snippets, not verified offers. Confirm the exact variant, price, shipping and stock with the seller.'),'notebook-hint'));
  if(data.searched_at)box.append(node('small',travelText('Поиск: ','Search: ')+new Date(data.searched_at).toLocaleString()));
  for(const item of data.results||[]){
    const row=node('section',undefined,'feature-card');row.append(node('strong',item.title));
    row.append(node('small',item.match==='name_in_title'?travelText('Название совпало; модификация не подтверждена','Name matches; variant unconfirmed'):travelText('Связанный источник / возможный аналог','Related source / possible alternative')));
    if(item.price_hint)row.append(node('p',travelText('Указано в выдаче: ','Search snippet: ')+item.price_hint.amount+' '+item.price_hint.currency));
    row.append(node('p',item.snippet,'notebook-hint'));
    try{const u=new URL(item.url);if(u.protocol==='https:'){const a=node('a',travelText('Открыть источник','Open source'));a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';row.append(a);}}catch{}
    box.append(row);
  }
  if(!data.results?.length)box.append(node('p',travelText('Цены не получены. Можно открыть поиск вручную.','Prices unavailable. Open the search manually.')));
  try{const u=new URL(data.search_url);if(u.origin==='https://www.google.com'&&u.pathname==='/search'){const a=node('a',travelText('Проверить цены снова','Check prices again'));a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';box.append(a);}}catch{}
  if((data.results||[]).length){
    const compare=node('details');compare.append(node('summary',travelText('Сравнить проверенные цены и доставку','Compare confirmed prices and delivery')));
    compare.append(node('p',travelText('Введи цену с сайта и доставку в одной валюте. 0 только если доставка бесплатна. Сравнивай одинаковую модификацию и состояние.','Enter seller price and shipping in the same currency. Use 0 only for free shipping. Compare the same variant and condition.'),'notebook-hint'));
    const form=node('div',undefined,'feature-form');
    const fields=[];
    for(const item of data.results.filter(x=>x.match==='name_in_title')){
      const row=node('div');row.append(node('strong',item.title));
      const price=node('input'),delivery=node('input');
      for(const [input,label] of [[price,travelText('Цена товара','Item price')],[delivery,travelText('Доставка','Shipping')]]){
        input.type='number';input.min='0';input.step='0.01';input.setAttribute('aria-label',label);input.placeholder=label;row.append(input);
      }
      const total=node('p','');row.append(total);fields.push({price,delivery,total,title:item.title});form.append(row);
    }
    if(fields.length){
      const out=node('p','');const recalc=()=>{
        const totals=[];
        for(const f of fields){
          const p=f.price.value,d=f.delivery.value;
          const total=p!==''&&d!==''&&Number(p)>0&&Number(p)<=1e9&&Number(d)>=0&&Number(d)<=1e9?Math.round((Number(p)+Number(d))*100):null;
          f.total.textContent=total===null?travelText('Итог неизвестен','Total unknown'):travelText('Итого: ','Total: ')+(total/100).toFixed(2);
          if(total!==null)totals.push({total,title:f.title});
        }
        const lowest=totals.length>1?Math.min(...totals.map(x=>x.total)):null;
        out.textContent=lowest===null?'':travelText('Минимальный введённый итог: ','Lowest entered total: ')+(lowest/100).toFixed(2)+' · '+totals.filter(x=>x.total===lowest).map(x=>x.title).join(' / ');
      };
      for(const f of fields){f.price.oninput=recalc;f.delivery.oninput=recalc;}
      form.append(out);compare.append(form);box.append(compare);
    }
  }
  box.append(mountOfferImport({node,button,t:travelText}));
  if(onPriceReminder&&p.product){
    const target=node('details');
    target.append(node('summary',travelText('Напомнить проверить целевую цену','Set a target-price check reminder')));
    const form=node('div',undefined,'feature-form'),amount=node('input'),currency=node('input'),status=node('p','');
    amount.type='number';amount.min='0.01';amount.step='0.01';amount.placeholder=travelText('Целевая цена','Target price');amount.setAttribute('aria-label',amount.placeholder);
    currency.placeholder=travelText('Валюта (например EUR)','Currency (e.g. EUR)');currency.maxLength=3;currency.value=p.currency||'';currency.setAttribute('aria-label',currency.placeholder);
    form.append(amount,currency,button(travelText('Открыть напоминание','Open reminder'),()=>{
      const value=offerAmount(amount.value),c=currency.value.toUpperCase().trim();
      if(!value||!['USD','EUR','GBP','TRY','RUB','BYN','PLN','CAD','AUD','JPY','CHF','AED','INR','BRL','MXN','CNY','UAH','SEK','NOK','DKK','CZK','HUF','RON','KRW','SGD','NZD','SAR','ZAR'].includes(c)){
        status.textContent=travelText('Укажи положительную сумму и валюту.','Enter a positive amount and supported currency.');return;
      }
      status.textContent='';
      onPriceReminder((travelText('Проверить цену до ','Check price under ')+value+' '+c+': '+p.product).slice(0,160));
    }),status);
    target.append(node('p',travelText('Ты сам выберешь дату напоминания. Велия не отслеживает изменения цен автоматически.','You choose the reminder date. Velia does not automatically monitor price changes.'),'notebook-hint'),form);
    box.append(target);
  }
  box.append(node('small',travelText('Снимок сохранён в задаче. Для сравнения позже повтори поиск; автоматических уведомлений о цене пока нет.','Snapshot saved in the task. Repeat the search later to compare; automatic price alerts are not enabled.'),'notebook-hint'));
  return box;
}
function travelHeading(label,icon){
  const header=node('header',undefined,'travel-heading'),badge=node('span',icon,'travel-heading-icon');
  badge.setAttribute?.('aria-hidden','true');header.append(badge,node('strong',label));return header;
}
function travelRoute(from,to){
  const route=node('div',undefined,'travel-route');
  if(from)route.append(node('strong',from));if(from&&to)route.append(node('span','→','travel-route-arrow'));if(to)route.append(node('strong',to));
  return route;
}
export function groundTransportCard(data){
  const p=data?.parameters||{},ru=(document.documentElement.lang||'ru').startsWith('ru'),t=(r,e)=>ru?r:e;
  const box=node('section',undefined,'feature-card travel-card');
  box.append(travelHeading(t('Наземный транспорт','Ground transportation'),'↔'),travelRoute([p.origin,p.origin_country].filter(Boolean).join(', '),[p.destination,p.destination_country].filter(Boolean).join(', ')));
  if(p.departure)box.append(node('p',[p.departure,p.return_date].filter(Boolean).join(' → '),'travel-context'));
  const schedule=data?.published_schedule;
  if(schedule?.kind==='gtfs_static'&&schedule?.live===false&&schedule?.direct_only===true&&schedule?.source_url==='https://www.ccrta.org/knowledge/gtfs-feed'&&schedule?.license_url==='https://creativecommons.org/licenses/by/4.0/'&&schedule?.timezone==='America/Chicago'){
    const planned=node('article',undefined,'travel-option');
    planned.append(node('strong',t('Расписание оператора · без пересадок','Operator timetable · direct journeys')),node('p',t('Плановые часы, не в реальном времени. Возможны задержки и отмены. Это не бронь.','Scheduled times, not live. Delays and cancellations are possible. Nothing booked.'),'notebook-hint'));
    const timeFormat=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?[+-]\d{2}:\d{2}$/.test(x)?x.slice(0,16).replace('T',' '):null;
    for(const section of (Array.isArray(schedule.sections)?schedule.sections:[]).slice(0,2)){
      if(![p.departure,p.return_date].includes(section.date))continue;
      planned.append(node('strong',(section.direction==='return'?t('Обратно · ','Return · '):t('Туда · ','Outbound · '))+section.date));
      for(const row of (Array.isArray(section.departures)?section.departures:[]).slice(0,6)){
        const start=timeFormat(row.departure),end=timeFormat(row.arrival);
        if(!start||!end||row.departure.slice(0,10)!==section.date||!Number.isInteger(row.duration_minutes)||row.duration_minutes<0||row.duration_minutes>1440)continue;
        planned.append(node('p',start+' → '+end+' · '+row.duration_minutes+' '+t('мин','min'),'travel-context'),node('small',t('Маршрут ','Route ')+String(row.route||'').slice(0,80)+' · '+String(row.from_stop||'').slice(0,100)+' → '+String(row.to_stop||'').slice(0,100)));
      }
    }
    if(p.return_date&&!schedule.sections?.some?.(x=>x.date===p.return_date&&x.direction==='return'))planned.append(node('small',t('Обратное расписание не найдено. Проверь маршрут у перевозчика.','Return timetable not found. Check with the operator.'),'notebook-hint'));
    if(!schedule.sections?.some?.(x=>x.date===p.departure&&x.direction==='outbound'))planned.append(node('small',t('Расписание туда не найдено. Проверь маршрут у перевозчика.','Outbound timetable not found. Check with the operator.'),'notebook-hint'));
    planned.append(node('p','Corpus Christi, Texas, US','travel-context'));
    planned.append(node('p',t('Часовой пояс расписания: ','Timetable timezone: ')+schedule.timezone,'travel-context'));
    if(typeof schedule.retrieved_at==='string'&&Number.isFinite(Date.parse(schedule.retrieved_at)))planned.append(node('small',t('Получено (UTC): ','Retrieved (UTC): ')+new Date(schedule.retrieved_at).toISOString().slice(0,16).replace('T',' ')));
    const source=node('a','CCRTA · GTFS','mission-file');source.href=schedule.source_url;source.target='_blank';source.rel='noopener noreferrer';
    const license=node('a','CC BY 4.0','mission-file');license.href=schedule.license_url;license.target='_blank';license.rel='noopener noreferrer';
    planned.append(source,license);box.append(planned);
  }else{
    box.append(node('p',t('Ссылки для самостоятельной проверки. Расписание, цены и наличие не подтверждены. Брони нет.','Links for you to check. Schedules, prices and availability are not verified. Nothing booked.'),'notebook-hint'));
  }
  const names={train:t('Поезд','Train'),bus:t('Автобус','Bus'),rental_car:t('Аренда авто','Car rental'),transit:t('Общественный транспорт','Public transit')};
  const labels={transit_map:t('Проверить маршрут в Google Maps','Check route in Google Maps'),driving_map:t('Открыть автодорогу','Open driving route'),rental_map:t('Найти пункты проката','Find rental offices'),tcdd:'TCDD',flixbus:'FlixBus'};
  const checklist={train:t('Проверь станцию, пересадки, багаж, условия возврата.','Check station, transfers, baggage and refund terms.'),bus:t('Проверь остановку, пересадки, багаж и отмену.','Check stop, transfers, baggage and cancellation.'),rental_car:t('Проверь страхование, депозит, пробег, топливо и условия возврата в другом городе.','Check insurance, deposit, mileage, fuel and one-way return terms.'),transit:t('Проверь отправление, остановки, пересадки и тариф на нужную дату.','Check departure, stops, transfers and fare for your date.')};
  for(const item of (data?.options||[]).slice(0,4)){
    if(!Object.hasOwn(names,item.mode))continue;
    const row=node('article',undefined,'travel-option');row.append(node('strong',names[item.mode]),node('p',checklist[item.mode],'travel-context'));
    for(const link of (item.links||[]).slice(0,3)){
      try{
        const u=new URL(link.url);
        if(u.username||u.password||u.hash||u.protocol!=='https:'||!Object.hasOwn(labels,link.kind))continue;
        const allowed=link.kind==='tcdd'?u.href==='https://ebilet.tcddtasimacilik.gov.tr/':link.kind==='flixbus'?u.href==='https://www.flixbus.com/':u.origin==='https://www.google.com'&&u.searchParams.get('api')==='1'&&((link.kind==='rental_map'&&u.pathname==='/maps/search/')||(['driving_map','transit_map'].includes(link.kind)&&u.pathname==='/maps/dir/'));
        if(!allowed)continue;
        const a=node('a',labels[link.kind],'mission-file');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';row.append(a);
      }catch{}
    }
    box.append(row);
  }
  if(Array.isArray(data?.sources)&&data.sources.length){
    const notes=node('details');notes.open=true;notes.append(node('summary',t('Источники поиска · не проверенное расписание','Search leads · not verified schedules')));
    for(const source of data.sources.slice(0,6)){
      try{
        const u=new URL(source.url);
        if(u.protocol!=='https:'||u.username||u.password||u.port||!u.hostname.includes('.')||/\.(?:internal|local|localhost)$/i.test(u.hostname))continue;
        const link=node('a',source.title,'mission-file');link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';
        notes.append(link,node('p',source.snippet,'travel-context'));
      }catch{}
    }
    box.append(notes);
  }
  return box;
}
export function hotelCard(data){
  const box=node('section',undefined,'feature-card travel-card travel-hotel'),p=data?.parameters||{};
  const ru=(document.documentElement.lang||'ru').startsWith('ru'),t=(r,e)=>ru?r:e;
  box.append(travelHeading(t('Подбор отелей','Hotel search'),'⌂'),node('p',[p.city,p.country_code,p.checkin+' → '+p.checkout].join(' · '),'travel-context'),node('small',p.adults+' '+t('взрослых','adults')+' · '+(p.children_ages?.length||0)+' '+t('детей','children')+' · '+p.rooms+' '+t('комнат','rooms')));
  if(p.budget)box.append(node('p',t('Бюджет за весь срок: ','Total budget: ')+p.budget+' '+p.currency));
  if(data?.recommendation)box.append(node('strong',t('Выбор Велии из найденных вариантов','Velia’s choice among returned offers')));
  const rows=(data?.options?.length?data.options:data?.unpriced||[]).slice(0,3);
  for(const [i,r] of rows.entries()){
    const card=node('article',undefined,'mission-text travel-option');
    card.append(node('strong',r.name,'travel-option-title'),node('p',[r.address,r.stars?'★ '+r.stars:'',r.rating?t('Оценка гостей: ','Guest rating: ')+r.rating+'/10':''].filter(Boolean).join(' · '),'travel-context'));
    mountHotelGallery(card,r,document.documentElement.lang||'ru');
    card.append(node('p',r.total?t('Ориентир за весь срок: ','Indicative stay total: ')+r.total+' '+r.currency:t('Цена на выбранные даты не подтверждена.','No date-specific price confirmed.'),r.total?'travel-price':'travel-context'));
    if(r.total&&r.fetched_at)card.append(node('small',t('Цена получена: ','Price observed: ')+new Date(r.fetched_at).toLocaleString()));
    if(r.total&&r.free_cancel)card.append(node('small',t('У источника есть возвратный тариф; срок проверь при бронировании.','A refundable rate was shown; check cancellation deadline.')));
    try{const u=new URL(r.url);if(((u.origin==='https://staylist.world'&&/^\/hotels\/[A-Za-z0-9_-]+$/u.test(u.pathname))||(u.origin==='https://letsfg.co'&&/^\/(?:en\/)?hotels?\/[A-Za-z0-9_./-]+$/u.test(u.pathname)))&&!u.username&&!u.password&&!u.hash){const a=node('a',t('Проверить номер и цену','Check room and price'),'mission-file');a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';card.append(a);}}catch{}
    box.append(card);
  }
  if(!rows.length)box.append(node('p',t('Не удалось проверить подходящие цены. Открой поиск у продавца; Велия не будет придумывать стоимость.','No matching price could be checked. Open seller search; Velia won’t invent prices.')));
  try{const u=new URL(data.search_url);if(u.origin==='https://www.google.com'&&u.pathname==='/travel/hotels'&&!u.username&&!u.password){const a=node('a',t('Сравнить в Google Hotels','Compare in Google Hotels'),'mission-file');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';box.append(a);}}catch{}
  if(data.letsfg_available&&!data.letsfg_connected){const a=node('a',t('Подключить поиск LetsFG в плагинах','Connect LetsFG search in plugins'),'mission-file');a.href='/?connection=letsfg&result=manage';box.append(a);}
  box.append(node('small',t('Источник: ','Source: ')+(data.provider==='LetsFG'?'LetsFG':'Staylist World')+'. '+t('Цены ориентировочные; проверь даты, налоги, условия и наличие перед оплатой. Бронь не создана.','Indicative prices; confirm dates, taxes, terms and availability before paying. Nothing booked.')));
  return box;
}
const travelLanguage=()=>String(document.documentElement?.lang||'ru').startsWith('ru');
const travelText=(r,e)=>travelLanguage()?r:e;
function travelLink(url,label){
  try{const u=new URL(url);if(u.username||u.password||u.hash)return null;
    const maps=u.origin==='https://www.google.com'&&['/maps/dir/','/maps/search/'].includes(u.pathname)&&u.searchParams.get('api')==='1';
    const wiki=u.origin==='https://www.wikidata.org'&&/^\/wiki\/Q[1-9]\d*$/u.test(u.pathname)&&!u.search;
    const flight=u.origin==='https://whentofly.io'&&/^\/book\/[A-Za-z0-9_-]{1,500}$/u.test(u.pathname)&&u.search==='?ch=out-velia';
    const osm=u.origin==='https://www.openstreetmap.org'&&(/^\/(?:node|way|relation)\/[1-9]\d*$/u.test(u.pathname)||u.pathname==='/copyright')&&!u.search;
    if(!maps&&!wiki&&!flight&&!osm)return null;const a=node('a',label,'mission-file');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a;
  }catch{return null;}
}
function travelDetail(title,child,open=false){const d=node('details');d.open=open;d.append(node('summary',title),child);return d;}
export function flexCard(data){
  const t=travelText,box=node('section',undefined,'feature-card travel-card travel-flex');box.append(travelHeading(t('Гибкие даты и аэропорты','Flexible dates and airports'),'↔'));
  const options=Array.isArray(data?.alternatives)?data.alternatives.slice(0,2):[];
  if(!options.length)box.append(node('p',t('Сопоставимые варианты пока не получены. Исходный поиск остаётся без изменений.','No comparable alternatives returned. The original search is unchanged.')));
  for(const v of options){
    const p=v.parameters||{},r=v.selection?.indicative;
    const row=node('article',undefined,'mission-text travel-option');
    row.append(node('strong',v.kind==='date'?t('Другая дата','Different dates'):t('Другой аэропорт','Alternative airport')),node('p',[p.origin+' → '+p.destination,p.departure,p.return_date].filter(Boolean).join(' · ')));
    row.append(node('p',r?.total?t('Ориентир за перелёт: ','Indicative airfare: ')+r.total+' '+r.currency:t('Цена не подтверждена','Price not confirmed')));
    if(r?.total)row.append(node('small',r.freshness==='live_kiwi'||r.freshness==='live_observed'?t('Наблюдение из живого поиска','Live search observation'):t('Сохранённая или неподтверждённая цена','Cached or unverified price')));
    for(const c of v.airport_changes||[])row.append(node('small',c.original_airport+' → '+c.airport+' · '+c.straight_line_distance_km+' km '+t('по прямой; трансфер не включён','straight-line; transfer excluded')));
    const a=travelLink(r?.book_url,t('Проверить рейс','Check flight'));if(a)row.append(a);box.append(row);
  }
  const low=data?.lowest_indicative;
  if(low)box.append(node('p',t('Среди сопоставимых свежих вариантов перелёт дешевле на ','Among comparable recent observations, airfare is lower by ')+low.difference+' '+low.currency));
  if(data?.partial)box.append(node('small',t('Сравнение неполное из-за лимита или задержки источника.','Partial comparison due to source limits or delay.')));
  box.append(node('small',t('Проверено не более двух альтернатив. При новых датах отель нужно пересчитать отдельно; экономия относится только к перелёту.','Up to two alternatives checked. Hotel rates must be rechecked for new dates; savings refer to airfare only.')));
  return box;
}
function attachGuideMap(parent,places,signal){
  if(!signal||!places.length)return;
  const t=travelText,canvas=node('div',undefined,'velia-map chat-map-preview');canvas.hidden=true;let map=null,loading=false;
  const toggle=button(t('Показать места на карте','Show places on map'),async()=>{
    if(signal.aborted||loading)return;
    if(map){canvas.hidden=!canvas.hidden;toggle.textContent=canvas.hidden?t('Показать места на карте','Show places on map'):t('Скрыть карту','Hide map');if(!canvas.hidden)map.invalidateSize();return;}
    loading=true;toggle.disabled=true;
    try{
      const L=await loadMapLibrary();if(signal.aborted||!canvas.isConnected)return;canvas.hidden=false;
      map=L.map(canvas,{scrollWheelZoom:false});map.attributionControl.setPrefix(false);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,updateWhenIdle:true,keepBuffer:1,referrerPolicy:'strict-origin-when-cross-origin',attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'}).addTo(map);
      places.forEach((p,i)=>{const marker=L.marker([p.lat,p.lon],{icon:L.divIcon({className:'map-pin map-pin-number',html:'<span>'+(i+1)+'</span>',iconSize:[24,24],iconAnchor:[12,24]})}).addTo(map);marker.bindPopup(node('strong',p.name));});
      if(places.length===1)map.setView([places[0].lat,places[0].lon],14);else map.fitBounds(places.map(p=>[p.lat,p.lon]),{padding:[24,24],maxZoom:15});
      toggle.textContent=t('Скрыть карту','Hide map');toggle.setAttribute('aria-expanded','true');
    }catch{map?.remove();map=null;canvas.hidden=true;toggle.textContent=t('Карта недоступна, открой маршрут','Map unavailable, open route');}
    finally{loading=false;if(!signal.aborted)toggle.disabled=false;}
  });toggle.setAttribute('aria-expanded','false');parent.append(toggle,canvas);signal.addEventListener('abort',()=>map?.remove(),{once:true});
}
// Display the published schedule in the venue's own local wall time, not
// the device's timezone. Never calculate current opening status from a cache.
function appendListedPlaceDetails(row,p,data){
  if(data?.source!=='OpenStreetMap (ODbL)')return;
  try{
    const source=new URL(p.source_url);
    if(source.origin!=='https://www.openstreetmap.org'||source.username||source.password||source.search||source.hash||!/^\/(?:node|way|relation)\/[1-9]\d*$/u.test(source.pathname))return;
  }catch{return;}
  const t=travelText,hours=p.listed_hours;
  if(hours?.kind==='always_listed'){
    row.append(node('small',t('По данным карты: 24/7 (проверь перед визитом)','Map lists 24/7 (check before visiting)')));
  }else if(hours?.kind==='weekly_listed'&&Array.isArray(hours.rules)&&hours.rules.length>=1&&hours.rules.length<=7){
    const week=node('details'),days=new Set();
    week.append(node('summary',t('Часы работы по карте','Map-listed hours')));
    const locale=String(data.language||'en');
    let fmt;
    try{fmt=new Intl.DateTimeFormat(/^[a-z]{2,3}$/u.test(locale)?locale:'en',{weekday:'short',timeZone:'UTC'});}
    catch{fmt=new Intl.DateTimeFormat('en',{weekday:'short',timeZone:'UTC'});}
    const valid=hours.rules.every(rule=>{
      if(!Array.isArray(rule?.days)||!rule.days.length||rule.days.length>7)return false;
      for(const d of rule.days){
        if(!Number.isInteger(d)||d<0||d>6||days.has(d))return false;
        days.add(d);
      }
      if(!Array.isArray(rule.periods)||rule.periods.length>4||!rule.periods.every(x=>x&&typeof x.start==='string'&&typeof x.end==='string'&&/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/u.test(x.start)&&/^(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00)$/u.test(x.end)&&x.start!==x.end&&x.next_day===(x.end<x.start)))return false;
      const labels=rule.days.map(d=>fmt.format(new Date(Date.UTC(2020,0,6+d)))).join(', ');
      const spans=rule.periods.map(x=>x.start+'–'+x.end+(x.next_day?t(' (до следующего дня)',' (+1 day)'):'')).join(', ');
      week.append(node('p',labels+': '+(spans||t('выходной по карте','listed closed')),'travel-context'));
      return true;
    });
    if(valid){
      week.append(node('small',t('Местное время заведения. Праздники и изменения не учтены; уточни перед визитом.','Venue-local time. Holidays and changes are not accounted for; check before visiting.')));
      row.append(week);
    }
  }else if(hours?.kind==='unsupported'){
    row.append(node('small',t('Особое или сложное расписание: уточни в источнике.','Special or complex schedule: check the source.')));
  }
  // Strictly one preformatted international public business number. The
  // user's click opens the device dialer; nothing is called automatically.
  if(typeof p.phone==='string'&&/^\+[1-9][0-9]{7,14}$/u.test(p.phone)){
    const call=node('a',t('Позвонить: ','Call: ')+p.phone,'mission-file');
    call.href='tel:'+p.phone;
    row.append(call,node('small',t('Номер указан в карте, не проверен.','Number listed on map, not verified.')));
  }
}
export function localPlacesCard(data,{signal}={}){
  const t=travelText,box=node('section',undefined,'feature-card travel-card travel-guide');
  box.append(travelHeading((data?.categories||[]).some(c=>!['restaurant','cafe','shop','supermarket','mall','department_store'].includes(c))?t('Местные услуги и заведения','Local services and places'):t('Рестораны и магазины','Restaurants and shops'),'⌖'),node('p',[data?.city,data?.country_code].filter(Boolean).join(' · '),'travel-context'));
  const labels={restaurant:t('Ресторан','Restaurant'),cafe:t('Кафе','Cafe'),shop:t('Магазин','Shop'),supermarket:t('Супермаркет','Supermarket'),mall:t('Торговый центр','Shopping center'),department_store:t('Универмаг','Department store'),plumber:t('Сантехник','Plumber'),electrician:t('Электрик','Electrician'),locksmith:t('Слесарь / замки','Locksmith'),carpenter:t('Столяр','Carpenter'),hvac:t('Ремонт кондиционеров','HVAC repair'),cleaning:t('Клининг','Cleaning'),electronics_repair:t('Ремонт электроники','Electronics repair'),car_repair:t('Автосервис','Car repair'),clinic:t('Клиника','Clinic'),dentist:t('Стоматолог','Dentist'),vet:t('Ветеринар','Veterinarian'),laundry:t('Прачечная','Laundry'),hairdresser:t('Парикмахерская','Hairdresser'),pharmacy:t('Аптека','Pharmacy'),bicycle_repair:t('Ремонт велосипедов','Bicycle repair'),shoemaker:t('Сапожник','Shoemaker')};
  const rows=(Array.isArray(data?.places)?data.places:[]).slice(0,12).filter(p=>p&&typeof p.name==='string'&&labels[p.category]&&Number.isFinite(p.lat)&&Math.abs(p.lat)<=90&&Number.isFinite(p.lon)&&Math.abs(p.lon)<=180);
  for(const p of rows){
    const row=node('article',undefined,'mission-text travel-option travel-place');
    row.append(node('strong',p.name,'travel-option-title'),node('span',labels[p.category],'travel-place-tag'));
    if(typeof p.description==='string')row.append(node('small',p.description.slice(0,180)));
    if(Number.isFinite(p.distance_km))row.append(node('small',p.distance_km+' km '+t('по прямой от условной точки города','straight-line from representative city point')));
    appendListedPlaceDetails(row,p,data);
    const map=travelLink(p.map_url,t('На карте','On map'));if(map)row.append(map);
    const source=travelLink(p.source_url,t('Источник','Source'));if(source){const lang=String(data.language||'en');if(/^[a-z]{2,3}$/u.test(lang)){const u=new URL(source.href);if(u.origin==='https://www.wikidata.org'){u.searchParams.set('uselang',lang);source.href=u.href;}}row.append(source);}
    box.append(row);
  }
  if(!rows.length)box.append(node('p',t('Подтверждённые записи пока не найдены. Открой поиск на карте по своим условиям.','No matching records returned. Open the map search with your criteria.')));
  attachGuideMap(box,rows,signal);
  for(const h of (data?.handoff||[]).slice(0,6)){if(!labels[h.category])continue;const a=travelLink(h.url,t('Поиск на карте: ','Map search: ')+labels[h.category]);if(a)box.append(a);}
  if(data?.source==='OpenStreetMap (ODbL)'){
    const attribution=travelLink('https://www.openstreetmap.org/copyright','© OpenStreetMap contributors · ODbL');if(attribution)box.append(attribution);
  }else if(rows.length)box.append(node('small','Wikidata · CC0'));
  box.append(node('small',t('Открытые записи мест, не рейтинг. Часы, меню, цены, наличие товаров, квалификация и запись не проверены.','Public venue records, not a ranking. Opening hours, menus, prices, stock, credentials and appointments are not verified.')));
  return box;
}
export function guideCard(data,{signal}={}){
  const t=travelText,box=node('section',undefined,'feature-card travel-card travel-guide');box.append(travelHeading(t('Личный путеводитель','Personal city guide'),'◎'));
  if(data?.city)box.append(node('p',data.city+' · '+(data.country_code||'')));
  if(data?.anchor_kind==='city_center')box.append(node('small',t('Расстояния от условной точки города по данным Wikidata.','Distances from Wikidata’s representative city coordinate.')));
  if(data?.anchor_kind==='hotel'&&data.hotel_name)box.append(node('small',t('Отправная точка: ','Starting point: ')+data.hotel_name));
  const places=Array.isArray(data?.places)?data.places.slice(0,21):[];
  const valid=places.filter(p=>p&&typeof p.name==='string'&&Number.isFinite(p.lat)&&Math.abs(p.lat)<=90&&Number.isFinite(p.lon)&&Math.abs(p.lon)<=180);
  if(!valid.length)box.append(node('p',t('Проверенные места пока не найдены. Можно открыть поиск достопримечательностей и ресторанов на карте.','Verified places not yet returned. Open attractions and restaurant searches on the map.')));
  const labels={attraction:t('Достопримечательность','Attraction'),museum:t('Музей','Museum'),restaurant:t('Ресторан','Restaurant')};
  const photoPlaces=new Set(valid.filter(p=>p.category!=='restaurant').slice(0,3));
  for(const day of (data?.days||[]).slice(0,7)){
    if(!Array.isArray(day.place_indices))continue;
    const d=node('section',undefined,'feature-card travel-day');d.append(travelHeading(t('День ','Day ')+day.day+' · '+day.date,'•'));
    for(const index of day.place_indices.slice(0,4)){
      const p=places[index];if(!valid.includes(p))continue;
      const line=node('article',undefined,'mission-text travel-option travel-place');
      line.append(node('strong',p.name,'travel-option-title'));if(labels[p.category])line.append(node('span',labels[p.category],'travel-place-tag'));
      if(typeof p.description==='string'&&p.description.length<=180){const desc=node('small',p.description);if(p.description_lang)desc.setAttribute('lang',p.description_lang);line.append(desc);}
      if(Number.isFinite(p.distance_from_hotel_km))line.append(node('small',p.distance_from_hotel_km+' km '+t('по прямой от отеля','straight-line from hotel')));
      else if(Number.isFinite(p.distance_from_city_center_km))line.append(node('small',p.distance_from_city_center_km+' km '+t('по прямой от центра','straight-line from city center')));
      const a=travelLink(p.map_url,t('На карте','On map'));if(a)line.append(a);const language=String(data.language||document.documentElement?.lang||'en').toLowerCase().split('-')[0];
      const source=travelLink(p.source_url,t('Источник','Source'));if(source){if(/^[a-z]{2,3}$/u.test(language)){const u=new URL(source.href);u.searchParams.set('uselang',language);source.href=u.href;}line.append(source);}
      try{const u=new URL(p.article_url);if(p.article_language===language&&/^[a-z]{2,3}$/u.test(language)&&u.origin==='https://'+language+'.wikipedia.org'&&u.pathname.startsWith('/wiki/')&&!u.username&&!u.password&&!u.hash&&!u.search){const link=node('a',t('Подробнее о месте','Read about this place'),'mission-file');link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';line.append(link);}}catch{}
      if(photoPlaces.has(p)){mountPlaceGallery(line,p,language);photoPlaces.delete(p);}d.append(line);
    }
    const a=travelLink(day.route_url,t('Открыть маршрут дня','Open daily route'));if(a)d.append(a);box.append(d);
  }
  attachGuideMap(box,valid.slice(0,12),signal);
  for(const row of (data?.handoff||[]).slice(0,4)){const a=travelLink(row.url,t('Найти на карте: ','Find on map: ')+(labels[row.category]||row.category));if(a)box.append(a);}
  if(data?.source==='Wikidata')box.append(node('small',t('Источник: Wikidata (CC0).','Source: Wikidata (CC0).')));
  box.append(node('small',t('Маршрут ориентировочный; время в пути, часы работы, цены и доступность проверь перед визитом.','Suggested route; check travel time, opening hours, prices and availability before visiting.')));
  return box;
}
export function tripCard(data,{signal}={}){
  const t=travelText,box=node('section',undefined,'feature-card travel-card travel-trip'),p=data?.parameters||{},b=data?.budget||{},f=data?.flight||{},h=data?.hotel||{};
  const title=t('Путешествие под ключ','Trip planner');box.append(travelHeading(title,'✦'),node('p',[p.flight?.origin,p.hotel?.city,p.flight?.departure+' → '+p.flight?.return_date].filter(Boolean).join(' · '),'travel-context'));
  const purposes={leisure:t('Отдых и туризм','Leisure and tourism'),business:t('Деловая поездка','Business travel'),mixed:t('Работа и отдых','Business and leisure')};
  if(purposes[p.purpose])box.append(node('small',purposes[p.purpose]));
  const cost=node('section',undefined,'feature-card travel-cost');cost.append(node('strong',t('Смета поездки','Trip estimate')));
  if(b.budget!=null)cost.append(node('p',t('Бюджет: ','Budget: ')+b.budget+' '+(p.currency||b.currency||'')));
  for(const row of b.rows||[])cost.append(node('p',(row.kind==='flight'?t('Перелёт','Flights'):t('Отель','Hotel'))+' · '+row.amount+' '+row.currency));
  if(b.local_budget!=null)cost.append(node('small',t('Расходы, указанные тобой: ','Your planned local costs: ')+b.local_budget+' '+(p.currency||b.currency||'')));
  if(b.total!=null)cost.append(node('strong',(b.status==='subtotal'?t('Перелёт + отель: ','Flights + hotel: '):t('Суммарная оценка: ','Estimated total: '))+b.total+' '+b.currency));
  else cost.append(node('p',b.status==='mixed_currencies'?t('Цены в разных валютах; общий итог не рассчитан.','Mixed currencies; no combined total.'):t('Не все цены получены. Общая стоимость пока неизвестна.','Not all prices returned. Total remains unknown.')));
  if(b.remaining!=null)cost.append(node('p',(b.over_budget?t('Превышение бюджета: ','Over budget: '):t('Остаток бюджета после известных расходов: ','Remaining budget after known costs: '))+String(b.remaining).replace(/^-/,'')+' '+b.currency));
  if(b.local_daily_allowance!=null)cost.append(node('small',t('Лимит на местные расходы в день для всей группы: ','Available local spending per day for the whole party: ')+b.local_daily_allowance+' '+b.currency));
  cost.append(node('small',b.local_budget==null?t('Трансфер, питание, досуг и дополнительные сборы не включены.','Transfer, food, activities and extra fees not included.'):t('Локальные расходы указаны пользователем, а не предоставлены поставщиком. Доплаты не подтверждены.','Local costs are user-provided, not provider quotes. Extra fees unconfirmed.')));
  box.append(cost);
  if(f.parameters)box.append(travelDetail(t('Перелёт','Flights'),flightCard(f)));
  if(h.parameters)box.append(travelDetail(t('Отель','Hotel'),hotelCard(h)));
  const transfer=node('section',undefined,'feature-card travel-transfer');transfer.append(travelHeading(t('Трансфер','Airport transfer'),'↗'));
  for(const item of data?.transfer?.routes||[]){const a=travelLink(item.url,(item.kind==='arrival'?t('Из аэропорта в отель','Airport to hotel'):t('Из отеля в аэропорт','Hotel to airport'))+' · '+item.airport);if(a)transfer.append(a);}
  transfer.append(node('small',t('Цена трансфера не подтверждена. Сверь время прилёта и доступный транспорт.','Transfer price not confirmed. Check arrival time and available transport.')));box.append(transfer);
  if(data?.flex)box.append(travelDetail(t('Альтернативные перелёты','Alternative flights'),flexCard(data.flex)));
  if(data?.guide)box.append(travelDetail(p.purpose==='mixed'?t('Места на свободное время','Places for free time'):t('Маршрут и места','Itinerary and places'),guideCard(data.guide,{signal}),true));
  if(data.stay_alignment==='mismatch')box.append(node('p',t('Внимание: прилёт или обратный вылет не совпадает с датами отеля. Уточни проживание перед покупкой.','Warning: flight arrival or return does not align with hotel dates. Recheck your stay before booking.'),'feature-notice'));
  box.append(node('p',t('Это независимые варианты, не пакетный тур и не бронь. Проверь прилёт, заезд, выезд и окончательные цены.','Independent travel options, not a package or reservation. Confirm arrival, check-in, checkout and final prices.'),'feature-notice'));
  return box;
}
export function flightCard(data){
  const box=node('section',undefined,'feature-card travel-card travel-flight');
  const lang=(globalThis.document?.documentElement?.lang||globalThis.navigator?.language||'ru').toLowerCase();
  const ru=lang.startsWith('ru'),a=data?.parameters||{};
  const t=(r,e)=>ru?r:e;
  const labels={economy:t('Эконом','Economy'),premium_economy:t('Премиум-эконом','Premium economy'),business:t('Бизнес','Business'),first:t('Первый класс','First class')};
  const bags={unknown:t('уточнить','check'),personal:t('личная вещь','personal item'),carry_on:t('ручная кладь','carry-on'),checked:t('сдаваемый багаж','checked bag')};
  box.append(travelHeading(t('Подбор авиабилетов','Flight search'),'✈'),
      travelRoute(a.origin,a.destination),
      node('p',(a.departure||'')+(a.return_date?' · '+t('Обратно: ','Return: ')+a.return_date:' · '+t('В одну сторону','One way'))),
      node('p',t('Взрослых: ','Adults: ')+a.adults+' · '+t('Детей: ','Children: ')+a.children+' · '+(labels[a.cabin]||'')),
      node('p',(a.direct_only?t('Только прямой рейс','Nonstop only'):t('Пересадки допустимы','Connections allowed'))+' · '+t('Багаж: ','Baggage: ')+(bags[a.baggage]||bags.unknown)));
  if(data.letsfg_available){
    const manage=node('a',data.letsfg_connected?t('Управлять LetsFG в плагинах','Manage LetsFG in plugins'):t('Подключить LetsFG в плагинах','Connect LetsFG in plugins'),'mission-file');
    manage.href='/?connection=letsfg&result=manage';
    box.append(manage,node('small',t('Необязательное подключение; обычный поиск работает без него.','Optional connection; ordinary search does not require it.')));
  }
  if(a.airline){
    box.append(node('p',(a.airline_only?t('Только авиакомпания: ','Only airline: '):t('Предпочтительный перевозчик: ','Preferred airline: '))+a.airline),
      node('small',t('Проверь, что рейс выполняет именно этот перевозчик: поиск не гарантирует наличие мест или фильтр авиакомпании.','Check the operating airline. Search does not guarantee seat availability or enforce an airline filter.')));
    let linked=false;
    try{
      const site=data.airline_site,u=new URL(site.website),source=new URL(site.source);
      const host=u.hostname.toLowerCase().replace(/^www\./u,'');
      if(site.basis==='directory_and_search'&&u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&!u.search&&!u.hash
          &&host===site.domain&&/^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$/u.test(host)
          &&source.origin==='https://www.wikidata.org'&&/^\/wiki\/Q[1-9][0-9]*$/u.test(source.pathname)){
        const link=node('a',t('Сайт авиакомпании: ','Airline website: ')+host,'mission-file');
        link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';box.append(link);
        box.append(node('small',t('Домен совпал в каталоге Wikidata и поиске. Проверь адрес и условия у перевозчика.','Domain matched Wikidata and search. Verify address and terms on the airline site.')));
        linked=true;
      }
    }catch{}
    if(!linked){
      try{
        const u=new URL(data.airline_search_url);
        if(u.origin==='https://www.google.com'&&u.pathname==='/search'&&u.searchParams.has('q')&&!u.username&&!u.password){
          const link=node('a',t('Найти официальный сайт перевозчика','Find the official airline site'),'mission-file');
          link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';box.append(link);
        }
      }catch{}
      box.append(node('small',t('Официальный адрес не подтверждён двумя источниками.','Official address could not be corroborated.')));
    }
  }
  if(a.destination_country)box.append(node('p',t('Поиск по стране: ','Country search: ')+a.destination_country));
  const selection=data.selection,rec=selection?.recommendation;
  if(selection?.status==='indicative'&&selection.indicative){
    const r=selection.indicative,best=node('section',undefined,'feature-card travel-option travel-flight-offer');
    best.append(node('strong',t('Предложение Велии (ориентировочная цена)','VELIA suggestion (indicative fare)')),
      node('p',[r.carrier,r.carrier_code,(r.route||[]).join(' → '),r.departure,r.return_date||''].filter(Boolean).join(' · ')),
      node('p',r.total+' '+r.currency+' · '+t('оценка на всех взрослых','estimated total for all adults'),'travel-price'),
      node('small',t('Источник: WhentoFly. Цена за взрослого: ','Source: WhentoFly. Per-adult fare: ')+r.per_adult+' '+r.currency),
      node('small',r.freshness==='live_kiwi'||r.freshness==='live_observed'?t('Наблюдение из живого поиска; наличие не подтверждено.','Live search observation; availability not confirmed.'):t('Сохранённая или неподтверждённая по свежести цена.','Cached or freshness-unverified price.')));
    if(r.found_at)best.append(node('small',t('Цена найдена: ','Price observed: ')+new Date(r.found_at).toLocaleString()));
    if(selection.scope==='country_sample'||selection.scope==='metro_sample'||selection.partial)best.append(node('small',t('Сравнены только полученные варианты; выборка неполная.','Only returned offers compared; results may be incomplete.')));
    if(a.airline_only)best.append(node('small',t('Совпадает указанная авиакомпания; фактического оператора нужно проверить.','Reported carrier matches; verify actual operating airline.')));
    try{const u=new URL(r.book_url);if(u.origin==='https://whentofly.io'&&/^\/book\/[A-Za-z0-9_-]{1,500}$/u.test(u.pathname)&&u.search==='?ch=out-velia'&&!u.hash&&!u.username&&!u.password){
      const link=node('a',t('Проверить цену и купить у продавца','Check price and book with seller'),'mission-file');
      link.href=r.book_url;link.target='_blank';link.rel='noopener noreferrer';best.append(link,node('small',t('WhentoFly может получить комиссию от продавца.','WhentoFly may earn a seller referral commission.')));}}
    catch{}
    best.append(node('p',t('Не подтверждённая бронь. Багаж и итоговую цену проверь у продавца.','Not a confirmed booking. Check baggage and the final price with the seller.'),'feature-notice'));
    box.append(best);
  }else if(selection?.status==='recommendation'&&rec&&Array.isArray(rec.segments)){
    const best=node('section',undefined,'feature-card travel-option travel-flight-offer');
    best.append(node('strong',t('Рекомендация Велии','VELIA recommendation')),
      node('p',t('Цена на всех в поиске: ','Search quote for all: ')+rec.total+' '+rec.currency,'travel-price'),
      node('small',t('Наименьшая цена среди проверенных подходящих предложений: ','Lowest price among checked matching quotes: ')+selection.compared));
    for(const slice of rec.segments)for(const seg of slice)best.append(node('p',[seg.carrier,seg.code+seg.flight_number,seg.from+' → '+seg.to,seg.departure+' → '+seg.arrival].join(' · '),'travel-segment'));
    if(rec.baggage_confirmed)best.append(node('small',t('Указанный багаж включён в предложение.','Requested baggage is included in the quote.')));
    else best.append(node('small',t('Багаж не подтверждён; возможны доплаты.','Baggage is unknown; extra charges may apply.')));
    if(selection.scope==='country_sample'){
      if((selection.searched_routes||[]).length<(selection.requested_routes||[]).length)best.append(node('small',t('Часть аэропортов не вернула актуальные данные.','Some airport searches returned no live data.')));
      best.append(node('small',t('Сравнены только выбранные аэропорты: ','Only sampled airports compared: ')+(selection.searched_routes||[]).map(r=>r.join(' → ')).join(', ')));
    }
    if(selection.provider==='LetsFG'){
      best.append(node('small',t('Источник: ваш подключённый LetsFG. Бронь ещё не создана.','Source: your connected LetsFG account. No reservation created.')));
      try{const u=new URL(rec.booking_url);if(u.origin==='https://letsfg.co'&&/^\/(?:en\/)?(?:book|booking)\//u.test(u.pathname)&&!u.username&&!u.password&&!u.hash){const a=node('a',t('Проверить и оформить у LetsFG','Check and book with LetsFG'),'mission-file');a.href=rec.booking_url;a.target='_blank';a.rel='noopener noreferrer';best.append(a);}}catch{}
    }
    if(selection.provider==='OctoTrip')best.append(node('small',t('Источник: OctoTrip, часть предложений. Покупка и итоговая цена проверяются у продавца.','Source: OctoTrip, sampled offers. Confirm checkout price with the seller.')));
    if(rec.expires_at)best.append(node('small',t('Срок действия предложения: ','Quote expires: ')+new Date(rec.expires_at).toLocaleString()));
    best.append(node('p',t('Это цена поставщика на момент поиска, не подтверждённая бронь. Перепроверь цену и наличие перед покупкой.','Provider search quote, not a confirmed booking. Recheck price and availability before purchase.'),'feature-notice'));
    box.append(best);
  }else if(selection){
    const reason={not_configured:t('Нет подключённого источника актуальных тарифов, поэтому лучший рейс не выбираю.','No live fare provider is connected, so no best flight is claimed.'),no_matching_quotes:t('Не найдено проверенных предложений, соответствующих условиям.','No checked quotes meet the conditions.'),mixed_currencies:t('Цены в разных валютах без единого курса нельзя сравнить.','Mixed currencies cannot be ranked without a common rate.'),child_ages_required:t('Для актуального тарифа на детей нужны возрастные условия поставщика.','Child fares require provider-specific ages.'),airport_required:t('Для актуального запроса нужен точный аэропорт или однозначный город.','A live search requires an exact airport or unambiguous city.'),country_pilot_disabled:t('Поиск по нескольким аэропортам страны пока не включён.','Multi-airport country comparison is not enabled.'),provider_unavailable:t('Поставщик не вернул актуальные предложения.','The provider returned no live quotes.'),queue_busy:t('Очередь поиска занята. Можно повторить позже или открыть сайт перевозчика.','Search queue is busy. Try later or open the airline website.'),queue_unavailable:t('Очередь временно недоступна.','Search queue temporarily unavailable.'),provider_blocked:t('Источник ограничил доступ. Поиск у продавца доступен.','Provider access restricted. Use the seller search.'),rate_limited:t('Лимит поставщика достигнут. Повтори позже.','Provider rate limit reached. Try later.'),provider_constraints:t('Источник пока не подтверждает все условия запроса.','The provider cannot verify all requested constraints yet.')};
    if(reason[selection.status])box.append(node('p',reason[selection.status],'notebook-hint'));
  }
  if(a.budget!=null)box.append(node('p',t('Бюджет на всех: ','Total budget: ')+a.budget+' '+a.currency));
  box.append(node('p',t('Бронь не создана, оплата не выполнялась. Проверь маршрут, число пассажиров, багаж, окончательную цену и правила возврата у продавца.','Nothing has been reserved or paid. Verify itinerary, passengers, baggage, final price and refund terms with the seller.'),'feature-notice'));
  try{
    const u=new URL(data.search_url);
    if(u.origin==='https://www.google.com'&&u.pathname==='/travel/flights'&&!u.username&&!u.password){
      const link=node('a',t('Сравнить рейсы в Google Flights','Compare flights on Google Flights'),'mission-file');
      link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';box.append(link);
      box.append(node('small',t('Откроется поиск. Если параметры не перенеслись, введи их по карточке.','Opens flight search. If parameters are not carried over, enter them from this card.')));
    }
  }catch{}
  try{
    if(a.airline_only)throw Error('Strict airline preference');
    const u=new URL(data.fallback_url);
    const route=/^\/flights\/[A-Z]{3}-[A-Z]{3}\/\d{4}-\d{2}-\d{2}(?:\/\d{4}-\d{2}-\d{2})?\/[1-9]adults$/u.test(u.pathname);
    if(u.origin==='https://www.kayak.com'&&!u.username&&!u.password&&!u.hash&&((u.pathname==='/flights'&&!u.search)||(route&&u.search==='?sort=bestflight_a'))){
      const link=node('a',route?t('Открыть поиск по маршруту на KAYAK','Open route search on KAYAK'):t('Открыть KAYAK','Open KAYAK'),'mission-file');
      link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';box.append(link);
    }
  }catch{}
  if(!a.airline_only&&data.leads?.length){
    const details=node('details');details.append(node('summary',t('Открытые источники (не подтверждённые предложения)','Public leads (not verified offers)')));
    for(const lead of data.leads.slice(0,3)){
      try {
        const u=new URL(lead.url);
        if(u.protocol!=='https:'||u.username||u.password)continue;
        const host=u.hostname.toLowerCase();
        const isKayak=(host==='kayak.com'||host==='www.kayak.com')&&u.pathname.startsWith('/flight-routes/');
        const isSky=(host==='www.skyscanner.net'||host==='skyscanner.net')&&(u.pathname.startsWith('/routes/')||u.pathname.startsWith('/flights/flights-from-'));
        if((isKayak||isSky)&&!u.search&&!u.hash){
          const link=node('a',lead.title+' · '+host);link.href=u.href;link.target='_blank';link.rel='noopener noreferrer';details.append(link);
        }else details.append(node('p',lead.title+' · '+host));
      }catch{}
    }
    box.append(details);
  }else box.append(node('small',t('Подтверждённых тарифов нет. Актуальные предложения смотри у продавца.','No confirmed fares. View current options from the seller.')));
  return box;
}
function resultText(step){
  const data=step.result?.data;if(!data)return '';
  if(step.result.kind==='draft')return data.text;
  if(step.tool==='finance.report'){try{return financeReport(data);}catch{return 'Финансовые данные получены.';}}
  if(step.tool==='notebook.search')return data.records.map(r=>r.title+'\n'+r.text).join('\n\n')||'Подходящих записей нет.';
  if(step.tool==='crm.search')return data.contacts.map(c=>[c.name,c.company,c.email,c.phone,...c.next_actions.map(a=>a.title)].filter(Boolean).join(' · ')).join('\n')||'Контакты не найдены.';
  if(step.tool==='calendar.list')return data.events.map(e=>e.title+' · '+(e.start?.dateTime||e.start?.date||'')).join('\n')||'Событий за этот период нет.';
  if(step.tool==='calendar.create')return 'Событие создано: '+data.event.title+'. Приглашения не отправлялись.';
  if(step.tool==='gmail.draft')return 'Черновик создан в Gmail. Письмо не отправлено.';
  if(step.tool==='notebook.save')return 'Сохранено в заметки: '+data.title;
  if(step.tool==='review')return 'Результат согласован пользователем.';
  return '';
}
const projectFields={goal:'цель',audience:'аудитория',style:'стиль',constraints:'ограничения',decisions:'решения'};
export function mountMissionCard(parent,{client,id,signal,toast=()=>{},remind,openTask,openProject,openChat,onTemplateSaved,saveArtifact}){
  const root=node('article',undefined,'mission-card feature-card');parent.append(root);let signature='',working=false;const games=new Map();let travelView=new AbortController();signal.addEventListener('abort',()=>travelView.abort(),{once:true});
  const unwatch=client.watch(id);
  async function run(m,name,b){
    if(working||signal.aborted)return;working=true;b.disabled=true;
    try{await client.action(m,name);}catch(e){if(!signal.aborted){toast(e.message);await client.refresh(id).catch(()=>{});}}
    finally{working=false;if(!signal.aborted){signature='';draw();}}
  }
  function draw(){
    if(signal.aborted)return;
    const m=client.get(id);if(!m){root.replaceChildren(node('p',client.loaded?.()&&!client.list().some(m=>m.id===id)?'Миссия удалена или недоступна.':'Загружаю состояние миссии…'));return;}
    const next=m.revision+':'+(client.status?.()||'');if(next===signature)return;if(root.contains?.(document.activeElement)&&document.activeElement?.tagName==='TEXTAREA')return;signature=next;travelView.abort();travelView=new AbortController();
    root.replaceChildren(node('h3',m.title),node('p',MISSION_LABELS[m.status]||'Проверяю состояние','mission-state'));
    if(m.due_at)root.append(node('p','Срок · '+new Date(m.due_at*1000).toLocaleString('ru',{dateStyle:'medium',timeStyle:'short'})));
    if(m.project){
      const connection=node('p','Проект «'+m.project.title+'»');
      if(m.project.fields.length)connection.append(node('small','Материалы · '+m.project.fields.map(key=>projectFields[key]).join(', ')));
      for(const resource of m.project.resources||[])connection.append(node('small','Источник · '+resource.title));
      if(openProject)connection.append(button('Открыть проект',()=>openProject(m.project.id)));
      root.append(connection);
    }
    if(m.parent_id&&openTask)root.append(button('Исходный результат',()=>openTask(m.parent_id)));
    if(m.source&&!m.source.detached&&openChat)root.append(button('Исходный чат',()=>openChat(m.source)));
    if(m.planning_error)root.append(node('p',missionError(m.planning_error),'feature-notice'));
    if(m.status==='waiting_input'&&m.question){
      const form=node('form',undefined,'feature-form'),input=node('textarea'),submit=node('button','Продолжить с ответом');
      input.maxLength=2000;input.required=true;input.rows=3;input.setAttribute('aria-label','Ответ на уточнение задачи');submit.type='submit';
      form.append(node('p',m.question),input,submit);let key=crypto.randomUUID(),previous='';
      form.onsubmit=async e=>{e.preventDefault();if(working||!input.value.trim())return;working=true;submit.disabled=true;if(previous!==input.value.trim()){key=crypto.randomUUID();previous=input.value.trim();}try{await client.answer(m,input.value.trim(),key);}catch(error){toast(error.message);}finally{working=false;signature='';draw();}};root.append(form);
    }
    const done=m.steps.filter(s=>s.status==='completed').length;root.append(node('p',(m.needs_plan&&!m.steps.length?'План ещё не составлен':done+' из '+m.steps.length+' шагов')+' · '+({'velia-flash':'Flash','velia-quantum':'Quantum','velia-pro':'PRO'}[m.model]||'VELIA'),'notebook-hint'));
    const supervision=supervisionPanel(m);if(supervision)root.append(supervision);
    if(client.status?.())root.append(node('p','Не удалось обновить состояние. Показан последний полученный результат.','feature-notice'));
    const steps=node('ol',undefined,'mission-steps');
    for(const step of m.steps){
      const row=node('li');const label=step.status==='completed'?(step.result?.kind==='draft'?'Черновик готов':'Готово'):({pending:'Ожидает',running:'Выполняется',awaiting_approval:'Нужно подтверждение',failed:'Не выполнен',uncertain:'Нужно проверить результат'})[step.status]||step.status;
      row.append(node('strong',step.title),node('small',label+(roleNames[step.role]?' · '+roleNames[step.role]:'')));
      const check=step.result?.evidence?.supervision;
      if(check?.status==='checked')row.append(node('small','Автопроверка структуры пройдена.'));
      else if(check?.status==='review')for(const warning of check.warnings||[])if(checkNames[warning])row.append(node('p',checkNames[warning],'notebook-hint'));
      if(step.error)row.append(node('p',missionError(step.error),'feature-notice'));
      if(step.result){
        if(step.tool==='flight.prepare'){
          row.append(flightCard(step.result.data));
        }else if(step.tool==='hotel.prepare'){
          row.append(hotelCard(step.result.data));
        }else if(step.tool==='trip.prepare'){
          row.append(tripCard(step.result.data,{signal:travelView.signal}));
        }else if(step.tool==='flight.flex'){
          if(step.result.data.flight?.parameters)row.append(flightCard(step.result.data.flight));row.append(flexCard(step.result.data.flex));
        }else if(step.tool==='local.places'){
          row.append(localPlacesCard(step.result.data,{signal:travelView.signal}));
        }else if(step.tool==='ground.transport'){
          row.append(groundTransportCard(step.result.data));
        }else if(step.tool==='shopping.find'){
          row.append(shoppingCard(step.result.data,{onPriceReminder:remind?title=>remind({...m,title}):undefined}));
        }else if(step.tool==='city.guide'){
          row.append(guideCard(step.result.data,{signal:travelView.signal}));
        }else if(step.result.kind==='game'){
          const url=gamePreviewLink(step.result.data?.url);
          if(url){
            if(!games.has(url))games.set(url,mountGameExport({url,client,id,step:step.id,model:m.model,chatBound:m.source&&!m.source.detached,signal}));
            row.append(node('p',step.result.data.title,'mission-text'),games.get(url));
          }else row.append(node('p','Ссылка на игру недоступна.','feature-notice'));
        }else if(step.result.kind==='file'){
          const a=node('a','Скачать '+step.result.data.format.toUpperCase()+' · '+Math.ceil(step.result.data.bytes/1024)+' КБ');a.href='/web-api/v1/missions/'+encodeURIComponent(id)+'/files/'+encodeURIComponent(step.id);a.className='mission-file';row.append(a);
        }else{
          const details=node('details'),summary=node('summary',step.result.kind==='draft'?'Проверить текст':'Результат шага');details.append(summary);
          if(step.tool==='web.search')for(const item of step.result.data.results||[]){const p=node('p',item.snippet||item.content||''),a=node('a',item.title||item.url);try{const url=new URL(item.url);if(!['https:','http:'].includes(url.protocol))continue;a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';}catch{continue;}details.append(a,p);}
          else details.append(node('p',resultText(step),'mission-text'));
          if(step.result.evidence?.checked_at)details.append(node('small','Результат получен: '+new Date(step.result.evidence.checked_at*1000).toLocaleString()));
          if(step.result.kind==='draft'){
            details.append(node('p','Текст подготовлен моделью. Проверь факты и источники перед использованием.','notebook-hint'));
            const text=resultText(step);if(typeof text==='string'&&text.trim()&&text.length<=50000)details.append(button('Редактировать отдельную копию',()=>{try{openArtifact({content:text,title:m.title,signal,toast,saveCopy:saveArtifact});}catch(e){toast(e.message);}}));
          }
          row.append(details);
        }
      }
      if(step.status==='awaiting_approval'&&step.approval){
        const approval=step.approval,p=approval.preview,box=node('section',undefined,'mission-approval');
        box.append(node('strong',p.action==='calendar.create'?'Создать событие в основном календаре?':p.action==='gmail.draft'?'Создать черновик в Gmail?':'Согласовать подготовленный текст?'));
        if(p.action==='calendar.create')box.append(node('p',[p.title,p.start+' → '+p.end,p.time_zone,'Приглашения участникам не отправляются.'].join('\n'),'mission-text'));
        else if(p.action==='gmail.draft')box.append(node('p','Кому: '+p.to+'\nТема: '+p.subject+'\n\n'+p.body,'mission-text'));
        else box.append(node('p',p.text,'mission-text'));
        const expired=approval.expires_at*1000<=Date.now();
        const confirm=button(expired?'Обновить подтверждение':p.action==='calendar.create'?'Подтвердить и создать событие':p.action==='gmail.draft'?'Создать черновик Gmail':'Согласовать',()=>run(m,expired?'refresh-approval':'approve',confirm));box.append(confirm);row.append(box);
      }
      steps.append(row);
    }
    root.append(steps);
    if(m.status==='uncertain')root.append(node('p','Проверь внешний сервис: операция могла выполниться. Автоматический повтор заблокирован.','feature-notice'));
    const actions=node('div',undefined,'feature-actions');
    if(client.deadline){
      const deadline=node('details');deadline.append(node('summary',m.due_at?'Изменить срок':'Указать срок'));
      const form=node('form',undefined,'feature-form'),date=node('input'),save=node('button','Сохранить срок');
      date.type='datetime-local';date.setAttribute('aria-label','Срок задачи по времени устройства');save.type='submit';
      if(m.due_at){const local=new Date(m.due_at*1000);date.value=new Date(local.getTime()-local.getTimezoneOffset()*60000).toISOString().slice(0,16);}
      const change=async value=>{
        if(working)return;working=true;save.disabled=true;
        try{await client.deadline(m,value,signal);}catch(error){if(!signal.aborted)toast(error.message);}
        finally{working=false;save.disabled=false;}
      };
      form.append(date,save);if(m.due_at)form.append(button('Убрать срок',()=>change(null)));
      form.onsubmit=event=>{event.preventDefault();if(date.value)change(Math.floor(new Date(date.value).getTime()/1000));};deadline.append(form);actions.append(deadline);
    }
    if(remind){
      const shopping=m.steps.find(s=>s.tool==='shopping.find'&&s.status==='completed'&&s.result?.data?.parameters?.product);
      if(shopping)actions.append(button(travelText('Напомнить проверить цену','Remind me to check price'),()=>remind({...m,title:(travelText('Проверить цену: ','Check price: ')+shopping.result.data.parameters.product).slice(0,160)})));
      else actions.append(button('Напомнить в Пульсе',()=>remind(m)));
    }
    if (client.saveTemplate && m.status === 'completed') {
      const save = button('Сохранить как шаблон', async () => {
        save.disabled = true;
        try {
          const template = await client.saveTemplate(m, signal);
          if (!signal.aborted) {
            toast('Шаблон сохранён в разделе «Задачи → Миссии».');
            onTemplateSaved?.(template);
          }
        } catch (error) {
          if (!signal.aborted) toast(error.message);
        } finally {
          if (!signal.aborted) save.disabled = false;
        }
      });
      actions.append(save);
    }
    if(client.revise&&m.status==='completed'&&m.steps.some(s=>s.result?.kind==='draft')){
      const edit=node('details'),form=node('form',undefined,'feature-form'),input=node('textarea'),send=node('button','Создать доработку');
      edit.append(node('summary','Доработать'));input.maxLength=1500;input.required=true;input.rows=3;input.setAttribute('aria-label','Что изменить в результате');input.placeholder='Например, сократи отчёт до одной страницы';send.type='submit';
      form.append(input,send);edit.append(form);actions.append(edit);let key,previous;
      form.onsubmit=async event=>{
        event.preventDefault();const instruction=input.value.trim();if(working||!instruction)return;
        if(previous!==instruction){previous=instruction;key=crypto.randomUUID();}
        working=true;send.disabled=true;
        try{const revised=await client.revise(m,{instruction,request_id:key},signal);if(!signal.aborted)openTask?.(revised.id);}
        catch(error){if(!signal.aborted)toast(error.message);}
        finally{working=false;send.disabled=false;}
      };
    }
    if(['draft','paused','failed','interrupted'].includes(m.status)){const b=button(m.status==='draft'?'Запустить':m.needs_plan?'Повторить планирование':'Продолжить с сохранённого шага',()=>run(m,'run',b));actions.append(b);}
    if(['queued','planning','running'].includes(m.status)){const pause=button('Приостановить',()=>run(m,'pause',pause));actions.append(pause);}
    if(!['completed','cancelled'].includes(m.status)){const cancel=button('Отменить миссию',()=>run(m,'cancel',cancel));actions.append(cancel);}
    const refresh=button('Обновить',async()=>{try{await client.refresh(id);}catch(e){if(!signal.aborted)toast(e.message);}});actions.append(refresh);
    if(!active(m)){const remove=button('Удалить',async()=>{if(!confirm('Удалить миссию и её файлы?'))return;try{await client.remove(m);if(!signal.aborted)root.replaceChildren(node('p','Миссия удалена.'));}catch(e){if(!signal.aborted)toast(e.message);}});actions.append(remove);}
    root.append(actions);
  }
  const unsubscribe=client.subscribe(draw);signal.addEventListener('abort',()=>{unsubscribe();unwatch();},{once:true});
  draw();if(!client.get(id))client.refresh(id).catch(e=>{if(!signal.aborted)root.replaceChildren(node('p',e.message,'feature-notice'));});
  return root;
}
export async function mountMissionList(parent,{client,signal,toast,prepare,selectedId,remind,openProject,openChat,saveArtifact}){
  const list=node('div'),detail=node('div'),templates=node('section');
  parent.append(button('Новое поручение в чате',()=>prepare()),
    button('Подобрать авиабилеты',()=>prepare(null,'Подбери авиабилеты для меня. Уточни маршрут, даты, число пассажиров, бюджет и авиакомпанию, если она важна, затем подготовь поиск для оформления у продавца.')),
    button('Обновить поручения',()=>client.poll().catch(e=>toast(e.message))),templates,detail,list);
  const saved = new Map();
  function drawTemplates() {
    templates.replaceChildren(node('h3','Шаблоны поручений'));
    for (const template of [meetingBrief, ...saved.values()]) {
      const card = node('article', undefined, 'feature-card');
      const actions = node('div', undefined, 'feature-actions');
      card.append(node('strong', template.title), actions);
      actions.append(button('Открыть черновик', () => prepare(null, template.goal)));
      if (template.id) {
        const remove = button('Удалить шаблон', async () => {
          if (!confirm('Удалить сохранённый шаблон?')) return;
          remove.disabled = true;
          try {
            await client.deleteTemplate(template.id, signal);
            if (!signal.aborted) {
              saved.delete(template.id);
              drawTemplates();
            }
          } catch (error) {
            if (!signal.aborted) {
              remove.disabled = false;
              toast(error.message);
            }
          }
        });
        actions.append(remove);
      }
      templates.append(card);
    }
  }
  function templateSaved(template) {
    saved.set(template.id, template);
    drawTemplates();
  }
  drawTemplates();
  if (client.templates) {
    client.templates(signal).then(rows => {
      if (signal.aborted) return;
      for (const template of rows) saved.set(template.id, template);
      drawTemplates();
    }).catch(error => {
      if (!signal.aborted) templates.append(node('p', error.message, 'feature-notice'));
    });
  }
  let controller=null,signature='';
  function open(id){controller?.abort();controller=new AbortController();detail.replaceChildren();mountMissionCard(detail,{client,id,signal:controller.signal,toast,remind,openProject,openChat,openTask:open,onTemplateSaved:templateSaved,saveArtifact});}
  function draw(){
    if(signal.aborted)return;const rows=client.list(),next=rows.map(m=>m.id+':'+m.revision).join('|');if(next===signature&&list.childNodes.length)return;signature=next;
    list.replaceChildren();if(!rows.length)list.append(node('p','Миссий пока нет. Опиши в чате цель и нужные результаты.','feature-empty'));
    for(const m of rows){const card=node('article',undefined,'feature-card');card.append(node('strong',m.title),node('p',MISSION_LABELS[m.status]||m.status),button('Открыть шаги и результаты',()=>open(m.id)));list.append(card);}
  }
  const unsubscribe=client.subscribe(draw);signal.addEventListener('abort',()=>{unsubscribe();controller?.abort();},{once:true});draw();
  try{await client.poll();if(!signal.aborted&&selectedId)open(selectedId);}catch(e){if(!signal.aborted)list.replaceChildren(node('p',e.message,'feature-notice'));}
}

// Bounded, structured checkout facts only. No page capture, polling, or network here.
import {hasPaymentDetails} from './checkout-review.mjs';

const curr=['TRY','EUR','USD','GBP','RUB'];
const tokens={TRY:'TRY',TL:'TRY','₺':'TRY',EUR:'EUR','€':'EUR',USD:'USD','US$':'USD',GBP:'GBP','£':'GBP',RUB:'RUB','₽':'RUB'};
const moneyPattern=/^(?:(TRY|TL|EUR|USD|GBP|RUB|US\$|[₺€£₽]) ?)?(\d{1,3}(?: \d{3})+|\d{1,8})(?:[.,](\d{1,2}))?(?: ?(TRY|TL|EUR|USD|GBP|RUB|US\$|[₺€£₽]))?$/iu;
const tidy=s=>String(s??'').normalize('NFKC').trim().replace(/[ \t\u00a0\u202f\u2009]+/g,' ');
const minorValid=n=>Number.isSafeInteger(n)&&n>=0&&n<1e10;
const validMoney=m=>m&&curr.includes(m.currency)&&minorValid(m.minor)?{currency:m.currency,minor:m.minor}:null;
const levels=['unknown','yes','no'];
const renewalValue=s=>levels.includes(s)?s:'unknown';
const blank=()=>({total:null,ship:null,renew:'unknown'});

export function offerMoney(value,fallback=''){
  const match=moneyPattern.exec(tidy(value));
  if(!match||match[1]&&match[4])return null;
  const [,left,major,dec='',right]=match;
  return validMoney({currency:tokens[(left||right||fallback).toUpperCase()],minor:Number(major.replaceAll(' ',''))*100+Number(dec.padEnd(2,'0'))});
}
const totalRX=/^(?:итого к оплате|к оплате(?: сейчас| сегодня)?|итого|order total|total due(?: today)?|pay today|amount due(?: today)?|genel toplam|bugün ödenecek(?: tutar)?|ödenecek tutar)\s*(?:[:：]|\s)\s*(.+)$/iu;
const shipRX=/^(?:стоимость доставки|доставка|shipping fee|shipping|delivery fee|delivery|kargo ücreti|kargo|teslimat ücreti)\s*(?:[:：]|\s)\s*(.+)$/iu;
const renewRX=/^(?:автопродление|автоматическое продление|auto[- ]renew(?:al)?|otomatik yenileme)\s*[:：]\s*(да|нет|включено|выключено|on|off|enabled|disabled|yes|no|evet|hayır|açık|kapalı)[.!]?$/iu;
const noRenew=/^(?:нет|выключено|off|disabled|no|hayır|kapalı)$/iu;
const free=/^(?:бесплатно|free|ücretsiz)[.!]?$/iu;

export function factsFromExcerpt(input){
  if(typeof input!=='string'||input.length>4500||hasPaymentDetails(input))return blank();
  const lines=input.split(/\r?\n/u).map(tidy).filter(Boolean);
  if(lines.length>60)return blank();
  const found={total:[],ship:[],renew:[]};
  for(const line of lines){
    const total=totalRX.exec(line),ship=shipRX.exec(line),renew=renewRX.exec(line);
    if(total)found.total.push(offerMoney(total[1]));
    if(ship)found.ship.push(free.test(ship[1])?'free':offerMoney(ship[1]));
    if(renew)found.renew.push(noRenew.test(renew[1])?'no':'yes');
  }
  const one=key=>found[key].length===1?found[key][0]:null;
  const total=one('total'),shipping=one('ship');
  return {total,ship:shipping==='free'?{currency:total?.currency??null,minor:0}:shipping,renew:one('renew')||'unknown'};
}
const shipMoney=m=>m?.currency===null&&m.minor===0?{currency:null,minor:0}:validMoney(m);
const format=m=>m.currency?new Intl.NumberFormat('ru-RU',{style:'currency',currency:m.currency}).format(m.minor/100):'бесплатно';
const labelList={yes:'включено',no:'выключено',unknown:'не указано'};
export function checkOfferRules(facts,rules){
  const rows=[];
  if(rules.cap){
    const total=validMoney(facts.total);
    rows.push(['Бюджет',!total?'Итог к оплате не указан.':total.currency!==rules.cap.currency?
      'Валюта отличается. Суммы не сравниваю.':(total.minor<=rules.cap.minor?'Подходит: ':'Не подходит: ')+format(total)+' при лимите '+format(rules.cap)+'.']);
  }
  if(rules.freeShip){
    const ship=shipMoney(facts.ship);
    rows.push(['Бесплатная доставка',!ship?'Стоимость доставки не указана.':ship.minor===0?'Подходит: доставка бесплатная.':'Не подходит: доставка стоит '+format(ship)+'.']);
  }
  if(rules.noRenew){
    rows.push(['Без автопродления',facts.renew==='no'?'Подходит: автопродление выключено.':facts.renew==='yes'?'Не подходит: автопродление включено.':'Условия автопродления не указаны.']);
  }
  return rows;
}
function compareMoney(a,b){
  if(!a&&!b)return 'Не указано в обоих фрагментах.';
  if(!a||!b)return 'Было '+(a?format(a):'не указано')+' → сейчас '+(b?format(b):'не указано')+'. Не считаю это изменением цены.';
  if(a.currency!==b.currency&&!(a.minor===0&&b.minor===0)&&!(a.currency===null||b.currency===null))return format(a)+' → '+format(b)+'. Валюты разные.';
  return a.minor===b.minor?'Без изменений: '+format(b)+'.':format(a)+' → '+format(b)+'.';
}
export function compareOfferFacts(previous,current){
  const a=renewalValue(previous.renew),b=renewalValue(current.renew);
  return [
    ['К оплате',compareMoney(validMoney(previous.total),validMoney(current.total))],
    ['Доставка',compareMoney(shipMoney(previous.ship),shipMoney(current.ship))],
    ['Автопродление',a===b?(a==='unknown'?'Не указано в обоих фрагментах.':'Без изменений: '+labelList[a]+'.'):
      'Было '+labelList[a]+' → сейчас '+labelList[b]+'.'+(a==='unknown'||b==='unknown'?' По неполному фрагменту нельзя подтвердить изменение.':'')],
  ];
}

const titleOf=value=>{
  const s=tidy(value);
  return s.length<=65&&/^[\p{L}\p{N} .,_()+-]+$/u.test(s)&&!hasPaymentDetails(s)?s:'';
};
const cleanRules=r=>({cap:validMoney(r?.cap),freeShip:r?.freeShip===true,noRenew:r?.noRenew===true});
const cleanSaved=value=>{
  const title=titleOf(value?.title);
  if(!title||!Number.isSafeInteger(value?.at)||value.at<=0)return null;
  const facts={total:validMoney(value.total),ship:shipMoney(value.ship),renew:renewalValue(value.renew)};
  return facts.total||facts.ship||facts.renew!=='unknown'?{title,at:value.at,...facts}:null;
};
const LIMIT=5;
export function offerStorage(storage,owner){
  if(typeof owner!=='string'||!owner||owner.length>180)throw Error('owner_required');
  const key='velia-private-offers-v1:'+encodeURIComponent(owner);
  const read=()=>{
    const raw=storage.getItem(key);
    if(!raw)return {rules:cleanRules(),snapshots:[]};
    if(raw.length>9000)throw Error('invalid_store');
    const data=JSON.parse(raw);
    return {rules:cleanRules(data?.rules),snapshots:Array.isArray(data?.snapshots)?data.snapshots.slice(0,LIMIT).map(cleanSaved).filter(Boolean):[]};
  };
  function write(state){
    if(!state.rules.cap&&!state.rules.freeShip&&!state.rules.noRenew&&!state.snapshots.length)storage.removeItem(key);
    else storage.setItem(key,JSON.stringify(state));
  }
  return {
    read,
    rules(rules){write({...read(),rules:cleanRules(rules)});},
    baseline(value,{replaceAt=null}={}){
      const item=cleanSaved(value);if(!item)throw Error('invalid_snapshot');
      const state=read(),existing=state.snapshots.find(x=>x.title===item.title);
      if(existing&&existing.at!==replaceAt||!existing&&replaceAt!==null)throw Error('snapshot_conflict');
      if(!existing&&state.snapshots.length>=LIMIT)throw Error('snapshot_limit');
      state.snapshots=[item,...state.snapshots.filter(c=>c.title!==item.title)];write(state);
    },
    remove(title,at){
      const state=read();
      state.snapshots=state.snapshots.filter(c=>c.title!==title||c.at!==at);write(state);
    },
  };
}

export function setupOfferReview({owner}){
  const el=(name,text='')=>{const x=document.createElement(name);x.textContent=text;return x;};
  const box=el('section');box.hidden=true;box.className='offer-review';box.setAttribute('aria-label','Условия покупки');
  const add=(parent,name,ctrl)=>{const l=el('label',name);l.append(ctrl);parent.append(l);return ctrl;};
  const input=(len,placeholder='')=>{const n=el('input');n.type='text';n.maxLength=len;n.placeholder=placeholder;return n;};
  const select=(pairs)=>{const e=el('select');for(const [value,title] of pairs){const o=el('option',title);o.value=value;e.append(o);}return e;};
  const btn=text=>{const x=el('button',text);x.type='button';return x;};
  const announce=el('p');announce.setAttribute('role','status');
  const output=el('dl');output.setAttribute('aria-live','polite');
  const settings=el('div');
  const budget=add(settings,'Лимит к оплате (необязательно)',input(16,'1750'));budget.inputMode='decimal';
  const currSelect=add(settings,'Валюта лимита',select(curr.map(x=>[x,x])));
  const checked=()=>{const i=el('input');i.type='checkbox';return i;};
  const shipping=add(settings,' Только бесплатная доставка ',checked());
  const renewing=add(settings,' Без автопродления ',checked());
  const saveRules=btn('Сохранить мои условия');const clearRules=btn('Очистить условия');
  settings.append(saveRules,clearRules);

  const snapshots=el('div');
  const existing=add(snapshots,'Ранее сохранённые варианты',select([]));
  const name=add(snapshots,'Короткая метка товара или заказа',input(65,'Например: Наушники, магазин А'));
  const saveSnapshot=btn('Сохранить как исходный вариант');
  const deleteSnapshot=btn('Удалить выбранный вариант');
  const replaceSnapshot=btn('Заменить выбранный сохранённый вариант текущим');
  snapshots.append(saveSnapshot,replaceSnapshot,deleteSnapshot);
  const facts=el('div');
  const take=btn('Взять видимые значения из текста');facts.append(take);
  const sum=add(facts,'К оплате сейчас, с валютой',input(22,'1 750 ₺'));
  const delivery=add(facts,'Доставка с валютой или «бесплатно»',input(22,'150 ₺'));
  const renew=add(facts,'Автопродление',select([['unknown','Не указано'],['yes','Включено'],['no','Выключено']]));
  const compare=btn('Проверить');facts.append(compare);
  box.append(el('p','Условия и до пяти вариантов сохраняются только в этом браузере. Вводи только суммы и короткие метки, без имён, адресов и реквизитов.'),facts,settings,snapshots,announce,output);
  let account=null,active=null,excerpt='',blocked=false,store=null,state=null,taken=false;
  const alive=()=>!!active&&!!account&&owner()===account;
  const say=(message)=>{announce.textContent=message;};
  const moneyInput=(field,allowFree=false)=>{
    const value=tidy(field.value);
    if(!value)return null;
    if(allowFree&&free.test(value))return {currency:null,minor:0};
    const m=offerMoney(value);
    if(!m||hasPaymentDetails(value))throw Error('money');
    return m;
  };
  const getFacts=()=>({total:moneyInput(sum),ship:moneyInput(delivery,true),renew:renew.value});
  const inputFormat=m=>!m?'':m.currency?(m.minor/100).toFixed(2)+' '+m.currency:'бесплатно';
  const selected=()=>state?.snapshots.find(x=>x.title===existing.value);
  const usage=()=>{take.disabled=blocked||!excerpt;compare.disabled=blocked||(active==='changes'?!selected():!state?.rules.cap&&!state?.rules.freeShip&&!state?.rules.noRenew);saveSnapshot.disabled=blocked||!state;replaceSnapshot.disabled=deleteSnapshot.disabled=blocked||!selected();saveRules.disabled=clearRules.disabled=blocked||!state;};
  const loadSnapshotList=(prefer=existing.value)=>{
    const none=el('option','Выбрать сохранённый вариант');none.value='';
    const opts=state.snapshots.map(x=>{
      const o=el('option',x.title+' · '+new Date(x.at).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'}));o.value=x.title;return o;
    });
    existing.replaceChildren(none,...opts);
    existing.value=state.snapshots.some(x=>x.title===prefer)?prefer:'';usage();
  };
  const perform=fn=>()=>{
    if(!alive()||blocked||!store||!state)return;
    say('');output.replaceChildren();
    try{ fn(); }catch(e){
      say({money:'Укажи точную сумму с валютой, например 1 750 ₺. Неизвестное поле можно оставить пустым.',
        budget:'Введи число без валюты или оставь лимит пустым.',
        invalid_snapshot:'Добавь короткую метку и хотя бы одно видимое условие.',
        snapshot_conflict:'Такая метка уже есть или запись изменилась. Выбери сохранённый вариант или используй новую метку.',
        snapshot_limit:'Уже сохранено пять вариантов. Удали ненужный или замени выбранный.',
      }[e.message]||'Не удалось прочитать или сохранить данные в этом браузере.');
    }
  };
  take.onclick=()=>{
    if(!alive()||take.disabled)return;
    const f=factsFromExcerpt(excerpt);
    sum.value=inputFormat(f.total);delivery.value=inputFormat(f.ship);renew.value=f.renew;taken=true;output.replaceChildren();
    say(f.total||f.ship||f.renew!=='unknown'?'Сверь значения с оригиналом. Неясные строки оставлены пустыми.':'Не нашла однозначных строк. Введи только значения, которые видны.');
  };
  saveRules.onclick=perform(()=>{
    const cap=budget.value.trim()?offerMoney(budget.value,currSelect.value):null;
    if(budget.value.trim()&&(!cap||!/^\d[\d .,]*$/u.test(tidy(budget.value))))throw Error('budget');
    store.rules({cap,freeShip:shipping.checked,noRenew:renewing.checked});
    state=store.read();usage();say('Условия сохранены в этом браузере.');
  });
  clearRules.onclick=perform(()=>{store.rules({});state=store.read();budget.value='';shipping.checked=renewing.checked=false;usage();say('Условия удалены.');});
  const saveBase=(title,replaceAt)=>{
    const at=Math.max(Date.now(),(replaceAt??0)+1);
    store.baseline({title,at,...getFacts()},{replaceAt});state=store.read();
    loadSnapshotList(titleOf(title));say('Сохранено. Сравнение запускается вручную.');
  };
  saveSnapshot.onclick=perform(()=>saveBase(name.value,null));
  replaceSnapshot.onclick=perform(()=>{const old=selected();if(old)saveBase(old.title,old.at);});
  deleteSnapshot.onclick=perform(()=>{const old=selected();if(!old)return;store.remove(old.title,old.at);state=store.read();loadSnapshotList('');say('Сохранённый вариант удалён.');});
  existing.onchange=()=>{output.replaceChildren();say('');usage();};
  for(const i of [sum,delivery,renew])i.oninput=()=>output.replaceChildren();
  compare.onclick=perform(()=>{
    const current=getFacts(),base=selected();
    if(active==='changes'&&!base)return;
    const rows=active==='changes'?compareOfferFacts(base,current):checkOfferRules(current,state.rules);
    for(const [key,value] of rows)output.append(el('dt',key),el('dd',value));
    if(rows.length)say(active==='changes'?'Сравнение с «'+base.title+'».':'Проверка только по указанным значениям.');
  });
  const close=()=>{
    account=active=store=state=null;excerpt='';blocked=taken=false;
    box.hidden=true;sum.value=delivery.value=name.value=budget.value='';renew.value='unknown';shipping.checked=renewing.checked=false;
    existing.replaceChildren();output.replaceChildren();say('');
  };
  window.addEventListener('pagehide',close);
  return {element:box,close,update(text,busy){
    if(!alive())return;
    if(text!==excerpt){excerpt=text;output.replaceChildren();if(taken){sum.value=delivery.value='';renew.value='unknown';taken=false;say('Текст изменился. Возьми видимые значения заново.');}}
    blocked=busy;usage();
  },open(mode){
    close();if(!['terms','changes'].includes(mode)||!owner())return;
    active=mode;account=owner();
    settings.hidden=mode!=='terms';snapshots.hidden=mode!=='changes';
    compare.textContent=mode==='terms'?'Проверить по моим условиям':'Сравнить с сохранённым';
    box.hidden=false;
    try{
      store=offerStorage(window.localStorage,account);state=store.read();loadSnapshotList();
      if(state.rules.cap){budget.value=String(state.rules.cap.minor/100);currSelect.value=state.rules.cap.currency;}
      else currSelect.value='TRY';
      shipping.checked=state.rules.freeShip;renewing.checked=state.rules.noRenew;
    }catch{say('Хранилище этого браузера недоступно.');usage();}
  }};
}

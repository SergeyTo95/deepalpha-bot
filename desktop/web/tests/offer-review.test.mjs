import test from 'node:test';
import assert from 'node:assert/strict';
import {offerMoney,factsFromExcerpt,checkOfferRules,compareOfferFacts,offerStorage} from '../offer-review.mjs';

const store=()=>{const raw=new Map();return {raw,getItem:k=>raw.get(k),setItem:(k,v)=>raw.set(k,v),removeItem:k=>raw.delete(k)};};
test('only unambiguous explicit major currency units, no assumed dollar or regional separators',()=>{
  assert.deepEqual(offerMoney('1 750,50 ₺'),{currency:'TRY',minor:175050});
  assert.deepEqual(offerMoney('USD 0'),{currency:'USD',minor:0});
  for(const text of ['$100','100', '1.999 TL','1,999 USD','1 7 TRY','EUR 50 €','-500 TL','30 EUR/mo'])assert.equal(offerMoney(text),null,text);
});
test('page excerpt extracts visible labels in three languages and ignores renewals embedded in prose',()=>{
  assert.deepEqual(factsFromExcerpt('İndirim: 100 TL\nÖdenecek tutar: 1 750 TL\nTeslimat ücreti: ücretsiz\nOtomatik yenileme: kapalı'),
    {total:{currency:'TRY',minor:175000},ship:{currency:'TRY',minor:0},renew:'no'});
  const russian=factsFromExcerpt('К оплате сегодня: 1 749 ₽\nДоставка: 25 ₽\nАвтопродление: включено');
  assert.equal(russian.renew,'yes');assert.equal(russian.ship.minor,2500);
  const english=factsFromExcerpt('Order total: 22.10 EUR\nDelivery fee: free\nRecurring availability: unknown');
  assert.deepEqual(english.ship,{currency:'EUR',minor:0});assert.equal(english.renew,'unknown');
});
test('duplicate totals, estimates, and sensitive inputs fail closed',()=>{
  assert.equal(factsFromExcerpt('Итого: 200 ₽\nК оплате: 150 ₽').total,null);
  assert.equal(factsFromExcerpt('Pay today: up to 20 EUR').total,null);
  assert.equal(factsFromExcerpt('Total due: 20 EUR\nCVV: 665').total,null);
  assert.equal(factsFromExcerpt('Pay today: 20 EUR\nAuto-renewal: enabled\nAuto-renewal: no').renew,'unknown');
});
test('user rules distinguish missing, eligible and ineligible without converting currencies',()=>{
  const rules={cap:{currency:'TRY',minor:175000},freeShip:true,noRenew:true};
  let r=checkOfferRules(factsFromExcerpt('Итого: 1 750 ₺\nДоставка: 150 ₺'),rules);
  assert.match(r[0][1],/^Подходит:/);assert.match(r[1][1],/^Не подходит:/);assert.match(r[2][1],/не указаны/);
  r=checkOfferRules(factsFromExcerpt('Итого: 20 EUR\nДоставка: бесплатно\nАвтопродление: выключено'),rules);
  assert.match(r[0][1],/Валюта отличается/);assert.match(r[1][1],/^Подходит/);assert.match(r[2][1],/^Подходит/);
  assert.match(checkOfferRules(factsFromExcerpt('Итого: 1 751 ₺'),rules)[0][1],/^Не подходит/);
});
test('change detection reports unchanged total and newly paid delivery, not false change on missing data',()=>{
  const previous=factsFromExcerpt('Итого: 1 750 ₺\nДоставка: бесплатно\nАвтопродление: выключено');
  const current=factsFromExcerpt('Итого: 1 750 ₺\nДоставка: 150 ₺');
  const r=compareOfferFacts(previous,current);
  assert.match(r[0][1],/^Без изменений/);assert.match(r[1][1],/0,00.+ → 150,00/);
  assert.match(r[2][1],/нельзя подтвердить/);
  assert.match(compareOfferFacts(previous,factsFromExcerpt('Итого: 1 750 EUR'))[0][1],/Валюты разные/);
  assert.match(compareOfferFacts(previous,factsFromExcerpt(''))[0][1],/Не считаю это изменением/);
});
test('local facts isolate accounts, bound saved items, and reject stale edits and secret-like labels',()=>{
  const storage=store(),a=offerStorage(storage,'account-a'),b=offerStorage(storage,'account-b');
  const item={title:'Наушники, магазин А',at:13,total:{currency:'TRY',minor:175000},url:'https://shop/?secret',excerpt:'PRIVATE'};
  assert.throws(()=>offerStorage(storage,''),/owner_required/);
  a.rules({cap:item.total,noRenew:true});a.baseline(item);
  assert.equal(b.read().snapshots.length,0);assert.equal(b.read().rules.cap,null);
  assert.equal(a.read().snapshots[0].title,item.title);
  assert.ok(!JSON.stringify([...storage.raw.values()]).includes('PRIVATE'));
  assert.ok(!JSON.stringify([...storage.raw.values()]).includes('https'));
  assert.throws(()=>a.baseline({...item,at:14}),/snapshot_conflict/);
  assert.throws(()=>a.baseline({...item,title:'4111 1111 1111 1111'}),/invalid_snapshot/);
  a.baseline({...item,at:14},{replaceAt:13});a.remove(item.title,13);
  assert.equal(a.read().snapshots[0].at,14);
  for(let i=0;i<4;i++)a.baseline({...item,title:'Товар '+i,at:i+20});
  assert.throws(()=>a.baseline({...item,title:'Лишний товар'}),/snapshot_limit/);
  a.remove(item.title,14);assert.equal(a.read().snapshots.length,4);
});

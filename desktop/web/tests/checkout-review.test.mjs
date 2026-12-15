import test from 'node:test';
import assert from 'node:assert/strict';
import {checkVisibleTotal,hasPaymentDetails,totalNote,CHECKOUT_PROMPT,CHECKOUT_EVIDENCE} from '../checkout-review.mjs';
import {siteQuestion} from '../page-explain.mjs';

test('counts readable Turkish and Russian checkout lines as integer minor units',()=>{
 assert.deepEqual(checkVisibleTotal('Ara toplam: 900,15 TL\nKargo ücreti: 70,15 TL\nGenel toplam: 990,30 TL'),
  {currency:'TRY',parts:97030,total:99030,difference:2000});
 assert.deepEqual(checkVisibleTotal('Подытог\n1 200,50 ₽\nДоставка: ₽99,50\nСкидка: −50 ₽\nК оплате сейчас: 1 250 ₽'),
  {currency:'RUB',parts:125000,total:125000,difference:0});
});
test('surfaces a discrepancy without treating it as an unauthorized charge',()=>{
 const result=checkVisibleTotal('Items subtotal: USD 100.00\nDelivery fee: USD 15.00\nAmount due: USD 120.00');
 assert.equal(result.difference,500);
 assert.match(totalNote(result),/Видимые строки дают.*в итоге указано.*проверь/u);
 assert.match(totalNote({...result,total:result.parts,difference:0}),/не проверка отсутствия других сборов/);
});
test('does not calculate with included taxes, mixed/unspecified currencies, unsigned discounts or partial rows',()=>{
 for(const excerpt of [
  'Subtotal: 100 EUR\nTax: 20 EUR (included)\nTotal: 100 EUR',
  'Subtotal: 100 EUR\nShipping: 10 USD\nTotal: 110 EUR',
  'Subtotal: $100\nShipping: $10\nTotal: $110',
  'Subtotal: 100 EUR\nDiscount: 10 EUR\nTotal: 90 EUR',
  'Subtotal: 100 EUR\nShipping: 10 EUR\nProtection add-on: 2 EUR\nTotal: 112 EUR',
  'Subtotal: 100 EUR\nShipping: 10 EUR\nTotal: 110 EUR\nTotal: 115 EUR',
  'Subtotal: 1.234 EUR\nShipping: 5 EUR\nTotal: 1.239 EUR',
  'Subtotal: 10 EUR\nFee: 1 EUR\nTotal: 11 EUR\nАвтопродление через месяц',
  'Subtotal: 100 EUR\nTotal: 120 EUR',
  'Subtotal: 100 EUR\nShipping: 5 EUR'
 ])assert.equal(checkVisibleTotal(excerpt),null,excerpt);
});
test('pasted secrets are blocked before prompt construction, but sample amounts and dates are allowed',()=>{
 for(const excerpt of ['Card: 4242 4242 4242 4242','Код подтверждения: 123456','CVV: １２３','IBAN: TR12345678','güvenlik kodu: 123']){
  assert.equal(hasPaymentDetails(excerpt),true,excerpt);
  assert.throws(()=>siteQuestion('checkout','',[{excerpt}]),/payment_details/);
 }
 const sample='К оплате: 90 TL, дата 12.07.2026. CVV не требуется.';
 assert.equal(hasPaymentDetails(sample),false);
 assert.throws(()=>siteQuestion('checkout','OTP: 123456',[{excerpt:'Оплата 49 лир'}]),/payment_details/);
});
test('checkout prompt is read-only, treats missing future terms as unknown, and prioritizes a renewal citation',()=>{
 assert.match(CHECKOUT_PROMPT,/не выполняй и не одобряй оплату/);
 assert.match(CHECKOUT_PROMPT,/если статус подписки, итог или часть сборов отсутствуют или неразборчивы, так и скажи/);
 assert.match(CHECKOUT_EVIDENCE,/первой цитатой.*автопродлении/);
 const content=siteQuestion('checkout','',[{excerpt:'Today 0 TRY; renews at 199 TRY per month'}]);
 assert.match(content,/будущие списания/);
 assert.match(content,/Today 0 TRY; renews at 199 TRY per month/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {extractProductOffers,offerAmount,compareExactOffers,MAX_OFFER_SOURCE,mountOfferImport} from '../shopping-offers.mjs';
const offer=(price='499.95',extra={})=>({'@type':'Offer',price,priceCurrency:'EUR',availability:'https://schema.org/InStock',itemCondition:'https://schema.org/NewCondition',...extra});
const product=(extra={})=>({'@type':'https://schema.org/Product',name:'Phone 256GB',sku:'P256',gtin13:'4006381333931',color:'Black',size:'256 GB',brand:{name:'Acme'},offers:offer(),...extra});
const parse=(p)=>extractProductOffers(JSON.stringify(p));
test('exact JSON-LD price, variant identifiers, listed stock and seller; unknown delivery is not zero',()=>{
  const [r]=parse(product({offers:offer('499.95',{seller:{name:'Shop'}})}));
  assert.deepEqual(r.price,{amount:'499.95',currency:'EUR'});
  assert.equal(r.availability,'InStock');assert.equal(r.condition,'NewCondition');
  assert.equal(r.gtin,'04006381333931');assert.equal(r.sku,'P256');
  assert.equal(r.color,'Black');assert.equal(r.seller,'Shop');
  assert.equal(r.shipping,undefined);
});
test('HTML scanner is inert and only reads JSON-LD blocks, ignores comments and unrelated scripts',()=>{
  const payload=JSON.stringify(product());
  const s='<img src="https://untrusted.test/track"><!-- <script type="application/ld+json">'+payload+'</script> -->'+
    '<script data-type="application/ld+json">'+payload+'</script>'+
    '<script type="text/javascript">'+payload+'</script>'+
    '<script type="application/ld+json">'+payload+'</script>';
  assert.equal(extractProductOffers(s).length,1);
  assert.deepEqual(extractProductOffers(s.split('<script type="application/ld+json">').slice(0,1).join('')),[]);
});
test('local graph reference works; aggregate or inconsistent SKU and price ranges rejected',()=>{
  const p=product({'@id':'#p',offers:{'@id':'#offer'}});
  const o=offer('49.00',{'@id':'#offer',itemOffered:{'@id':'#p'}});
  assert.equal(parse({'@graph':[p,o]})[0].price.amount,'49.00');
  assert.deepEqual(parse(product({offers:{'@type':'AggregateOffer',lowPrice:10,highPrice:90}})),[]);
  assert.deepEqual(parse(product({offers:offer('50',{sku:'OTHER'})})),[]);
  assert.equal(parse(product({offers:offer('50 - 90')}))[0].price,null);
  assert.equal(parse(product({offers:offer('99',{priceCurrency:'$'})}))[0].price,null);
  assert.equal(parse(product({offers:offer('99',{priceCurrency:'USD',availability:'perhaps'})}))[0].availability,'');
});
test('prices need decimal representation and supported bounds; no fuzzy variant match',()=>{
  for(const v of ['1,000','EUR 19','19-20','0','-10','1e3',Infinity,{},null])assert.equal(offerAmount(v),null);
  assert.equal(offerAmount('0',{allowZero:true}),'0');
  assert.equal(parse(product({gtin13:'4006381333932'}))[0].gtin,'');
  assert.equal(parse(product({gtin:'4006381333932'}))[0].gtin,'');
  assert.throws(()=>extractProductOffers('x'.repeat(MAX_OFFER_SOURCE+1)),/offer_source_too_large/);
});
test('shipping only from explicit single rate and country; no assumption for regions or multiple rates',()=>{
  const shippingDetails={shippingRate:{value:'0',currency:'EUR'},shippingDestination:{addressCountry:'DE'}};
  assert.deepEqual(parse(product({offers:offer('99',{shippingDetails})}))[0].shipping,{amount:'0',currency:'EUR',country:'DE'});
  assert.equal(parse(product({offers:offer('99',{shippingDetails:[shippingDetails,shippingDetails]})}))[0].shipping,undefined);
  assert.equal(parse(product({offers:offer('99',{shippingDetails:{...shippingDetails,shippingDestination:{addressCountry:'DE',postalCode:'10000'}}})}))[0].shipping,undefined);
});
test('compare only exact valid GTIN, same condition, currency and stock; expired excluded',()=>{
  const rows=parse([product({offers:offer('99',{seller:{name:'A'}})}),product({offers:offer('80',{seller:{name:'B'}})}),
    product({offers:offer('1',{priceCurrency:'USD'})}),product({offers:offer('2',{itemCondition:'UsedCondition'})}),
    product({offers:offer('3',{availability:'OutOfStock'})}),product({offers:offer('4',{priceValidUntil:'2020-01-01'})}),
    product({gtin13:'4006381333932',offers:offer('5')})]);
  const groups=compareExactOffers(rows,new Date('2026-12-24'));
  assert.deepEqual(groups,[{gtin:'04006381333931',currency:'EUR',amount:'80',count:2}]);
});
test('import UI renders only text and combines separate sources locally',()=>{
  class El{constructor(tag,text){this.tag=tag;this.text=text;this.children=[];this.value='';}append(...x){this.children.push(...x)}replaceChildren(...x){this.children=x}setAttribute(){}}
  const node=(tag,text)=>new El(tag,text),button=(text,act)=>Object.assign(node('button',text),{onclick:act});
  const ui=mountOfferImport({node,button,t:(r,e)=>e});
  const find=(e,tag)=>[...(e.tag===tag?[e]:[]),...e.children.flatMap(c=>find(c,tag))];
  const paste=find(ui,'textarea')[0],buttons=find(ui,'button');
  paste.value=JSON.stringify(product({name:'<script>alert(1)</script>',offers:offer('99',{seller:{name:'A'}})}));buttons[0].onclick();
  paste.value=JSON.stringify(product({offers:offer('80',{seller:{name:'B'}})}));buttons[0].onclick();
  assert.match(JSON.stringify(ui),/Lowest listed item price/);assert.match(JSON.stringify(ui),/80 EUR/);assert.equal(find(ui,'script').length,0);
  assert.equal(paste.value,'');
  buttons[1].onclick();assert.doesNotMatch(JSON.stringify(ui),/80 EUR/);
});

test('contradictory variant metadata and invalid expiry cannot determine lowest price',()=>{
 const rows=parse([product({offers:offer('99')}),product({color:'Red',offers:offer('80')})]);
 assert.deepEqual(compareExactOffers(rows,new Date('2026-12-24')),[]);
 const expired=parse([product({offers:offer('99')}),product({offers:offer('80',{priceValidUntil:'2027-02-31'})})]);
 assert.deepEqual(compareExactOffers(expired,new Date('2026-12-24')),[]);
});

/** Local, inert Schema.org Product/Offer reader. No URL fetching, DOM parsing,
 * script execution, model requests, storage or analytics. Deliberately ignores
 * ambiguous aggregate/range prices, remote contexts and unresolved references.
 * Own implementation of structured product extraction (no third-party code). */
export const MAX_OFFER_SOURCE=1024*1024;
const MAX_ROWS=12, MAX_NODES=2000;
const CURRENCIES=new Set('AED AUD BRL CAD CHF CNY CZK DKK EUR GBP HUF INR JPY KRW MXN NOK NZD PLN RON RUB SAR SEK SGD TRY UAH USD ZAR BYN BGN CLP COP HKD IDR ILS ISK MYR PHP THB TWD VND'.split(' '));
const record=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const list=x=>Array.isArray(x)?x:[x];
const clean=(x,max=140)=>typeof x==='string'?x.replace(/[\x00-\x1f\x7f]/g,' ').trim().slice(0,max):'';
const schemaName=x=>typeof x==='string'?x.replace(/^https?:\/\/schema\.org\//,''):'';
const typed=(x,type)=>record(x)&&list(x['@type']).some(v=>schemaName(v)===type);
const code=x=>typeof x==='string'&&CURRENCIES.has(x)?x:null;
export function offerAmount(x,{allowZero=false}={}){
  // JSON-LD price must be a decimal, not a formatted label or range.
  if(typeof x==='number'){if(!Number.isFinite(x))return null;x=String(x);}
  if(typeof x!=='string'||!/^\d{1,9}(?:\.\d{1,3})?$/.test(x))return null;
  const n=Number(x);
  return (n>0||allowZero&&n===0)&&n<=999999999?x:null;
}
function goodGtin(value){
  if(typeof value!=='string'||!/^\d+$/.test(value)||![8,12,13,14].includes(value.length)||/^0+$/.test(value))return '';
  let sum=0;
  for(let i=value.length-2,j=0;i>=0;i--,j++)sum+=Number(value[i])*(j%2===0?3:1);
  return (10-sum%10)%10===Number(value.at(-1))?value.padStart(14,'0'):'';
}
const matchingGtin=p=>{
  const values=['gtin','gtin8','gtin12','gtin13','gtin14'].filter(k=>p[k]!=null).map(k=>goodGtin(p[k]));
  return values.length&&values.every(v=>v&&v===values[0])?values[0]:'';
};
const availability=x=>['InStock','OutOfStock','PreOrder','BackOrder','LimitedAvailability','Discontinued','SoldOut','OnlineOnly','InStoreOnly'].includes(schemaName(x))?schemaName(x):'';
const validDate=x=>typeof x==='string'&&/^\d{4}-\d\d-\d\d$/.test(x)&&Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const condition=x=>['NewCondition','UsedCondition','RefurbishedCondition','DamagedCondition'].includes(schemaName(x))?schemaName(x):'';
function productOffer(p,o){
  if(!typed(o,'Offer'))return null;
  const currency=code(o.priceCurrency),amount=offerAmount(o.price);
  // A conflicting item reference or offer-specific SKU is not the product's price.
  if(record(o.itemOffered)&&((o.itemOffered['@id']&&o.itemOffered['@id']!==p['@id'])||
      (o.itemOffered.sku&&o.itemOffered.sku!==p.sku)||
      (o.itemOffered.name&&o.itemOffered.name!==p.name)))return null;
  if(o.sku&&p.sku&&o.sku!==p.sku)return null;
  const snapshot={name:clean(p.name),brand:clean(record(p.brand)?p.brand.name:p.brand),sku:clean(o.sku||p.sku,80),mpn:clean(p.mpn,80),gtin:matchingGtin(p),
    color:clean(p.color,80),size:clean(p.size,80),seller:clean(record(o.seller)?o.seller.name:o.seller),
    price:currency&&amount?{currency,amount}:null,availability:availability(o.availability),
    condition:condition(o.itemCondition||p.itemCondition),expires:validDate(o.priceValidUntil)?o.priceValidUntil:null,invalid_expiry:o.priceValidUntil!=null&&!validDate(o.priceValidUntil)};
  if(!snapshot.name)return null;
  // Shipping rate is only shown with explicit single currency/rate/region.
  // At no point treat a listed region or shipping amount as a checkout quote.
  const d=list(o.shippingDetails);
  if(d.length===1&&record(d[0])&&record(d[0].shippingRate)&&record(d[0].shippingDestination)){
    const rate=d[0].shippingRate,region=d[0].shippingDestination;
    const v=offerAmount(rate.value,{allowZero:true}),c=code(rate.currency);
    if(v!==null&&c&&c===currency&&typeof region.addressCountry==='string'&&/^[A-Z]{2}$/.test(region.addressCountry)&&!region.addressRegion&&!region.postalCode&&!region.postalCodePrefix&&!region.postalCodeRange&&!d[0].doesNotShip)
      snapshot.shipping={amount:v,currency:c,country:region.addressCountry};
  }
  return snapshot;
}
function jsonBlocks(source){
  const trimmed=source.trim();
  if(trimmed.startsWith('{')||trimmed.startsWith('['))return [trimmed];
  // Text scanner, never DOMParser: even inert DOM documents may load images.
  // Ignore comments and raw-text tags, scan only exact JSON-LD script types.
  const blocks=[];
  const tokens=/<!--[\s\S]*?(?:-->|$)|<(script|style|textarea|title|xmp|iframe|noembed|noframes)\b((?:"[^"]*"|'[^']*'|[^"'<>])*)>([\s\S]*?)(?:<\/\1\s*>|$)/gi;
  let m;
  while((m=tokens.exec(source))&&blocks.length<24){
    if(!m[1]||m[1].toLowerCase()!=='script')continue;
    const attrs=m[2],a=/([^\s=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s]+)))?/g;
    let match,types=[];
    while((match=a.exec(attrs)))if(match[1].toLowerCase()==='type')types.push((match[2]??match[3]??match[4]??'').toLowerCase().trim());
    if(types.length===1&&types[0]==='application/ld+json')blocks.push(m[3]);
  }
  return blocks;
}
export function extractProductOffers(source){
  if(typeof source!=='string'||source.length>MAX_OFFER_SOURCE)throw new Error('offer_source_too_large');
  const blocks=jsonBlocks(source),rows=[],seen=new Set();
  for(const block of blocks){
    let root;try{root=JSON.parse(block);}catch{continue;}
    const stack=[root],products=[],ids=new Map(),ambiguous=new Set();
    let n=0;
    while(stack.length&&n++<MAX_NODES){
      const obj=stack.pop();
      if(!obj||typeof obj!=='object')continue;
      if(Array.isArray(obj)){for(const child of obj.slice(0,MAX_NODES))if(child&&typeof child==='object')stack.push(child);continue;}
      if(!record(obj))continue;
      // A local JSON-LD ID may reference a typed node later in the same block.
      // Never resolve external contexts or make a network lookup.
      const id=obj['@id'];
      if(typeof id==='string'&&obj['@type']){
        if(ids.has(id))ambiguous.add(id);
        else ids.set(id,obj);
      }
      if(typed(obj,'Product'))products.push(obj);
      for(const [key,val] of Object.entries(obj).slice(0,MAX_NODES))if(key!=='@context'&&val&&typeof val==='object')stack.push(val);
    }
    // Don't report partial results from oversized/very complex graphs.
    if(stack.length)continue;
    for(const p of products){
      for(let o of list(p.offers).slice(0,MAX_ROWS)){
        if(record(o)&&Object.keys(o).length===1&&typeof o['@id']==='string'&&!ambiguous.has(o['@id']))o=ids.get(o['@id']);
        const row=productOffer(p,o);
        if(!row)continue;
        const key=JSON.stringify(row);
        if(!seen.has(key)){seen.add(key);rows.push(row);}
        if(rows.length>=MAX_ROWS)return rows;
      }
    }
  }
  return rows;
}
export function compareExactOffers(rows,now=new Date()){
  const groups=new Map(),day=now.toISOString().slice(0,10);
  for(const row of rows){
    if(!row.gtin||!row.price||!row.condition||row.availability!=='InStock'||row.invalid_expiry||(row.expires&&row.expires<day))continue;
    // Even an identical identifier does not prove price availability in a region.
    // Only compare the displayed item prices, never infer a checkout total.
    const key=[row.gtin,row.condition,row.price.currency].join(':');
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(row);
  }
  return [...groups.values()].filter(group=>group.length>1&&['brand','mpn','color','size'].every(key=>new Set(group.map(row=>row[key]?.trim().toLowerCase()).filter(Boolean)).size<=1)).map(group=>{
    const lowest=Math.min(...group.map(r=>Number(r.price.amount)));
    return {gtin:group[0].gtin,currency:group[0].price.currency,amount:group.find(r=>Number(r.price.amount)===lowest).price.amount,count:group.length};
  });
}
export function mountOfferImport({node,button,t}){
  const box=node('details');
  box.append(node('summary',t('Разобрать точные данные товара','Read structured product details')));
  box.append(node('p',t('Можно импортировать сохранённую страницу HTML или вставить JSON-LD разметку Product/Offer. Только на устройстве: ни файл, ни текст не отправляются.','Import a saved HTML product page or paste Product/Offer JSON-LD. On-device only: neither the file nor the text is uploaded.'),'notebook-hint'));
  const form=node('div',undefined,'feature-form'),file=node('input'),paste=node('textarea'),out=node('div');
  file.type='file';file.accept='.html,.htm,.json,.jsonld,application/ld+json,application/json,text/html';
  file.setAttribute('aria-label',t('Локальный файл товара','Local product file'));
  paste.placeholder=t('Вставь JSON-LD или исходный HTML','Paste JSON-LD or source HTML');
  paste.rows=3;paste.maxLength=MAX_OFFER_SOURCE;paste.setAttribute('aria-label',paste.placeholder);
  let generation=0,allRows=[];
  const clear=()=>out.replaceChildren();
  function render(source){
    try{
      const newRows=extractProductOffers(source);
      if(!newRows.length){out.append(node('p',t('Однозначные Product/Offer не найдены. Разметка может отсутствовать или содержать диапазон цен.','No unambiguous Product/Offer found. The page may lack markup or contain a price range.')));return;}
      const union=new Map(allRows.map(r=>[JSON.stringify(r),r]));
      for(const r of newRows)union.set(JSON.stringify(r),r);
      allRows=[...union.values()].slice(0,MAX_ROWS);
      const rows=allRows;
      clear();
      out.append(node('p',t('Данные из твоего файла. Это не проверенная актуальная цена, не подтверждение наличия и не счёт.','Details from your file, not a verified current price, stock confirmation or checkout quote.'),'notebook-hint'));
      const states={InStock:['В наличии','In stock'],OutOfStock:['Нет в наличии','Out of stock'],PreOrder:['Предзаказ','Preorder'],BackOrder:['Под заказ','Backorder'],LimitedAvailability:['Ограничено','Limited availability'],Discontinued:['Снято с продажи','Discontinued'],SoldOut:['Распродано','Sold out'],OnlineOnly:['Только онлайн','Online only'],InStoreOnly:['Только в магазине','In-store only']};
      const conditions={NewCondition:['Новый','New'],UsedCondition:['Б/у','Used'],RefurbishedCondition:['Восстановленный','Refurbished'],DamagedCondition:['Повреждённый','Damaged']};
      for(const g of compareExactOffers(rows))out.append(node('p',t('Минимальная указанная цена товара (одинаковые GTIN, состояние и валюта): ','Lowest listed item price (same GTIN, condition and currency): ')+g.amount+' '+g.currency+' · GTIN '+g.gtin+' · '+t('без доставки','excluding shipping'),'notebook-hint'));
      for(const row of rows){
        const item=node('section',undefined,'feature-card');
        item.append(node('strong',row.name),node('small',[row.brand,row.color,row.size].filter(Boolean).join(' · ')));
        if(row.seller)item.append(node('p',t('Продавец: ','Seller: ')+row.seller));
        for(const [label,value] of [['SKU',row.sku],['MPN',row.mpn],['GTIN',row.gtin]])if(value)item.append(node('small',label+': '+value+' '));
        item.append(node('p',row.price?t('Цена в файле: ','File price: ')+row.price.amount+' '+row.price.currency:t('Точная цена неизвестна','Exact price unknown')));
        item.append(node('p',t('Наличие в разметке: ','Stock in markup: ')+(row.availability?t(...states[row.availability]):t('неизвестно','unknown'))+' · '+(row.condition?t(...conditions[row.condition]):t('Состояние неизвестно','Condition unknown'))));
        if(row.expires)item.append(node('small',t('Цена действовала до: ','Price valid until: ')+row.expires));
        if(row.shipping)item.append(node('p',t('Указана доставка: ','Listed shipping: ')+row.shipping.amount+' '+row.shipping.currency+' ('+row.shipping.country+')'));
        else item.append(node('small',t('Стоимость доставки неизвестна','Shipping cost unknown')));
        item.append(node('small',t('Проверь вариант и итог у продавца.','Confirm variant and total with the seller.'),'notebook-hint'));
        out.append(item);
      }
    }catch{out.append(node('p',t('Файл или текст слишком большой (лимит 1 МБ).','File or text too large (limit 1 MB).'),'feature-notice'));}
  }
  file.onchange=async()=>{
    const f=file.files?.[0],request=++generation;
    if(!f)return;
    if(f.size>MAX_OFFER_SOURCE){out.append(node('p',t('Файл слишком большой (лимит 1 МБ).','File too large (limit 1 MB).'),'feature-notice'));return;}
    try{const source=await f.text();if(request===generation){paste.value='';render(source);}}
    catch{if(request===generation)out.append(node('p',t('Не удалось прочитать файл.','Could not read file.')));}
  };
  form.append(file,paste,button(t('Разобрать текст','Read pasted text'),()=>{++generation;file.value='';render(paste.value);paste.value='';}),button(t('Очистить','Clear'),()=>{++generation;file.value='';paste.value='';allRows=[];clear();}));
  box.append(node('small',t('Добавляй несколько источников подряд (до 12 предложений). Сравнение по точному GTIN и одинаковому состоянию; доставка отдельно.','Add multiple sources in succession (up to 12 offers). Compare exact GTIN and condition; shipping is separate.'),'notebook-hint'),form,out);return box;
}

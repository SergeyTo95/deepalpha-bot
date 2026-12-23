// Browser-only metadata and images. No image bytes, guest data or travel dates
// are sent through VELIA's backend. Exact hotel identity precedes photo lookup.
const WIKI='https://www.wikidata.org/w/api.php',COMMONS='https://commons.wikimedia.org/w/api.php';
const imageHosts=new Set(['upload.wikimedia.org','thumb.wikimedia.org']);
const licenses={
 'CC BY 4.0':'https://creativecommons.org/licenses/by/4.0/',
 'CC BY-SA 4.0':'https://creativecommons.org/licenses/by-sa/4.0/',
 'CC BY 3.0':'https://creativecommons.org/licenses/by/3.0/',
 'CC BY-SA 3.0':'https://creativecommons.org/licenses/by-sa/3.0/',
 'CC0':'https://creativecommons.org/publicdomain/zero/1.0/'
};
const cache=new Map();let tail=Promise.resolve(),blockedUntil=0,pending=0;
const cleanName=s=>typeof s==='string'?s.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim():'';
export function hotelCoordinate(v){return Array.isArray(v)&&v.length===2&&v.every(Number.isFinite)&&Math.abs(v[0])<=90&&Math.abs(v[1])<=180&&!(v[0]===0&&v[1]===0);}
const vals=(entity,key)=>(entity?.claims?.[key]||[]).filter(x=>x.rank!=='deprecated').map(x=>x.mainsnak?.datavalue?.value).filter(Boolean);
function distance(a,b){
  const rad=Math.PI/180,dl=(a[1]-b[1])*rad,dp=(a[0]-b[0])*rad;
  const h=Math.sin(dp/2)**2+Math.cos(a[0]*rad)*Math.cos(b[0]*rad)*Math.sin(dl/2)**2;
  return 6371000*2*Math.asin(Math.sqrt(Math.min(1,h)));
}
export function exactHotelEntity(entities,hotel){
  if(!hotelCoordinate(hotel.coordinates)||!cleanName(hotel.name))return null;
  const name=cleanName(hotel.name),normalName=name.replace(/^the /,'');
  const candidates=Object.values(entities||{}).filter(e=>{
    const labels=[e?.labels?.en?.value,...(e?.aliases?.en||[]).map(a=>a.value)].map(cleanName);
    if(!labels.some(s=>s===name||s.replace(/^the /,'')===normalName))return false;
    if(!vals(e,'P31').some(v=>v.id==='Q27686'))return false; // hotel, not chain or city
    return vals(e,'P625').some(v=>v.globe==='http://www.wikidata.org/entity/Q2'&&hotelCoordinate([v.latitude,v.longitude])&&distance(hotel.coordinates,[v.latitude,v.longitude])<=250);
  });
  return candidates.length===1?candidates[0]:null;
}
function safeImage(value){
  try{const u=new URL(value);if(u.protocol==='https:'&&imageHosts.has(u.hostname)&&!u.port&&!u.username&&!u.password&&!u.hash&&u.pathname.startsWith('/wikipedia/commons/')&&/\.(?:jpe?g|png|webp)$/iu.test(u.pathname))return u.href;}catch{}
  return null;
}
function safeSource(value){
  try{const u=new URL(value);if(u.origin==='https://commons.wikimedia.org'&&u.pathname.startsWith('/wiki/File:')&&!u.username&&!u.password&&!u.hash&&!u.search)return u.href;}catch{}
  return null;
}
// Strip only standard metadata formatting. No HTML is ever mounted.
function creditText(v){
  if(typeof v!=='string'||v.length>3000||/<(?:img|script|iframe|object|style|svg|video|audio)\b/iu.test(v))return '';
  const plain=v.replace(/<[^>]*>/gu,'').replace(/&(?:amp|lt|gt|quot|apos|#39|nbsp);/gu,x=>({'&amp;':'&','&lt;':'<','&gt;':'>','&quot;':'"','&apos;':"'",'&#39;':"'",'&nbsp;':' '})[x]).replace(/\s+/gu,' ').trim();return plain.length<=300?plain:'';
}
export function licensedPhotos(pages,files){
  const wanted=new Set(files.map(s=>'File:'+s.replaceAll('_',' '))),seen=new Set(),out=[];
  for(const p of Object.values(pages||{})){
    if(!wanted.has(p?.title?.replaceAll('_',' ')))continue;
    const i=p.imageinfo?.[0],m=i?.extmetadata;
    if(!m||!['image/jpeg','image/png','image/webp'].includes(i.mime)||!Number.isFinite(i.width)||!Number.isFinite(i.height)||i.width<320||i.height<200||m.Restrictions?.value)continue;
    const license=m.LicenseShortName?.value,licenseUrl=licenses[license];
    if(!licenseUrl)continue;
    // Verify license URL, not merely the human-readable label.
    try{const u=new URL(m.LicenseUrl?.value);if(u.hostname!=='creativecommons.org'||!['http:','https:'].includes(u.protocol)||u.username||u.password||u.port||!(u.pathname.replace(/\/$/u,'')===new URL(licenseUrl).pathname.replace(/\/$/u,'')||u.pathname.startsWith(new URL(licenseUrl).pathname+'deed.')))continue;}catch{continue;}
    const author=creditText(m.Attribution?.value||m.Artist?.value),credit=creditText(m.Credit?.value);
    if((license!=='CC0'&&!author)||(m.Attribution?.value&&!creditText(m.Attribution.value)))continue;
    const src=safeImage(i.thumburl),source=safeSource(i.descriptionurl);
    if(!src||!source||seen.has(src))continue;
    seen.add(src);out.push({src,source,license,licenseUrl,author,credit,title:p.title.slice(5,250)});
    if(out.length>=6)break;
  }
  return out;
}
async function getWiki(endpoint,params){
  if(Date.now()<blockedUntil)throw Error('wiki limited');
  const url=endpoint+'?'+new URLSearchParams({...params,format:'json',origin:'*',maxlag:'5'});
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),5000);
  try{
    const res=await fetch(url,{credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:controller.signal,headers:{'Api-User-Agent':'VELIA/1.0 (https://velyoncore.ai)'}});
    if(res.status===429||res.status===503){blockedUntil=Date.now()+120000;throw Error('wiki limited');}
    if(!res.ok)throw Error('wiki unavailable');
    const raw=await res.text();if(raw.length>1800000)throw Error('large response');
    const value=JSON.parse(raw);if(value.error){if(value.error.code==='maxlag')blockedUntil=Date.now()+120000;throw Error('wiki error');}
    return value;
  }finally{clearTimeout(timeout);}
}
export async function discoverHotelPhotos(hotel,request=getWiki){
  if(!hotelCoordinate(hotel.coordinates)||typeof hotel.name!=='string'||hotel.name.length>180||!cleanName(hotel.name))return [];
  // Public property name only; no booking parameters, account IDs or secrets.
  const found=await request(WIKI,{action:'wbsearchentities',language:'en',search:hotel.name,limit:'6'});
  const ids=(found.search||[]).map(x=>x.id).filter(x=>/^Q[1-9]\d{0,12}$/u.test(x)).slice(0,6);
  if(!ids.length)return [];
  const data=await request(WIKI,{action:'wbgetentities',ids:ids.join('|'),props:'claims|labels|aliases',languages:'en'});
  const entity=exactHotelEntity(data.entities,hotel);
  if(!entity)return [];
  const files=[...new Set(vals(entity,'P18').filter(s=>typeof s==='string'&&s.length<=250&&/\.(?:jpe?g|png|webp)$/iu.test(s)&&!s.includes('|')))].slice(0,6);
  if(!files.length)return [];
  const result=await request(COMMONS,{action:'query',prop:'imageinfo',iiprop:'url|mime|extmetadata|dimensions',iiurlwidth:'640',titles:files.map(s=>'File:'+s).join('|')});
  return licensedPhotos(result.query?.pages,files);
}
// A guide place already has a verified Wikidata entity and coordinates;
// revalidate the entity id and exact coordinates before reading P18.
export async function discoverPlacePhotos(place,request=getWiki){
  let id;try{const u=new URL(place.source_url);if(u.origin!=='https://www.wikidata.org'||u.search||u.hash||!/^\/wiki\/Q[1-9]\d{0,11}$/u.test(u.pathname))return [];id=u.pathname.split('/').at(-1);}catch{return [];}
  const coordinates=[place.lat,place.lon];if(!hotelCoordinate(coordinates))return [];
  const data=await request(WIKI,{action:'wbgetentities',ids:id,props:'claims'});
  const entity=data.entities?.[id];
  if(!entity||!vals(entity,'P625').some(v=>v.globe==='http://www.wikidata.org/entity/Q2'&&hotelCoordinate([v.latitude,v.longitude])&&distance(coordinates,[v.latitude,v.longitude])<=250))return [];
  const files=[...new Set(vals(entity,'P18').filter(s=>typeof s==='string'&&s.length<=250&&/\.(?:jpe?g|png|webp)$/iu.test(s)&&!s.includes('|')))].slice(0,3);
  if(!files.length)return [];
  const result=await request(COMMONS,{action:'query',prop:'imageinfo',iiprop:'url|mime|extmetadata|dimensions',iiurlwidth:'640',titles:files.map(s=>'File:'+s).join('|')});
  return licensedPhotos(result.query?.pages,files);
}
function loadPlacePhotos(place){
  const key=JSON.stringify(['place',place.source_url,place.lat,place.lon]);const old=cache.get(key);
  if(old&&Date.now()-old.at<600000)return old.promise;if(pending>=6)return Promise.resolve([]);
  pending++;const promise=tail.then(()=>discoverPlacePhotos(place)).catch(()=>[]).finally(()=>{pending--;});
  tail=promise.then(()=>undefined);cache.set(key,{at:Date.now(),promise});while(cache.size>64)cache.delete(cache.keys().next().value);return promise;
}
export function loadHotelPhotos(hotel){
  const key=JSON.stringify([cleanName(hotel.name),hotel.coordinates]);
  const old=cache.get(key);
  if(old&&Date.now()-old.at<600000)return old.promise;
  // One metadata lookup at a time. Rerender and repeat requests share it.
  if(pending>=6)return Promise.resolve([]);
  pending++;const promise=tail.then(()=>discoverHotelPhotos(hotel)).catch(()=>[]).finally(()=>{pending--;});
  tail=promise.then(()=>undefined);cache.set(key,{at:Date.now(),promise});
  while(cache.size>64)cache.delete(cache.keys().next().value);
  return promise;
}
function element(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function link(text,url){const a=element('a',text);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;}
export function photoCarousel(items,{name='',language='ru',kind='hotel'}={}){
  const ru=language.startsWith('ru'),t=(r,e)=>ru?r:e;
  const photos=items.filter(x=>safeImage(x.src)&&safeSource(x.source)&&licenses[x.license]===x.licenseUrl).slice(0,6);
  if(!photos.length)return null;
  const gallery=element('figure',undefined,'hotel-gallery');
  gallery.setAttribute('aria-label',kind==='place'?t('Фотографии места','Place photos'):t('Фотографии отеля','Hotel photos'));
  const frame=element('div',undefined,'hotel-gallery-frame'),caption=element('figcaption',undefined,'hotel-gallery-credit');
  const previous=element('button','‹','hotel-gallery-prev'),next=element('button','›','hotel-gallery-next'),counter=element('span',undefined,'hotel-gallery-count');
  previous.type=next.type='button';previous.setAttribute('aria-label',t('Предыдущее фото','Previous photo'));next.setAttribute('aria-label',t('Следующее фото','Next photo'));
  counter.setAttribute('aria-live','polite');let index=0,startX=null;
  function render(){
    if(!photos.length){gallery.remove();return;}
    const p=photos[index],img=element('img');
    img.alt=name+' · '+t('фото здания или территории','property photo');img.loading='lazy';img.decoding='async';img.referrerPolicy='no-referrer';
    img.onerror=()=>{const j=photos.indexOf(p);if(j<0)return;photos.splice(j,1);index=Math.min(index,photos.length-1);render();};
    img.src=p.src;
    previous.hidden=next.hidden=counter.hidden=photos.length<2;
    previous.disabled=index===0;next.disabled=index===photos.length-1;counter.textContent=(index+1)+' / '+photos.length;
    frame.replaceChildren(img,previous,next,counter);
    caption.replaceChildren(element('span',kind==='place'?t('Фото места. ','Place photo. '):t('Фото объекта, не выбранного номера. ','Property photo, not the selected room. ')),link(p.title,p.source),element('span',' · '+(p.author||'Wikimedia Commons')+' · '),link(p.license,p.licenseUrl));
    if(p.credit&&!/^(own work|self-photographed)$/iu.test(p.credit))caption.append(element('span',' · '+p.credit));
  }
  previous.onclick=()=>{if(index>0){index--;render();}};next.onclick=()=>{if(index<photos.length-1){index++;render();}};
  frame.addEventListener('touchstart',e=>{startX=e.changedTouches[0]?.clientX??null;},{passive:true});
  frame.addEventListener('touchend',e=>{if(startX===null)return;const delta=(e.changedTouches[0]?.clientX??startX)-startX;startX=null;if(delta<-45)next.onclick();else if(delta>45)previous.onclick();},{passive:true});
  gallery.append(frame,caption);render();return gallery;
}
export function mountHotelGallery(parent,hotel,language){
  if(!hotelCoordinate(hotel.coordinates)||!globalThis.IntersectionObserver)return null;
  const slot=element('div',undefined,'hotel-gallery-slot');
  const observer=new IntersectionObserver(entries=>{
    if(!entries.some(e=>e.isIntersecting))return;
    observer.disconnect();
    loadHotelPhotos(hotel).then(photos=>{if(!slot.isConnected)return;const gallery=photoCarousel(photos,{name:hotel.name,language});if(gallery)slot.replaceChildren(gallery);else slot.remove();});
  },{rootMargin:'0px'});
  parent.append(slot);observer.observe(slot);return slot;
}

export function mountPlaceGallery(parent,place,language){
  if(!hotelCoordinate([place.lat,place.lon])||!globalThis.IntersectionObserver)return null;
  const slot=element('div',undefined,'hotel-gallery-slot');
  const observer=new IntersectionObserver(entries=>{
    if(!entries.some(e=>e.isIntersecting))return;observer.disconnect();
    loadPlacePhotos(place).then(photos=>{if(!slot.isConnected)return;const gallery=photoCarousel(photos,{name:place.name,language,kind:'place'});if(gallery)slot.replaceChildren(gallery);else slot.remove();});
  },{rootMargin:'0px'});parent.append(slot);observer.observe(slot);return slot;
}

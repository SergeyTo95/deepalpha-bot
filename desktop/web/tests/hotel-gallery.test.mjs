import {test} from 'node:test';
import assert from 'node:assert/strict';
import {exactHotelEntity,licensedPhotos,discoverHotelPhotos,photoCarousel,mountHotelGallery} from '../hotel-gallery.mjs';

const hotel={name:'The Ritz-Carlton, Berlin',coordinates:[52.5103,13.3753]};
const claim=value=>({mainsnak:{datavalue:{value}}});
const entity={labels:{en:{value:'The Ritz-Carlton Berlin'}},aliases:{en:[{value:hotel.name}]},claims:{P31:[claim({id:'Q27686'})],P625:[claim({latitude:52.5103,longitude:13.3753,globe:'http://www.wikidata.org/entity/Q2'})],P18:[claim('A.jpg'),claim('B.jpg')]}};
function page(title='A.jpg',patch={}){
  return {title:'File:'+title,imageinfo:[{mime:'image/jpeg',width:1000,height:650,thumburl:'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/11/'+title+'/640px-'+title,descriptionurl:'https://commons.wikimedia.org/wiki/File:'+title,extmetadata:{LicenseShortName:{value:'CC BY-SA 4.0'},LicenseUrl:{value:'https://creativecommons.org/licenses/by-sa/4.0'},Artist:{value:'<a href="//commons.wikimedia.org/wiki/User:Author">Author</a>'},Credit:{value:'Own work'},Restrictions:{value:''}},...patch}]};
}
test('exact unique hotel entity requires name, hotel type and coordinates',()=>{
  assert.equal(exactHotelEntity({Q1:entity},hotel),entity);
  assert.equal(exactHotelEntity({Q1:entity,Q2:entity},hotel),null);
  assert.equal(exactHotelEntity({Q1:entity},{...hotel,coordinates:[0,0]}),null);
  assert.equal(exactHotelEntity({Q1:entity},{...hotel,coordinates:[52.5,13.4]}),null);
  assert.equal(exactHotelEntity({Q1:entity},{...hotel,name:'Another hotel'}),null);
  assert.equal(exactHotelEntity({Q1:{...entity,claims:{...entity.claims,P31:[claim({id:'Q5'})]}}},hotel),null);
});
test('only exact image files, allowed MIME and hosts, open license and credit',()=>{
  assert.equal(licensedPhotos({a:page()},['A.jpg']).length,1);
  assert.equal(licensedPhotos({a:page()},['Unrelated.jpg']).length,0);
  assert.equal(licensedPhotos({a:page('A.jpg',{thumburl:'https://evil.example/a.jpg'})},['A.jpg']).length,0);
  assert.equal(licensedPhotos({a:page('A.jpg',{mime:'image/svg+xml'})},['A.jpg']).length,0);
  const p=page();p.imageinfo[0].extmetadata.LicenseShortName.value='CC BY-NC 4.0';
  assert.equal(licensedPhotos({a:p},['A.jpg']).length,0);
});
test('photo discovery sends only public name and entity/file IDs',async()=>{
  const seen=[];
  const request=async(url,args)=>{seen.push([url,args]);if(args.action==='wbsearchentities')return {search:[{id:'Q1'}]};if(args.action==='wbgetentities')return {entities:{Q1:entity}};return {query:{pages:{a:page('A.jpg'),b:page('B.jpg')}}};};
  const photos=await discoverHotelPhotos({...hotel,checkin:'PRIVATE',children_ages:[3]},request);
  assert.equal(photos.length,2);assert.equal(photos[0].author,'Author');assert.equal(seen.length,3);assert.doesNotMatch(JSON.stringify(seen),/PRIVATE|children_ages/);
});
class El{
  constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.hidden=false;this.disabled=false;this.isConnected=true;}
  append(...x){this.children.push(...x)} replaceChildren(...x){this.children=x}setAttribute(k,v){this.attrs[k]=v}addEventListener(){}remove(){this.isConnected=false;}
}
test('carousel shows image not URL, controls only on multiples, no referrer',()=>{
  const old=globalThis.document;globalThis.document={createElement:t=>new El(t)};
  try{
    const photos=licensedPhotos({a:page('A.jpg'),b:page('B.jpg')},['A.jpg','B.jpg']);
    const carousel=photoCarousel(photos,{name:hotel.name,language:'en'}),frame=carousel.children[0],caption=carousel.children[1];
    assert.equal(frame.children[0].tag,'img');assert.equal(frame.children[0].src,photos[0].src);assert.equal(frame.children[0].referrerPolicy,'no-referrer');assert.equal(frame.children[3].textContent,'1 / 2');
    assert.equal(caption.children[1].href,photos[0].source);assert.equal(frame.children[1].disabled,true);
    frame.children[2].onclick();assert.equal(frame.children[0].src,photos[1].src);assert.equal(frame.children[3].textContent,'2 / 2');
    const single=photoCarousel(photos.slice(0,1),{name:hotel.name});assert.equal(single.children[0].children[1].hidden,true);
    assert.equal(mountHotelGallery(new El('div'),{name:'No coordinates'},'en'),null);
  }finally{globalThis.document=old;}
});

test('published sightseeing image uses exact existing entity and matching coordinates',async()=>{
  const {discoverPlacePhotos}=await import('../hotel-gallery.mjs');
  const place={source_url:'https://www.wikidata.org/wiki/Q12',name:'Museum',lat:52.5103,lon:13.3753};
  const calls=[];
  async function request(url,args){calls.push([url,args]);if(args.action==='wbgetentities')return {entities:{Q12:entity}};return {query:{pages:{a:page('A.jpg')}}};}
  const pictures=await discoverPlacePhotos(place,request);
  assert.equal(pictures.length,1);assert.equal(calls[0][1].ids,'Q12');
  assert.equal((await discoverPlacePhotos({...place,lat:40},request)).length,0);
  assert.equal((await discoverPlacePhotos({...place,source_url:'https://fake.example/Q12'},request)).length,0);
});

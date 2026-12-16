const locales=new Set('en ru es fr de it pt pl tr ja ko zh uk hi id th vi nl ar'.split(' '));
const slug=/^[a-z0-9]+(?:-[a-z0-9]+)*$/u;
export function marketReference(value){
 if(typeof value!=='string'||value.length>720)return '';
 try{
  const raw=value.trim(),u=new URL(raw);
  if(!/^https:\/\/(?:www\.)?polymarket\.com\//iu.test(raw)||u.protocol!=='https:'||u.username||u.password||/\s|\\/u.test(raw))return '';
  const parts=u.pathname.replace(/^\//u,'').replace(/\/$/u,'').split('/');
  const locale=locales.has(parts[0])?parts.shift():'';
  if(![2,3].includes(parts.length)||!['event','market'].includes(parts[0])||
     (parts[0]==='market'&&parts.length!==2)||parts.slice(1).some(x=>x.length>200||!slug.test(x)))return '';
  const target=u.searchParams.getAll('marketSlug');
  if([...u.searchParams].length>32||(target.length&&(target.length!==1||target[0].length>200||!slug.test(target[0])||
     ((parts[0]==='market'||parts.length===3)&&parts.at(-1)!==target[0]))))return '';
  return 'https://polymarket.com/'+(locale?locale+'/':'')+parts.join('/')+
    (target.length&&parts[0]==='event'&&parts.length===2?'?marketSlug='+target[0]:'');
 }catch{return '';}
}
export function marketReferenceKind(value){
 const ref=marketReference(value);
 if(!ref)return '';
 const url=new URL(ref),parts=url.pathname.split('/').filter(Boolean);
 if(locales.has(parts[0]))parts.shift();
 return parts[0]==='market'||parts.length===3||url.searchParams.has('marketSlug')?'market':'event';
}

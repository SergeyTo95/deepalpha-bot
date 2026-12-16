/** Verifies literal references against the prepared page excerpts, not that prose follows from them. */
export const FILE_COMPARE_LIMITS=Object.freeze({
 rawChars:28000,claims:8,claimChars:600,refsPerClaim:6,quoteChars:360,
 caveats:6,caveatChars:400,pagesPerDoc:300,pageChars:30000,catalogChars:450000,
});
const L=FILE_COMPARE_LIMITS;
const exact=(o,keys)=>o!==null&&typeof o==='object'&&!Array.isArray(o)&&
 Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
const value=(s,max)=>typeof s==='string'&&s.length>0&&s.length<=max&&s.trim()===s&&
 !/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u.test(s);
const quoteValue=s=>typeof s==='string'&&s.length>0&&s.length<=L.quoteChars&&s.trim()===s&&
 !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u.test(s);
const pageNumber=n=>Number.isSafeInteger(n)&&n>=1&&n<=10000;

function catalogOf(docs){
 if(!Array.isArray(docs)||docs.length<2||docs.length>3)return null;
 const catalog=new Map();let chars=0;
 for(const doc of docs){
  if(typeof doc?.id!=='string'||!/^d[1-3]$/u.test(doc.id)||catalog.has(doc.id)||
    !Array.isArray(doc.pages)||!doc.pages.length||doc.pages.length>L.pagesPerDoc)return null;
  const pages=new Map();
  for(const p of doc.pages){
   if(!pageNumber(p?.page)||pages.has(p.page)||typeof p.text!=='string'||p.text.length>L.pageChars)return null;
   chars+=p.text.length;if(chars>L.catalogChars)return null;
   pages.set(p.page,p.text);
  }
  catalog.set(doc.id,pages);
 }
 return catalog;
}

/** Returns checked plain-text display data, or null. No caller-defined markup or attachment IDs are accepted. */
export function parseFileCompare(raw,docs){
 if(typeof raw!=='string'||raw.length>L.rawChars)return null;
 const catalog=catalogOf(docs);if(!catalog)return null;
 let parsed;try{parsed=JSON.parse(raw);}catch{return null;}
 if(!exact(parsed,['claims','caveats'])||!Array.isArray(parsed.claims)||parsed.claims.length>L.claims||
  !Array.isArray(parsed.caveats)||parsed.caveats.length>L.caveats||
  (!parsed.claims.length&&!parsed.caveats.length))return null;
 const claims=[],allCited=new Set(),seenClaims=new Set();
 for(const claim of parsed.claims){
  if(!exact(claim,['text','refs'])||!value(claim.text,L.claimChars)||seenClaims.has(claim.text)||
   !Array.isArray(claim.refs)||claim.refs.length<2||claim.refs.length>L.refsPerClaim)return null;
  seenClaims.add(claim.text);
  const distinctDocs=new Set(),seenRefs=new Set(),refs=[];
  for(const ref of claim.refs){
   if(!exact(ref,['docId','page','quote'])||!pageNumber(ref.page)||!quoteValue(ref.quote))return null;
   const fragment=catalog.get(ref.docId)?.get(ref.page);
   if(typeof fragment!=='string'||!fragment.includes(ref.quote))return null;
   const key=JSON.stringify([ref.docId,ref.page,ref.quote]);
   if(seenRefs.has(key))continue;
   seenRefs.add(key);distinctDocs.add(ref.docId);allCited.add(ref.docId);
   refs.push({docId:ref.docId,page:ref.page,quote:ref.quote});
  }
  if(distinctDocs.size<2)return null;
  claims.push({text:claim.text,refs});
 }
 if(parsed.caveats.some(note=>!value(note,L.caveatChars)))return null;
 return {claims,caveats:[...new Set(parsed.caveats)],uncoveredDocIds:[...catalog.keys()].filter(id=>!allCited.has(id))};
}

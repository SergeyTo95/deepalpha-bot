import {Readability} from './research-readability-vendor.mjs';

export const ARTICLE_MAX_BYTES = 512 * 1024;
const MAX_ELEMENTS = 8000;
const TEXT_LIMIT = 16000;
const REMOVE = 'script,style,link,meta,base,iframe,object,embed,img,picture,video,audio,source,svg,math,template,noscript,form,nav,footer,aside,button,input,select,textarea,[hidden],[aria-hidden="true"]';
const KEPT = new Set(['id','class','role']);
const normalize = value=>String(value||'').split('\n').map(line=>line.replace(/[^\S\r\n]+/gu,' ').trim()).filter(Boolean).join('\n');

export function extractResearchArticle(html, ownerDocument = document){
  if(typeof html!=='string'||!html.trim()||html.length>ARTICLE_MAX_BYTES||
    new TextEncoder().encode(html).length>ARTICLE_MAX_BYTES)throw new Error('invalid-file');
  // Template contents are inert. Never attach the parsed DOM to the real page.
  const doc=ownerDocument.implementation.createHTMLDocument('');
  const template=doc.createElement('template');
  template.innerHTML=html;
  if(template.content.querySelectorAll('*').length>MAX_ELEMENTS)throw new Error('too-complex');
  for(const element of template.content.querySelectorAll(REMOVE))element.remove();
  for(const element of template.content.querySelectorAll('*')){
    for(const name of element.getAttributeNames())if(!KEPT.has(name))element.removeAttribute(name);
  }
  const fallbackNode=template.content.querySelector('article,main,[role="main"]');
  const fallback=fallbackNode?normalize(fallbackNode.textContent):'';
  doc.body.append(template.content);
  let parsed=null;
  try{parsed=new Readability(doc,{maxElemsToParse:MAX_ELEMENTS,charThreshold:140}).parse();}catch{}
  const text=normalize(parsed?.textContent)||fallback;
  if(text.length<40)return null;
  return {text:text.slice(0,TEXT_LIMIT),truncated:text.length>TEXT_LIMIT};
}

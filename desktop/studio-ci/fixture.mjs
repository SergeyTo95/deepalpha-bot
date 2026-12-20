import {mountItStudio,mountScreenshotTaskDraft} from './it-studio.mjs';
const element=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
const button=(text,click)=>{const b=element('button',text);b.type='button';b.onclick=click;return b;};
const head='1'.repeat(40),base='2'.repeat(40),calls=[];
window.fixtureRequests=calls;
await mountItStudio(document.querySelector('main'),{
 element,button,locale:'en',signal:new AbortController().signal,mountGithub:()=>{},
 request:async(path,options)=>{
  calls.push([path,options?.method??'GET']);
  if(path==='developer/projects')return {pr_review_enabled:true,projects:[{id:'p',repository_full_name:'fixture/owned-repo',private:true}]};
  if(path.endsWith('/pull-requests'))return {pulls:[{number:13,title:'Documentation',head_sha:head,base_sha:base}]};
  if(path.endsWith('/test-runs'))return {run:{status:'completed',conclusion:'success',head_sha:'3'.repeat(40)}};
  if(path.endsWith('/pr-reviews'))return {reviews:[{pull_number:13,head_sha:head,base_sha:base,status:'completed',report:{findings:[{}],skipped:[],reviewed_files:2}}]};
  throw Error('Unexpected route: '+path);
 },
 handlers:{work:(card,_project,signal)=>{
  const form=element('form'),input=element('textarea');
  input.name='instruction';input.maxLength=6000;form.append(input);card.append(form);
  mountScreenshotTaskDraft(card,form,{element,button,locale:'en',signal});
 }},
});

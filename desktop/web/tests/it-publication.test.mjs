import test from 'node:test';
import assert from 'node:assert/strict';
import {PUBLICATION_PROVIDERS,createPublicationPlan,publicationBrief,mountPublication} from '../it-publication.mjs';

const base={name:'Portfolio',goal:'Build a responsive portfolio with contacts',kind:'website',provider:'google-ai-studio'};
test('Provider registry is fixed and no direct deployment is enabled',()=>{
 assert.ok(Object.isFrozen(PUBLICATION_PROVIDERS));
 for(const p of PUBLICATION_PROVIDERS){assert.ok(Object.isFrozen(p));assert.equal(p.directPublish,false);assert.equal(p.mode,'manual-handoff');}
 assert.equal(PUBLICATION_PROVIDERS[0].freeEligibility,'provider-determined');
});
test('Drafts make no unverified commitment about release or account',()=>{
 const plan=createPublicationPlan({...base,status:'published',token:'secret',revision:'x',database:true,authentication:true}, {repository_full_name:'user/private',selected_branch:'main',head_sha:'a'.repeat(40),secret:'secret'});
 assert.equal(plan.status,'draft');assert.equal(plan.source.revision,null);
 assert.deepEqual(plan.requirements,{database:false,authentication:false});
 assert.equal(plan.policy.publication,'explicit-approval-required');
 assert.equal(plan.policy.billing,'no-paid-upgrade-without-approval');
 assert.ok(!JSON.stringify(plan).includes('secret'));
 assert.equal(createPublicationPlan({...base,provider:'https://evil.example'}),null);
 assert.equal(createPublicationPlan({...base,goal:'short'}),null);
 assert.equal(createPublicationPlan({...base,kind:'__proto__'}),null);
 assert.equal(createPublicationPlan(base,{repository_full_name:'../repo'}).source,null);
});
test('Plans work without a repository, full stack is optional, no Google guarantee',()=>{
 const plan=createPublicationPlan({...base,kind:'webapp',database:true,authentication:true});
 assert.equal(plan.source,null);assert.deepEqual(plan.requirements,{database:true,authentication:true});
 const en=publicationBrief(plan,'en'),ru=publicationBrief(plan,'ru');
 assert.match(en,/Do not promise free access/);assert.match(ru,/Не обещай бесплатный доступ/);
 assert.match(en,/exact SHA/);assert.match(en,/Never automatically enable paid billing/);
 assert.match(ru,/Не передавай исходники/);
 assert.equal(publicationBrief({...plan,status:'published'},'ru'),'');
 assert.doesNotMatch(publicationBrief(createPublicationPlan({...base,provider:'manual'}),'en'),/Google: before/);
});
function fixture(project){
 function make(tag,text=''){return {tag,textContent:text,children:[],value:'',hidden:false,handlers:{},
  append(...c){this.children.push(...c);},replaceChildren(...c){this.children=c;},
  setAttribute(){},addEventListener(type,fn){this.handlers[type]=fn;}};}
 const root=make('main'),ctl=new AbortController();
 mountPublication(root,{element:make,button:(text,click)=>({...make('button',text),click}),locale:'ru',signal:ctl.signal,project});
 const nodes=(n=root)=>[n,...n.children.flatMap(nodes)];
 return {nodes,find:text=>nodes().find(n=>n.textContent===text),ctl};
}
test('Local UI generates draft only, clears on edit and on account/section abort',()=>{
 const f=fixture({repository_full_name:'owner/project',selected_branch:'test'});
 const [name]=f.nodes().filter(n=>n.tag==='input'&&n.type==='text');
 const [goal,output]=f.nodes().filter(n=>n.tag==='textarea');
 assert.equal(name.value,'project');assert.equal(output.value,'');
 goal.value='Create a working responsive site';
 f.find('Подготовить задачу').click();
 assert.match(output.value,/owner\/project/);
 assert.ok(f.find('Черновик готов. Код, тесты и публикация ещё не выполнены.'));
 const links=f.nodes().filter(n=>n.tag==='a');
 assert.equal(links.length,2);assert.equal(links[0].href,'https://aistudio.google.com/');
 goal.value='Changed requirements';goal.handlers.input();assert.equal(output.value,'');
 f.find('Подготовить задачу').click();assert.ok(output.value);
 f.ctl.abort();assert.equal(goal.value,'');assert.equal(output.value,'');
});

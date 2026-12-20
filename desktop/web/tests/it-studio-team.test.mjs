import {test} from 'node:test';
import assert from 'node:assert/strict';
import {studioWorkspaces,studioExecutions,mountStudioTeam} from '../it-studio-team.mjs';

const ws=(id,project_id)=>({workspace_id:id,title:id,repositories:[{project_id}]});
const run=(id,workspace_id,project_id)=>({execution_id:id,workspace_id,status:'review_ready',plan:{tasks:[{project_id}]}});
test('Factory history is scoped to selected repo and workspace',()=>{
 assert.deepEqual(studioWorkspaces([ws('ok','A'),ws('ok','A'),ws('../bad','A'),ws('other','B')],'A').map(row=>row.workspace_id),['ok']);
 assert.deepEqual(studioExecutions([run('a','ok','A'),run('b','ok','B'),run('c','wrong','A')],'ok','A').map(row=>row.execution_id),['a']);
});

function fixture(enabled=true, overrides={}) {
 const make=(tag,text='')=>({tag,textContent:text,children:[],value:'',hidden:false,append(...c){
   this.children.push(...c);if(this.tag==='select'&&!this.value)this.value=this.children[0].value;
  },replaceChildren(...c){this.children=c;if(this.tag==='select')this.value=c[0]?.value||'';},
  setAttribute(){},addEventListener(type,callback){this[type]=callback;}});
 const root=make('main'),ctl=new AbortController(),calls=[];
 const workspaces=[ws('primary','A'),ws('other','A'),ws('wrong','B')];
 const reply={
  'developer/factory/team':{enabled,roles:[{id:'planner',writes_code:false},{id:'backend',writes_code:true},{id:'__proto__'}]},
  'developer/factory/status':{enabled,developer_enabled:true,autopilot_enabled:true,rollout:{live_execution:true},workspace_capabilities:{multi_repo_execution_enabled:true}},
  'developer/factory/workspaces?limit=15':{workspaces},
  'developer/factory/workspaces/primary/executions?limit=5':{executions:[run('a','primary','A'),run('b','primary','B')]},...overrides};
 const request=async(path,opts)=>{
  assert.deepEqual(Object.keys(opts),['signal']);assert.equal(opts.signal,ctl.signal);calls.push(path);
  assert.ok(Object.hasOwn(reply,path));return await reply[path];
 };
 mountStudioTeam(root,{element:make,button:(text,click)=>({...make('button',text),click}),request,signal:ctl.signal,locale:'ru',projectId:'A'});
 const nodes=(node=root)=>[node,...node.children.flatMap(child=>nodes(child))];
 const find=text=>nodes().find(n=>n.textContent===text);
 return {nodes,find,calls,ctl};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('Team view never starts a task and loads runs only after click', async()=>{
 const f=fixture();await tick();
 assert.ok(f.find('Роли команды'));assert.ok(f.find('Планировщик · Роль без изменения кода'));
 assert.equal(f.find('wrong'),undefined);
 assert.equal(f.calls.length,3);
 await f.find('Показать недавние запуски').click();
 assert.equal(f.calls.length,4);
 assert.equal(f.nodes().filter(n=>n.textContent==='Готов к ревью').length,1);
});
test('Disabled Factory displays roles but does not read workspace history', async()=>{
 const f=fixture(false);await tick();
 assert.ok(f.find('Запуск командных задач для аккаунта недоступен. Роли можно посмотреть.'));
 assert.equal(f.calls.length,2);
});
test('Switching workspaces discards stale results', async()=>{
 let done;
 const pending=new Promise(resolve=>{done=resolve;});
 const f=fixture(true,{'developer/factory/workspaces/primary/executions?limit=5':pending});await tick();
 const old=f.find('Показать недавние запуски').click();
 const select=f.nodes().find(n=>n.tag==='select');select.value='other';select.change();
 done({executions:[run('a','primary','A')]});await old;
 assert.equal(f.find('Готов к ревью'),undefined);
});

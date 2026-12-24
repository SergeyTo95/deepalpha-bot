import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const app=fs.readFileSync(new URL('../app.mjs',import.meta.url),'utf8');
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
function fixture(){
 const nodes=new Map(),el=id=>{if(!nodes.has(id))nodes.set(id,{hidden:false,attrs:{},classList:{toggle(){ }},setAttribute(k,v){this.attrs[k]=v},focus(){}});return nodes.get(id)};
 const state={profile:{browser_agent:true},current:()=>state.chat,chat:null,legacyTopic:null,companyChatLink:null,siteChatLink:null,currentId:null,uiLocale:()=> 'ru',busy:false,model:'velia-flash',EXTERNAL_MODEL:'external',agentMode:false,$:el,selectedFiles:[],render:()=>{},toast:()=>{},openAuth:()=>{},setAgentMode(v){state.agentMode=v;}};
 vm.createContext(state);
 const sync=app.slice(app.indexOf('function syncAgentModeControls(){'),app.indexOf('function updateExternalModel'));
 const choose=app.slice(app.indexOf('function chooseChatMode(enabled){'),app.indexOf('$("agent-toggle").onclick = () => chooseChatMode'));
 vm.runInContext(sync+choose,state);
 return {state,el};
}
test('new chat has two header choices; ongoing chat has one accessible switch',()=>{
 const {state,el}=fixture();state.syncAgentModeControls();
 assert.equal(el('agent-mode-controls').hidden,false);assert.equal(el('agent-mode-choices').hidden,false);assert.equal(el('agent-toggle').hidden,true);
 state.agentMode=true;state.chat={messages:[{role:'user',content:'Test'}]};state.syncAgentModeControls();
 assert.equal(el('agent-mode-choices').hidden,true);assert.equal(el('agent-toggle').hidden,false);assert.equal(el('agent-toggle').attrs['aria-checked'],'true');assert.equal(el('agent-mode-label').textContent,'Agent');
 state.agentMode=false;state.syncAgentModeControls();assert.equal(el('agent-mode-label').textContent,'Чат');
 const end=html.indexOf('</header>',html.indexOf('class="topbar"'));assert.ok(html.indexOf('id="agent-toggle"')<end);assert.equal(html.match(/id="agent-toggle"/g).length,1);
});
test('specialty, unauthorized and busy modes remain guarded; files cannot be routed to Agent',()=>{
 const {state,el}=fixture();state.chat={nutritionCenter:true,messages:[{}]};state.syncAgentModeControls();assert.equal(el('agent-mode-controls').hidden,true);
 state.chat=null;state.profile=null;state.syncAgentModeControls();assert.equal(el('agent-mode-controls').hidden,true);
 state.profile={browser_agent:true};state.busy=true;state.syncAgentModeControls();assert.equal(el('mode-agent').disabled,true);state.chooseChatMode(true);assert.equal(state.agentMode,false);
 state.busy=false;state.selectedFiles=[{}];state.chooseChatMode(true);assert.equal(state.agentMode,false);
 state.selectedFiles=[];state.chooseChatMode(true);assert.equal(state.agentMode,true);
});

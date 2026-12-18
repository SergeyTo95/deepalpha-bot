import React, {useState, useEffect} from 'react';
import {createRoot} from 'react-dom/client';
import {ReactFlow, Background, Controls, addEdge, useNodesState, useEdgesState, MarkerType} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import './editor.css';
import {bare,button,download,loadStyles,prepare,safeDraft,safeText,MAX_NODES,MAX_EDGES} from './shared.mjs';
const h=React.createElement;
const node=(n)=>({id:n.id,data:{label:n.label},position:{x:n.x,y:n.y}});
const edge=(e)=>({...e,markerEnd:{type:MarkerType.ArrowClosed}});
function Canvas({bridge,draft}) {
  const [nodes,setNodes,onNodesChange]=useNodesState(draft.nodes.map(node));
  const [edges,setEdges,onEdgesChange]=useEdgesState(draft.edges.map(edge));
  const [selected,setSelected]=useState('');
  useEffect(()=>{
    bridge.take=()=>safeDraft({title:draft.title,nodes:nodes.map(n=>({id:n.id,label:n.data.label,x:n.position.x,y:n.position.y})),edges});
    bridge.add=(label)=>{if(nodes.length>=MAX_NODES)return false;const id='step-'+crypto.randomUUID(); const i=nodes.length;setNodes([...nodes,node({id,label,x:260*(i%3),y:130*Math.floor(i/3)})]);setSelected(id);return true;};
    bridge.rename=(label)=>{if(!nodes.some(n=>n.id===selected))return false;setNodes(nodes.map(n=>n.id===selected?{...n,data:{label}}:n));return true;};
    bridge.del=()=>{if(!nodes.some(n=>n.id===selected))return false;setNodes(nodes.filter(n=>n.id!==selected));setEdges(edges.filter(e=>e.source!==selected&&e.target!==selected));setSelected('');return true;};
    bridge.isReady?.();
  },[bridge,draft,nodes,edges,selected,setNodes,setEdges]);
  return h(ReactFlow,{
    nodes,edges,onNodesChange,onEdgesChange,
    onNodeClick:(_event,n)=>{setSelected(n.id);bridge.showLabel(n.data.label);},
    onPaneClick:()=>setSelected(''),
    onConnect:(connection)=>setEdges(prev=>prev.length<MAX_EDGES?addEdge(edge(connection),prev):prev),
    proOptions:{hideAttribution:true},fitView:true,deleteKeyCode:['Backspace','Delete'],minZoom:0.15,
    attributionPosition:'bottom-right',ariaLabelConfig:{'node.a11yDescription.default':'Перетаскивайте выбранный шаг; стрелки перемещают его с клавиатуры.'},
  },h(Background),h(Controls,{showInteractive:false}));
}
export async function mount(container,dto) {
  await loadStyles(container.ownerDocument,new URL('./viz-flow.css',import.meta.url));
  const {host,controls,body,status}=prepare(container);
  let draft=safeDraft(dto), dead=false, revision=0;
  const input=bare(container,'input');
  input.type='text';input.maxLength=96;input.placeholder='Название шага';input.setAttribute('aria-label','Название шага');
  controls.append(input);
  const bridge={take:()=>draft,showLabel:value=>{input.value=value??'';}};
  const root=createRoot(body);
  const draw=()=>root.render(h(Canvas,{key:revision,bridge,draft}));
  const write=()=>JSON.stringify({schema:'velia-flow-draft-v1',...bridge.take()},null,2);
  const label=()=>safeText(input.value);
  button(controls,'Добавить шаг',()=>{if(!label()){status.textContent='Введите название шага.';input.focus();return;} const ok=bridge.add?.(label());status.textContent=ok?'Шаг добавлен.':'Достигнут предел черновика или редактор ещё загружается.';});
  button(controls,'Переименовать',()=>{status.textContent=label()&&bridge.rename?.(label())?'Название обновлено.':'Выберите шаг и введите новое название.';});
  button(controls,'Удалить шаг',()=>{status.textContent=bridge.del?.()?'Шаг удалён из черновика.':'Сначала выберите шаг на схеме.';});
  button(controls,'Скачать JSON',()=>{download(host,write(),'velia-process.json','application/json');status.textContent='Файл черновика подготовлен.';});
  const picker=bare(container,'input');picker.type='file';picker.accept='application/json,.json';picker.hidden=true;controls.append(picker);
  button(controls,'Открыть черновик',()=>picker.click());
  picker.addEventListener('change',async()=>{
    try {
      const file=picker.files[0];if(!file)return;
      if(file.size>128000)throw Error();
      const parsed=JSON.parse(await file.text());if(dead)return;
      if(parsed?.schema!=='velia-flow-draft-v1'||!Array.isArray(parsed.nodes)||!Array.isArray(parsed.edges))throw Error();
      draft=safeDraft(parsed);revision++;draw();status.textContent='Черновик открыт.';
    } catch {if(!dead)status.textContent='Этот файл не похож на черновик процесса Велии.';}
    finally {picker.value='';}
  });
  draw();
  return {
    destroy:()=>{if(dead)return;dead=true;root.unmount();host.remove();},
    export:()=>new Blob([write()],{type:'application/json'}),
  };
}

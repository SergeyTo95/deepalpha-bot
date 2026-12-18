import React from 'react';
import {createRoot} from 'react-dom/client';
import '@excalidraw/excalidraw/index.css';
import './editor.css';
import './board.css';
import {button,download,loadStyles,prepare,safeDraft} from './shared.mjs';
const h=React.createElement;

function skeleton(draft) {
  const byId=new Map(draft.nodes.map((n,i)=>[n.id,{...n,shape:'shape-'+(i+1)}]));
  const boxes=[...byId.values()].map(n=>({
    id:n.shape,type:'rectangle',x:n.x,y:n.y,width:200,height:82,strokeColor:'#345acc',
    backgroundColor:'#dce7ff',fillStyle:'solid',label:{text:n.label,fontSize:15},
  }));
  const wires=draft.edges.map((e,i)=>{
    const start=byId.get(e.source),end=byId.get(e.target);
    const x=start.x+100,y=start.y+41;
    return {id:'link-'+(i+1),type:'arrow',x,y,
      points:[[0,0],[end.x+100-x,end.y+41-y]],start:{id:start.shape},end:{id:end.shape},
      endArrowhead:'arrow',strokeColor:'#3b5183'};
  });
  return [...boxes,...wires];
}
const allowed=new Set(['rectangle','diamond','ellipse','arrow','line','freedraw','text','frame']);
function safeScene(elements) {
  if(elements.length>1200)throw Error('Доска слишком большая для экспорта.');
  return elements.filter(e=>!e.isDeleted&&allowed.has(e.type)).map(({link,customData,...e})=>({...e,link:null}));
}
export async function mount(container,dto,options={}) {
  const doc=container.ownerDocument,win=doc.defaultView;
  const assetUrl=new URL('./',import.meta.url);
  if(assetUrl.origin!==doc.location.origin)throw Error('Недопустимый адрес файлов доски');
  win.EXCALIDRAW_ASSET_PATH=assetUrl.href;
  const [lib]=await Promise.all([import('@excalidraw/excalidraw'),loadStyles(doc,new URL('./viz-board.css',import.meta.url))]);
  const {host,controls,body,status}=prepare(container);
  host.classList.add('velia-viz-board');
  const draft=safeDraft(dto),root=createRoot(body);
  let api=null, dead=false, revision=0, busy=false;
  // Never navigate or embed an external address from board content.
  const stopLinks=e=>{if(e.target.closest?.('a[href]')){e.preventDefault();e.stopPropagation();}};
  host.addEventListener('click',stopLinks,true);
  host.addEventListener('auxclick',stopLinks,true);
  host.addEventListener('drop',e=>{e.preventDefault();e.stopPropagation();},true);
  const capable=[];
  const draw=(blank)=>{
    api=null;capable.forEach(b=>b.disabled=true);
    const data=blank?[]:lib.convertToExcalidrawElements(skeleton(draft),{regenerateIds:false});
    root.render(h(lib.Excalidraw,{
      key:revision,
      excalidrawAPI:value=>{if(dead)return;api=value;capable.forEach(b=>b.disabled=false);},
      initialData:{elements:data,scrollToContent:true},
      isCollaborating:false,handleKeyboardGlobally:false,autoFocus:false,
      langCode:'ru-RU',theme:options.theme==='dark'?'dark':'light',aiEnabled:false,
      validateEmbeddable:false,renderEmbeddable:()=>null,onLinkOpen:(_,e)=>e.preventDefault(),
      onPaste:data=>!(data?.files?.length||data?.elements||data?.text?.length>15000),
      UIOptions:{canvasActions:{loadScene:false,saveToActiveFile:false,saveAsImage:false,export:false},tools:{image:false}},
    },h(lib.MainMenu,null,h(lib.MainMenu.DefaultItems.ClearCanvas))));
  };
  async function exportBoard(kind) {
    if(!api||dead)throw Error('Доска ещё загружается.');
    const elements=safeScene(api.getSceneElements());
    if(!elements.length)throw Error('Доска пуста.');
    const {viewBackgroundColor,theme}=api.getAppState();
    const appState={viewBackgroundColor,theme,exportBackground:true,exportEmbedScene:false,exportWithDarkMode:theme==='dark',exportScale:1};
    if(kind==='json')return new Blob([lib.serializeAsJSON(elements,appState,{},'local')],{type:'application/json'});
    if(kind==='svg'){
      const svg=await lib.exportToSvg({elements,appState,files:{},exportPadding:20,renderEmbeddables:false});
      return new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml'});
    }
    if(kind==='png'){
      return lib.exportToBlob({elements,appState,files:{},mimeType:'image/png',exportPadding:20,getDimensions:(width,height)=>{
        const scale=Math.min(1,4096/Math.max(width,height));
        return {width:Math.max(1,Math.ceil(width*scale)),height:Math.max(1,Math.ceil(height*scale)),scale};
      }});
    }
    throw Error('Неизвестный формат.');
  }
  for(const [kind,extension] of [['svg','svg'],['png','png'],['json','excalidraw']]){
    capable.push(button(controls,kind==='json'?'Скачать .excalidraw':'Скачать '+kind.toUpperCase(),async()=>{
      if(busy||dead)return;
      busy=true;status.textContent='Готовлю файл…';capable.forEach(b=>b.disabled=true);
      try{const blob=await exportBoard(kind);if(!dead){download(doc.body,blob,'velia-board.'+extension,blob.type);status.textContent='Файл подготовлен.';}}
      catch(e){if(!dead)status.textContent=e instanceof Error&&['Доска ещё загружается.','Доска пуста.','Доска слишком большая для экспорта.'].includes(e.message)?e.message:'Не удалось подготовить файл.';}
      finally{busy=false;if(!dead&&api)capable.forEach(b=>b.disabled=false);}
    }));
  }
  const reset=button(controls,'Пустая доска',()=>{
    if(reset.dataset.confirm!=='true'&&api?.getSceneElements().length){
      reset.dataset.confirm='true';reset.textContent='Очистить черновик';status.textContent='Нажмите ещё раз, чтобы очистить черновик.';return;
    }
    reset.dataset.confirm='false';reset.textContent='Пустая доска';revision++;draw(true);status.textContent='Пустая доска открыта.';
  });
  draw(!draft.nodes.length);
  return {destroy:()=>{if(!dead){dead=true;root.unmount();host.remove();}},export:exportBoard};
}

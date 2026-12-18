import {Graph,NodeEvent} from '@antv/g6';

const fill={todo:'#eaf0ff',in_progress:'#fff4d9',done:'#dcf5e8',blocked:'#fee3e3'};
export async function mount(container, dto, options={}) {
  const data={nodes:[],edges:[]}, ids=new Map();
  for(const node of (Array.isArray(dto?.nodes)?dto.nodes:[]).slice(0,48)){
    if(typeof node?.id!=='string'||!node.id||ids.has(node.id))continue;
    const id='task-'+ids.size;ids.set(node.id,id);
    data.nodes.push({id,data:{taskId:node.id,label:String(node.label||'Задача').slice(0,60),status:node.status}});
  }
  if(!ids.size)throw new Error('no_graph_data');
  const seen=new Set();
  for(const edge of (Array.isArray(dto?.edges)?dto.edges:[]).slice(0,160)){
    const source=ids.get(edge?.source),target=ids.get(edge?.target);
    if(!source||!target||source===target||seen.has(source+':'+target))continue;
    seen.add(source+':'+target);data.edges.push({id:'edge-'+data.edges.length,source,target});
  }
  const host=document.createElement('div'); host.style.height='min(54vh, 440px)';
  host.style.minHeight='260px'; container.append(host);
  const graph=new Graph({
    container:host,data, width:host.clientWidth || 320,height:host.clientHeight || 300,
    autoResize:true,autoFit:'view',padding:22,animation:false,
    layout:{type:'dagre',enableWorker:false,rankdir:host.clientWidth<600?'TB':'LR',nodesep:22,ranksep:54},
    behaviors:['drag-canvas','zoom-canvas'],
    node:{type:'rect',style:{size:[148,52],radius:9,stroke:'#7990dc',fill:d=>Object.hasOwn(fill,d.data.status)?fill[d.data.status]:fill.todo,
      labelText:d=>d.data.label.length>21?d.data.label.slice(0,20)+'…':d.data.label,
      labelPlacement:'center',labelFill:'#182248',labelFontSize:12,cursor:'pointer'}},
    edge:{type:'line',style:{stroke:'#8395c6',lineWidth:2,endArrow:true}},
  });
  const lookup=new Map(data.nodes.map(n=>[n.id,n.data.taskId]));
  graph.on(NodeEvent.CLICK,event=>{const id=lookup.get(event.target?.id);if(id)options.onOpen?.(id);});
  const destroy=()=>{graph.destroy();host.remove();};
  try{await graph.render();}catch(error){destroy();throw error;}
  return {destroy, resize(){
    if(host.clientWidth>0&&host.clientHeight>0){
      graph.resize(host.clientWidth,host.clientHeight);
      return graph.fitView();
    }
  }};
}

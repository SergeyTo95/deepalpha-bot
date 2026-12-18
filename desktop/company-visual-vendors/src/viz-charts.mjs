export async function mount(container,dto) {
  const x=Array.isArray(dto?.x)?dto.x.slice(0,40).map(v=>String(v).slice(0,36)):[];
  const series=Array.isArray(dto?.series)?dto.series.slice(0,6).map(v=>({
    name:String(v?.name||'').slice(0,60),type:v?.type==='line'?'line':'bar',
    data:x.map((_,i)=>typeof v?.data?.[i]==='number'&&Number.isFinite(v.data[i])?v.data[i]:null),
  })):[];
  if(!x.length||!series.some(v=>v.data.some(n=>n!==null)))throw new Error('no_chart_data');
  const {init}=await import('/web/genui-echarts.mjs');
  const host=document.createElement('div');host.style.height='320px';host.style.width='100%';
  container.append(host);
  const chart=init(host,null,{renderer:'svg'});
  let clock=0;
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>{
    cancelAnimationFrame(clock);clock=requestAnimationFrame(()=>{chart.resize();});
  }):null;
  const destroy=()=>{observer?.disconnect();cancelAnimationFrame(clock);chart.dispose();host.remove();};
  try{
    chart.setOption({animation:false,color:['#5f79e7','#60af92','#ebaf56','#e87786','#8a78d5','#419cba'],
      tooltip:{trigger:'axis',renderMode:'richText'},
      legend:{type:'scroll',textStyle:{color:'#6d7994'}},
      aria:{enabled:true},
      grid:{left:58,right:20,top:50,bottom:64,containLabel:true},
      xAxis:{type:'category',data:x,axisLabel:{hideOverlap:true,color:'#6d7994'}},
      yAxis:{type:'value',axisLabel:{color:'#6d7994'},splitLine:{lineStyle:{color:'#8896bb33'}}},
      series});
    observer?.observe(host);
  }catch(error){destroy();throw error;}
  return {destroy, export(format='svg'){
    if(format!=='svg')throw new Error('invalid_export');
    return chart.getDataURL({type:'svg',pixelRatio:1});
  }};
}

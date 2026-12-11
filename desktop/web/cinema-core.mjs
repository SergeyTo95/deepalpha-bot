// Pure Cinema presentation helpers. Server remains authoritative.
const ID=/^[A-Za-z0-9_-]{1,128}$/;
export const cinemaEnabled=status=>status?.cinema?.enabled===true;
export function cinemaPath(id, suffix=''){
  if(typeof id!=='string'||!ID.test(id))throw Error('Некорректный идентификатор проекта.');
  return 'studio/cinema/projects/'+encodeURIComponent(id)+suffix;
}
export function timecode(seconds){
  const n=Math.max(0,Math.floor(Number(seconds)||0));
  return String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
}
export function timeline(project){
  let elapsed=0;
  return (Array.isArray(project?.plan?.shots)?project.plan.shots:[]).map((shot,index)=>{
    const duration=shot.render_duration_seconds===5?5:0;
    const result={...shot,index:index+1,start:elapsed,end:elapsed+duration,duration,
      status:project.renders?.[shot.id]?.status||'planned'};
    elapsed+=duration;return result;
  });
}
export function canRender({project,shot,session,reference,studioReady,dirty}){
  return !!(studioReady&&!dirty&&project&&shot&&shot.duration===5&&ID.test(session||'')&&
    (!reference||ID.test(reference))&&(!shot.first_frame_asset_id||reference)&&
    !['completed','pending','error'].includes(shot.status));
}
export function referenceKey(project,session,shot){
  return JSON.stringify([project.id,project.revision,session,shot.first_frame_asset_id||shot.id]);
}
export function videoPreviewPath(value,map){
  if(typeof value!=='string'||typeof map!=='function')return null;
  const path=map(value);
  return typeof path==='string'&&/^\/web-api\/v1\/features\/media\/videos\/[A-Za-z0-9_-]{1,128}\/content\?/.test(path)?path:null;
}

const ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/;
export const MAX_NODES = 60, MAX_EDGES = 120;
const bounded = v => (typeof v === 'number' && Number.isFinite(v) && Math.abs(v) <= 40000) ? v : null;
const records = (v, max) => Array.isArray(v) ? v.slice(0, max) : [];
export function safeText(value, limit = 96) {
  return typeof value === 'string' ? value.trim().replace(/[\x00-\x1f\x7f]/g, ' ').slice(0, limit) : '';
}
export function safeDraft(dto) {
  const ids = new Set(), edgesSeen = new Set(), edgeIds = new Set(), nodes = [], edges = [];
  for (const node of records(dto?.nodes, MAX_NODES)) {
    if (!node || typeof node.id !== 'string' || !ID.test(node.id) || ids.has(node.id)) continue;
    const label = safeText(node.label) || 'Шаг '+(nodes.length+1);
    const i = nodes.length, x = bounded(node.x), y = bounded(node.y);
    nodes.push({id:node.id, label, x:x??(i%3)*260, y:y??Math.floor(i/3)*130});
    ids.add(node.id);
  }
  for (const edge of records(dto?.edges, MAX_EDGES)) {
    if (!edge || !ids.has(edge.source) || !ids.has(edge.target) || edge.source === edge.target) continue;
    const key = edge.source+'>'+edge.target;
    if (edgesSeen.has(key)) continue;
    let id = typeof edge.id==='string' && ID.test(edge.id) ? edge.id : '';
    if (!id || edgeIds.has(id)) {
      let i=edges.length;
      do { id='edge-'+(++i); } while(edgeIds.has(id));
    }
    edgesSeen.add(key);edgeIds.add(id);
    edges.push({id,source:edge.source,target:edge.target});
  }
  return {title:safeText(dto?.title,160),nodes,edges};
}
export function bare(el, tag, label, cls) {
  const node=el.ownerDocument.createElement(tag);
  if (label) node.textContent=label;
  if (cls) node.className=cls;
  return node;
}
export function prepare(container) {
  const host=bare(container,'section',null,'velia-viz-editor');
  const controls=bare(container,'div',null,'velia-viz-controls');
  const note=bare(container,'p','Изменения здесь не меняют задачи и данные проекта. Скачайте черновик, чтобы сохранить его.','velia-viz-note');
  const status=bare(container,'p',null,'velia-viz-note');
  status.setAttribute('role','status');
  const body=bare(container,'div',null,'velia-viz-editor-body');
  host.append(note,controls,body,status);
  container.append(host);
  return {host,controls,body,status};
}
export function button(host,label,action) {
  const el=bare(host,'button',label);
  el.type='button';
  el.addEventListener('click',action);
  host.append(el);
  return el;
}
export function download(container, data, filename, type) {
  const blob=data instanceof Blob ? data : new Blob([data],{type});
  const url=URL.createObjectURL(blob);
  const a=bare(container,'a');
  a.href=url;
  a.download=filename;
  a.rel='noopener';
  container.append(a);try {a.click();} finally {a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
}
const sheetRequests=new WeakMap();
export function loadStyles(doc,url) {
  if (url.origin !== doc.location.origin) return Promise.reject(Error('Недопустимый адрес стилей'));
  let running=sheetRequests.get(doc);
  if (!running) {running=new Map();sheetRequests.set(doc,running);}
  const href = url.href;
  if (running.has(href)) return running.get(href);
  const link=doc.createElement('link');
  link.rel='stylesheet';link.href=href;
  const promise=new Promise((resolve,reject)=>{
    link.onload=resolve;
    link.onerror=()=>{running.delete(href);link.remove();reject(Error('Не загрузились стили редактора'));};
  });
  running.set(href,promise);doc.head.append(link);
  return promise;
}

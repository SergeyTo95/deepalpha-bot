/** Local audit of patch footprints: no write, transport, execution or persistence. */
const MAX_PATCH=256*1024, MAX_FILES=260;
const gitHeader=/^diff --git (?:"([^"\\]+)"|([^\s"]+)) (?:"([^"\\]+)"|([^\s"]+))$/u;
function safePath(value,side){
 if(side&&value.startsWith(side+'/'))value=value.slice(2);
 if(!value||value.length>500||/[\p{Cc}\p{Cf}\\]/u.test(value)||value.startsWith('/')||
    value.split('/').some(p=>!p||p==='.'||p==='..'))throw new Error('path');
 return value;
}
export function readGitDiff(input){
 if(typeof input!=='string'||!input.trim()||input.length>MAX_PATCH||new TextEncoder().encode(input).length>MAX_PATCH)throw new Error('size');
 let file=null,observed=false,added=0,removed=0,oldRemaining=0,newRemaining=0,binary=0,count=0;
 const paths=new Set(),list=[];
 const inHunk=()=>oldRemaining>0||newRemaining>0;
 for(const raw of input.split('\n')){
  const line=raw.endsWith('\r')?raw.slice(0,-1):raw;
  if(line.startsWith('diff --git ')){
   if(inHunk()||(file&&!observed))throw new Error('incomplete');
   observed=false;
   const m=gitHeader.exec(line);
   if(!m||++count>MAX_FILES)throw new Error('header');
   const from=m[1]||m[2],to=m[3]||m[4],prefixed=from.startsWith('a/')&&to.startsWith('b/');
   const old=safePath(from,prefixed?'a':null),next=safePath(to,prefixed?'b':null);
   if(list.some(x=>x.old===old&&x.next===next))throw new Error('duplicate');
   file={old,next,added:0,removed:0,binary:false};list.push(file);paths.add(old);paths.add(next);continue;
  }
  if(!file){if(line.trim())throw new Error('header');continue;}
  if(inHunk()){
   if(line==='\\ No newline at end of file')continue;
   if(line.startsWith('+')&&newRemaining>0){newRemaining--;added++;file.added++;continue;}
   if(line.startsWith('-')&&oldRemaining>0){oldRemaining--;removed++;file.removed++;continue;}
   if(line.startsWith(' ')&&oldRemaining>0&&newRemaining>0){oldRemaining--;newRemaining--;continue;}
   throw new Error('incomplete');
  }
  if(line.startsWith('@@')){
   const h=/^@@ -\d{1,10}(?:,(\d{1,10}))? \+\d{1,10}(?:,(\d{1,10}))? @@(?:.*)?$/u.exec(line);
   if(!h||file.binary)throw new Error('hunk');
   observed=true;oldRemaining=Number(h[1]??1);newRemaining=Number(h[2]??1);
  }else if((/^Binary files .+ differ$/u.test(line)||line==='GIT binary patch')&&!file.binary){binary++;file.binary=true;observed=true;}
  else if(/^(?:rename to |copy to |new mode [0-7]{6}$|(?:new|deleted) file mode [0-7]{6}$)/u.test(line))observed=true;
  else if(!file.binary&&line.startsWith('+')&&!line.startsWith('+++ '))throw new Error('hunk');
  else if(!file.binary&&line.startsWith('-')&&!line.startsWith('--- '))throw new Error('hunk');
 }
 if(!list.length||!observed||inHunk())throw new Error('incomplete');
 return {paths:[...paths],files:list,added,removed,binary};
}
export function compareGitDiffs(inputs){
 if(!Array.isArray(inputs)||inputs.length<2||inputs.length>5)throw new Error('variants');
 const variants=inputs.map(readGitDiff),byPath=new Map();
 variants.forEach((v,i)=>v.paths.forEach(path=>{
  const matches=byPath.get(path)??[];matches.push(i+1);byPath.set(path,matches);
 }));
 return {variants,overlaps:[...byPath].filter(([,ids])=>ids.length>1).map(([path,variants])=>({path,variants})).sort((a,b)=>a.path.localeCompare(b.path))};
}
export function mountDiffCompare(root,{element,button,locale}){
 const ru=locale==='ru',t=(a,b)=>ru?a:b;
 const el=(tag,value,cls)=>element(tag,value,cls),form=el('form',undefined,'feature-form');
 const fields=el('div'),result=el('section'),status=el('p',undefined,'feature-notice');status.setAttribute('role','status');
 const areas=[];
 function add(){
  if(areas.length===5)return;
  const n=areas.length+1,label=el('label',undefined,'feature-input'),area=el('textarea');
  label.append(el('span',t('Вариант ','Variant ')+n),area);
  area.required=true;area.maxLength=MAX_PATCH;area.rows=4;area.placeholder='diff --git a/src/file b/src/file';
  area.oninput=()=>{result.replaceChildren();status.textContent='';};
  const file=el('input'),fileLabel=el('label',undefined,'feature-input');
  file.type='file';file.accept='.diff,.patch,text/plain';
  fileLabel.append(el('small',t('Или открой .diff / .patch','Or open a .diff / .patch file')),file);
  file.onchange=async()=>{
   const chosen=file.files?.[0];file.value='';
   if(!chosen)return;
   if(chosen.size>MAX_PATCH){status.textContent=t('Файл больше 256 КБ.','The file exceeds 256 KB.');return;}
   const previous=area.value;
   try{
    const content=await chosen.text();
    if(!area.isConnected||area.value!==previous)return;
    area.value=content;area.oninput();
   }catch{if(area.isConnected)status.textContent=t('Не удалось открыть файл.','Could not open the file.');}
  };
  areas.push(area);fields.append(label,fileLabel);more.disabled=areas.length===5;
 }
 const more=button(t('Добавить вариант','Add variant'),add);
 const compare=el('button',t('Сравнить изменения','Compare changes'),'feature-primary');compare.type='submit';
 const clear=button(t('Очистить сравнение','Clear comparison'),()=>{
  fields.replaceChildren();areas.length=0;add();add();result.replaceChildren();status.textContent='';
 });
 add();add();form.append(fields,more,compare,clear);
 root.replaceChildren(el('p',t('Вставь 2–5 Git diff от одной базовой версии. Черновики остаются в этой вкладке: ничего не отправляется в GitHub, на сервер или ИИ.',
 'Paste 2–5 Git diffs against the same base revision. Drafts stay in this tab and are never sent to GitHub, a server, or a model.'),'feature-help'),form,status,result);
 form.onsubmit=event=>{
  event.preventDefault();status.textContent='';result.replaceChildren();
  try{
   const {variants,overlaps}=compareGitDiffs(areas.map(x=>x.value));
   for(const [i,v] of variants.entries()){
    const block=el('details',undefined,'feature-advanced'),files=el('ul');
    block.append(el('summary',t('Вариант ','Variant ')+(i+1)+' · '+v.files.length+' '+t('файл(ов)','file(s)')+' · +'+v.added+' / −'+v.removed));
    for(const f of v.files)files.append(el('li',(f.old===f.next?f.next:f.old+' → '+f.next)+' · '+(f.binary?t('двоичный файл','binary file'):'+'+f.added+' / −'+f.removed)));
    block.append(files);result.append(block);
   }
   result.append(el('h4',t('Общие изменённые файлы','Overlapping files')));
   if(!overlaps.length){result.append(el('p',t('Общих путей в этих патчах нет. Это не гарантия совместимости.',
    'These patches have no common paths. This does not guarantee compatibility.')));return;}
   const hits=el('ul');for(const f of overlaps)hits.append(el('li',f.path+' · '+t('варианты ','variants ')+f.variants.join(', ')));
   result.append(hits,el('p',t('Совпадение пути не означает конфликт. Проверь изменения перед слиянием.',
    'An overlapping path is not a merge conflict. Review the changes before merging.'),'feature-help'));
  }catch{
   status.textContent=t('Не удалось прочитать патч. Нужен полный Git diff с заголовками diff --git, до 256 КБ на вариант.',
    'Could not read the patch. Use a complete Git diff with diff --git headers, up to 256 KB per variant.');
  }
 };
}

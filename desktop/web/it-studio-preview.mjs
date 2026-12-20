const LIMIT=256*1024;
export const PREVIEW_WIDTHS={phone:390,tablet:768,desktop:1280};
export const validMarkup = value=>typeof value==='string'&&value.trim().length>0
 &&value.length<=LIMIT&&new TextEncoder().encode(value).length<=LIMIT;

export function mountStudioPreview(root,{element,button,locale,signal}){
 const t=(ru,en)=>locale==='ru'?ru:en;
 const input=element('textarea'),file=element('input'),mode=element('select');
 const status=element('p',undefined,'field-hint'), viewport=element('div');
 const field=(name,control)=>{
  const label=element('label',undefined,'feature-input');label.append(element('span',name),control);return label;
 };
 const title=t('Предпросмотр HTML','HTML preview');
 status.setAttribute('role','status');
 input.rows=6;input.maxLength=LIMIT;input.spellcheck=false;input.placeholder='<h1>…</h1>';
 file.type='file';file.accept='.html,.htm,text/html';
 mode.setAttribute('aria-label',t('Ширина экрана','Viewport width'));
 for(const [key,label] of Object.entries({phone:t('Телефон','Phone'),tablet:t('Планшет','Tablet'),desktop:t('Компьютер','Desktop')})){
  const option=element('option',label+' · '+PREVIEW_WIDTHS[key]+' px');option.value=key;mode.append(option);
 }
 mode.value='phone';
 viewport.style.overflow='auto';viewport.style.maxWidth='100%';
 let generation=0, reading=0, dispose=()=>{}, iframe=null;
 const updateWidth=()=>{if(iframe)iframe.width=String(PREVIEW_WIDTHS[mode.value]??390);};
 mode.addEventListener('change',updateWidth);
 const reset=()=>{generation++;dispose();dispose=()=>{};iframe=null;viewport.replaceChildren();};
 const invalid=t('Нужен HTML размером до 256 КБ.','Enter HTML up to 256 KB.');
 input.addEventListener('input',()=>{reading++;});
 file.addEventListener('change',async()=>{
  const selected=file.files?.[0], stamp=++reading;file.value='';
  if(!selected)return;
  if(selected.size>LIMIT){status.textContent=invalid;return;}
  try{
   const markup=await selected.text();
   if(signal.aborted||stamp!==reading)return;
   if(!validMarkup(markup)){status.textContent=invalid;return;}
   input.value=markup;render();
  }catch{
   if(!signal.aborted&&stamp===reading)status.textContent=t('Не удалось открыть файл.','Could not open the file.');
  }
 });
 function render(){
  if(signal.aborted)return;
  const markup=input.value;
  if(!validMarkup(markup)){status.textContent=invalid;return;}
  reset();
  const stamp=generation;
  iframe=element('iframe');const frame=iframe;
  frame.setAttribute('sandbox','allow-scripts');
  frame.referrerPolicy='no-referrer';frame.title=title;frame.height='540';updateWidth();
  let channel;
  const stop=()=>{
   window.removeEventListener('message',ready);
   clearTimeout(timer);
   channel?.port1.close();
  };
  const finish=ok=>{
   stop();
   if(signal.aborted||stamp!==generation)return;
   status.textContent=ok?t('Макет открыт.','Preview ready.'):t('Не удалось открыть макет. Попробуй более простой HTML.','Could not open the preview. Try simpler HTML.');
   if(!ok)reset();
  };
  function ready(event){
   if(event.source!==frame.contentWindow||event.origin!=='null'||event.data?.type!=='velia-preview-ready')return;
   window.removeEventListener('message',ready);
   channel=new MessageChannel();
   channel.port1.onmessage=message=>finish(message.data?.ok===true);
   frame.contentWindow.postMessage({type:'velia-preview-content',markup},'*',[channel.port2]);
  }
  const timer=setTimeout(()=>finish(false),8000);
  dispose=stop;window.addEventListener('message',ready);
  status.textContent=t('Открываю макет…','Opening preview…');
  frame.src='/web/it-preview-frame.html';viewport.append(frame);
 }
 signal.addEventListener('abort',()=>{reading++;reset();input.value='';},{once:true});
 root.replaceChildren(element('p',t('Открой HTML-файл или вставь код. Работают вёрстка и встроенный CSS. Скрипты, формы и внешние ресурсы отключены. Файл остаётся в браузере.',
  'Open an HTML file or paste its source. Layout and inline CSS work; scripts, forms and external resources are disabled. Your file stays in the browser.'),'feature-help'),
  field(title,input),field(t('Открыть HTML-файл','Open an HTML file'),file),field(t('Ширина экрана','Viewport width'),mode),
  button(t('Показать макет','Show preview'),render),status,viewport);
}

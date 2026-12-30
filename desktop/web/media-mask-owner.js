/* Private VELIA Studio: exact-resolution brush mask, one explicitly paid request. */
(() => {
  'use strict';
  const MAX_PIXELS=1200000, MAX_BYTES=20*1024*1024, MAX_ENCODED=4*1024*1024;
  const TYPES=new Set(['image/png','image/jpeg','image/webp']);
  const dimensionsOK=(w,h)=>Number.isInteger(w)&&Number.isInteger(h)&&Math.min(w,h)>=256&&Math.max(w,h)<=3584&&w*h<=MAX_PIXELS;
  function point(x,y,rect,w,h){
    return [Math.max(0,Math.min(w,(x-rect.left)*w/Math.max(1,rect.width))),Math.max(0,Math.min(h,(y-rect.top)*h/Math.max(1,rect.height)))];
  }
  function binaryMask(data){
    let white=0;
    for(let i=0;i<data.length;i+=4){const v=data[i]>=128?255:0;data[i]=data[i+1]=data[i+2]=v;data[i+3]=255;if(v)white++;}
    return {white,pixels:data.length/4};
  }
  function budgetOK(b){
    const o=b?.imageMaskOption;
    return b?.available===true&&!b.closed&&!b.running&&!b.busy&&o?.max_pixels===MAX_PIXELS&&o.estimate===8000&&o.reserve===30000&&Number.isInteger(b.reserved)&&(b.limit===null||(Number.isInteger(b.limit)&&b.reserved+o.reserve<=b.limit));
  }
  const usd=n=>'$'+(n/1e6).toFixed(3);
  function readBlob(blob){
    return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Не удалось прочитать файл.'));r.readAsDataURL(blob);});
  }
  const blobOf=canvas=>new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Не удалось подготовить PNG.')),'image/png'));
  function mount(container,{getAssets,saveResult,getBudget,onRefresh,runEdit}={}){
    const mk=(tag,t)=>{const el=document.createElement(tag);if(t)el.textContent=t;return el;};
    const btn=(t,action)=>{const b=mk('button',t);b.className='download';b.type='button';b.onclick=action;return b;};
    const label=(t,el)=>{const l=mk('label',t);l.append(el);return l;};
    const h=mk('h2','Ретушь по маске'),intro=mk('p','Закрась только область, которую хочешь изменить, и опиши результат. Остальные пиксели исходного изображения сохраняются.');
    const picker=mk('select'),upload=mk('input');upload.type='file';upload.accept='image/png,image/jpeg,image/webp';picker.setAttribute('aria-label','Выбрать исходник');
    const canvas=mk('canvas'),rawCanvas=mk('canvas'),maskCanvas=mk('canvas');
    canvas.style.cssText='touch-action:none;display:block;width:100%;height:auto;max-height:72vh;object-fit:contain;background:#171b27;border-radius:12px;cursor:crosshair;';
    // Width/height are kept at real source resolution; constrain display width only.
    canvas.style.maxHeight='none';
    canvas.setAttribute('aria-label','Кисть по области изменения');canvas.hidden=true;
    const brush=mk('input');brush.type='range';brush.min='8';brush.max='120';brush.value='36';
    const prompt=mk('textarea');prompt.maxLength=800;prompt.placeholder='Например: замени фон внутри выделенной области на тёплый вечерний свет';prompt.rows=3;
    const quote=mk('p'),status=mk('p');quote.className='notice';status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const preview=mk('img');preview.alt='Новый вариант изображения';preview.hidden=true;
    const dl=mk('a','Скачать вариант');dl.className='download';dl.hidden=true;
    let source=null,sourcePNG=null,assets=[],strokes=[],drawing=null,drawingId=null,busy=false,result=null,resultUrl=null,assetVersion=0;
    const ctx=canvas.getContext('2d'),rawCtx=rawCanvas.getContext('2d'),maskCtx=maskCanvas.getContext('2d',{willReadFrequently:true});
    if(!ctx||!rawCtx||!maskCtx){container.textContent='Редактор по маске недоступен в этом браузере.';return null;}
    const buttonRefresh=btn('Обновить список',()=>refreshAssets()),buttonOpen=btn('Открыть',async()=>{const a=assets.find(x=>x.id===picker.value);if(a)await openAsset(a);});
    const undo=btn('Отменить штрих',()=>{if(busy)return;strokes.pop();redraw();sync();});
    const clear=btn('Очистить маску',()=>{if(busy)return;strokes=[];redraw();sync();});
    const save=btn('Сохранить вариант в проект',async()=>{if(!result||busy||!saveResult)return;try{await saveResult(result);status.textContent='Новый вариант сохранён отдельно. Исходник не изменён.';}catch(e){status.textContent=e.message||'Не удалось сохранить; можно скачать результат.';}});
    function stroke(context,s,color){
      context.strokeStyle=color;context.fillStyle=color;context.lineWidth=s.width;context.lineJoin=context.lineCap='round';
      const [x,y]=s.points[0];context.beginPath();context.arc(x,y,s.width/2,0,Math.PI*2);context.fill();
      if(s.points.length>1){context.beginPath();context.moveTo(x,y);for(const [px,py] of s.points.slice(1))context.lineTo(px,py);context.stroke();}
    }
    function redraw(){
      if(!source)return;
      ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(rawCanvas,0,0);
      maskCtx.fillStyle='#000';maskCtx.fillRect(0,0,canvas.width,canvas.height);
      for(const s of [...strokes,...(drawing?[drawing]:[])]){stroke(ctx,s,'rgba(190,145,255,.54)');stroke(maskCtx,s,'white');}
    }
    function sync(){
      let b=getBudget?.()||{};
      for(const el of [picker,upload,buttonRefresh,buttonOpen,brush,prompt])el.disabled=busy;
      undo.disabled=clear.disabled=busy||!strokes.length;
      submit.disabled=busy||!sourcePNG||!strokes.length||prompt.value.trim().length<5||!budgetOK(b);
      save.hidden=!result||!saveResult;save.disabled=busy;
      quote.textContent=b.imageMaskOption?'Оценка API '+usd(b.imageMaskOption.estimate)+' · резерв '+usd(b.imageMaskOption.reserve)+' · точное качество P-Image 2.': 'Проверяем доступность ретуши…';
    }
    async function refreshAssets(){
      if(busy)return;
      try{
        const got=await getAssets?.();assets=(Array.isArray(got)?got:[]).filter(x=>x?.kind==='image'&&x.blob instanceof Blob&&TYPES.has(x.blob.type));
        const initial=picker.value;picker.replaceChildren(new Option('Выбрать из проекта / текущую картинку',''));
        for(const a of assets)picker.append(new Option(a.name,a.id));if(assets.some(a=>a.id===initial))picker.value=initial;
      }catch(e){status.textContent=e.message||'Не удалось обновить изображения.';}
      sync();
    }
    async function openAsset(a){
      if(busy)return;busy=true;sync();let bitmap;
      const version=++assetVersion;
      try{
        if(!(a?.blob instanceof Blob)||!TYPES.has(a.blob.type)||a.blob.size>MAX_BYTES)throw Error('Выбери PNG, JPG или WebP до 20 МБ.');
        bitmap=await createImageBitmap(a.blob);
        if(!dimensionsOK(bitmap.width,bitmap.height))throw Error('Точная ретушь: исходник от 256 px по каждой стороне и до 1,2 МП. Масштаб не меняем автоматически — выбери меньший файл.');
        rawCanvas.width=bitmap.width;rawCanvas.height=bitmap.height;rawCtx.clearRect(0,0,bitmap.width,bitmap.height);rawCtx.drawImage(bitmap,0,0);
        const png=await blobOf(rawCanvas);if(png.size>MAX_ENCODED-512*1024)throw Error('PNG слишком велик для точного редактирования. Выбери меньший исходник.');
        if(version!==assetVersion)return;
        source=a;sourcePNG=png;canvas.width=maskCanvas.width=bitmap.width;canvas.height=maskCanvas.height=bitmap.height;
        canvas.hidden=false;strokes=[];drawing=null;drawingId=null;redraw();
        status.textContent=bitmap.width+' × '+bitmap.height+' px · исходник сохранён без изменения размера. Закрась нужную область.';
      }catch(e){source=null;sourcePNG=null;canvas.hidden=true;strokes=[];status.textContent=e.message||'Не удалось открыть изображение.';}
      finally{bitmap?.close();busy=false;sync();}
    }
    upload.onchange=async()=>{const f=upload.files?.[0];if(f)await openAsset({kind:'image',name:f.name,blob:f,id:crypto.randomUUID()});upload.value='';};
    canvas.onpointerdown=e=>{
      if(busy||!source||drawing||strokes.length>=100||e.button>0)return;
      e.preventDefault();canvas.setPointerCapture(e.pointerId);
      drawingId=e.pointerId;drawing={width:Number(brush.value)*canvas.width/Math.max(1,canvas.getBoundingClientRect().width),points:[point(e.clientX,e.clientY,canvas.getBoundingClientRect(),canvas.width,canvas.height)]};redraw();
    };
    canvas.onpointermove=e=>{if(!drawing||drawingId!==e.pointerId||busy)return;e.preventDefault();if(drawing.points.length<1000){drawing.points.push(point(e.clientX,e.clientY,canvas.getBoundingClientRect(),canvas.width,canvas.height));redraw();}};
    const finish=e=>{if(!drawing||drawingId!==e.pointerId)return;strokes.push(drawing);drawing=null;drawingId=null;redraw();sync();};
    canvas.onpointerup=finish;canvas.onpointercancel=finish;canvas.onlostpointercapture=finish;
    prompt.oninput=sync;
    const submit=btn('Изменить выделенное',async()=>{
      if(busy||!sourcePNG||!budgetOK(getBudget?.()))return;
      busy=true;sync();
      try{
        const pixels=maskCtx.getImageData(0,0,canvas.width,canvas.height),stats=binaryMask(pixels.data);
        if(!stats.white||stats.white===stats.pixels)throw Error('Выдели часть изображения, оставив часть нетронутой.');
        maskCtx.putImageData(pixels,0,0);const mask=await blobOf(maskCanvas);
        if(mask.size>512*1024||sourcePNG.size+mask.size>MAX_ENCODED)throw Error('Маска слишком велика; сократи число штрихов.');
        const b=getBudget?.();if(!budgetOK(b))throw Error('Лимит или доступность изменились. Обнови список.');
        if(!window.confirm('Запустить один платный запрос ретуши? Оценка '+usd(b.imageMaskOption.estimate)+', резерв '+usd(b.imageMaskOption.reserve)+'. Исходник и маска отправятся в DeepInfra.')){status.textContent='Запрос не отправлен.';return;}
        const id=crypto.randomUUID();
        const data={request_id:id,model:'pimage-mask',prompt:prompt.value.trim(),source_image:await readBlob(sourcePNG),mask_image:await readBlob(mask)};
        status.textContent='Редактируем выделенную область…';
        const blob=await runEdit(data);
        if(!(blob instanceof Blob)||blob.type!=='image/png')throw Error('Получен неожиданный формат результата.');
        if(resultUrl)URL.revokeObjectURL(resultUrl);
        result={id,kind:'image',name:'Вариант · '+source.name,blob,meta:{sourceRequired:true,settings:{model:'pimage-mask',prompt:data.prompt},variantOf:source.id}};
        resultUrl=URL.createObjectURL(blob);preview.src=resultUrl;preview.hidden=false;dl.href=resultUrl;dl.download='velia-variant.png';dl.hidden=false;
        status.textContent='Вариант готов. Исходное изображение не заменено.';
      }catch(e){status.textContent=e.message||'Ретушь не завершилась.';}
      finally{busy=false;redraw();try{await onRefresh?.();}catch{}sync();}
    });
    container.replaceChildren(h,intro,label('Исходник',picker),buttonOpen,buttonRefresh,label('Загрузить свою фотографию',upload),canvas,label('Размер кисти',brush),undo,clear,label('Что изменить?',prompt),quote,submit,status,preview,dl,save);
    window.addEventListener('pagehide',()=>{if(resultUrl)URL.revokeObjectURL(resultUrl);},{once:true});
    sync();refreshAssets();return {refreshAssets,openAsset};
  }
  globalThis.VeliaMediaMask={mount,dimensionsOK,point,binaryMask,budgetOK};
})();

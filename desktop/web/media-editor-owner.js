(function (global) {
  'use strict';
  // This editor never makes network requests. It renders only user-supplied or
  // already-generated local media blobs through standard browser APIs.
  const MAX_BYTES=160*1024*1024, MAX_OUTPUT=100*1024*1024, MAX_DURATION=120, MAX_CLIPS=8;
  const INPUT_TYPES={image:new Set(['image/jpeg','image/png','image/webp']),video:new Set(['video/mp4','video/webm']),music:new Set(['audio/mpeg','audio/wav','audio/x-wav','audio/mp4','audio/ogg','audio/webm'])};
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  function number(v,fallback){const n=Number(v);return Number.isFinite(n)?n:fallback;}
  function normalizeClip(c){
    const duration=number(c.duration,0);
    if(!(duration>=.25)) throw new Error('Длительность файла недоступна.');
    const start=clamp(number(c.start,0),0,Math.max(0,duration-.25));
    const end=clamp(number(c.end,duration),start+.25,duration);
    return {start,end,length:end-start,caption:String(c.caption||'').trim().slice(0,160)};
  }
  function plan(clips,opts={}){
    if(!clips.length||clips.length>MAX_CLIPS)throw new Error('Добавь от 1 до 8 сцен.');
    let total=0;
    const timeline=clips.map(c=>{
      const span=normalizeClip(c);
      const item={...span,offset:total,fade:0};
      total+=span.length;
      return item;
    });
    if(total>MAX_DURATION+.0001)throw new Error('Монтаж ограничен двумя минутами. Обрежь сцены.');
    const transition=opts.transition==='fade';
    timeline.forEach((item,i)=>{item.fade=transition&&timeline.length>1?Math.min(.35,item.length/3):0;item.fadeIn=i>0;item.fadeOut=i<timeline.length-1;});
    return {timeline,total,videoVolume:clamp(number(opts.videoVolume,1),0,1),musicVolume:clamp(number(opts.musicVolume,.3),0,1),fade:clamp(number(opts.fade,0),0,total/2)};
  }
  function alphaAt(item,t){
    if(!item.fade)return 1;
    return Math.min(item.fadeIn?clamp(t/item.fade,0,1):1,item.fadeOut?clamp((item.length-t)/item.fade,0,1):1);
  }
  function fit(w,h,cw,ch){
    if(!(w>0&&h>0))return {x:0,y:0,w:cw,h:ch};
    const scale=Math.min(cw/w,ch/h);
    return {x:(cw-w*scale)/2,y:(ch-h*scale)/2,w:w*scale,h:h*scale};
  }
  function mimeChoice(M){
    if(!M||typeof M.isTypeSupported!=='function')return '';
    return ['video/webm;codecs=vp8,opus','video/webm','video/mp4'].find(x=>M.isTypeSupported(x))||'';
  }
  function outputName(mime){return 'velia-montage.'+(String(mime).includes('mp4')?'mp4':'webm');}
  function stopTracks(stream){if(stream)for(const track of stream.getTracks())track.stop();}
  function abortError(){return new DOMException('Монтаж отменён.','AbortError');}
  function waitEvent(el,ok,signal,timeout=15000){
    return new Promise((resolve,reject)=>{
      let timer;
      const clear=()=>{clearTimeout(timer);el.removeEventListener(ok,done);el.removeEventListener('error',bad);signal?.removeEventListener('abort',aborted);};
      const done=()=>{clear();resolve();}, bad=()=>{clear();reject(new Error('Не удалось открыть медиафайл.'));}, aborted=()=>{clear();reject(abortError());};
      if(signal?.aborted){aborted();return;}
      el.addEventListener(ok,done,{once:true});el.addEventListener('error',bad,{once:true});signal?.addEventListener('abort',aborted,{once:true});
      timer=setTimeout(()=>{clear();reject(new Error('Не удалось загрузить медиафайл вовремя.'));},timeout);
    });
  }
  async function playMedia(node,signal){
    let timer;
    try{await Promise.race([node.play(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('Браузер не запустил воспроизведение.')),10000);})]);if(signal?.aborted)throw abortError();}
    finally{clearTimeout(timer);}
  }
  async function openAsset(asset,signal){
    if(!(asset.blob instanceof Blob)||asset.blob.size>MAX_BYTES)throw new Error('Файл слишком большой или недоступен.');
    if(asset.blob.type&&!INPUT_TYPES[asset.kind]?.has(asset.blob.type.split(';')[0]))throw new Error('Формат этого медиа не поддерживается.');
    const url=URL.createObjectURL(asset.blob);
    const node=document.createElement(asset.kind==='image'?'img':asset.kind==='music'?'audio':'video');
    if(asset.kind!=='image'){node.preload='auto';node.playsInline=true;node.loop=false;}
    const cleanup=()=>{if(typeof node.pause==='function')node.pause();node.removeAttribute('src');if(typeof node.load==='function')node.load();URL.revokeObjectURL(url);};
    try{
      const loaded=waitEvent(node,asset.kind==='image'?'load':'loadedmetadata',signal);
      node.src=url;await loaded;
      const duration=asset.kind==='image'?5:node.duration;
      if(!Number.isFinite(duration)||duration<=0)throw new Error('Формат или длительность файла не поддерживаются.');
      return {node,duration,cleanup};
    }catch(err){cleanup();throw err;}
  }
  function drawFrame(ctx,canvas,record,item,t){
    const node=record.node,sz=fit(node.videoWidth||node.naturalWidth,node.videoHeight||node.naturalHeight,canvas.width,canvas.height);
    ctx.fillStyle='#05070e';ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.globalAlpha=alphaAt(item,t);ctx.drawImage(node,sz.x,sz.y,sz.w,sz.h);ctx.globalAlpha=1;
    if(item.caption){
      ctx.font='600 28px system-ui, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
      const words=item.caption.split(/\s+/), lines=[];let line='';
      for(const word of words){const next=(line+' '+word).trim();if(line&&ctx.measureText(next).width>canvas.width*.84){lines.push(line);line=word;}else line=next;}
      if(line)lines.push(line);
      const h=36*Math.min(4,lines.length)+20,y=canvas.height-38-h;
      ctx.fillStyle='rgba(0,0,0,.72)';ctx.fillRect(canvas.width*.06,y,canvas.width*.88,h);
      ctx.fillStyle='#fff';lines.slice(0,4).forEach((s,i)=>ctx.fillText(s,canvas.width/2,y+26+i*36,canvas.width*.84));
    }
  }
  async function exportMontage(clips,music,opts,{signal,progress,audioContext}={}){
    const timeline=plan(clips,opts),type=mimeChoice(global.MediaRecorder);
    if(!type||!global.HTMLCanvasElement?.prototype.captureStream)throw new Error('Этот браузер не поддерживает экспорт видео. Попробуй Chrome на компьютере.');
    if(document.hidden)throw new Error('Открой вкладку монтажа.');
    const sum=clips.reduce((s,c)=>s+c.blob.size,0)+(music?.blob.size||0);
    if(sum>MAX_BYTES)throw new Error('Сумма файлов превышает 160 МБ.');
    const records=[];let audio,stream,videoStream,dest,recorder,frameId,buffers=[],size=0,recordingResult,master;
    const cancellation=new AbortController();
    function abort(){cancellation.abort();}signal?.addEventListener('abort',abort,{once:true});
    if(signal?.aborted)abort();
    const onVis=()=>{if(document.hidden)abort();};document.addEventListener('visibilitychange',onVis);
    const active=cancellation.signal;
    try{
      if(active.aborted)throw abortError();
      if(audioContext){let timer;try{await Promise.race([audioContext.resume(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('Браузер не разрешил обработку звука.')),5000);})]);}finally{clearTimeout(timer);}}
      for(const c of clips){records.push(await openAsset(c,active));}
      for(let i=0;i<records.length;i++){
        if(clips[i].kind==='video'&&timeline.timeline[i].end>records[i].duration+.01)throw new Error('Изменённая длительность файла. Добавь его заново.');
      }
      if(music){audio=await openAsset(music,active);audio.node.loop=true;}
      const canvas=document.createElement('canvas');
      canvas.width=1280;canvas.height=720;
      const ctx=canvas.getContext('2d',{alpha:false});
      if(!ctx)throw new Error('Не удалось создать видеохолст.');
      // WebAudio routing sends source sound to recorder only, not speakers.
      if(audioContext){
        dest=audioContext.createMediaStreamDestination();master=audioContext.createGain();master.connect(dest);
      }else if(music||timeline.videoVolume>0&&clips.some(c=>c.kind==='video')){
        throw new Error('Звук недоступен в этом браузере. Отключи звук исходников и музыку или используй Chrome.');
      }
      for(const [i,r] of records.entries()){
        if(clips[i].kind==='video'){
          if(audioContext){r.audioGain=audioContext.createGain();r.audioGain.gain.value=0;audioContext.createMediaElementSource(r.node).connect(r.audioGain);r.audioGain.connect(master);}
          else r.node.muted=true;
          const start=timeline.timeline[i].start;
          if(Math.abs(r.node.currentTime-start)>.01){const seek=waitEvent(r.node,'seeked',active);r.node.currentTime=start;await seek;}
          if(r.node.readyState<2)await waitEvent(r.node,'loadeddata',active);
        }
      }
      if(audio){audio.gain=audioContext.createGain();audio.gain.gain.value=timeline.musicVolume;audioContext.createMediaElementSource(audio.node).connect(audio.gain);audio.gain.connect(master);}
      videoStream=canvas.captureStream(25);stream=new MediaStream([...videoStream.getVideoTracks(),...(dest?dest.stream.getAudioTracks():[])]);
      recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:4000000,audioBitsPerSecond:128000});
      recordingResult=new Promise((resolve,reject)=>{
        recorder.ondataavailable=e=>{if(e.data?.size){size+=e.data.size;if(size>MAX_OUTPUT){abort();return;}buffers.push(e.data);}};
        recorder.onerror=()=>{abort();reject(new Error('Ошибка экспорта браузера.'));};
        recorder.onstop=()=>resolve(new Blob(buffers,{type:recorder.mimeType||type}));
      });
      recordingResult.catch(()=>{}); // observed below, even when cancelling early
      drawFrame(ctx,canvas,records[0],timeline.timeline[0],0);
      recorder.start(1000);
      if(audio)await playMedia(audio.node,active);
      for(let i=0;i<records.length;i++){
        if(active.aborted)throw abortError();
        const r=records[i],item=timeline.timeline[i];
        if(r.audioGain)r.audioGain.gain.value=timeline.videoVolume;
        if(clips[i].kind==='video')await playMedia(r.node,active);
        const begin=performance.now();
        await new Promise((resolve,reject)=>{
          const aborted=()=>{if(frameId)cancelAnimationFrame(frameId);reject(abortError());};
          active.addEventListener('abort',aborted,{once:true});
          function tick(now){
            if(active.aborted){active.removeEventListener('abort',aborted);aborted();return;}
            const t=clamp((now-begin)/1000,0,item.length),elapsed=item.offset+t;
            try{drawFrame(ctx,canvas,r,item,t);if(r.audioGain)r.audioGain.gain.value=timeline.videoVolume*alphaAt(item,t);if(master){master.gain.value=timeline.fade?clamp((timeline.total-elapsed)/timeline.fade,0,1):1;}progress?.(elapsed/timeline.total);}
            catch(err){active.removeEventListener('abort',aborted);reject(err);return;}
            if(t>=item.length){active.removeEventListener('abort',aborted);resolve();}else frameId=requestAnimationFrame(tick);
          }
          frameId=requestAnimationFrame(tick);
        });
        if(clips[i].kind==='video')r.node.pause();
        if(r.audioGain)r.audioGain.gain.value=0;
      }
      recorder.stop();let finalizeTimer,blob;try{blob=await Promise.race([recordingResult,new Promise((_,reject)=>{finalizeTimer=setTimeout(()=>reject(new Error('Браузер не завершил запись.')),15000);})]);}finally{clearTimeout(finalizeTimer);}
      if(active.aborted||!blob.size)throw active.aborted?abortError():new Error('Экспорт создал пустой файл.');
      return {kind:'video',name:outputName(blob.type),blob,meta:{duration:timeline.total,width:1280,height:720,format:blob.type,local:true}};
    }finally{
      if(frameId)cancelAnimationFrame(frameId);
      if(recorder&&recorder.state!=='inactive')recorder.stop();
      records.forEach(r=>r.cleanup());audio?.cleanup();stopTracks(stream);stopTracks(videoStream);stopTracks(dest?.stream);
      master?.disconnect();document.removeEventListener('visibilitychange',onVis);signal?.removeEventListener('abort',abort);
      if(audioContext&&audioContext.state!=='closed')await audioContext.close().catch(()=>{});
    }
  }
  const labelKind={image:'Картинка',video:'Видео',music:'Музыка'};
  function mount(container,{getAssets,saveResult}={}){
    if(!container)return;
    const mk=(tag,t)=>{const e=document.createElement(tag);if(t)e.textContent=t;return e;};
    const btn=(t,f)=>{const b=mk('button',t);b.type='button';b.addEventListener('click',f);return b;};
    const label=(t,control)=>{const e=mk('label',t);e.append(control);return e;};
    const input=(type,value)=>{const i=mk('input');i.type=type;i.value=value;return i;};
    const select=values=>{const s=mk('select');for(const [v,t] of values){const o=mk('option',t);o.value=v;s.append(o);}return s;};
    container.classList.add('card');
    container.replaceChildren();
    const head=mk('h2','Монтаж'),hint=mk('p','Соедини созданные сцены и свои файлы, добавь музыку и субтитры. Экспорт выполняется на устройстве, без токенов.');
    const assetSelect=select([]),musicSelect=select([]),scenes=mk('div'),status=mk('p'),preview=mk('video'),download=mk('a','Скачать видео'),meter=mk('progress');
    status.setAttribute('role','status');preview.controls=true;preview.playsInline=true;preview.hidden=true;preview.style.maxWidth='100%';download.hidden=true;meter.max=1;meter.hidden=true;meter.style.width='100%';
    let assets=[],local=[],clips=[],busy=false,abort=null,resultUrl=null,result=null,selectedMusicId='';
    const file=input('file','');file.accept='image/jpeg,image/png,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/mp4,audio/ogg,audio/webm';file.multiple=true;
    const transition=select([['cut','Склейка'],['fade','Плавный переход через затемнение']]);
    const sound=input('range','100');sound.min=0;sound.max=100;
    const musicVolume=input('range','35');musicVolume.min=0;musicVolume.max=100;
    const fade=select([['0','Без затухания'],['1','1 секунда'],['3','3 секунды'],['5','5 секунд']]);
    const refresh=async()=>{
      if(busy)return;
      try{
        const got=await getAssets?.();
        const unique=new Map();for(const a of [...(Array.isArray(got)?got:[]),...local])if(a?.id&&a?.blob instanceof Blob&&labelKind[a.kind])unique.set(String(a.id),a);assets=[...unique.values()];
        const previous=assetSelect.value;assetSelect.replaceChildren();
        for(const a of assets.filter(a=>a.kind!=='music')){const o=mk('option',labelKind[a.kind]+' · '+a.name);o.value=String(a.id);assetSelect.append(o);}
        if([...assetSelect.options].some(o=>o.value===previous))assetSelect.value=previous;
        musicSelect.replaceChildren(new Option('Без музыки',''));
        for(const a of assets.filter(a=>a.kind==='music'))musicSelect.append(new Option(a.name,String(a.id)));
        musicSelect.value=selectedMusicId;selectedMusicId=musicSelect.value;
      }catch(e){status.textContent=e.message||'Не удалось загрузить список медиа.';}
    };
    musicSelect.addEventListener('change',()=>{selectedMusicId=musicSelect.value;});
    file.addEventListener('change',async()=>{
      if(busy)return;
      for(const f of file.files||[]){if(!f.size||f.size>MAX_BYTES||local.length>=16){status.textContent='Локальная коллекция: до 16 файлов, до 160 МБ на файл.';continue;}const kind=f.type.startsWith('video/')?'video':f.type.startsWith('image/')?'image':f.type.startsWith('audio/')?'music':null;if(kind&&INPUT_TYPES[kind].has(f.type))local.push({id:crypto.randomUUID(),kind,name:f.name,blob:f});}
      file.value='';await refresh();
    });
    const add=btn('Добавить сцену',async()=>{
      if(busy||clips.length>=MAX_CLIPS)return;
      const a=assets.find(a=>String(a.id)===assetSelect.value);
      if(!a)return;
      busy=true;sync();let opened;
      try{
        opened=await openAsset(a);
        const duration=a.kind==='image'?15:opened.duration;
        clips.push({...a,duration,start:0,end:Math.min(a.kind==='image'?5:10,duration),caption:''});
        status.textContent='';
      }catch(err){status.textContent=err.message;}
      finally{opened?.cleanup();busy=false;sync();draw();}
    });
    const refreshButton=btn('Обновить медиа',refresh),cancel=btn('Отменить монтаж',()=>abort?.abort());
    cancel.hidden=true;
    const render=btn('Создать ролик',async()=>{
      if(busy)return;
      let ac;
      try{
        plan(clips,{transition:transition.value});
        // Resume during the initiating click; browsers can deny later autoplay.
        const AC=global.AudioContext||global.webkitAudioContext;if(AC){ac=new AC();ac.resume().catch(()=>{});}
        busy=true;abort=new AbortController();sync();meter.value=0;status.textContent='Запись в реальном времени. Не закрывай вкладку.';
        const music=assets.find(a=>String(a.id)===selectedMusicId);
        const out=await exportMontage(clips,music,{transition:transition.value,videoVolume:Number(sound.value)/100,musicVolume:Number(musicVolume.value)/100,fade:Number(fade.value)},{signal:abort.signal,audioContext:ac,progress:x=>{meter.value=x;}});
        if(resultUrl)URL.revokeObjectURL(resultUrl);result=out;resultUrl=URL.createObjectURL(out.blob);
        preview.src=resultUrl;preview.hidden=false;download.href=resultUrl;download.download=out.name;download.hidden=false;
        status.textContent='Ролик готов · '+out.name.split('.').pop().toUpperCase()+' · 720p.';
      }catch(err){status.textContent=err.name==='AbortError'?'Монтаж отменён.':err.message||'Экспорт не завершился.';if(ac&&ac.state!=='closed')await ac.close().catch(()=>{});}
      finally{busy=false;abort=null;sync();}
    });
    const save=btn('Сохранить в проект',async()=>{if(!result||busy||!saveResult)return;try{await saveResult(result);status.textContent='Ролик сохранён в проект.';}catch(err){status.textContent=err.message||'Не удалось сохранить. Скачай ролик.';}});
    function sync(){for(const el of [file,assetSelect,musicSelect,transition,sound,musicVolume,fade,refreshButton,render,add,save])el.disabled=busy;for(const el of scenes.querySelectorAll('button,input'))el.disabled=busy;add.disabled=busy||clips.length>=MAX_CLIPS;render.disabled=busy||!clips.length;save.hidden=!result||!saveResult;cancel.hidden=!abort;meter.hidden=!abort;}
    function draw(){
      scenes.replaceChildren();
      clips.forEach((c,i)=>{
        const row=mk('div');row.style.cssText='border:1px solid rgba(180,180,220,.23);border-radius:12px;padding:12px;margin:10px 0;';
        const h=mk('strong',(i+1)+'. '+c.name);row.append(h);
        const start=input('number',c.start);start.min=0;start.step='.1';start.max=c.duration;
        const end=input('number',c.end);end.min=.25;end.step='.1';end.max=c.duration;
        if(c.kind==='image'){start.hidden=true;}
        const update=()=>{c.start=start.value;c.end=end.value;const n=normalizeClip(c);c.start=n.start;c.end=n.end;start.value=n.start;end.value=n.end;};
        start.onchange=update;end.onchange=update;
        const caption=input('text',c.caption);caption.maxLength=160;caption.oninput=()=>{c.caption=caption.value;};
        row.append(...(c.kind==='image'?[]:[label('Начало, с',start)]),label(c.kind==='image'?'Длительность, с':'Конец, с',end),label('Субтитр к сцене',caption));
        const up=btn('↑',()=>{if(i>0){[clips[i-1],clips[i]]=[clips[i],clips[i-1]];draw();}}),down=btn('↓',()=>{if(i<clips.length-1){[clips[i+1],clips[i]]=[clips[i],clips[i+1]];draw();}});up.setAttribute('aria-label','Сцена выше');down.setAttribute('aria-label','Сцена ниже');
        row.append(up,down,btn('Удалить',()=>{clips.splice(i,1);draw();}));scenes.append(row);
      });
      if(!clips.length)scenes.append(mk('p','Пока нет сцен. Выбери картинку или видео.'));
      sync();
    }
    container.append(head,hint,label('Локальные файлы',file),refreshButton,label('Выбрать сцену',assetSelect),add,scenes,label('Переходы',transition),label('Звук исходных видео',sound),label('Музыкальная дорожка',musicSelect),label('Громкость музыки',musicVolume),label('Затухание звука',fade),mk('p','До 8 сцен, 2 минут и 160 МБ. Видео 720p, формат зависит от браузера.'),render,cancel,meter,status,preview,download,save);
    global.addEventListener('pagehide',()=>{abort?.abort();if(resultUrl)URL.revokeObjectURL(resultUrl);},{once:true});
    draw();refresh();return {refresh,refreshAssets:refresh,cancel:()=>abort?.abort()};
  }
  global.VeliaMediaEditor={mount,plan,normalizeClip,alphaAt,fit,mimeChoice,outputName,exportMontage};
})(globalThis);

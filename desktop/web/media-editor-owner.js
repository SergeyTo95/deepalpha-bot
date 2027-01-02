(function (global) {
  'use strict';
  // This editor never makes network requests. It renders only user-supplied or
  // already-generated local media blobs through standard browser APIs.
  const MAX_BYTES=640*1024*1024, MAX_FILE=160*1024*1024, MAX_OUTPUT=280*1024*1024, MAX_DURATION=300, MAX_CLIPS=35;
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
    if(!clips.length||clips.length>MAX_CLIPS)throw new Error('Добавь от 1 до 35 сцен.');
    let total=0;
    const timeline=clips.map(c=>{
      const span=normalizeClip(c);
      const item={...span,offset:total,fade:0};
      total+=span.length;
      return item;
    });
    if(total>MAX_DURATION+.0001)throw new Error('Монтаж ограничен пятью минутами. Обрежь сцены.');
    const transition=opts.transition==='fade';
    timeline.forEach((item,i)=>{item.fade=transition&&timeline.length>1?Math.min(.35,item.length/3):0;item.fadeIn=i>0;item.fadeOut=i<timeline.length-1;item.blend=i>0&&(opts.transition==="blend"||opts.transition==="smart"&&!(clips[i-1].beatCut&&i%2===1))?Math.min(.32,item.length/3):0;});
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
  function dimensions(opts={}){
    const full=opts.resolution==='1080p',portrait=opts.aspectRatio==='9:16';
    return {width:portrait?(full?1080:720):(full?1920:1280),height:portrait?(full?1920:1280):(full?1080:720)};
  }
  function mimeCandidates(M,audio=true){
    if(!M||typeof M.isTypeSupported!=='function')return [];
    const types=audio?['video/mp4;codecs=avc1.420028,mp4a.40.2','video/mp4;codecs=avc1,mp4a.40.2','video/webm;codecs=vp8,opus','video/webm;codecs=vp9,opus','video/webm']:['video/mp4;codecs=avc1.420028','video/mp4;codecs=avc1','video/webm;codecs=vp8','video/webm;codecs=vp9','video/webm'];
    return types.filter(x=>M.isTypeSupported(x));
  }
  function mimeChoice(M,audio=true){return mimeCandidates(M,audio)[0]||'';}
  // Analyze transient energy offline; this is approximate onset alignment,
  // not tempo metadata nor a music generation service.
  function detectOnsets(samples,rate){
    if(!samples?.length||!(rate>0))return [];
    const window=Math.max(1,Math.round(rate*.025)),energies=[],maxSamples=Math.min(samples.length,rate*MAX_DURATION);
    for(let i=0;i<maxSamples;i+=window){let sum=0,n=0;for(let j=i;j<Math.min(i+window,maxSamples);j+=4){sum+=samples[j]*samples[j];n++;}energies.push(Math.sqrt(sum/Math.max(n,1)));}
    let average=0,prev=0,last=-1;const beats=[];
    energies.forEach((energy,i)=>{const t=i*window/rate;if(i>1&&energy>Math.max(.012,average*1.9,prev*1.5)&&t-last>=.22){beats.push(t);last=t;}average=.92*average+.08*energy;prev=energy;});
    return beats;
  }
  // Local analysis of a user-supplied or already generated audio file. Only
  // aggregate rhythm and relative section energy are used for the storyboard;
  // no audio, lyrics, fingerprints or melody are sent to a model.
  async function analyzeMusic(asset,target=30,start=0){
    if(!asset||asset.kind!=='music'||!(asset.blob instanceof Blob)||!asset.blob.size||asset.blob.size>64*1024*1024||!INPUT_TYPES.music.has(asset.blob.type.split(';')[0]))throw Error('Выбери MP3, WAV, M4A, OGG или WebM до 64 МБ.');
    if(![15,30,45,"full"].includes(target)||!Number.isFinite(start)||start<0||start>295)throw Error('Неверная длительность или начало клипа.');
    let opened,ac;
    try{
      opened=await openAsset(asset);
      if(opened.duration<5||opened.duration>300)throw Error('Нужна музыка от 5 секунд до 5 минут.');
      const AC=global.AudioContext||global.webkitAudioContext;
      if(!AC)throw Error('Анализ музыки недоступен в этом браузере.');
      ac=new AC();
      const decoded=await ac.decodeAudioData(await asset.blob.arrayBuffer());
      if(!Number.isFinite(decoded.duration)||decoded.duration<5||decoded.duration>300.1)throw Error('Неверная длительность аудио.');
      const duration=Math.min(opened.duration,decoded.duration),offset=target==="full"?0:Math.min(start,Math.max(0,duration-5)),length=target==="full"?duration:Math.min(target,duration-offset);
      const raw=decoded.getChannelData(0),rate=decoded.sampleRate,first=Math.floor(offset*rate),samples=raw.subarray(first,Math.min(raw.length,first+Math.floor(length*rate))),end=samples.length;
      const beats=detectOnsets(samples,rate).filter(t=>t>0&&t<length);
      function relativeEnergy(a,b){
        const levels=[];
        for(let i=0;i<3;i++){
          let sum=0,n=0;
          for(let j=Math.floor(a+(b-a)*i/3);j<Math.floor(a+(b-a)*(i+1)/3);j+=8){sum+=samples[j]*samples[j];n++;}
          levels.push(Math.sqrt(sum/Math.max(1,n)));
        }
        const peak=Math.max(...levels);
        return levels.map(v=>peak<.001?'quiet':v/peak>.85?'high':v/peak>.5?'medium':'low');
      }
      const energy=relativeEnergy(0,end);
      const chapters=chapterLayout(length).map(c=>({...c,energy:relativeEnergy(c.start/length*end,c.end/length*end),onsets:beats.filter(t=>t>=c.start&&t<c.end).length}));
      return {duration,start:offset,length,beats,energy,chapters,full:target==="full"};
    }finally{opened?.cleanup();if(ac&&ac.state!=='closed')await ac.close().catch(()=>{});}
  }
  // A chapter fits the existing bounded Flash storyboard and provider request limits.
  function chapterLayout(length){
    if(!Number.isFinite(length)||length<5||length>MAX_DURATION)throw Error('Неверная длительность клипа.');
    const count=Math.max(2,Math.ceil(length/9)),parts=Math.ceil(count/5);
    let offset=0,remaining=count;
    return Array.from({length:parts},(_,i)=>{
      const shots=Math.ceil(remaining/(parts-i)),start=offset*length/count;
      offset+=shots;remaining-=shots;
      return {start,end:i===parts-1?length:offset*length/count,shots};
    });
  }
  function musicClipPlan(clips,analysis){
    if(!analysis||!Number.isFinite(analysis.length)||analysis.length<.25||analysis.length>MAX_DURATION||!Array.isArray(analysis.beats))throw Error('Нужен анализ музыкальной дорожки.');
    const normalized=clips.map(normalizeClip), capacities=normalized.map(n=>n.length);
    const target=Math.min(analysis.length,capacities.reduce((a,b)=>a+b,0));
    const beats=analysis.beats.filter(t=>Number.isFinite(t)&&t>0&&t<target);
    let offset=0,matched=0;
    const next=clips.map((c,i)=>{
      const n=normalized[i],remaining=capacities.slice(i+1).reduce((a,b)=>a+b,0),after=clips.length-i-1;
      const lower=Math.max(.25,target-offset-remaining),upper=Math.min(n.length,target-offset-after*.25);
      if(lower>upper+.00001)throw Error('Не хватает кадров для музыкального клипа.');
      const ideal=clamp((target-offset)/(after+1),lower,Math.max(lower,upper));
      let length=ideal,beatCut=false;
      if(after){
        const candidate=beats.map(t=>t-offset).filter(v=>v>=lower&&v<=upper&&Math.abs(v-ideal)<=1.25).sort((a,b)=>Math.abs(a-ideal)-Math.abs(b-ideal))[0];
        if(candidate!==undefined){length=candidate;matched++;beatCut=true;}
      }else length=target-offset;
      offset+=length;
      return {...c,start:n.start,end:n.start+length,caption:n.caption,beatCut};
    });
    plan(next);
    return {clips:next,matched,total:target};
  }
  function autoAssets(assets,imports=[],preferred=''){
    const isVisual=a=>a.kind==='image'||a.kind==='video';
    const created=a=>number(a.created??a.meta?.createdAt??a.createdAt,0);
    const candidates=(imports.some(isVisual)?imports.filter(isVisual):assets.filter(a=>isVisual(a)&&!a.meta?.local)).slice().sort((a,b)=>created(a)-created(b));
    if(imports.some(isVisual))return candidates.slice(0,MAX_CLIPS);
    const id=a=>String(a.meta?.assetId||a.id),indexed=new Map(candidates.map(a=>[id(a),a]));
    const chain=leaf=>{const found=[],seen=new Set();let a=leaf;while(a?.kind==='video'&&!seen.has(id(a))){seen.add(id(a));found.unshift(a);a=indexed.get(String(a.meta?.variantOf||''));}return found;};
    const preferredLeaf=candidates.find(a=>String(a.id)===String(preferred));
    const ordered=[preferredLeaf,...candidates.slice().reverse()].filter(Boolean);
    for(const leaf of ordered){const linked=chain(leaf);if(linked.length>1)return linked.slice(-MAX_CLIPS);}
    return [...indexed.values()].sort((a,b)=>created(a)-created(b)).slice(0,MAX_CLIPS);
  }
  function autoPlan(clips,beats=[],musicDuration=0){
    let offset=0,matched=0;
    const next=clips.map((c,i)=>{
      const n=normalizeClip(c);let length=n.length;
      if(i<clips.length-1&&beats.length&&musicDuration>0){
        const target=offset+length;let nearest=null,distance=.5;
        for(const cycle of [Math.max(0,Math.floor(target/musicDuration)-1),Math.floor(target/musicDuration),Math.floor(target/musicDuration)+1])for(const onset of beats){
          const time=cycle*musicDuration+onset,span=time-offset,error=Math.abs(time-target);
          if(time<MAX_DURATION&&span>=.5&&span<=n.length+.5&&n.start+span<=c.duration&&error<=distance){nearest=span;distance=error;}
        }
        if(nearest!==null){length=nearest;matched++;}
      }
      offset+=length;return {...c,start:n.start,end:n.start+length,caption:n.caption};
    });
    plan(next);return {clips:next,matched};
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
    if(!(asset.blob instanceof Blob)||asset.blob.size>MAX_FILE)throw new Error('Файл слишком большой или недоступен.');
    if(asset.blob.type&&!INPUT_TYPES[asset.kind]?.has(asset.blob.type.split(';')[0]))throw new Error('Формат этого медиа не поддерживается.');
    const url=URL.createObjectURL(asset.blob);
    const node=document.createElement(asset.kind==='image'?'img':asset.kind==='music'?'audio':'video');
    if(asset.kind!=='image'){node.preload='auto';node.playsInline=true;node.loop=false;}
    const cleanup=()=>{if(typeof node.pause==='function')node.pause();node.removeAttribute('src');if(typeof node.load==='function')node.load();URL.revokeObjectURL(url);};
    try{
      const loaded=waitEvent(node,asset.kind==='image'?'load':'loadedmetadata',signal);
      node.src=url;await loaded;
      const reported=node.duration;
      const duration=asset.kind==='image'?5:Number.isFinite(reported)?reported:asset.meta?.local&&Number.isFinite(asset.meta?.duration)?asset.meta.duration:reported;
      if(!Number.isFinite(duration)||duration<=0)throw new Error('Формат или длительность файла не поддерживаются.');
      return {node,duration,cleanup};
    }catch(err){cleanup();throw err;}
  }
  // Keep captions clear of the lower portrait interface overlays used by social apps.
  // A portrait cover uses the same composed first frame as the video.
  function captionLayout(width,height,lineCount){
    const portrait=height>width, scale=portrait?width/720:1;
    const font=(portrait?32:28)*scale,lineHeight=(portrait?40:36)*scale;
    const h=lineHeight*Math.min(4,lineCount)+20*scale;
    const y=portrait?height*.65-h:height-38-h;
    return {font,lineHeight,h,y,x:width*.06,w:width*.88,textY:y+26*scale,textX:width/2,textWidth:width*.84};
  }
  async function prepareSequence(entries,open=openAsset,trimToMusic=false){
    if(!Array.isArray(entries)||!entries.length||entries.length>MAX_CLIPS)throw new Error('Добавь от 1 до 35 сцен.');
    let bytes=0;const next=[];
    for(const a of entries){
      if(!a||!['image','video'].includes(a.kind)||!(a.blob instanceof Blob)||!a.blob.size||!INPUT_TYPES[a.kind].has(a.blob.type.split(';')[0]))throw new Error('Недоступный файл сцены.');
      bytes+=a.blob.size;
      if(bytes>MAX_BYTES)throw new Error('Сумма файлов превышает 640 МБ.');
      const source=await open(a);
      try{
        const duration=a.kind==='image'?15:source.duration;
        const start=a.start===undefined?0:a.start;
        const end=a.end===undefined?Math.min(a.kind==='image'?5:10,duration):a.end;
        if(!Number.isFinite(duration)||!Number.isFinite(start)||!Number.isFinite(end)||start<0||end>duration||end-start<.25||a.kind==='image'&&start!==0)throw new Error('Неверная длительность сцены.');
        next.push({...a,name:String(a.name||'Сцена '+(next.length+1)).slice(0,160),duration,start,end,caption:String(a.caption||'').trim().slice(0,160)});
      }finally{source.cleanup();}
    }
    if(!trimToMusic)plan(next);
    return next;
  }
  function firstFrameCover(canvas){
    return new Promise(resolve=>{
      const timer=setTimeout(()=>resolve(null),3000);
      try{canvas.toBlob(blob=>{clearTimeout(timer);resolve(blob?.type==='image/png'&&blob.size&&blob.size<=MAX_OUTPUT?blob:null);},'image/png');}
      catch{clearTimeout(timer);resolve(null);}
    });
  }
  function drawFrame(ctx,canvas,record,item,t){
    const node=record.node,sz=fit(node.videoWidth||node.naturalWidth,node.videoHeight||node.naturalHeight,canvas.width,canvas.height);
    ctx.fillStyle='#05070e';ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.globalAlpha=alphaAt(item,t);ctx.drawImage(node,sz.x,sz.y,sz.w,sz.h);ctx.globalAlpha=1;
    if(item.caption){
      const base=captionLayout(canvas.width,canvas.height,1);ctx.font='600 '+base.font+'px system-ui, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
      const words=item.caption.split(/\s+/), lines=[];let line='';
      for(const word of words){const next=(line+' '+word).trim();if(line&&ctx.measureText(next).width>canvas.width*.84){lines.push(line);line=word;}else line=next;}
      if(line)lines.push(line);
      const layout=captionLayout(canvas.width,canvas.height,lines.length);
      ctx.fillStyle='rgba(0,0,0,.72)';ctx.fillRect(layout.x,layout.y,layout.w,layout.h);
      ctx.fillStyle='#fff';lines.slice(0,4).forEach((s,i)=>ctx.fillText(s,layout.textX,layout.textY+i*layout.lineHeight,layout.textWidth));
    }
  }
  async function exportMontage(clips,music,opts,{signal,progress,audioContext}={}){
    const timeline=plan(clips,opts);
    if(!mimeChoice(global.MediaRecorder,Boolean(audioContext))||!global.HTMLCanvasElement?.prototype.captureStream)throw new Error('Этот браузер не поддерживает экспорт видео. Попробуй Chrome на компьютере.');
    if(document.hidden)throw new Error('Открой вкладку монтажа.');
    const sum=clips.reduce((s,c)=>s+c.blob.size,0)+(music?.blob.size||0);
    if(sum>MAX_BYTES)throw new Error('Сумма файлов превышает 640 МБ.');
    const records=[];let audio,stream,videoStream,dest,recorder,frameId,buffers=[],size=0,recordingResult,master,completedTimeline=false;
    const cancellation=new AbortController();
    function abort(){cancellation.abort();}signal?.addEventListener('abort',abort,{once:true});
    if(signal?.aborted)abort();
    const onVis=()=>{if(document.hidden)abort();};document.addEventListener('visibilitychange',onVis);
    const active=cancellation.signal;
    try{
      if(active.aborted)throw abortError();
      if(audioContext){let timer;try{await Promise.race([audioContext.resume(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('Браузер не разрешил обработку звука.')),5000);})]);}finally{clearTimeout(timer);}}
      if(music){audio=await openAsset(music,active);audio.node.loop=opts.musicLoop!==false;const start=Number(opts.musicStart||0);if(!Number.isFinite(start)||start<0||start>=audio.duration)throw Error('Начало музыки вне дорожки.');if(start>.01){const seek=waitEvent(audio.node,'seeked',active);audio.node.currentTime=start;await seek;}}
      const canvas=document.createElement('canvas');
      const dim=dimensions(opts);canvas.width=dim.width;canvas.height=dim.height;
      const ctx=canvas.getContext('2d',{alpha:false});
      const previousFrame=document.createElement("canvas");previousFrame.width=canvas.width;previousFrame.height=canvas.height;const prevCtx=previousFrame.getContext("2d",{alpha:false});
      if(!ctx)throw new Error('Не удалось создать видеохолст.');
      // WebAudio routing sends source sound to recorder only, not speakers.
      if(audioContext){
        dest=audioContext.createMediaStreamDestination();master=audioContext.createGain();master.connect(dest);
      }else if(music||timeline.videoVolume>0&&clips.some(c=>c.kind==='video')){
        throw new Error('Звук недоступен в этом браузере. Отключи звук исходников и музыку или используй Chrome.');
      }
      const pendingRecords=new Map();
      function release(r){if(!r)return;r.audioGain?.disconnect();r.cleanup();}
      async function loadRecord(i){
        const r=await openAsset(clips[i],active);
        try{
          if(active.aborted)throw abortError();
          if(clips[i].kind==='video'){
            if(timeline.timeline[i].end>r.duration+.01)throw new Error('Изменённая длительность файла. Добавь его заново.');
            if(audioContext&&timeline.videoVolume>0){r.audioGain=audioContext.createGain();r.audioGain.gain.value=0;audioContext.createMediaElementSource(r.node).connect(r.audioGain);r.audioGain.connect(master);}
            else r.node.muted=true;
            const start=timeline.timeline[i].start;
            if(Math.abs(r.node.currentTime-start)>.01){const seek=waitEvent(r.node,'seeked',active);r.node.currentTime=start;await seek;}
            if(r.node.readyState<2)await waitEvent(r.node,'loadeddata',active);
          }
          if(active.aborted)throw abortError();
          records[i]=r;return r;
        }catch(e){release(r);throw e;}
      }
      function preload(i){
        if(i>=clips.length)return;
        const promise=loadRecord(i);promise.catch(()=>{});pendingRecords.set(i,promise);
      }
      preload(0);await pendingRecords.get(0);preload(1);
      if(audio){audio.gain=audioContext.createGain();audio.gain.gain.value=timeline.musicVolume;audioContext.createMediaElementSource(audio.node).connect(audio.gain);audio.gain.connect(master);}
      drawFrame(ctx,canvas,records[0],timeline.timeline[0],0);
      const cover=await firstFrameCover(canvas);
      if(active.aborted)throw abortError();
      videoStream=canvas.captureStream(25);stream=new MediaStream([...videoStream.getVideoTracks(),...(dest?dest.stream.getAudioTracks():[])]);
      // A codec support probe is not a guarantee that the encoder will start.
      // Try another supported container only if no recording has begun.
      for(const candidate of mimeCandidates(global.MediaRecorder,Boolean(dest))){
        let attempt;
        try{
          attempt=new MediaRecorder(stream,{mimeType:candidate,videoBitsPerSecond:opts.resolution==='1080p'?6500000:4000000,audioBitsPerSecond:128000});
          const pending=new Promise((resolve,reject)=>{
            attempt.ondataavailable=e=>{if(e.data?.size){size+=e.data.size;if(size>MAX_OUTPUT){abort();return;}buffers.push(e.data);}};
            attempt.onerror=()=>{abort();reject(new Error('Ошибка экспорта браузера.'));};
            attempt.onstop=()=>{if(!completedTimeline){abort();reject(new Error('Браузер остановил запись до конца клипа.'));return;}resolve(new Blob(buffers,{type:attempt.mimeType||candidate}));};
          });
          pending.catch(()=>{});attempt.start(1000);recorder=attempt;recordingResult=pending;break;
        }catch{if(attempt){attempt.ondataavailable=attempt.onerror=attempt.onstop=null;if(attempt.state!=='inactive')attempt.stop();}}
      }
      if(!recorder)throw new Error('Браузер не смог начать экспорт видео.');
      if(audio)await playMedia(audio.node,active);
      const audioClock=audio&&opts.musicLoop===false, musicOffset=Number(opts.musicStart||0);
      for(let i=0;i<clips.length;i++){
        if(active.aborted)throw abortError();
        const r=await pendingRecords.get(i),item=timeline.timeline[i];pendingRecords.delete(i);
        if(r.audioGain)r.audioGain.gain.value=timeline.videoVolume;
        if(audioClock&&audio.node.currentTime-musicOffset>item.offset+0.75)throw Error("Устройство не успевает за музыкой. Попробуй экспорт HD или компьютер.");
        if(clips[i].kind==='video')await playMedia(r.node,active);
        const begin=performance.now();let previousClock=-1,lastAdvance=begin;
        await new Promise((resolve,reject)=>{
          const aborted=()=>{if(frameId)cancelAnimationFrame(frameId);reject(abortError());};
          active.addEventListener('abort',aborted,{once:true});
          function tick(now){
            if(active.aborted){active.removeEventListener('abort',aborted);aborted();return;}
            const clockTime=audioClock?audio.node.currentTime-musicOffset-item.offset:(now-begin)/1000;
            if(audioClock&&clockTime>previousClock){previousClock=clockTime;lastAdvance=now;}
            if(audioClock&&now-lastAdvance>10000){active.removeEventListener("abort",aborted);reject(Error("Воспроизведение музыки остановилось. Попробуй повторить экспорт."));return;}
            if(audioClock&&audio.node.ended&&clockTime<item.length-.1){active.removeEventListener("abort",aborted);reject(Error("Музыкальная дорожка закончилась раньше видео."));return;}
            const t=clamp(audioClock&&audio.node.ended?item.length:clockTime,0,item.length),elapsed=item.offset+t;
            try{drawFrame(ctx,canvas,r,item,t);if(prevCtx&&item.blend&&t<item.blend){ctx.globalAlpha=1-clamp(t/item.blend,0,1);ctx.drawImage(previousFrame,0,0);ctx.globalAlpha=1;}if(r.audioGain)r.audioGain.gain.value=timeline.videoVolume*alphaAt(item,t);if(master){master.gain.value=timeline.fade?clamp((timeline.total-elapsed)/timeline.fade,0,1):1;}progress?.(elapsed/timeline.total);}
            catch(err){active.removeEventListener('abort',aborted);reject(err);return;}
            if(t>=item.length){active.removeEventListener('abort',aborted);resolve();}else frameId=requestAnimationFrame(tick);
          }
          frameId=requestAnimationFrame(tick);
        });
        if(prevCtx&&timeline.timeline[i+1]?.blend)prevCtx.drawImage(canvas,0,0);
        if(clips[i].kind==='video')r.node.pause();
        if(r.audioGain)r.audioGain.gain.value=0;
        release(r);records[i]=null;preload(i+2);
      }
      completedTimeline=true;
      if(recorder.state==='inactive')throw Error('Браузер остановил запись до конца клипа.');
      recorder.stop();let finalizeTimer,blob;try{blob=await Promise.race([recordingResult,new Promise((_,reject)=>{finalizeTimer=setTimeout(()=>reject(new Error('Браузер не завершил запись.')),15000);})]);}finally{clearTimeout(finalizeTimer);}
      if(active.aborted||!blob.size)throw active.aborted?abortError():new Error('Экспорт создал пустой файл.');
      let cleanup=null,verifiedDuration=timeline.total;
      if(blob.type.includes('mp4')){
        try{
          const fixed=await global.VeliaMediaRemux.repair(blob,{expected:timeline.total,requireAudio:!!dest,signal:active});
          blob=fixed.blob;cleanup=fixed.cleanup;verifiedDuration=fixed.duration;
        }catch(error){error.rawRecording=blob;throw error;}
      }
      return {kind:'video',name:outputName(blob.type),blob,cover,cleanup,meta:{duration:verifiedDuration,width:dim.width,height:dim.height,format:blob.type,local:true}};
    }finally{
      if(frameId)cancelAnimationFrame(frameId);
      if(recorder&&recorder.state!=='inactive')recorder.stop();
      cancellation.abort();records.forEach(r=>{if(r){r.audioGain?.disconnect();r.cleanup();}});audio?.cleanup();stopTracks(stream);stopTracks(videoStream);stopTracks(dest?.stream);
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
    const assetSelect=select([]),musicSelect=select([]),scenes=mk('div'),status=mk('p'),preview=mk('video'),download=mk('a','Скачать видео'),coverDownload=mk('a','Скачать обложку (PNG)'),meter=mk('progress');
    status.setAttribute('role','status');preview.controls=true;preview.playsInline=true;preview.hidden=true;preview.style.maxWidth='100%';download.hidden=true;coverDownload.hidden=true;meter.max=1;meter.hidden=true;meter.style.width='100%';
    let assets=[],local=[],clips=[],busy=false,abort=null,resultUrl=null,coverUrl=null,result=null,rawUrl=null,selectedMusicId='',clipMusicId='',clipMusicAnalysis=null;
    const rawDownload=mk('a','Скачать исходную запись для восстановления (не проверена)');rawDownload.hidden=true;rawDownload.className='download';
    function clearResult(){
      if(resultUrl)URL.revokeObjectURL(resultUrl);if(coverUrl)URL.revokeObjectURL(coverUrl);if(rawUrl)URL.revokeObjectURL(rawUrl);if(result?.cleanup){const oldCleanup=result.cleanup;setTimeout(()=>void oldCleanup(),60000);}
      resultUrl=coverUrl=rawUrl=null;result=null;download.hidden=coverDownload.hidden=rawDownload.hidden=preview.hidden=true;
      preview.removeAttribute('src');download.removeAttribute('href');coverDownload.removeAttribute('href');rawDownload.removeAttribute('href');
    }
    function presentResult(out){
      result=out;resultUrl=URL.createObjectURL(out.blob);preview.src=resultUrl;preview.hidden=false;download.href=resultUrl;download.download=out.name;download.hidden=false;
      coverUrl=out.cover?URL.createObjectURL(out.cover):null;coverDownload.hidden=!coverUrl;
      if(coverUrl){coverDownload.href=coverUrl;coverDownload.download='velia-cover.png';}
      status.textContent='Ролик готов · '+out.name.split('.').pop().toUpperCase()+' · '+out.meta.duration.toFixed(1)+' сек · '+(out.blob.size/1024/1024).toFixed(1)+' МБ.'+
        (out.meta.width?' '+out.meta.width+' × '+out.meta.height+'.':'')+(out.name.endsWith('.webm')?' Этот браузер экспортирует WebM; для MP4 попробуй другой браузер.':'');
    }
    const repairInput=input('file','');repairInput.accept='video/mp4,.mp4';repairInput.hidden=true;
    const repairButton=btn('Исправить скачанный MP4',()=>repairInput.click());repairButton.className='chip';repairButton.hidden=!global.VeliaMediaRemux;
    repairInput.addEventListener('change',async()=>{
      const f=repairInput.files?.[0];repairInput.value='';if(busy||!f)return;
      clearResult();busy=true;abort=new AbortController();sync();meter.value=0;
      status.textContent='Исправляю MP4 на устройстве, без перекодирования и загрузки на сервер…';
      try{
        const fixed=await global.VeliaMediaRemux.repair(f,{signal:abort.signal,progress:v=>{meter.value=v;}});
        presentResult({kind:'video',name:'velia-repaired.mp4',blob:fixed.blob,cleanup:fixed.cleanup,meta:{duration:fixed.duration,format:'video/mp4',local:true}});
      }catch(err){status.textContent=err.name==='AbortError'?'Обработка отменена.':err.message||'Не удалось исправить MP4.';}
      finally{busy=false;abort=null;sync();}
    });
    const file=input('file','');file.accept='image/jpeg,image/png,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/mp4,audio/ogg,audio/webm';file.multiple=true;
    const quality=select([['720p','HD · 720p'],['1080p','Full HD · 1080p']]);
    const formatHint=mk('small');
    const globalFormat=document.getElementById('media-format');
    const updateFormat=()=>{const d=dimensions({aspectRatio:globalFormat?.value,resolution:quality.value});formatHint.textContent=(d.height>d.width?'Reels / Stories · ':'YouTube · ')+d.width+' × '+d.height+' · MP4 при поддержке, иначе WebM';};
    globalFormat?.addEventListener('change',updateFormat);quality.addEventListener('change',updateFormat);updateFormat();
    const transition=select([['cut','Склейка'],['smart','Ритм + мягкие переходы'],['blend','Мягкое смешение кадров'],['fade','Плавный переход через затемнение']]);
    const sound=input('range','100');sound.min=0;sound.max=100;
    const musicVolume=input('range','35');musicVolume.min=0;musicVolume.max=100;
    const fade=select([['0','Без затухания'],['1','1 секунда'],['3','3 секунды'],['5','5 секунд']]);
    const refresh=async()=>{
      if(busy)return;updateFormat();
      try{
        const got=await getAssets?.();
        const unique=new Map();for(const a of [...(Array.isArray(got)?got:[]),...local])if(a?.id&&a?.blob instanceof Blob&&labelKind[a.kind])unique.set(String(a.id),a);assets=[...unique.values()];
        const previous=assetSelect.value;assetSelect.replaceChildren();
        for(const a of assets.filter(a=>a.kind!=='music')){const o=mk('option',labelKind[a.kind]+' · '+a.name);o.value=String(a.id);assetSelect.append(o);}
        if([...assetSelect.options].some(o=>o.value===previous))assetSelect.value=previous;
        musicSelect.replaceChildren(new Option('Без музыки',''));
        for(const a of assets.filter(a=>a.kind==='music'))musicSelect.append(new Option(a.name,String(a.id)));
        musicSelect.value=selectedMusicId;selectedMusicId=musicSelect.value;sync();
      }catch(e){status.textContent=e.message||'Не удалось загрузить список медиа.';}
    };
    musicSelect.addEventListener('change',()=>{selectedMusicId=musicSelect.value;});
    file.addEventListener('change',async()=>{
      if(busy)return;
      for(const f of file.files||[]){if(!f.size||f.size>MAX_FILE||local.length>=16){status.textContent='Локальная коллекция: до 16 файлов, до 160 МБ на файл.';continue;}const kind=f.type.startsWith('video/')?'video':f.type.startsWith('image/')?'image':f.type.startsWith('audio/')?'music':null;if(kind&&INPUT_TYPES[kind].has(f.type))local.push({id:crypto.randomUUID(),kind,name:f.name,blob:f});}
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
    // Explicit handoff from the film storyboard. Decode/validate before changing the
    // scene list; no generation, publication, upload or export starts here.
    const loadSequence=async (orderedAssets,clip=null)=>{
      if(busy)throw new Error('Дождись окончания монтажа.');
      busy=true;sync();
      try{
        const next=await prepareSequence(orderedAssets,openAsset,Boolean(clip));
        if(clip){
          if(!clip.music?.blob||clip.music.kind!=='music'||!clip.analysis)throw Error('Музыкальная дорожка недоступна.');
          if(next.reduce((sum,a)=>sum+a.blob.size,0)+clip.music.blob.size>MAX_BYTES)throw Error('Сумма файлов превышает 640 МБ.');
          const adjusted=musicClipPlan(next,clip.analysis);
          if(clip.analysis.full&&adjusted.total<clip.analysis.length-.05)throw Error('Не хватает видео для полного трека. Скачай готовые сцены и добавь недостающие в монтаж.');
          // Keep this exact soundtrack in the editor, independent of gallery refresh.
          local=local.filter(a=>String(a.id)!==String(clip.music.id)&&String(a.id)!==clipMusicId);
          local.push(clip.music);assets=assets.filter(a=>String(a.id)!==String(clip.music.id));assets.push(clip.music);
          if(![...musicSelect.options].some(o=>o.value===String(clip.music.id)))musicSelect.append(new Option(clip.music.name,String(clip.music.id)));
          selectedMusicId=clipMusicId=String(clip.music.id);clipMusicAnalysis=clip.analysis;musicSelect.value=selectedMusicId;
          clips=adjusted.clips;sound.value='0';musicVolume.value='100';fade.value=clip.analysis.full?'0':'1';
          transition.value='smart';quality.value='1080p';updateFormat();
          status.textContent='Клип '+adjusted.total.toFixed(1)+' сек · '+adjusted.matched+' переходов по ритмическим акцентам. Музыка добавлена. Проверь и нажми «Создать ролик».';
          return {count:clips.length,total:adjusted.total,matched:adjusted.matched};
        }
        if(clipMusicId&&selectedMusicId===clipMusicId){selectedMusicId='';musicSelect.value='';sound.value='100';musicVolume.value='35';}clipMusicId='';clipMusicAnalysis=null;const timeline=plan(next);
        clips=next;
        status.textContent='Сцены фильма добавлены по порядку. Проверь монтаж и создай ролик.';
        return {count:next.length,total:timeline.total};
      }catch(err){status.textContent=err.message;throw err;}
      finally{busy=false;draw();}
    };
    const refreshButton=btn('Обновить медиа',refresh),cancel=btn('Отменить монтаж',()=>abort?.abort());
    file.hidden=true;const pick=btn('＋ Добавить файлы',()=>file.click());pick.className='download';
    cancel.hidden=true;
    const automatic=btn('Автомонтаж',async()=>{
      if(busy)return;busy=true;sync();
      let ac,opened;const omitted=[];
      try{
        if(!clips.length){
          // Prefer the files just imported; otherwise show the selected project's
          // assets in chronological order before creating anything.
          const candidates=autoAssets(assets,local,assetSelect.value);
          for(const a of candidates){let source;try{source=await openAsset(a);const duration=a.kind==='image'?15:source.duration;clips.push({...a,duration,start:0,end:Math.min(a.kind==='image'?5:10,duration),caption:''});}catch{omitted.push(a.name);}finally{source?.cleanup();}}
          if(!clips.length)throw Error('Добавь фото или видео для монтажа.');
        }
        const music=assets.find(a=>String(a.id)===selectedMusicId);
        if(music&&selectedMusicId===clipMusicId&&clipMusicAnalysis){
          const adjusted=musicClipPlan(clips,clipMusicAnalysis);clips=adjusted.clips;
          transition.value='smart';fade.value='1';
          status.textContent='Музыкальные переходы: '+adjusted.matched+' · '+adjusted.total.toFixed(1)+' сек.';return;
        }
        let beats=[],duration=0;
        if(music){
          opened=await openAsset(music);duration=opened.duration;
          if(duration<=300){
            const AC=global.AudioContext||global.webkitAudioContext;
            if(AC){ac=new AC();const decoded=await ac.decodeAudioData(await music.blob.arrayBuffer());duration=decoded.duration;beats=detectOnsets(decoded.getChannelData(0),decoded.sampleRate);}
          }
        }
        const adjusted=autoPlan(clips,beats,duration);clips=adjusted.clips;
        transition.value=adjusted.matched?'cut':'fade';fade.value='1';
        status.textContent=adjusted.matched?'Подстроено под ритмические акценты: '+adjusted.matched+' переходов. Можно поправить сцены перед экспортом.':music?'Ритмические акценты не найдены. Подготовлены плавные переходы.':'Подготовлены плавные переходы. Можно поправить сцены перед экспортом.';if(omitted.length)status.textContent+=' Не удалось открыть: '+omitted.join(', ').slice(0,180);
      }catch(e){status.textContent='Автомонтаж: '+(e.message||'не удалось подготовить сцены.');}
      finally{opened?.cleanup();if(ac&&ac.state!=='closed')await ac.close().catch(()=>{});busy=false;draw();}
    });
    const render=btn('Создать ролик',async()=>{
      if(busy)return;
      let ac;
      try{
        plan(clips,{transition:transition.value});
        // Resume during the initiating click; browsers can deny later autoplay.
        const AC=global.AudioContext||global.webkitAudioContext;if(AC){ac=new AC();ac.resume().catch(()=>{});}
        clearResult();busy=true;abort=new AbortController();sync();meter.value=0;status.textContent='Запись в реальном времени. Не закрывай вкладку.';
        const music=assets.find(a=>String(a.id)===selectedMusicId);
        if(clipMusicAnalysis?.full&&selectedMusicId===clipMusicId&&Math.abs(plan(clips).total-clipMusicAnalysis.length)>.1)throw Error("Для полного клипа длительность сцен должна совпадать с треком. Нажми «Автомонтаж».");
        const out=await exportMontage(clips,music,{transition:transition.value,videoVolume:Number(sound.value)/100,musicVolume:Number(musicVolume.value)/100,musicLoop:!clipMusicId||selectedMusicId!==clipMusicId,musicStart:clipMusicId&&selectedMusicId===clipMusicId?clipMusicAnalysis?.start||0:0,fade:Number(fade.value),aspectRatio:globalFormat?.value,resolution:quality.value},{signal:abort.signal,audioContext:ac,progress:x=>{meter.value=x;if(x>=.999)status.textContent='Проверяю итоговый файл и завершаю упаковку…';}});
        presentResult(out);
      }catch(err){
        status.textContent=err.name==='AbortError'?'Монтаж отменён.':err.message||'Экспорт не завершился.';
        if(err.rawRecording instanceof Blob&&err.rawRecording.size){rawUrl=URL.createObjectURL(err.rawRecording);rawDownload.href=rawUrl;rawDownload.download='velia-unverified-recording.mp4';rawDownload.hidden=false;}
        if(ac&&ac.state!=='closed')await ac.close().catch(()=>{});
      }
      finally{busy=false;abort=null;sync();}
    });
    const save=btn('Сохранить в проект',async()=>{if(!result||busy||!saveResult)return;try{const {cleanup,...asset}=result;if(cleanup)asset.blob=new Blob([await asset.blob.arrayBuffer()],{type:asset.blob.type});await saveResult(asset);status.textContent='Ролик сохранён в проект.';}catch(err){status.textContent=err.message||'Не удалось сохранить. Скачай ролик.';}});
    function sync(){for(const el of [file,pick,repairInput,repairButton,assetSelect,musicSelect,transition,sound,musicVolume,fade,quality,refreshButton,automatic,render,add,save])el.disabled=busy;for(const el of scenes.querySelectorAll('button,input'))el.disabled=busy;add.disabled=busy||clips.length>=MAX_CLIPS;render.hidden=!clips.length;render.disabled=busy||!clips.length;automatic.disabled=busy||!clips.length&&!assets.some(a=>a.kind==='image'||a.kind==='video');save.hidden=!result||!saveResult||result.blob.size>48*1024*1024;cancel.hidden=!abort;meter.hidden=!abort;}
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
    automatic.className='primary';render.className='primary';
    const options=mk('details');options.className='source-box';
    options.append(mk('summary','Настроить вручную'),refreshButton,label('Выбрать сцену',assetSelect),add,label('Переходы',transition),label('Звук исходных видео',sound),label('Громкость музыки',musicVolume),label('Затухание звука',fade),mk('p','До 35 сцен, 5 минут и 640 МБ. Без платных запросов.'));
    const qualityRow=label('Качество экспорта',quality);
    container.append(head,hint,repairInput,repairButton,file,pick,label('Музыкальная дорожка',musicSelect),automatic,status,scenes,options,qualityRow,formatHint,render,cancel,meter,preview,download,coverDownload,rawDownload,save);
    global.addEventListener('pagehide',()=>{abort?.abort();for(const url of [resultUrl,coverUrl,rawUrl])if(url)URL.revokeObjectURL(url);},{once:true});
    draw();refresh();return {refresh,refreshAssets:refresh,loadSequence,cancel:()=>abort?.abort()};
  }
  global.VeliaMediaEditor={mount,plan,normalizeClip,alphaAt,fit,dimensions,mimeChoice,mimeCandidates,outputName,captionLayout,prepareSequence,detectOnsets,analyzeMusic,chapterLayout,musicClipPlan,autoPlan,autoAssets,exportMontage};
})(globalThis);

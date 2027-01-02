/* Private studio: local, lossless H.264/AAC MP4 container repair. No model calls. */
(function(root){
  'use strict';
  const MAX=280*1024*1024, MAX_MEMORY=160*1024*1024;
  const checkAbort=signal=>{if(signal?.aborted)throw new DOMException('Обработка отменена.','AbortError');};
  async function targetFor(V, blob){
    // Large files stay on the device's origin-private disk rather than doubling JS heap.
    if(root.navigator?.storage?.getDirectory){
      let dir,name,handle,writer;
      try{
        const base=await root.navigator.storage.getDirectory();
        dir=await base.getDirectoryHandle('velia-mp4-repair-v1',{create:true});
        // Clean only abandoned repair outputs, with a day-long download grace period.
        try{for await(const [old,entry] of dir.entries()){
          if(entry.kind==='file'&&/^[a-f0-9-]{36}\.mp4$/.test(old)){
            const f=await entry.getFile();if(Date.now()-f.lastModified>86400000)await dir.removeEntry(old).catch(()=>{});
          }
        }}catch{}
        name=(root.crypto.randomUUID())+'.mp4';
        handle=await dir.getFileHandle(name,{create:true});writer=await handle.createWritable();
        const stream=new WritableStream({
          async write(c){if(c.position<0||c.position+c.data.byteLength>MAX)throw Error('Ролик превышает 280 МБ.');await writer.write(c);},
          async close(){await writer.close();},
          async abort(){await writer.abort().catch(()=>{});}
        });
        const cleanup=async()=>{await writer.abort().catch(()=>{});await dir.removeEntry(name).catch(()=>{});};
        return {target:new V.StreamTarget(stream,{chunked:true,chunkSize:1024*1024}),async result(){const file=await handle.getFile();return file.slice(0,file.size,'video/mp4');},cleanup};
      }catch{if(writer)await writer.abort().catch(()=>{});if(dir&&name)await dir.removeEntry(name).catch(()=>{});}
    }
    if(blob.size>MAX_MEMORY)throw Error('Для большого MP4 нужно свободное локальное хранилище браузера или компьютер.');
    const target=new V.BufferTarget();
    return {target,async result(){return new Blob([target.buffer],{type:'video/mp4'});},cleanup:async()=>{}};
  }
  function checkDuration(duration,expected,label){
    if(!Number.isFinite(duration)||duration<.2||duration>302)throw Error('Неверная длительность '+label+'.');
    if(Number.isFinite(expected)&&Math.abs(duration-expected)>Math.max(.75,Math.min(1.5,expected*.025)))throw Error('Запись неполная: '+label+' '+duration.toFixed(1)+' с из '+expected.toFixed(1)+' с. Повтори экспорт без новых генераций.');
  }
  async function repair(blob,{expected=null,requireAudio=false,signal,progress}={}){
    const V=typeof VeliaMp4Vendor!=='undefined'?VeliaMp4Vendor:root.VeliaMp4Vendor;
    if(!V)throw Error('Модуль исправления MP4 недоступен. Обнови студию.');
    if(!(blob instanceof Blob)||blob.size<32||blob.size>MAX)throw Error('Выбери MP4 до 280 МБ.');
    const header=new Uint8Array(await blob.slice(0,12).arrayBuffer());
    if(String.fromCharCode(...header.slice(4,8))!=='ftyp')throw Error('Поддерживается только MP4.');
    checkAbort(signal);
    const input=new V.Input({source:new V.BlobSource(blob),formats:[V.MP4]});
    let target,output,done=false,onAbort;
    try{
      const videos=await input.getVideoTracks(),audios=await input.getAudioTracks();
      if(videos.length!==1||audios.length>1||requireAudio&&audios.length!==1||(await input.getTracks()).length!==videos.length+audios.length)throw Error('Нужна одна видеодорожка и не более одной аудиодорожки.');
      const video=videos[0],audio=audios[0],vc=await video.getCodec(),ac=audio?await audio.getCodec():null;
      if(vc!=='avc'||audio&&ac!=='aac')throw Error('Исправление рассчитано на MP4 H.264/AAC, без перекодирования.');
      const vd=await video.getDecoderConfig(),ad=audio?await audio.getDecoderConfig():null;
      if(!vd||audio&&!ad)throw Error('Не удалось прочитать параметры MP4.');
      checkAbort(signal);
      target=await targetFor(V,blob);
      // An ordinary non-fragmented MP4, with a complete sample table and moov.
      output=new V.Output({format:new V.Mp4OutputFormat({fastStart:false}),target:target.target});
      const vs=new V.EncodedVideoPacketSource(vc),as=audio?new V.EncodedAudioPacketSource(ac):null;
      output.addVideoTrack(vs,{rotation:await video.getRotation(),flip:await video.getFlip()});
      if(as)output.addAudioTrack(as);
      onAbort=()=>{void output.cancel().catch(()=>{});};signal?.addEventListener('abort',onAbort,{once:true});
      checkAbort(signal);await output.start();
      let bytes=0;
      async function copy(track,source,config){
        let first=true,start=Infinity,end=-Infinity,count=0;
        const sink=new V.EncodedPacketSink(track);
        for await(const packet of sink.packets()){
          checkAbort(signal);
          if(!Number.isFinite(packet.timestamp)||!Number.isFinite(packet.duration)||packet.timestamp>302||packet.timestamp< -5||packet.duration<0||++count>30000)throw Error('Некорректные метки времени MP4.');
          start=Math.min(start,packet.timestamp);end=Math.max(end,packet.timestamp+packet.duration);bytes+=packet.data.byteLength;
          if(bytes>MAX)throw Error('Ролик превышает 280 МБ.');
          await source.add(packet,first?{decoderConfig:config}:undefined);first=false;
          progress?.(Math.min(.99,bytes/blob.size));
        }
        source.close();
        if(!count||!Number.isFinite(end-start))throw Error('Пустая дорожка MP4.');
        return {duration:end-Math.max(0,start),start,end,count};
      }
      const [v,a]=await Promise.all([copy(video,vs,vd),audio?copy(audio,as,ad):Promise.resolve(null)]);
      checkDuration(v.duration,expected,'видео');
      if(a){checkDuration(a.duration,expected,'аудио');if(Math.abs(a.end-v.end)>1.5)throw Error('Аудио и видео имеют разную длительность.');}
      await output.finalize();checkAbort(signal);
      const repaired=await target.result();
      if(!repaired.size||repaired.size>MAX)throw Error('Не удалось сохранить MP4.');
      const verified=new V.Input({source:new V.BlobSource(repaired),formats:[V.MP4]});
      try{
        const outVideo=await verified.getPrimaryVideoTrack(),outAudio=await verified.getPrimaryAudioTrack();
        if(!outVideo||Boolean(outAudio)!==Boolean(audio)||await outVideo.getCodec()!=='avc'||outAudio&&await outAudio.getCodec()!=='aac')throw Error('Проверка дорожек MP4 не пройдена.');
        const duration=await verified.computeDuration();
        checkDuration(duration,expected??Math.max(v.end,a?.end??0),'готового файла');
        const [endV,endA]=await Promise.all([new V.EncodedPacketSink(outVideo).getPacket(Infinity),outAudio?new V.EncodedPacketSink(outAudio).getPacket(Infinity):Promise.resolve(null)]);
        if(!endV||endV.timestamp+endV.duration<v.end-1||a&&(!endA||endA.timestamp+endA.duration<a.end-1))throw Error('Конец готового файла недоступен.');
        done=true;progress?.(1);return {blob:repaired,duration,videoDuration:v.duration,audioDuration:a?.duration??null,cleanup:target.cleanup};
      }finally{verified.dispose();}
    }finally{
      signal?.removeEventListener('abort',onAbort);
      if(!done){if(output&&output.state!=='finalized')await output.cancel().catch(()=>{});await target?.cleanup();}
      input.dispose();
    }
  }
  root.VeliaMediaRemux={repair,checkDuration};
})(globalThis);

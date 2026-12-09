export const liveTurnSupported=()=>typeof globalThis.Worker==='function'
 &&typeof globalThis.AudioWorkletNode==='function'
 &&typeof (globalThis.AudioContext||globalThis.webkitAudioContext)==='function';

// Only sustained speech can start a turn. New speech invalidates any old score.
export function createEndpointPolicy(){
 let streak=0, heard=false, quiet=0, scored=0, confirmed=false;
 return {
   push(p){
     if(p>=.55){if(++streak>=3)heard=true;}else streak=0;
     if(p>=.35){quiet=0;scored=0;confirmed=false;}else if(heard)quiet++;
     if(!heard)return 'wait';
     if(quiet>=46||(confirmed&&quiet>=25))return 'end';
     if((quiet>=12&&scored===0)||(quiet>=25&&scored===1)){scored++;return 'score';}
     return 'wait';
   },
   get quietMs(){return quiet*32;},
   score(p){confirmed=Number.isFinite(p)&&p>=.72;},
 };
}
export function createLiveTurnCapture({
 onReady,onEnd,onFailure,
 makeContext=()=>new (globalThis.AudioContext||globalThis.webkitAudioContext)(),
 makeWorker=()=>new Worker('/web/voice-turn-worker.mjs',{type:'module'}),
 makeWorklet=context=>new AudioWorkletNode(context,'velia-voice-frames',{
   numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],
 }),
 setTimer=setTimeout,clearTimer=clearTimeout,
}){
 let worker=null,ctx=null,source=null,node=null,timeout=null,frameTimeout=null;
 let closed=false,localReady=false,runtimeReady=false,ready=false,nextTurn=0,current=null;
 const safe=fn=>{try{fn();}catch{}};
 function detach(){
   const turn=current;current=null;
   clearTimer(frameTimeout);frameTimeout=null;
   if(node){
     node.port.onmessage=null;node.onprocessorerror=null;
     safe(()=>node.port.close());safe(()=>node.disconnect());node=null;
   }
   if(source){safe(()=>source.disconnect());source=null;}
   if(turn&&worker)safe(()=>worker.postMessage({type:'stop',turn:turn.id}));
 }
 function close(){
   if(closed)return;
   closed=true;ready=false;clearTimer(timeout);timeout=null;detach();
   if(worker){safe(()=>worker.terminate());worker=null;}
   if(ctx){safe(()=>{void ctx.close().catch(()=>{});});ctx=null;}
 }
 function fail(){if(!closed){close();onFailure();}}
 function maybeReady(){
   if(closed||ready||!runtimeReady||!localReady)return;
   ready=true;clearTimer(timeout);timeout=null;onReady();
 }
 function watchProgress(){clearTimer(frameTimeout);frameTimeout=setTimer(fail,3500);}
 function warm(){
   if(ctx||closed)return;
   try{
     ctx=makeContext();worker=makeWorker();
     if(!ctx.audioWorklet){fail();return;}
     worker.onmessage=({data})=>{
       if(closed)return;
       if(data?.type==='ready'){runtimeReady=true;maybeReady();return;}
       if(data?.type==='failure'&&(!data.turn||data.turn===current?.id)){fail();return;}
       if(!current||data?.turn!==current.id)return;
       if(data.type==='progress'){watchProgress();return;}
       // Do not submit a stale pause while newer microphone frames are queued.
       if(data.type!=='endpoint'||current.seq<1||data.seq!==current.seq)return;
       const quietMs=data.quiet_ms;
       if(!Number.isInteger(quietMs)||quietMs<800||quietMs>1500)return;
       detach();onEnd(quietMs);
     };
     worker.onerror=fail;
     timeout=setTimer(fail,12000);
     worker.postMessage({type:'warm'});
     void Promise.all([ctx.resume(),ctx.audioWorklet.addModule('/web/voice-turn-worklet.mjs')])
       .then(()=>{if(!closed){localReady=true;maybeReady();}}).catch(fail);
   }catch{fail();}
 }
 function attach(stream){
   if(closed||!ready)return;
   detach();const state={id:++nextTurn,seq:0};current=state;
   try{
     worker.postMessage({type:'start',turn:state.id});
     source=ctx.createMediaStreamSource(stream);node=makeWorklet(ctx);
     node.onprocessorerror=fail;watchProgress();
     node.port.onmessage=({data:frame})=>{
       if(closed||current!==state||!(frame instanceof Float32Array)||frame.length!==512)return;
       try{worker.postMessage({type:'frame',turn:state.id,seq:++state.seq,frame},[frame.buffer]);}
       catch{fail();}
     };
     // Connecting keeps the worklet alive, but it emits only silent output.
     source.connect(node);node.connect(ctx.destination);
   }catch{fail();}
 }
 return {warm,attach,detach,close,get ready(){return ready;}};
}

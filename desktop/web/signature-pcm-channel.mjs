// A persistent owner-scoped socket transports already-created jobs. If it
// disconnects, the same job resumes via HTTP from the last received offset.
export function signaturePCMChannel({Socket=globalThis.WebSocket,location=globalThis.location}={}){
 let socket=null,opening=null,current=null;
 function close(){const old=socket;socket=null;opening=null;current?.fail();current=null;old?.close();}
 function open(){
  if(opening)return opening;
  opening=new Promise((resolve,reject)=>{
   if(!Socket){reject(Error('ws_unavailable'));return;}
   const url=new URL('/web-api/v1/voice-lab/pcm-channel',location.href);url.protocol=url.protocol==='https:'?'wss:':'ws:';
   const ws=new Socket(url.href,'velia-signature-v1');socket=ws;ws.binaryType='arraybuffer';
   const timer=setTimeout(()=>{reject(Error('ws_timeout'));if(socket===ws)close();},3000);
   ws.onopen=()=>{clearTimeout(timer);resolve(ws);};
   ws.onclose=ws.onerror=()=>{clearTimeout(timer);reject(Error('ws_closed'));if(socket===ws)close();};
   ws.onmessage=e=>{
    if(socket!==ws||!current)return;
    try{
     if(typeof e.data==='string'){
      const data=JSON.parse(e.data);
      if(data.type==='start'&&data.id===current.id)return;
      if(data.type==='end'&&data.id===current.id&&data.offset===current.offset()){current.done();return;}
      throw Error('invalid_pcm');
     }
     const bytes=new Uint8Array(e.data);
     if(!bytes.length||bytes.length%2)throw Error('invalid_pcm');
     current.push(bytes);
    }catch{close();}
   };
  });
  return opening;
 }
 return {prepare(){open().catch(()=>{});},close,async consume(id,offset,push,signal){
   if(current||signal?.aborted)throw Error('ws_busy');
   const ws=await open();
   if(signal?.aborted||ws!==socket)throw Error('ws_closed');
   return new Promise((resolve,reject)=>{
    let received=offset;
    const cleanup=()=>{clearTimeout(timer);signal?.removeEventListener('abort',abort);current=null;};
    const fail=()=>{cleanup();reject(Error('ws_closed'));};
    const abort=()=>close();
    const timer=setTimeout(()=>close(),240000);
    current={id,offset:()=>received,push(bytes){if(received+bytes.length>4*1024*1024)throw Error('invalid_pcm');push(bytes);received+=bytes.length;},done(){cleanup();resolve();},fail};
    signal?.addEventListener('abort',abort,{once:true});
    try{ws.send(JSON.stringify({id,offset}));}catch{close();}
   });
 }};
}

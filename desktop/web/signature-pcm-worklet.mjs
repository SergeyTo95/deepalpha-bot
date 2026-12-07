class SignaturePCMProcessor extends AudioWorkletProcessor {
 constructor(){super();this.queue=[];this.offset=0;this.done=false;this.playing=false;this.ended=false;
  this.port.onmessage=({data})=>{if(data.type==='push')this.queue.push(data.samples);else if(data.type==='finish')this.done=true;else if(data.type==='cancel'){this.queue=[];this.done=true;}};
 }
 process(_inputs,outputs){
  const out=outputs[0][0];if(!out)return true;out.fill(0);
  let n=0;
  while(n<out.length&&this.queue.length){
   const head=this.queue[0],take=Math.min(out.length-n,head.length-this.offset);
   out.set(head.subarray(this.offset,this.offset+take),n);n+=take;this.offset+=take;
   if(this.offset===head.length){this.queue.shift();this.offset=0;}
  }
  if(n&&!this.playing){this.playing=true;this.port.postMessage('playing');}
  if(!this.queue.length&&!this.done&&this.playing){this.playing=false;this.port.postMessage('buffering');}
  if(this.done&&!this.queue.length&&!this.ended){this.ended=true;this.port.postMessage('ended');return false;}
  return true;
 }
}
registerProcessor('velia-signature-pcm',SignaturePCMProcessor);

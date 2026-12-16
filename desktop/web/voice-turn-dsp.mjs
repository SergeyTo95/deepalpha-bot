// Whisper-compatible 80-bin log-mel frontend for the local turn classifier.
export const RATE = 16000, WINDOW = RATE * 8, FRAME = 512;
const N = 400, HOP = 160, BINS = 201, MEL = 80, TIME = 800, RADIX = 20;
const sq = x => x * x;
const hzToMel = hz => hz < 1000 ? hz * 0.015 : 15 + Math.log(hz / 1000) / (Math.log(6.4) / 27);
const melToHz = mel => mel < 15 ? mel / 0.015 : 1000 * Math.exp((mel - 15) * Math.log(6.4) / 27);
const centers = Array.from({length:MEL+2}, (_, i) => melToHz(i * hzToMel(RATE/2) / (MEL+1)));
const filters = Array.from({length:MEL},(_,i)=>{
  const lo=centers[i], center=centers[i+1], hi=centers[i+2];
  const from=Math.max(0,Math.ceil(lo*N/RATE)), to=Math.min(BINS-1,Math.floor(hi*N/RATE));
  const rates=[];
  for(let j=from;j<=to;j++){
    const hz=j*RATE/N;
    rates.push(Math.max(0,Math.min((hz-lo)/(center-lo),(hi-hz)/(hi-center)))*2/(hi-lo));
  }
  return {from,rates};
});
const hann = Float64Array.from({length:N},(_,i)=>0.5-0.5*Math.cos(2*Math.PI*i/N));
const cosine=Float64Array.from({length:N},(_,i)=>Math.cos(2*Math.PI*i/N));
const sine=Float64Array.from({length:N},(_,i)=>-Math.sin(2*Math.PI*i/N));

// Exact 400-point real transform, factored into two 20-point transforms.
function magnitudePower(windowed, re, im, out) {
  for(let n=0;n<RADIX;n++)for(let k=0;k<RADIX;k++){
    let a=0,b=0;
    for(let m=0;m<RADIX;m++){
      const v=windowed[n+RADIX*m], j=((k*m)%RADIX)*RADIX;
      a+=v*cosine[j];b+=v*sine[j];
    }
    re[n*RADIX+k]=a;im[n*RADIX+k]=b;
  }
  for(let k=0;k<BINS;k++){
    let a=0,b=0;
    for(let n=0;n<RADIX;n++){
      const j=(k*n)%N, i=n*RADIX+(k%RADIX), c=cosine[j], s=sine[j];
      a+=re[i]*c-im[i]*s;b+=re[i]*s+im[i]*c;
    }
    out[k]=sq(a)+sq(b);
  }
}
function reflect(idx) {
  return idx<0?-idx:idx>=WINDOW?2*(WINDOW-1)-idx:idx;
}
export function voiceFeatures(input) {
  const tail=input.subarray(Math.max(0,input.length-WINDOW));
  const samples=new Float32Array(WINDOW);
  const padding=WINDOW-tail.length;
  samples.set(tail,padding);
  let mean=0, variance=0;
  for(const v of samples)mean+=v;
  mean/=WINDOW;
  for(const v of samples)variance+=sq(v-mean);
  const scale=1/Math.sqrt(variance/WINDOW+1e-7);
  for(let i=0;i<WINDOW;i++)samples[i]=(samples[i]-mean)*scale;

  const values=new Float32Array(MEL*TIME), windowed=new Float64Array(N);
  const re=new Float64Array(N), im=new Float64Array(N), power=new Float64Array(BINS);
  let max=-Infinity;
  function write(frame){
    for(let m=0;m<MEL;m++){
      const {from,rates}=filters[m];let sum=0;
      for(let j=0;j<rates.length;j++)sum+=power[from+j]*rates[j];
      const value=Math.log10(Math.max(1e-10,sum));
      values[m*TIME+frame]=value;max=Math.max(max,value);
    }
  }
  // Every full window in left padding is the same after normalization.
  // Reuse its exact spectrum, including the reflected first frame.
  let frame=0;
  const prefix=padding>N/2?Math.min(TIME,1+Math.floor((padding-N/2)/HOP)):0;
  if(prefix){
    for(let k=0;k<N;k++)windowed[k]=samples[0]*hann[k];
    magnitudePower(windowed,re,im,power);write(0);
    for(let m=0;m<MEL;m++)values.fill(values[m*TIME],m*TIME+1,m*TIME+prefix);
    frame=prefix;
  }
  for(;frame<TIME;frame++){
    const start=frame*HOP-N/2;
    for(let k=0;k<N;k++)windowed[k]=samples[reflect(start+k)]*hann[k];
    magnitudePower(windowed,re,im,power);write(frame);
  }
  for(let i=0;i<values.length;i++)values[i]=(Math.max(values[i],max-8)+4)/4;
  return values;
}

// Require multiple consecutive speech frames so a click isn't a model input.
export function lastSpeechFrame(probabilities) {
  let streak=0, last=-1;
  for(let i=0;i<probabilities.length;i++){
    if(probabilities[i]>=0.55){if(++streak>=3)last=i;}
    else streak=0;
  }
  return last;
}

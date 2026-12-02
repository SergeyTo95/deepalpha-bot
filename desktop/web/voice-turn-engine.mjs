import {RATE,WINDOW,FRAME,voiceFeatures,lastSpeechFrame} from './voice-turn-dsp.mjs';

export function createTurnEngine(ort, speech, turn) {
  const tensor=(type,data,dims)=>new ort.Tensor(type,data,dims);
  const sampleRate=tensor('int64',BigInt64Array.of(BigInt(RATE)),[]);
  return async function analyze(samples) {
    if(!(samples instanceof Float32Array)||samples.length<FRAME*3||samples.length>WINDOW)return null;
    let state=tensor('float32',new Float32Array(256),[2,1,128]);
    const chunk=new Float32Array(64+FRAME), probabilities=[];
    for(let start=0;start<samples.length;start+=FRAME){
      chunk.fill(0,64);chunk.set(samples.subarray(start,start+FRAME),64);
      const result=await speech.run({input:tensor('float32',chunk,[1,chunk.length]),state,sr:sampleRate});
      probabilities.push(result.output.data[0]);state=result.stateN;
      chunk.copyWithin(0,FRAME);
    }
    const frame=lastSpeechFrame(probabilities);
    if(frame<0)return null;
    const speechEnd=Math.min(samples.length,(frame+1)*FRAME);
    const quietMs=Math.round((samples.length-speechEnd)*1000/RATE);
    // Evaluate at a bounded pause, not after the speaker has waited to tap Send.
    const end=Math.min(samples.length,speechEnd+Math.round(.32*RATE));
    const features=voiceFeatures(samples.subarray(0,end));
    const result=await turn.run({input_features:tensor('float32',features,[1,80,800])});
    const probability=result[turn.outputNames[0]]?.data[0];
    return Number.isFinite(probability)&&probability>=0&&probability<=1
      ? {quiet_ms:quietMs,complete_pct:Math.round(probability*100)}:null;
  };
}

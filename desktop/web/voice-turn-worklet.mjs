// Resample the microphone to 16 kHz in 32 ms frames, with silent output.
class VeliaVoiceFrames extends AudioWorkletProcessor {
  constructor(){
    super();this.phase=0;this.count=0;this.total=0;this.cursor=0;
    this.frame=new Float32Array(512);
  }
  process(inputs){
    const audio=inputs[0]?.[0];
    if(!audio||sampleRate<16000)return true;
    for(const sample of audio){
      this.total+=sample;this.count++;this.phase+=16000;
      if(this.phase<sampleRate)continue;
      this.phase-=sampleRate;this.frame[this.cursor++]=this.total/this.count;
      this.count=0;this.total=0;
      if(this.cursor===512){
        this.port.postMessage(this.frame,[this.frame.buffer]);this.cursor=0;
        this.frame=new Float32Array(512);
      }
    }
    return true;
  }
}
registerProcessor('velia-voice-frames',VeliaVoiceFrames);

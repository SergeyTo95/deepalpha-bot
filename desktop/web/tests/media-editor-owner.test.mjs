import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const script=readFileSync(new URL('../media-editor-owner.js',import.meta.url),'utf8');
const ctx=vm.createContext({Blob});
new vm.Script(script).runInContext(ctx);
const editor=ctx.VeliaMediaEditor;
test('montage preserves scene order and bounds total duration',()=>{
  const p=editor.plan([{duration:10,start:2,end:7,caption:'Example'},{duration:15,start:0,end:6}],{transition:'fade',videoVolume:2,musicVolume:.3,fade:3});
  assert.equal(p.total,11);
  assert.equal(p.timeline[1].offset,5);
  assert.equal(p.timeline[0].caption,'Example');
  assert.equal(p.videoVolume,1);
  assert.equal(p.musicVolume,.3);
  assert.equal(p.fade,3);
  assert.throws(()=>editor.plan([{duration:301,start:0,end:301}]),/пятью минутами/);
  assert.throws(()=>editor.plan([]));
  assert.throws(()=>editor.plan(Array.from({length:36},()=>({duration:1}))));
});
test('actual scene edge fade and framing',()=>{
  const p=editor.plan([{duration:3},{duration:3}],{transition:'fade'});
  const [a,b]=p.timeline;
  assert.equal(editor.alphaAt(a,0),1);assert.equal(editor.alphaAt(a,3),0);
  assert.equal(editor.alphaAt(b,0),0);assert.equal(editor.alphaAt(b,3),1);
  assert.equal(editor.alphaAt(b,.35),1);
  const f=editor.fit(720,1280,1280,720);
  assert.equal(f.h,720);assert.equal(f.x,(1280-f.w)/2);
});
test('export MIME is accurate, no unsupported format fallback claim',()=>{
  assert.equal(editor.mimeChoice({isTypeSupported:()=>true}),'video/mp4;codecs=avc1.420028,mp4a.40.2');
  assert.equal(editor.mimeChoice({isTypeSupported:x=>x==='video/mp4'}),'');
  assert.equal(editor.mimeChoice({isTypeSupported:x=>x==='video/webm;codecs=vp8,opus'}),'video/webm;codecs=vp8,opus');
  assert.equal(editor.mimeChoice({isTypeSupported:()=>false}),'');
  assert.match(editor.outputName('video/mp4'),/mp4$/);
  assert.match(editor.outputName('video/webm;codecs=vp8'),/webm$/);
});
test('editor invokes browser local recorder and audio mix rather than inference',()=>{
  assert.match(script,/canvas.captureStream\(25\)/);
  assert.match(script,/createMediaStreamDestination\(\)/);
  assert.match(script,/new MediaRecorder\(/);
  assert.doesNotMatch(script,/fetch\(|XMLHttpRequest|https?:\/\//);
});

test('portrait and landscape exports preserve selected HD or Full HD dimensions',()=>{
  for(const [aspectRatio,resolution,w,h] of [['9:16','1080p',1080,1920],['9:16','720p',720,1280],['16:9','1080p',1920,1080],['16:9','720p',1280,720]]){
    const d=editor.dimensions({aspectRatio,resolution});assert.equal(d.width,w);assert.equal(d.height,h);
  }
});
test('auto montage uses local onset data and trims near cuts without changing captions/order',()=>{
  const rate=4000,samples=new Float32Array(rate*4);
  for(const time of [.5,1,1.5,2,2.5,3])samples.fill(.8,time*rate,time*rate+100);
  const beats=editor.detectOnsets(samples,rate);assert.ok(beats.length>=5);
  const a=editor.autoPlan([{duration:3,start:0,end:1.9,caption:'one'},{duration:3,start:0,end:1.2,caption:'two'}],beats,4);
  assert.equal(a.matched,1);assert.ok(Math.abs(a.clips[0].end-2)<.1);assert.equal(a.clips[1].caption,'two');assert.equal(a.clips[1].end,1.2);
  assert.equal(editor.autoPlan([{duration:3}],[],0).matched,0);
});

test('auto selection follows linked video variants and prefers explicitly imported clips',()=>{
 const a={id:'stored1',kind:'video',created:2,meta:{assetId:'origin'}},b={id:'stored2',kind:'video',created:3,meta:{assetId:'child',variantOf:'origin'}},c={id:'unrelated',kind:'image',created:1};
 assert.equal(Array.from(editor.autoAssets([b,c,a]),x=>x.id).join(','),'stored1,stored2');
 assert.equal(Array.from(editor.autoAssets([b,c,a],[c]),x=>x.id).join(','),'unrelated');
 assert.equal(Array.from(editor.autoAssets([a,c]),x=>x.id).join(','),'unrelated,stored1');
});

test('portrait captions are resolution proportional and above bottom overlays',()=>{
  for(const lines of [1,2,4,8]){
    const hd=editor.captionLayout(720,1280,lines), fhd=editor.captionLayout(1080,1920,lines);
    for(const [box,w,h] of [[hd,720,1280],[fhd,1080,1920]]){
      assert.ok(box.y>=0&&box.y+box.h<=h*.65);
      assert.ok(box.textY+(Math.min(4,lines)-1)*box.lineHeight<box.y+box.h);
      assert.ok(box.x>0&&box.x+box.w<w);
    }
    for(const key of ['font','lineHeight','h','y','textX','textY'])assert.ok(Math.abs(fhd[key]-hd[key]*1.5)<.0001);
  }
  const old=editor.captionLayout(1280,720,1);
  assert.equal(old.font,28);assert.equal(old.y,626);assert.equal(old.h,56);
});

test('film handoff decodes every asset, preserves order and enforces real duration',async()=>{
  const entries=[
    {kind:'video',name:'second',blob:new Blob(['video'],{type:'video/mp4'}),start:1,end:4,caption:'First'},
    {kind:'image',name:'first',blob:new Blob(['image'],{type:'image/png'}),end:3,caption:'Second'}
  ];let opens=0,cleaned=0;
  const open=async()=>{opens++;return {duration:6,cleanup(){cleaned++;}};};
  const result=await editor.prepareSequence(entries,open);
  assert.equal(Array.from(result,c=>c.name).join(','),'second,first');
  assert.equal(editor.plan(result).total,6);assert.equal(opens,2);assert.equal(cleaned,2);
  assert.equal(result[0].caption,'First');
  await assert.rejects(editor.prepareSequence([{...entries[0],end:7}],open),/длительность/);
  await assert.rejects(editor.prepareSequence([{...entries[0],kind:'music'}],open),/Недоступный/);
  await assert.rejects(editor.prepareSequence(Array(36).fill(entries[0]),open),/35 сцен/);
  assert.equal(cleaned,3);
  assert.equal(entries[0].duration,undefined);
});

test('cover is a separate PNG capture of the first composed frame, before recording',()=>{
  const draw=script.indexOf('drawFrame(ctx,canvas,records[0],timeline.timeline[0],0)');
  const cover=script.indexOf('const cover=await firstFrameCover(canvas)');
  const stream=script.indexOf('videoStream=canvas.captureStream(25)');
  assert.ok(draw>=0&&draw<cover&&cover<stream);
  assert.match(script,/coverDownload.download='velia-cover.png'/);
  assert.match(script,/coverDownload.hidden=!coverUrl/);
  assert.match(script,/canvas.toBlob.*'image\/png'/);
});

test('music clip keeps exact excerpt length and aligns transitions within available footage',()=>{
  const clips=Array.from({length:4},(_,i)=>({duration:10,start:0,end:10,name:String(i)}));
  const result=editor.musicClipPlan(clips,{length:30,beats:[7.2,15.1,22.8]});
  assert.equal(result.total,30);
  assert.equal(result.matched,3);
  assert.equal(editor.plan(result.clips).total,30);
  assert.deepEqual(Array.from(result.clips,x=>x.name),['0','1','2','3']);
  assert.ok(Math.abs(result.clips[0].end-7.2)<.0001);
  assert.ok(result.clips.every(x=>x.end<=10&&x.end>=.25));
  const partial=editor.musicClipPlan(clips.slice(0,2),{length:30,beats:[9.8]});
  assert.equal(partial.total,20);assert.equal(editor.plan(partial.clips).total,20);
  assert.throws(()=>editor.musicClipPlan(clips,{length:301,beats:[]}));
  const short=editor.musicClipPlan(clips.slice(0,2),{length:5.55,beats:[]});
  assert.ok(Math.abs(editor.plan(short.clips).total-5.55)<.001);
});

test('whole track chapters stay inside the model limits and cover the whole song',()=>{
 for(const seconds of [5,45,45.1,61,179.33,299.99,300]){
  const chapters=Array.from(editor.chapterLayout(seconds));
  assert.ok(chapters.length<=7);
  assert.equal(chapters[0].start,0);assert.equal(chapters.at(-1).end,seconds);
  for(const [i,c] of chapters.entries()){
   assert.ok(c.shots>=2&&c.shots<=5);assert.ok(c.end-c.start<=45.000001);
   if(i)assert.equal(c.start,chapters[i-1].end);
  }
  const n=chapters.reduce((s,c)=>s+c.shots,0);
  assert.ok(n<=35&&n*10>=seconds);
  const result=editor.musicClipPlan(Array.from({length:n},(_,i)=>({duration:10,start:0,end:10,name:String(i)})),{length:seconds,beats:Array.from({length:Math.floor(seconds*2)},(_,i)=>i*.5)});
  assert.ok(Math.abs(editor.plan(result.clips).total-seconds)<.00001);
  assert.equal(result.clips.length,n);
 }
});
test('long recorder uses only current and next decoder and the soundtrack clock',()=>{
 assert.match(script,/preload\(0\);await pendingRecords.get\(0\);preload\(1\)/);
 assert.match(script,/release\(r\);records\[i\]=null;preload\(i\+2\)/);
 assert.match(script,/audio\.node\.currentTime-musicOffset-item\.offset/);
 assert.match(script,/duration.*target==="full"/);
});

test('five-minute music export follows the original audio clock and releases completed video decoders',async()=>{
 let now=0,playingAudio=null,activeVideos=0,peakVideos=0,videoPlays=0,recorderStops=0,progress=0;
 const urlFiles=new Map();let key=0;
 const URL={createObjectURL(blob){const url='local:'+ ++key;urlFiles.set(url,blob);return url;},revokeObjectURL(url){urlFiles.delete(url);}};
 class Media extends EventTarget{
  constructor(kind){super();this.kind=kind;this.readyState=4;this.duration=kind==='audio'?300:10;this.currentTime=0;this.videoWidth=720;this.videoHeight=1280;}
  set src(url){this.url=url;if(this.kind==='video'){activeVideos++;peakVideos=Math.max(peakVideos,activeVideos);}
   queueMicrotask(()=>this.dispatchEvent(new Event('loadedmetadata')));}
  removeAttribute(){if(this.url&&this.kind==='video')activeVideos--;this.url=null;}
  load(){}
  async play(){if(this.kind==='audio')playingAudio=this;else videoPlays++;}
  pause(){if(this.kind==='audio')playingAudio=null;}
  get ended(){return this.kind==='audio'&&this.currentTime>=this.duration;}
 }
 const track=()=>({stop(){}});
 class Stream{constructor(tracks=[]){this.tracks=tracks;}getTracks(){return this.tracks;}getVideoTracks(){return this.tracks;}getAudioTracks(){return this.tracks;}}
 class Canvas{getContext(){return {fillRect(){},drawImage(){}};}toBlob(fn){fn(new Blob(['cover'],{type:'image/png'}));}captureStream(){return new Stream([track()]);}}
 class Recorder{
   static isTypeSupported(type){return type.startsWith('video/webm');}
   constructor(stream,opts){this.mimeType=opts.mimeType;this.state='inactive';}
   start(){this.state='recording';}
   stop(){this.state='inactive';recorderStops++;this.ondataavailable?.({data:new Blob(['movie'])});this.onstop?.();}
 }
 const document=Object.assign(new EventTarget(),{hidden:false,createElement(tag){return tag==='canvas'?new Canvas():new Media(tag);}});
 const gain=()=>({gain:{value:1},connect(){},disconnect(){}});
 const ac={state:'running',async resume(){},async close(){this.state='closed';},createMediaStreamDestination(){return {stream:new Stream([track()])};},createGain:gain,createMediaElementSource:gain};
 const browser=vm.createContext({Blob,URL,document,HTMLCanvasElement:Canvas,MediaRecorder:Recorder,MediaStream:Stream,AbortController,DOMException,
  setTimeout,clearTimeout,performance:{now:()=>now},requestAnimationFrame(fn){return setImmediate(()=>{now+=100;if(playingAudio)playingAudio.currentTime=Math.min(300,now/1000);fn(now);});},cancelAnimationFrame:clearImmediate});
 new vm.Script(script).runInContext(browser);
 const source=Array.from({length:34},(_,i)=>({kind:'video',name:'shot '+i,duration:10,start:0,end:10,blob:new Blob(['fixture '+i],{type:'video/mp4'})}));
 const analysis={length:300,beats:Array.from({length:299},(_,i)=>i+1),full:true}, adjusted=browser.VeliaMediaEditor.musicClipPlan(source,analysis);
 const output=await browser.VeliaMediaEditor.exportMontage(adjusted.clips,{kind:'music',blob:new Blob(['audio fixture'],{type:'audio/wav'})},{musicLoop:false,videoVolume:0,musicVolume:1,fade:0,resolution:'1080p',aspectRatio:'9:16'},{audioContext:ac,progress:v=>{progress=v;}});
 assert.equal(output.meta.duration,300);assert.equal(output.meta.width,1080);assert.equal(output.meta.height,1920);
 assert.equal(recorderStops,1);assert.equal(videoPlays,34);assert.ok(peakVideos<=2);assert.equal(activeVideos,0);assert.equal(urlFiles.size,0);assert.equal(progress,1);
});

test('full-length handoff validates footage longer than final duration before rhythm trimming',async()=>{
 const entries=Array.from({length:34},(_,i)=>({kind:'video',name:'shot '+i,blob:new Blob(['fixture'],{type:'video/mp4'})}));
 const open=async()=>({duration:10,cleanup(){}});
 await assert.rejects(editor.prepareSequence(entries,open),/пятью минутами/);
 const source=await editor.prepareSequence(entries,open,true);
 assert.equal(source.length,34);
 const adjusted=editor.musicClipPlan(source,{length:300,beats:[],full:true});
 assert.ok(Math.abs(editor.plan(adjusted.clips).total-300)<.00001);
});

test('smart transitions preserve exact timeline with alternating beat cuts and soft frame blends',()=>{
 const clips=[{duration:10,beatCut:true},{duration:10,beatCut:true},{duration:10,beatCut:false},{duration:10}];
 const p=editor.plan(clips,{transition:'smart'});
 assert.equal(p.total,40);assert.equal(p.timeline[1].blend,0);
 assert.ok(p.timeline[2].blend>0);assert.ok(p.timeline[3].blend>0);
 assert.equal(p.timeline[2].offset,20);assert.equal(editor.alphaAt(p.timeline[2],0),1);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import {spawnSync} from 'node:child_process';
const read=name=>fs.readFileSync(new URL('../'+name,import.meta.url),'utf8');
const ctx=vm.createContext({Blob,Uint8Array,ArrayBuffer,DataView,TextEncoder,TextDecoder,DOMException,console,setTimeout,clearTimeout,performance,WritableStream});
new vm.Script(read('media-remux-vendor.js')).runInContext(ctx);
new vm.Script(read('media-remux-owner.js')).runInContext(ctx);
const repair=ctx.VeliaMediaRemux.repair;
const ff=(program,args)=>{const result=spawnSync(program,args,{encoding:'utf8',timeout:60000});assert.equal(result.status,0,result.stderr);return result.stdout;};
const ffAvailable=['ffmpeg','ffprobe'].every(p=>spawnSync(p,['-version']).status===0);
test('reject truncated output and invalid files',async()=>{
  await assert.rejects(repair(new Blob(['bad file'],{type:'video/mp4'})),/280 МБ/);
  assert.throws(()=>ctx.VeliaMediaRemux.checkDuration(4,180,'видео'),/Запись неполная/);
});
test('remux a three-minute fragmented H264/AAC file without losing any encoded samples',{skip:!ffAvailable},async()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'velia-remux-'));
  try{
    const f=path.join(dir,'fragmented.mp4'),out=path.join(dir,'flat.mp4');
    ff('ffmpeg',['-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x96:rate=10','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','180','-c:v','libx264','-preset','ultrafast','-g','40','-c:a','aac','-b:a','64k','-movflags','+empty_moov+frag_keyframe+default_base_moof','-y',f]);
    const blob=new Blob([fs.readFileSync(f)],{type:'video/mp4'});
    const fixed=await repair(blob,{expected:180,requireAudio:true});
    try{
      assert.ok(Math.abs(fixed.duration-180)<.1);assert.ok(Math.abs(fixed.videoDuration-180)<.1);assert.ok(Math.abs(fixed.audioDuration-180)<.1);
      fs.writeFileSync(out,Buffer.from(await fixed.blob.arrayBuffer()));
      const info=JSON.parse(ff('ffprobe',['-v','error','-show_entries','format=duration:stream=codec_name,duration,nb_frames','-of','json',out]));
      assert.deepEqual(info.streams.map(s=>s.codec_name),['h264','aac']);
      assert.ok(Math.abs(Number(info.format.duration)-180)<.1);
      assert.equal(Number(info.streams[0].nb_frames),1800);
      const hash=p=>ff('ffmpeg',['-v','error','-i',p,'-map','0:v','-map','0:a','-c','copy','-f','streamhash','-hash','sha256','-']);
      assert.equal(hash(f),hash(out));
    }finally{await fixed.cleanup();}
    await assert.rejects(repair(blob,{expected:300,requireAudio:true}),/Запись неполная/);
    let data=new Uint8Array(blob.size+1024*1024),len=0,closed=false,removed=false;
    const writer={async write(c){assert.equal(c.type,'write');data.set(c.data,c.position);len=Math.max(len,c.position+c.data.length);},async close(){closed=true;},async abort(){}};
    const handle={async createWritable(){return writer;},async getFile(){assert.ok(closed);return new Blob([data.subarray(0,len)],{type:'video/mp4'});}};
    const dirHandle={async getFileHandle(){return handle;},async removeEntry(){removed=true;},async *entries(){}};
    ctx.navigator={storage:{async getDirectory(){return {async getDirectoryHandle(){return dirHandle;}};}}};ctx.crypto={randomUUID:()=> '00000000-0000-4000-8000-000000000001'};
    const disk=await repair(blob,{expected:180,requireAudio:true});
    assert.ok(closed);assert.ok(Math.abs(disk.duration-180)<.1);assert.ok(!removed);
    await disk.cleanup();assert.ok(removed);delete ctx.navigator;delete ctx.crypto;
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});

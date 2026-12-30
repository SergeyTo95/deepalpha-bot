import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
const js=readFileSync(new URL('../media-workspace-owner.js',import.meta.url),'utf8');
const html=readFileSync(new URL('../media-studio-owner.html',import.meta.url),'utf8');
const context=vm.createContext({Blob,Map,Set,Date,URL});
new vm.Script(js).runInContext(context);
const api=context.VeliaMediaWorkspace;
const toJSON=x=>JSON.parse(JSON.stringify(x));
test('private studio keeps generation settings but never source image or API secrets',()=>{
  const input={request_id:'unique',model:'pvideo',prompt:'A fictional garden',duration:10,resolution:'720p',fps:24,
    source_image:'data:image/png;base64,x',api_key:'secret',scene_audio:true,lyrics:'original text',lyrics_original:true,instruments:['guitar']};
  const result=toJSON(api.metadata(input));
  assert.equal(result.sourceRequired,true);
  assert.equal(result.settings.prompt,input.prompt);
  assert.equal(result.settings.duration,10);
  assert.deepEqual(result.settings.instruments,['guitar']);
  for(const k of ['source_image','api_key','request_id'])assert.equal(k in result.settings,false);
});
test('workspace filters compatible media and merges current with saved assets',()=>{
  const jpg=new Blob(['fixture'],{type:'image/jpeg'}),mp4=new Blob(['fixture'],{type:'video/mp4'});
  const assets=api.mergeAssets([{id:'a',kind:'image',name:'now',blob:jpg}],
     [{id:'a',kind:'image',name:'old',blob:jpg},{id:'b',kind:'video',blob:mp4},{id:'c',kind:'music',blob:mp4}]);
  assert.equal(assets.length,2);assert.equal(assets[0].name,'now');
  assert.equal(api.extFor(mp4,'video'),'mp4');assert.equal(api.extFor(mp4,'music'),null);
  assert.equal(api.extFor(new Blob(['fixture'],{type:'video/webm;codecs=vp8'}),'video'),'webm');
});
test('main page keeps three creation tabs and four workspace destinations without automatic generation',()=>{
  assert.equal((html.match(/role="tab" /g)||[]).length,3);
  for(const pane of ['create','projects','director','montage']){
    assert.match(html,new RegExp('data-studio-pane="'+pane+'"'));
    assert.match(html,new RegExp('id="studio-pane-'+pane+'"'));
  }
  for(const module of ['projects','director','editor','workspace'])
    assert.match(html,new RegExp('/assets/media-'+module+'-owner\\.js" defer'));
  assert.match(html,/meta:globalThis\.VeliaMediaWorkspace\?\.metadata\(data\)/);
  assert.match(js,/lastFrame\(r.blob\)/);
  assert.doesNotMatch(js,/fetch\(|\.submit\(|requestSubmit\(/);
});

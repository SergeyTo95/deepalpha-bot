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
  const input={request_id:'unique',model:'pvideo',draft:true,prompt:'A fictional garden',duration:10,resolution:'720p',fps:24,
    source_image:'data:image/png;base64,x',api_key:'secret',scene_audio:true,lyrics:'original text',lyrics_original:true,instruments:['guitar']};
  const result=toJSON(api.metadata(input));
  assert.equal(result.sourceRequired,true);
  assert.equal(result.settings.prompt,input.prompt);
  assert.equal(result.settings.duration,10);assert.equal(result.settings.draft,true);
  assert.deepEqual(result.settings.instruments,['guitar']);
  for(const k of ['source_image','api_key','request_id'])assert.equal(k in result.settings,false);
});
test('reference metadata records only reupload need and transparent setting, never uploaded references',()=>{
  const data=toJSON(api.metadata({model:'pimage',reference_images:['data:image/webp;base64,SECRET'],transparent_background:true,aspect_ratio:'9:16'}));
  assert.equal(data.sourceRequired,true);assert.equal(data.settings.transparent_background,true);assert.equal(data.settings.aspect_ratio,'9:16');
  assert.equal(data.settings.reference_images,undefined);
  assert.doesNotMatch(JSON.stringify(data),/SECRET/);
});
test('workspace filters compatible media and merges current with saved assets',()=>{
  const jpg=new Blob(['fixture'],{type:'image/jpeg'}),mp4=new Blob(['fixture'],{type:'video/mp4'});
  const assets=api.mergeAssets([{id:'a',kind:'image',name:'now',blob:jpg}],
     [{id:'a',kind:'image',name:'old',blob:jpg},{id:'b',kind:'video',blob:mp4},{id:'c',kind:'music',blob:mp4}]);
  assert.equal(assets.length,2);assert.equal(assets[0].name,'now');
  assert.equal(api.extFor(mp4,'video'),'mp4');assert.equal(api.extFor(mp4,'music'),null);
  assert.equal(api.extFor(new Blob(['fixture'],{type:'video/webm;codecs=vp8'}),'video'),'webm');
});
test('main page keeps three creation tabs and five workspace destinations without unapproved generation',()=>{
  assert.equal((html.match(/role="tab" /g)||[]).length,3);
  for(const pane of ['create','projects','director','montage','mask']){
    assert.match(html,new RegExp('data-studio-pane="'+pane+'"'));
    assert.match(html,new RegExp('id="studio-pane-'+pane+'"'));
  }
  for(const module of ['projects','director','editor','mask','workspace'])
    assert.match(html,new RegExp('/assets/media-'+module+'-owner\\.js" defer'));
  assert.match(html,/\.\.\.\(globalThis\.VeliaMediaWorkspace\?\.metadata\(data\)/);
  assert.match(js,/lastFrame\(r.blob\)/);
  const repaint=js.slice(js.indexOf('    async function openRepaint('),js.indexOf('    const originalRender='));
  const mask=js.slice(js.indexOf('          runEdit:async data=>'),js.indexOf('    }catch(e){display(e.message')) ;
  assert.match(mask,/fetch\('\/web-api\/v1\/media-pilot',\{method:'POST'/);
  assert.equal((mask.match(/fetch\(/g)||[]).length,1);
  const film=js.slice(js.indexOf('          runFilm:async args=>'),js.indexOf('          onFilmMontage:'));
  assert.match(film,/VeliaMediaDirector.executeFilm/);assert.match(film,/busy=true/);
  assert.equal((film.match(/fetch\(/g)||[]).length,2);
  assert.doesNotMatch(js.replace(repaint,'').replace(mask,'').replace(film,''),/fetch\(|\.submit\(|requestSubmit\(/);
  assert.match(repaint,/fetch\('\/web-api\/v1\/media-pilot\/music-repaint\?digest=/);
  assert.match(repaint,/go.onclick=async/);
  assert.match(repaint,/consent.checked/);
  assert.match(repaint,/confirmed_reserve:cost.reserve/);
  assert.match(repaint,/saveResult\(/);
  assert.doesNotMatch(repaint,/results\.music\s*=/);
  assert.equal((repaint.match(/fetch\(/g)||[]).length,2);
});

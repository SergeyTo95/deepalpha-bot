import test from 'node:test';
import assert from 'node:assert/strict';
import {cinemaEnabled,cinemaPath,timecode,timeline,canRender,referenceKey,videoPreviewPath} from '../cinema-core.mjs';
const project={id:'film-1',revision:3,plan:{shots:[
  {id:'a',prompt:'scene one',render_duration_seconds:5,source_duration_seconds:12,first_frame_asset_id:'hero'},
  {id:'b',prompt:'scene two',render_duration_seconds:5,source_duration_seconds:3},
]},renders:{a:{status:'completed'}}};
test('Cinema only accepts explicit server access',()=>{
  assert.equal(cinemaEnabled({enabled:true}),false);
  assert.equal(cinemaEnabled({cinema:{enabled:'true'}}),false);
  assert.equal(cinemaEnabled({cinema:{enabled:true}}),true);
});
test('timeline uses actual render duration rather than script duration',()=>{
  const shots=timeline(project);
  assert.deepEqual(shots.map(s=>[s.start,s.end,s.status]),[[0,5,'completed'],[5,10,'planned']]);
  assert.equal(timecode(65),'01:05');
  assert.deepEqual(timeline(null),[]);
});
test('render requires saved script, worker, session and mandatory first frame',()=>{
  const shot={...timeline(project)[0],status:'planned'};
  const params={project,shot,session:'session1',reference:'asset1',studioReady:true,dirty:false};
  assert(canRender(params));
  for(const patch of [{dirty:true},{studioReady:false},{session:''},{reference:''},{reference:'https://evil.test'},{shot:{...shot,status:'completed'}},{shot:{...shot,status:'pending'}},{shot:{...shot,status:'error'}}])assert.equal(canRender({...params,...patch}),false);
});
test('project paths and reference identity are constrained',()=>{
  assert.equal(cinemaPath('p-1','/script'),'studio/cinema/projects/p-1/script');
  assert.throws(()=>cinemaPath('../other'));
  const shot=timeline(project)[0];
  assert.notEqual(referenceKey(project,'s',shot),referenceKey({...project,revision:4},'s',shot));
  assert.notEqual(referenceKey(project,'s',shot),referenceKey(project,'other',shot));
});
test('only same-origin video relay is allowed for preview',()=>{
  assert.equal(videoPreviewPath('url',()=>'/web-api/v1/features/media/videos/v1/content?signature=s'),'/web-api/v1/features/media/videos/v1/content?signature=s');
  for(const value of ['https://evil.test/x','/web-api/v1/features/media/images/v1/content?signature=s','/web-api/v1/features/media/videos/v1/content'])assert.equal(videoPreviewPath('url',()=>value),null);
});

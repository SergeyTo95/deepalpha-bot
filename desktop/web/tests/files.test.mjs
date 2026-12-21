import test from 'node:test';
import assert from 'node:assert/strict';
import {prepareFile,fileSize,shortFileName,imageAnalysisMode,nutritionPhotoRecovery} from '../files.mjs';
test('text formats normalize to the server-supported MIME without changing bytes',async()=>{
  for(const name of ['REPORT.CSV','note.md','data.json','note.txt']){const file=new File(['<script>example</script>'],name,{type:'application/json'}),prepared=prepareFile(file);assert.equal(prepared.type,'text/plain');assert.equal(await prepared.text(),await file.text());assert.equal(prepared.name,name);}
});
test('unsupported, empty and oversized files fail before upload',()=>{
  assert.match(prepareFile(new File(['x'],'sheet.xlsx')).type,/spreadsheetml/);
  assert.throws(()=>prepareFile(new File([],'empty.txt')),/Пустой/);
  assert.throws(()=>prepareFile(new File([new Uint8Array(15*1024*1024+1)],'big.pdf')),/15 МБ/);
  assert.throws(()=>prepareFile(new File(['<svg/>'],'image.svg')),/Поддерживаются/);
  assert.equal(prepareFile(new File(['x'],'photo.webp')).type,'image/webp');
});
test('size labels are bounded and readable',()=>{assert.equal(fileSize(1024),'1 КБ');assert.equal(fileSize(1024*1024),'1.0 МБ');});
test('meeting formats preserve original bytes and normalize recording MIME',async()=>{
  for(const [name,mime] of [['meeting.MP3','audio/mpeg'],['meeting.m4a','audio/mp4'],['meeting.wav','audio/wav'],['meeting.ogg','audio/ogg'],['meeting.webm','audio/webm'],['meeting.flac','audio/flac'],['meeting.srt','text/plain'],['meeting.vtt','text/plain']]){
    const file=new File(['source bytes'],name,{type:'application/octet-stream'}),prepared=prepareFile(file);
    assert.equal(prepared.type,mime);assert.equal(await prepared.text(),'source bytes');assert.equal(prepared.name,name);
  }
});


test('file labels keep the beginning, ending and extension without changing the original',()=>{
  const name='file_000000009c6081f4a925b8a826cd346b.png';
  const label=shortFileName(name,24);
  assert.ok(label.startsWith('file_')&&label.includes('…')&&label.endsWith('d346b.png'));
  assert.ok(Array.from(label).length<=24);
  assert.equal(shortFileName('cat.jpg'),'cat.jpg');
  assert.ok(shortFileName('очень_длинное_название_фотографии.jpeg').endsWith('.jpeg'));
});


test('image analysis selects explicit requests and defaults mixed requests safely',()=>{
  assert.equal(imageAnalysisMode('Что изображено на картинке?'),'visual');
  assert.equal(imageAnalysisMode('Извлеки видимый текст с изображений.'),'ocr');
  assert.equal(imageAnalysisMode('Подробно опиши изображение и его детали.'),'detail');
  assert.equal(imageAnalysisMode('Извлеки текст и опиши сцену'),'auto');
  assert.equal(imageAnalysisMode(''),'auto');
});

test('nutrition photo recovery is limited to terminal Flash errors and images',()=>{
 const chat={nutritionCenter:true},question={role:'user',fileNames:['plate.JPG']};
 const answer={role:'assistant',failed:'error',model:'velia-flash',failureCode:'flash_provider_error'};
 assert.equal(nutritionPhotoRecovery(chat,question,answer),true);
 assert.equal(nutritionPhotoRecovery({},question,answer),false);
 assert.equal(nutritionPhotoRecovery(chat,{...question,fileNames:['plate.jpg','report.pdf']},answer),false);
 assert.equal(nutritionPhotoRecovery(chat,question,{...answer,failed:false}),false);
 assert.equal(nutritionPhotoRecovery(chat,question,{...answer,failureCode:'flash_daily_user_limit_exceeded'}),false);
 assert.equal(nutritionPhotoRecovery(chat,question,{...answer,model:'velia-quantum'}),false);
});

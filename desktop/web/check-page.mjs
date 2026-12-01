const $=id=>document.getElementById(id);
const key='velia-project-check';
const format=/^[a-f0-9]{32}\.[A-Za-z0-9_-]{43}$/u;
let token=location.hash.slice(1);
try {
  if(format.test(token)){
    sessionStorage.setItem(key,token);
    history.replaceState(null,'','/check');
  }else token=sessionStorage.getItem(key)||'';
} catch { /* An invitation still works when the browser allows this tab to keep its session. */ }

const errors={
  check_not_found:'Ссылка на проверку недоступна.',
  check_taken:'Проверка уже начата в другом браузере. Продолжи там или запроси новую ссылку у автора поручения.',
  check_inactive:'Проверка сейчас недоступна. Если вход ещё выполняется, подожди немного.',
  check_browser_required:'Браузер не сохранил данные поручения. Открой ссылку снова.',
  check_unavailable:'Велия временно недоступна. Попробуй открыть ссылку ещё раз.',
  signin_unavailable:'Вход через Google сейчас недоступен.',
  signin_rate_limit:'Слишком много попыток. Попробуй через минуту.',
  unauthorized:'В этом браузере уже открыт аккаунт Велии. Для проверки открой ссылку в приватном окне.',
  check_image_invalid:'Выбери скриншот в PNG, JPEG или WebP объёмом до 1 МБ.',
  check_signin_unverified:'Сессия входа не подтверждена. Повтори вход или сообщи о проблеме.',
};
const stages={
  waiting:'Нажми «Проверить вход» и войди своим аккаунтом Google.',
  provider:'Проверка начата. Продолжи вход через Google или сообщи, что помешало.',
  returned:'Google вернул тебя в Велию. Проверяю сессию.',
  cancelled:'Вход через Google прерван. Можно ещё раз попробовать или сообщить о проблеме.',
  failed:'Google вернул тебя в Велию, но сессия не открылась. Сообщи, что увидел, или повтори вход.',
  unavailable:'Вход через Google сейчас недоступен. Можно зафиксировать проблему.',
  signed_in:'Вход прошёл. Подтверди, пожалуйста, что всё сработало с твоей стороны.',
};
let busy=false,snapshot,issue=false,navigating=false;
function showError(error){
  $('check-error').hidden=!error;
  $('check-error').textContent=error?.message||'';
}
async function request(path,data){
  const res=await fetch('/web-api/v1/'+path,{method:'POST',cache:'no-store',credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)});
  const value=await res.json();
  if(!res.ok||value.ok!==true)throw Error(errors[value.error]||'Не удалось выполнить действие. Попробуй ещё раз.');
  return value;
}
function draw(){
  if(!snapshot)return;
  const {check,signed_in:signedIn}=snapshot;
  const finished=['passed','issue'].includes(check.status),expired=check.status==='expired';
  const verified=check.session_verified===true;
  $('check-title').textContent=check.title;
  $('check-instructions').textContent=check.instructions;
  $('check-instructions').hidden=!check.instructions||finished||expired;
  $('check-actions').hidden=finished||expired;
  $('check-start').hidden=verified||signedIn||finished||expired;
  $('check-start').textContent=check.started?'Повторить вход':'Проверить вход';
  $('check-pass').hidden=!verified||finished||expired;
  $('check-issue').hidden=!check.started||finished||expired||issue;
  $('check-report').hidden=!issue||finished||expired;
  const text=finished?'Результат передан. Можно закрыть страницу.':expired?'Срок действия ссылки истёк.':
    signedIn&&!verified?errors.unauthorized:check.stage==='signed_in'&&!verified?errors.check_signin_unverified:stages[check.stage];
  $('check-status').textContent=text||stages.waiting;
}
async function load(){
  snapshot=await request('check/open',{token});
  draw();
}
async function perform(action){
  if(busy)return;
  busy=true;
  const controls=[...document.querySelectorAll('button, input, textarea')];
  const disabled=controls.map(el=>el.disabled);
  controls.forEach(el=>{el.disabled=true;});
  showError(null);
  try{await action();}
  catch(error){showError(error);}
  finally{if(!navigating){busy=false;controls.forEach((el,i)=>{el.disabled=disabled[i];});}}
}
$('check-start').onclick=()=>perform(async()=>{
  try {
    const data=await request('auth/google/start',{link:false,check:token});
    const url=new URL(data.url);
    if(url.origin!=='https://accounts.google.com')throw Error('Не удалось открыть Google.');
    navigating=true;
    location.assign(url.href);
  } catch(error){try{await load();}catch{}throw error;}
});
async function packImage(file){
  if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>12_000_000)
    throw Error(errors.check_image_invalid);
  let image=file;
  if(file.size>1_000_000&&typeof createImageBitmap==='function'){
    const bitmap=await createImageBitmap(file,{resizeWidth:1440,resizeQuality:'high'});
    try{
      const scale=Math.min(1,1440/bitmap.height);
      const canvas=document.createElement('canvas');
      canvas.width=Math.max(1,Math.round(bitmap.width*scale));
      canvas.height=Math.max(1,Math.round(bitmap.height*scale));
      canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
      image=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.8));
    }finally{bitmap.close();}
  }
  if(!image||image.size>1_000_000)throw Error(errors.check_image_invalid);
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]);
    reader.onerror=()=>reject(Error(errors.check_image_invalid));
    reader.readAsDataURL(image);
  });
}
async function submit(outcome){
  const data={token,outcome,note:outcome==='issue'?$('check-note').value.trim():''};
  const file=outcome==='issue'&&$('check-image').files[0];
  if(file)data.screenshot=await packImage(file);
  snapshot={...snapshot,...await request('check/report',data)};
  issue=false;
  $('check-image').value='';
  $('check-note').value='';
  draw();
}
$('check-pass').onclick=()=>perform(()=>submit('passed'));
$('check-issue').onclick=()=>{issue=true;draw();$('check-note').focus();};
$('check-report').onsubmit=event=>{event.preventDefault();void perform(()=>submit('issue'));};
const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Speech) {
  const control=$('check-voice'),note=$('check-note');
  control.hidden=false;
  control.onclick=()=>{
    const recognition=new Speech();
    recognition.lang='ru-RU';
    control.disabled=true;
    recognition.onresult=event=>{
      note.value=(note.value+' '+event.results[0][0].transcript).trim().slice(0,900);
    };
    recognition.onend=()=>{control.disabled=false;};
    recognition.onerror=()=>showError(Error('Распознавание недоступно. Можно написать короткий комментарий.'));
    try{recognition.start();}catch{control.disabled=false;}
  };
}
window.addEventListener('pageshow',event=>{
  if(!event.persisted||!format.test(token))return;
  navigating=false;busy=false;
  document.querySelectorAll('button, input, textarea').forEach(el=>{el.disabled=false;});
  void load().catch(showError);
});
if(format.test(token))await load().catch(error=>{$('check-status').textContent='Поручение недоступно.';showError(error);});
else $('check-status').textContent='Открой ссылку на поручение, которую прислал автор.';

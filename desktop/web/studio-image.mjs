const copy={
  ru:{
    title:'Изображения по описанию', prompt:'Опиши изображение', example:'Предметная фотография. Керамическая чашка на светлом камне, мягкий утренний свет.',
    create:'Создать изображение', loading:'Создаю изображение…', recent:'Недавние изображения', open:'Открыть оригинал', download:'Скачать изображение',
    ready:'Изображение готово · Создано ИИ', failed:'Не удалось создать изображение.', unavailable:'Генерация временно недоступна.',
    busy:'Высокая нагрузка. Попробуйте позже.', personal:'Твой дневной лимит исчерпан.', maintenance:'Генерация картинок на техобслуживании.',
  },
  en:{
    title:'Images from a description', prompt:'Describe the image', example:'Product photography. A ceramic cup on light stone, soft morning light.',
    create:'Create image', loading:'Creating image…', recent:'Recent images', open:'Open original', download:'Download image',
    ready:'Image ready · AI-generated', failed:'Could not create the image.', unavailable:'Image generation is temporarily unavailable.',
    busy:'High demand. Please try again later.', personal:'You have reached your daily limit.', maintenance:'Image generation is undergoing maintenance.',
  },
};

const errorMessages={image_provider_limit:'busy',image_provider_unavailable:'unavailable',
  image_account_limit:'personal',image_daily_limit:'busy',image_maintenance:'maintenance',image_unavailable:'unavailable'};

function element(tag,text,className){
  const node=document.createElement(tag);
  if(text)node.textContent=text;
  if(className)node.className=className;
  return node;
}

async function studioImageRequest(signal,data){
  const res=await fetch('/web-api/v1/studio-image',{
    method:data?'POST':'GET',signal:AbortSignal.any([signal,AbortSignal.timeout(20000)]),
    credentials:'same-origin',cache:'no-store',
    ...(data?{headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)}:{}),
  });
  const value=await res.json();
  if(!res.ok||!value.ok){
    const error=new Error(value.error||'image_unavailable');
    error.code=value.error;
    throw error;
  }
  return value;
}

export async function mountStudioImage(parent,signal){
  const lang=/^ru(?:-|$)/i.test(navigator.language)?'ru':'en',words=copy[lang];
  let initial;
  try{initial=await studioImageRequest(signal);}
  catch(error){if(!signal.aborted)parent.replaceChildren(element('p',words[errorMessages[error.code]||'unavailable'],'feature-notice'));return;}
  if(signal.aborted)return;
  const form=element('form',null,'feature-form feature-card');
  const label=element('label',words.prompt);
  const prompt=element('textarea');
  prompt.required=true;
  prompt.minLength=3;
  prompt.maxLength=1000;
  prompt.rows=4;
  prompt.dir='auto';
  prompt.placeholder=words.example;
  label.append(prompt);
  const submit=element('button',words.create,'feature-primary');
  const notice=element('p',null,'feature-notice');
  notice.setAttribute('role','status');
  const results=element('section',null,'studio-image-list');
  form.append(element('h2',words.title),label,submit,notice);
  parent.replaceChildren(form,results);
  form.lang=lang;
  results.lang=lang;
  let active=false,submitting=false,maintenance=false,timer,snapshot='',draftId=null,draftText='';
  const waiting=job=>job.status==='submitting';
  const message=(code,fallback='failed')=>words[errorMessages[code]||fallback];
  const notify=text=>{notice.textContent=text;notice.hidden=!text;};
  const updateButton=()=>{submit.disabled=active||submitting||maintenance;};
  function setMaintenance(value){
    if(maintenance!==value)notify(value?words.maintenance:'');
    maintenance=value;
    prompt.disabled=value;
    updateButton();
  }
  function draw({jobs,maintenance:paused}){
    active=jobs.some(waiting);
    setMaintenance(paused===true);
    const current=JSON.stringify(jobs);
    if(current===snapshot)return;
    snapshot=current;
    results.replaceChildren(...(jobs.length?[element('h2',words.recent)]:[]));
    for(const job of jobs){
      const card=element('article',null,'feature-card');
      const text=element('p',job.prompt,'secretary-text');
      text.dir='auto';
      card.append(text,element('p',waiting(job)?words.loading:job.status==='ready'?words.ready:message(job.error)));
      if(job.status==='ready'){
        const image=element('img',null,'studio-image-result');
        image.src=job.url;
        image.alt=job.prompt;
        image.loading='lazy';
        const link=element('a',words.open);
        link.href=job.url;
        link.target='_blank';
        link.rel='noopener noreferrer';
        const download=element('a',words.download,'feature-primary');
        download.href=`/web-api/v1/studio-image/${encodeURIComponent(job.id)}/download`;
        download.download='';
        const actions=element('div',null,'feature-actions studio-image-actions');
        actions.append(download,link);
        card.append(image,actions);
      }
      results.append(card);
    }
  }
  function schedule(){
    clearTimeout(timer);
    if((active||maintenance)&&!signal.aborted)timer=setTimeout(poll,active?3500:60000);
  }
  async function poll(){
    try{
      if(!signal.aborted)draw(await studioImageRequest(signal));
    }catch(error){
      if(!signal.aborted&&!maintenance)notify(message(error.code,'unavailable'));
    }finally{schedule();}
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    if(active||submitting||maintenance||signal.aborted)return;
    const text=prompt.value.trim();
    if(text.length<3){prompt.focus();return;}
    if(draftText!==text){draftText=text;draftId=crypto.randomUUID();}
    submitting=true;
    updateButton();
    notify(words.loading);
    try{
      const result=await studioImageRequest(signal,{id:draftId,prompt:text});
      if(signal.aborted)return;
      draw(result);
      if(prompt.value.trim()===draftText)prompt.value='';
      draftId=null;
      draftText='';
      if(!maintenance)notify('');
    }catch(error){
      if(!signal.aborted){
        if(error.code==='image_maintenance')setMaintenance(true);
        else notify(message(error.code,'unavailable'));
      }
    }finally{submitting=false;updateButton();schedule();}
  };
  signal.addEventListener('abort',()=>clearTimeout(timer),{once:true});
  notify('');
  draw(initial);
  schedule();
}

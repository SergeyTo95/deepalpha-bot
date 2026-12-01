const copy={
  ru:{
    title:'Видео по описанию', label:'Опиши видео', example:'Например, капли дождя на стекле. Камера медленно приближается, мягкий вечерний свет.',
    create:'Создать видео', recent:'Недавние видео', open:'Открыть ролик', ready:'Видео готово · Создано ИИ', waiting:'Готовлю видео…',
    failed:'Не удалось создать видео.', timeout:'Видео готовится слишком долго. Попробуй ещё раз позже.',
    unavailable:'Видео сейчас недоступно.', limit:'Дневной лимит Studio исчерпан. Попробуй завтра.',
    account:'Твой дневной лимит видео исчерпан. Попробуй завтра.',
    provider:'Генерация сейчас перегружена. Попробуй позже.', pending:'Одно видео уже готовится.',
    rejected:'Провайдер отклонил запрос. Попробуй изменить описание.', file:'Файл видео недоступен.',
    uncertain:'Не удалось подтвердить запуск. Попробуй ещё раз позже.',
  },
  en:{
    title:'Video from a description', label:'Describe the video', example:'For example, raindrops on a window. A slow camera push-in and warm evening light.',
    create:'Create video', recent:'Recent videos', open:'Open video', ready:'Video is ready · AI-generated', waiting:'Creating video…',
    failed:'Could not create the video.', timeout:'This video is taking too long. Try again later.',
    unavailable:'Video is temporarily unavailable.', limit:'Studio has reached its daily limit. Try again tomorrow.',
    account:'You have reached your daily video limit. Try again tomorrow.',
    provider:'Video generation is busy. Try again later.', pending:'A video is already being generated.',
    rejected:'The provider declined the request. Try editing the description.', file:'The video file is unavailable.',
    uncertain:'The request could not be confirmed. Try again later.',
  },
};
const errors={
  video_daily_limit:'limit',video_account_limit:'account',video_provider_limit:'provider',
  video_in_progress:'pending',video_prompt_rejected:'rejected',video_file_unavailable:'file',
  video_result_timeout:'timeout',video_provider_unavailable:'unavailable',video_submission_uncertain:'uncertain',
};

export async function studioVideoRequest(signal,data){
  const res=await fetch('/web-api/v1/studio-video',{
    method:data?'POST':'GET',signal:AbortSignal.any([signal,AbortSignal.timeout(20000)]),
    credentials:'same-origin',cache:'no-store',
    ...(data?{headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data)}:{}),
  });
  const value=await res.json();
  if(!res.ok||!value.ok){
    const error=new Error(value.error||'video_unavailable');
    error.code=value.error;
    throw error;
  }
  return value;
}

export function mountStudioVideo(parent,{initial,signal}){
  const ru=/^ru(?:-|$)/i.test(navigator.language),words=copy[ru?'ru':'en'];
  const node=(tag,text,cls)=>{
    const el=document.createElement(tag);
    if(text)el.textContent=text;
    if(cls)el.className=cls;
    return el;
  };
  const form=node('form',null,'feature-form feature-card'),label=node('label',words.label);
  const prompt=node('textarea');
  prompt.required=true;prompt.minLength=3;prompt.maxLength=500;prompt.rows=4;prompt.dir='auto';prompt.placeholder=words.example;
  label.append(prompt);
  const submit=node('button',words.create,'feature-primary');
  const notice=node('p',null,'feature-notice');notice.setAttribute('role','status');notice.hidden=true;
  form.append(node('h2',words.title),label,submit,notice);
  const results=node('section',null,'studio-video-list');
  parent.replaceChildren(form,results);
  parent.lang=ru?'ru':'en';
  let active=false,submitting=false,timer,snapshot='',draftId=null,draftText='';
  const waiting=job=>['submitting','running'].includes(job.status);
  const message=(code,fallback='failed')=>words[errors[code]||fallback];
  const notify=text=>{notice.textContent=text;notice.hidden=!text;};
  const updateButton=()=>{submit.disabled=active||submitting;};

  function draw({jobs}){
    active=jobs.some(waiting);
    updateButton();
    const current=JSON.stringify(jobs);
    if(current===snapshot)return;
    snapshot=current;
    if(jobs.length)results.replaceChildren(node('h2',words.recent));
    else results.replaceChildren();
    for(const job of jobs){
      const card=node('article',null,'feature-card');
      const text=node('p',job.prompt,'secretary-text');text.dir='auto';
      card.append(text,node('p',waiting(job)?words.waiting:job.status==='ready'?words.ready:message(job.error)));
      if(job.status==='ready'){
        const video=node('video',null,'studio-video-result');
        video.src=job.url;video.controls=true;video.playsInline=true;video.preload='none';
        const link=node('a',words.open);
        link.href=job.url;link.target='_blank';link.rel='noopener noreferrer';
        card.append(video,link);
      }
      results.append(card);
    }
  }
  function schedule(){
    clearTimeout(timer);
    if(active&&!signal.aborted)timer=setTimeout(poll,15000);
  }
  async function poll(){
    if(signal.aborted)return;
    try{
      if(document.hidden)return;
      draw(await studioVideoRequest(signal));notify('');
    }catch(error){
      if(!signal.aborted)notify(message(error.code,'unavailable'));
    }finally{schedule();}
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    if(active||submitting||signal.aborted)return;
    const text=prompt.value.trim();
    if(text.length<3){prompt.focus();return;}
    if(draftText!==text){draftText=text;draftId=crypto.randomUUID();}
    submitting=true;updateButton();notify(words.waiting);
    try{
      const result=await studioVideoRequest(signal,{id:draftId,prompt:text});
      if(signal.aborted)return;
      draw(result);
      if(active&&prompt.value.trim()===draftText)prompt.value='';
      draftId=null;draftText='';notify('');
    }catch(error){
      if(!signal.aborted)notify(message(error.code,'unavailable'));
    }finally{submitting=false;updateButton();schedule();}
  };
  signal.addEventListener('abort',()=>clearTimeout(timer),{once:true});
  draw(initial);schedule();
}

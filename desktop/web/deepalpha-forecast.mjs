const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const label=(title,input)=>{const n=el('label',undefined,'feature-input');n.append(el('span',title),input);return n;};
const anchor=(url,title)=>{const link=el('a',title);const target=new URL(url);
 if(target.protocol!=='https:'&&target.protocol!=='http:')return el('span',title);
 link.href=target.href;link.target='_blank';link.rel='noopener noreferrer';return link;};
const messages={
 deepalpha_deadline:'Укажи будущую дату исхода (UTC). Завершившиеся события не прогнозируем.',
 deepalpha_invalid_event:'Проверь вопрос, условия и ссылку. Подойдут ссылки на событие или рынок на polymarket.com.',
 deepalpha_busy:'Достигнут лимит прогнозов. Попробуй позже.',
 deepalpha_sources_unavailable:'Поиск источников временно недоступен. Прогноз не сформирован.',
 deepalpha_model_unavailable:'ИИ не вернул проверяемый прогноз. Попробуй позже.',
 deepalpha_unavailable:'Прогнозы временно недоступны.',
 account_changed:'Аккаунт сменился. Открой DeepAlpha заново.',
};
export async function requestDeepAlpha(data,{signal,fetcher=fetch}={}){
 const response=await fetcher('/web-api/v1/deepalpha/forecast',{method:'POST',credentials:'same-origin',cache:'no-store',
  headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(data),signal});
 const result=await response.json().catch(()=>({}));
 if(!response.ok||!result.ok)throw Object.assign(new Error(messages[result.error]||
  (response.status===401?'Войди в Велию, чтобы получить прогноз.':'Не удалось сформировать прогноз.')), {status:response.status});
 return result;
}
export function mountDeepAlphaForecast(root,{signal,account,isCurrent,draft={}}){
 const valid=()=>!signal.aborted&&isCurrent()&&root.isConnected;
 const card=el('section',undefined,'feature-card'), f=el('form',undefined,'feature-form');
 const url=el('input'),question=el('input'),rules=el('textarea'),deadline=el('input'),quote=el('input');
 url.type='url';url.maxLength=480;url.placeholder='https://polymarket.com/event/…';url.value=draft.url||'';
 question.required=true;question.minLength=12;question.maxLength=280;question.placeholder='Что именно должно произойти?';
 rules.required=true;rules.minLength=25;rules.maxLength=1600;rules.rows=3;rules.placeholder='Кратко: что считается исходом «Да» и кто его подтверждает?';
 deadline.type='datetime-local';deadline.required=true;deadline.min=new Date(Date.now()+60000).toISOString().slice(0,16);
 quote.type='number';quote.min='0';quote.max='100';quote.step='any';quote.placeholder='Например, 58';
 const advanced=el('details');advanced.append(el('summary','Сравнить с котировкой Polymarket'),label('Котировка «Да», % (необязательно)',quote));
 const status=el('p',undefined,'feature-notice');status.setAttribute('role','status');
 const send=el('button','Получить ИИ-прогноз','feature-primary');send.type='submit';
 const output=el('section',undefined,'feature-card');output.hidden=true;
 const linkBox=el('p',undefined,'field-hint');
 const showLink=()=>{linkBox.replaceChildren();try{const u=new URL(url.value);
   if(u.protocol==='https:'&&['polymarket.com','www.polymarket.com'].includes(u.host)&&
    /^\/(?:[a-z]{2}\/)?(?:event|market)\/[a-z0-9-]+(?:\/[a-z0-9-]+)?\/?$/u.test(u.pathname))
      linkBox.append(anchor('https://polymarket.com'+u.pathname,'Открыть событие и посмотреть правила'));
 }catch{}};
 url.addEventListener('input',showLink);showLink();
 f.append(label('Ссылка на Polymarket (необязательно)',url),linkBox,label('Вопрос рынка',question),
  label('Что должно случиться для исхода «Да»',rules),label('Крайний срок исхода (UTC)',deadline),advanced,send);
 card.append(el('h3','ИИ-прогноз по Polymarket'),
  el('p','Укажи событие и условие исхода. DeepAlpha найдёт открытые источники и оценит вероятность «Да», если данных достаточно.'),
  el('p','Вопрос рынка используется для поиска открытых источников. Котировка не влияет на прогноз. Без ставок и списаний.','field-hint'),f,status);
 root.append(card,output);
 const percent=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n)+'%';
 f.onsubmit=async e=>{
   e.preventDefault();if(send.disabled||!valid())return;
   const data={url:url.value.trim(),question:question.value.trim(),rules:rules.value.trim(),deadline:deadline.value,
     quote:quote.value===''?null:Number(quote.value),account,language:(document.documentElement.lang||'ru').slice(0,2)};
   output.hidden=true;output.replaceChildren();status.textContent='Ищу источники и готовлю прогноз…';send.disabled=true;
   for(const input of [url,question,rules,deadline,quote])input.disabled=true;
   try{
     const result=await requestDeepAlpha(data,{signal});if(!valid())return;
     const forecast=result.forecast;
     output.append(el('h3',data.question));
     if(Number.isInteger(forecast.yes)){
       output.append(el('h4','Оценка DeepAlpha: «Да» '+percent(forecast.yes)+' · «Нет» '+percent(100-forecast.yes)),
         el('p',forecast.summary),el('p','Что может изменить прогноз: '+forecast.uncertainty));
     }else output.append(el('p','Недостаточно подтверждений для численного прогноза. Рыночная котировка не заменяет оценку ИИ.'));
     if(result.market_quote!==null)output.append(el('p','Polymarket: «Да» '+percent(result.market_quote)+' (указано тобой).','field-hint'));
     if(forecast.arguments.length){
       const list=el('ul');for(const item of forecast.arguments){
         const source=result.sources.find(s=>s.id===item.source);
         const row=el('li',({yes:'За «Да»: ',no:'За «Нет»: ',unclear:'Неопределённость: '})[item.side]+item.text+' ');
         if(source)row.append(anchor(source.url,'['+source.id+']'));list.append(row);
       }output.append(el('h4','Аргументы'),list);
     }
     if(result.sources.length){
       const list=el('ol');for(const source of result.sources){const i=el('li');i.append(anchor(source.url,source.title));list.append(i);}
       output.append(el('h4','Источники'),list);
     }
     if(result.market_url)output.append(anchor(result.market_url,'Событие на Polymarket'));
     output.append(el('p','Оценка на '+new Date(result.as_of).toLocaleString('ru-RU',{timeZone:'UTC'})+' UTC. Может измениться с новыми данными.','field-hint'));
     status.textContent='Разбор готов.';output.hidden=false;
   }catch(err){if(valid()&&err.name!=='AbortError')status.textContent=err.message;}
   finally{if(valid()){send.disabled=false;for(const input of [url,question,rules,deadline,quote])input.disabled=false;}}
 };
}

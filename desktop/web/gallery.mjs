/** Private photo gallery using the existing cookie-authenticated web gateway. */
export async function mountGallery(root,{call,toast,signal}) {
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
  const btn=(text,action,cls)=>{const n=el('button',text,cls);n.type='button';n.onclick=action;return n;};
  const photoPath=id=>'/web-api/v1/features/gallery/'+encodeURIComponent(id)+'/content';
  const fmt=bytes=>bytes>=1e9?(bytes/1e9).toFixed(2)+' ГБ':(bytes/1e6).toFixed(2)+' МБ';
  const selected=new Set(), cards=new Map();
  let cursor=null,busy=false,loaded=false;
  const usage=el('p','Загрузка…','gallery-usage');usage.setAttribute('role','status');
  const toolbar=el('div',null,'gallery-toolbar'),grid=el('div',null,'gallery-grid'),status=el('p',null,'feature-empty');
  status.setAttribute('role','status');
  const viewer=el('dialog',null,'gallery-dialog');
  viewer.setAttribute('aria-label','Просмотр фотографии');
  root.append(usage,toolbar,status,grid,viewer);
  function closeViewer(){if(viewer.open)viewer.close();viewer.replaceChildren();}
  viewer.addEventListener('close',()=>viewer.replaceChildren());
  signal?.addEventListener('abort',()=>{closeViewer();grid.replaceChildren();selected.clear();cards.clear();},{once:true});
  const selectAll=btn('Выбрать показанные',()=>{for(const [id,check] of cards){if(selected.size>=100)break;selected.add(id);check.checked=true;}update();},'feature-secondary');
  const clear=btn('Снять выбор',()=>{selected.clear();for(const check of cards.values())check.checked=false;update();},'feature-secondary');
  const remove=btn('Удалить выбранные',()=>purge(false),'gallery-danger');
  const removeAll=btn('Удалить все фото',()=>purge(true),'gallery-danger');
  const more=btn('Показать ещё',()=>load(false),'feature-secondary gallery-more');more.hidden=true;
  const refresh=btn('Обновить',()=>load(true),'feature-secondary');
  toolbar.append(selectAll,clear,remove,removeAll,refresh);root.append(more);
  function update(){
    selectAll.disabled=busy||!cards.size||selected.size>=100;
    clear.disabled=busy||!selected.size;remove.disabled=busy||!selected.size;
    remove.textContent=selected.size?'Удалить выбранные ('+selected.size+')':'Удалить выбранные';
    removeAll.disabled=busy||!loaded||!cards.size;refresh.disabled=busy;more.disabled=busy;more.hidden=!cursor;
    for(const check of cards.values())check.disabled=busy;
  }
  function displayPhoto(photo){
    const id=String(photo.id||'');if(!/^[a-f0-9-]{36}$/i.test(id)||cards.has(id))return;
    const card=el('article',null,'gallery-item'),preview=btn(null,()=>{
      closeViewer();const image=el('img');image.alt='Фотография из диалога';image.src=photoPath(id);
      const close=btn('Закрыть',closeViewer,'feature-secondary');viewer.append(close,image);viewer.showModal();
    },'gallery-preview');
    preview.setAttribute('aria-label','Открыть фотографию');
    const image=el('img');image.loading='lazy';image.decoding='async';image.alt='Загруженная фотография';image.src=photoPath(id);
    preview.append(image);
    const label=el('label'),check=el('input');check.type='checkbox';
    const date=new Date(photo.created_at);label.append(check,el('span',Number.isNaN(date.getTime())?'Фото':date.toLocaleDateString('ru-RU')));
    check.onchange=()=>{if(check.checked){if(selected.size>=100){check.checked=false;toast('Можно удалить до 100 выбранных фото за раз.');return;}selected.add(id);}else selected.delete(id);update();};
    card.append(preview,label);grid.append(card);cards.set(id,check);
  }
  async function load(reset){
    if(busy||signal?.aborted)return;
    busy=true;update();
    try{
      const page=await call('gallery?limit=40'+(!reset&&cursor?'&before='+encodeURIComponent(cursor):''));
      if(signal?.aborted)return;
      if(reset){closeViewer();grid.replaceChildren();cards.clear();selected.clear();}
      cursor=page.next_cursor||null;loaded=true;
      usage.textContent='Хранилище: '+fmt(Number(page.used_bytes)||0)+' / '+fmt(Number(page.quota_bytes)||0);
      for(const photo of page.photos||[])displayPhoto(photo);
      status.textContent=cards.size?'':'Здесь будут сохранённые фотографии из твоих диалогов.';
      status.hidden=!!cards.size;
    }catch(error){if(!signal?.aborted){status.hidden=false;status.textContent=error.code==='gallery_unavailable'?'Галерея пока не подключена.':error.message||'Не удалось загрузить фотографии.';}}
    finally{busy=false;update();}
  }
  async function purge(all){
    if(busy||signal?.aborted||(!all&&!selected.size))return;
    const question=all?'Удалить все фотографии из галереи? Они также будут удалены из вложений чатов.':'Удалить выбранные фотографии ('+selected.size+') из галереи и чатов?';
    if(!window.confirm(question+' Восстановить их через галерею будет нельзя.'))return;
    busy=true;update();closeViewer();
    try{
      const result=await call('gallery/delete',{method:'POST',data:all?{all:true,confirm:'DELETE_ALL_PHOTOS'}:{ids:[...selected]}});
      if(signal?.aborted)return;
      toast('Убрано фотографий: '+result.removed+'. Очистка хранилища выполняется автоматически.');
      // Clear every local object reference, reload authoritative state.
      grid.replaceChildren();cards.clear();selected.clear();cursor=null;loaded=false;
      busy=false;await load(true);
    }catch(error){if(!signal?.aborted)toast(error.message||'Не удалось удалить фотографии.');}
    finally{busy=false;update();}
  }
  await load(true);
}

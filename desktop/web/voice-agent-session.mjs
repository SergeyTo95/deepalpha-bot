// A spoken phrase is a draft, never a browser instruction by itself.
export function createVoiceAgentSession({render, listenAgain, speakResult}) {
  let mode=null, draft='', controller=null;
  const cancel=()=>{
    controller?.abort();controller=null;draft='';mode=null;
    render({phase:'closed'});
  };
  return {
    open(actions){cancel();mode=actions;render({phase:'listening'});},
    active:()=>mode!==null,
    capture(text){
      if(!mode||controller)return false;
      draft=String(text||'').trim().slice(0,1800);
      if(!draft)return false;
      render({phase:'review',draft,canLookup:!!mode.lookup&&draft.length<=400,canHandoff:!!mode.handoff});
      return true;
    },
    async lookup(){
      const actions=mode;
      if(!actions?.lookup||!draft||draft.length>400||controller)return;
      const query=draft,d=new AbortController();
      controller=d;draft='';render({phase:'running',draft:query});
      try{
        const result=await actions.lookup(query,d.signal);
        const text=String(result?.text??result??'').trim();
        if(controller!==d||mode!==actions||d.signal.aborted)return;
        if(!text)throw new Error('Ответ не получен.');
        render({phase:'done',goal:query,text,sources:Array.isArray(result?.sources)?result.sources:[]});
        speakResult(String(result?.spoken||text));
      }catch{
        if(controller===d&&mode===actions&&!d.signal.aborted){
          render({phase:'error',text:'Не удалось получить результат. Повтори поручение.'});
        }
      }finally{if(controller===d)controller=null;}
    },
    handoff(){
      if(!mode?.handoff||!draft||controller)return;
      if(mode.handoff(draft))cancel();
    },
    retry(){
      if(!mode||controller)return;
      draft='';render({phase:'listening'});listenAgain();
    },
    cancel,
  };
}

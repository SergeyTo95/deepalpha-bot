// Only three first-party destinations; query values never execute an action.
const targets=Object.freeze({tasks:'pulse',connections:'plugins',voice:'voice'});
export function telegramMenuEntry(href,signedIn){
  if(!signedIn)return null;
  let url;
  try{url=new URL(href);}catch{return null;}
  const values=url.searchParams.getAll('velia_view');
  if(values.length!==1||!Object.hasOwn(targets,values[0]))return null;
  url.searchParams.delete('velia_view');
  return {destination:targets[values[0]],location:url.pathname+url.search+url.hash};
}

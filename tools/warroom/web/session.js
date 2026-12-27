// Module prelude for the new server. The running legacy server still serves
// room.js by itself. These names never replace properties on window.
const {fetch,localStorage,sessionStorage,imagePrefix}=(()=>{
 const root=document.documentElement;
 const binding=root.dataset.room,archive=root.dataset.archive==='true',feedback=root.dataset.feedback==='true';
 if(!/^[0-9a-f]{32}$/.test(binding))throw new Error('缺少战局标识，请刷新页面。');
 const key='aow4:'+binding+':';
 const scoped=which=>({
  getItem(k){try{return window[which].getItem(key+k)}catch{return null}},
  setItem(k,v){try{window[which].setItem(key+k,v)}catch{}},
  removeItem(k){try{window[which].removeItem(key+k)}catch{}}
 });
 const banner=document.createElement('div');
 banner.id='roomBanner';banner.role='status';banner.hidden=!archive&&!feedback;
 if(archive)banner.textContent='只读回看　可以查看决定、讨论和原图。留言与暂停已关闭。';
 if(feedback)banner.textContent='战局复盘 · 可留言　讨论只保存在该局，不影响当前局。';
 document.body.prepend(banner);
 let stale=false;
 function expire(){
  if(stale)return;
  stale=true;root.dataset.expired='true';
  const note=feedback?'复盘服务已更新。请复制未发送的草稿，再刷新战局复盘页。':'战局已切换。请复制未发送的草稿，刷新进入当前局。';
  const reload=document.createElement('button');
  reload.type='button';reload.textContent='刷新页面';
  reload.onclick=()=>{
   history.replaceState(null,'',window.location.pathname);
   window.location.reload();
  };
  banner.hidden=false;banner.replaceChildren(note,reload);
  const follow=document.getElementById('follow');
  if(follow?.open)document.getElementById('followHint').textContent=note;
 }
 async function request(url,options={}){
  if(stale)throw new Error('战局已切换，请先刷新。');
  if(archive&&url==='/submit')throw new Error('只读回看无法提交。');
  if(feedback&&url==='/submit'){
   const p=JSON.parse(options.body||'{}');
   if(p?.op!=='message'||!['ask','note','review'].includes(p.kind))throw new Error('战局复盘只能留言或续评。');
  }
  const headers=new Headers(options.headers);
  headers.set('X-AoW4-Room',binding);
  const res=await window.fetch(url,{...options,headers});
  if(res.status===409){
   const data=await res.clone().json().catch(()=>null);
   if(data?.code==='room_changed')expire();
  }
  return res;
 }
 return {fetch:request,localStorage:scoped('localStorage'),sessionStorage:scoped('sessionStorage'),
         imagePrefix:'/r/'+binding+'/image/'};
})();

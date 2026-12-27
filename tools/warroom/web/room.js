'use strict';
const $=id=>document.getElementById(id), esc=s=>String(s??'').replace(/[<>&'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const paths={
live:'M3 4h18v13H3zM7 21h10M12 17v4M6 10h3l2-3 3 6 2-3h2',
book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14M5 9l4 1M5 13l4 1M15 10l4-1M15 14l4-1',
chart:'M3 3v18h18M7 16l4-6 4 2 6-8M16 4h5v5',
team:'M9 4a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7M2 20v-1a6.5 5 0 0 1 14 0v1M16 4a3.5 3.5 0 0 1 0 7m2 3q4 1 4 6',
chat:'M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-6 4v-4H2V5a2 2 0 0 1 2-2M7 9h10M7 13h6',
pause:'M6 5h4v14H6zM14 5h4v14h-4z',play:'M6 4l14 8-14 8Z',down:'M5 9l7 7 7-7',left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',pin:'M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12M12 7a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
expand:'M8 3H3v5m13-5h5v5M3 16v5h5m8 0h5v-5',send:'M3 4l18 8-18 8 3-8zM6 12h15',close:'M5 5l14 14M19 5L5 19',
help:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M9 9a3 3 0 1 1 5 2.25Q12 13 12 14M12 17v.2',
gold:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M12 6l5 6-5 6-5-6z',
mana:'M12 2l7 6-3 12-4 2-4-2L5 8zM5 8l7 3 7-3M12 11v10M12 2v9',
imp:'M2 6l5 5 5-8 5 8 5-5-3 11H5zM6 21h12M12 11v2',
battle:'M3 3l4 1 13 16m-6-2 5-5M3 3l1 4 5 5m11-9-4 1-4 5m8-6-1 4-4 5M3 21l8-9m-6 1 6 6',
turn:'M19 6A9 9 0 1 0 21 14M20 2v6h-6M12 7v5l3 2',flag:'M5 22V3M5 4q5-2 8 0t7 0v10q-3 2-7 0t-8 0',
lens:'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14M15 15l6 6',check:'M4 12l5 5L20 6',
compass:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M17 7l-3 7-7 3 3-7Z',
};
const icon=k=>'<i aria-hidden="true"><svg viewBox="0 0 24 24"><path d="'+paths[k]+'"/></svg></i>';
document.querySelectorAll('[data-i]').forEach(e=>e.outerHTML=icon(e.dataset.i));
const kindNames={ask:'留言',guide:'指导',choice:'选项建议',note:'留言',review:'留言'};
const statusNames={new:'已保存 · 待主控查看',seen:'已查看',accepted:'已采纳 · 待执行',answered:'已答复',done:'已执行',declined:'未采纳',late:'已错过时机',recorded:'已记录'};
const controlNames={free:'暂停下令',now:'已设暂停',battle:'战前停',turn:'交轮前停',held:'已拦下令'};
const sceneNames={map:'战略地图',army:'军队',hero:'英雄',heroes:'英雄',battle:'交战预览',battle_result:'战果',tactical:'战场',tome:'魔典',event:'事件',research:'研究',city:'城市',construction:'建设',empire:'帝权',spells:'法术',diplomacy:'外交',reward:'战利品',notice:'通知',game_over:'终局',menu:'主菜单'};
const clock=ts=>ts?new Date(ts).toLocaleTimeString('zh-CN',{hour12:false}):'—';
const rel=(ts,ref=Date.now())=>{let s=Math.max(0,Math.floor((ref-ts)/1000));return s<6?'刚刚':s<60?s+' 秒前':s<3600?Math.floor(s/60)+' 分钟前':s<86400?Math.floor(s/3600)+' 小时前':Math.floor(s/86400)+' 天前'};
const txt=(id,s)=>{if($(id).textContent!==String(s))$(id).textContent=s};
const html=(id,s)=>{let el=$(id);if(el._prev!==s){el.innerHTML=s;el._prev=s}};
const act=(d,v,label,cl='')=>'<button data-'+d+'="'+esc(v)+'" class="'+cl+'">'+label+'</button>';
const viewUrl=(f,size='main')=>'/image/'+encodeURIComponent(f)+'/'+size;
const id=()=>crypto.randomUUID().replaceAll('-','');
let d,page='live',focus='',currentFrame='',frozen='',pins=[],marking=false,kind='ask',discuss=false,posting=false,checking=false,error=false;
let timeout,chartField='knowledge',chartTurn=0,filter='',query='',messageFilter='all',lastAgentSeq=0;
const item=()=>d.items.find(x=>x.id===(focus||d.room.current))||ordered()[0];
const isNow=x=>!!x&&x.id===d.room.current&&!x.result&&d.room.online&&!d.feedbackOnly;
const ordered=()=>[...d.items].sort((a,b)=>b.turn-a.turn||(b.id===d.room.current)-(a.id===d.room.current)||b.ts-a.ts);
const newGuide=()=>d.messages.some(m=>m.status==='new'&&m.kind==='guide');
function toast(s,fail=false){clearTimeout(timeout);txt('toast',s);$('toast').hidden=false;$('toast').classList.toggle('error',fail);timeout=setTimeout(()=>$('toast').hidden=true,4000)}

const colors={gold:'#ebc075',mana:'#92bcf1',imp:'#c0a6e8',book:'#8bd0b3'};
function metric(i,label,value,income){
 let a=Number.isFinite(income)?'<em class="'+(income<0?'neg':'')+'">'+(income>0?'+':'')+income+'</em>':'';
 return '<span class="metric" title="'+label+(i==='book'?'每回合收入':'库存与每回合净变化')+'"><span style="display:flex;color:'+colors[i]+'">'+icon(i)+'</span><small>'+label+'</small><b>'+esc(value??'—')+'</b>'+a+'</span>';
}
// A player's outgoing message is the operator's pending work, never an incoming reply.
// Reply indices in the append-only ledger are also the indices used for follow-ups.
const hasAnswer=r=>!!(String(r.body??'').trim()||r.frame);
const answered=m=>m.replies.some(hasAnswer);
const waitingForOperator=m=>['new','accepted','seen'].includes(m.status);
const answerKey=(m,i)=>m.id+'.'+i+'.'+m.replies[i].ts;
const readHere=new Set();
function alreadyRead(key){
 if(readHere.has(key))return true;
 try{return localStorage.getItem('reply-read:'+key)==='1'}catch{return false}
}
function markRead(key){
 readHere.add(key);
 try{localStorage.setItem('reply-read:'+key,'1')}catch{}
}
function unreadKeys(){
 const ids=new Set();
 for(const m of d.messages)m.replies.forEach((r,i)=>{
  if(hasAnswer(r)&&!alreadyRead(answerKey(m,i)))ids.add(answerKey(m,i));
 });
 return ids;
}
function inboxBadge(unread=unreadKeys()){
 const count=unread.size,button=$('inbox');
 $('badge').hidden=!count;txt('badge',count);
 button.querySelector('span').textContent=count?'回复':'留言';
 button.title=count?'查看 '+count+' 条未读回复':'留言与答复，暂无未读回复';
 button.setAttribute('aria-label',button.title);
 const next=$('nextUnread');
 if(next){next.hidden=!count;next.textContent='下一条未读 · '+count}
 for(const e of document.querySelectorAll('[data-answer-key]')){
  e.classList.toggle('unreadAnswer',unread.has(e.dataset.answerKey));
 }
}
function nextUnread(){
 const e=document.querySelector('.messages .unreadAnswer');
 if(e){const p=e.querySelector('p');(p?.clientHeight?p:e).scrollIntoView({block:p?.clientHeight>window.innerHeight*.6?'start':'center'})}
}
// A hidden tab, another filter or a modal covering the reply cannot clear the badge.
// Check the actual text in the viewport, including clipping by the discussion column.
let visibleReplies=new Set();
function checkRead(){
 const now=new Set();
 if(d&&!document.hidden&&!$('badge').hidden&&(page==='messages'||(page==='live'&&discuss))){
  let changed=false;
  const panel=page==='messages'?$('secondary'):$('discussion');
  for(const e of panel.querySelectorAll('.unreadAnswer')){
   const p=e.querySelector('p'),target=p?.clientHeight?p:e;
   const b=target.getBoundingClientRect(),a=panel.getBoundingClientRect();
   const top=Math.max(b.top,a.top,0),bottom=Math.min(b.bottom,a.bottom,window.innerHeight);
   if(bottom-top<Math.min(44,b.height*.9)||!b.height)continue;
   if(!target.contains(document.elementFromPoint(b.left+b.width/2,(top+bottom)/2)))continue;
   const key=e.dataset.answerKey;
   if(visibleReplies.has(key)){markRead(key);changed=true}
   else now.add(key);
  }
  if(changed)inboxBadge();
 }
 visibleReplies=now;
}
setInterval(checkRead,500);
document.addEventListener('visibilitychange',()=>{visibleReplies.clear()});
window.addEventListener('storage',()=>{if(d)inboxBadge()});

// Decision snapshots are immutable. Only the explicit latest button follows progress.current.
function progressSnapshot(ref){
 const snapshots=d?.progress?.snapshots;
 return typeof ref==='string'&&ref&&snapshots&&Object.hasOwn(snapshots,ref)?snapshots[ref]:null;
}
function latestProgress(){
 const s=progressSnapshot(d?.progress?.current);
 return s?'<button class="latestProgress" data-progress="tomes" aria-haspopup="dialog">'+icon('book')+'最新魔典与帝权 · T'+esc(s.turn)+icon('right')+'</button>':'';
}
const progressIds=xs=>Array.isArray(xs)?[...new Set(xs.filter(x=>typeof x==='string'&&x))]:[];
const progressCount=xs=>Array.isArray(xs)?xs.length:'—';
const countedBooks=xs=>Array.isArray(xs)?xs.filter(t=>t?.id&&t.id!=='general'):null;
function spellGroups(ids,catalog){
 const result={enchant:[],race:[],world:[],other:[]};
 for(const id of progressIds(ids)){
  const k=progressEntry(catalog,id).kind||'';
  const key=/附魔/.test(k)?'enchant':/种族|转化|转换/.test(k)?'race':/世界|全局/.test(k)?'world':'other';
  result[key].push(id);
 }
 return result;
}
// The tabs and gallery share one decision. Same-turn decisions may have different snapshots.
function frameProgress(x){
 const s=progressSnapshot(x.progressRef);
 if(!s||s.turn>x.turn)return '<span class="noFrameProgress">魔典与帝权 · 未记录</span>';
 const label='魔典与帝权 · T'+esc(s.turn);
 return '<button data-progress="tomes" data-progress-id="'+esc(x.id)+'" aria-haspopup="dialog" title="查看此决定的魔典与帝权，记录于第 '+esc(s.turn)+' 回合">'+
  icon('book')+label+icon('right')+'</button>';
}
function progressButtons(x,compact=false){
 const s=progressSnapshot(x.progressRef);
 if(!s||s.turn>x.turn){
  if(compact&&!d.progress)return '';
  return '<div class="progressMissing">'+icon('book')+'此决定未记录魔典与帝权'+(compact?'':latestProgress())+'</div>';
 }
 const jump=(tab,i,label,n,more,v,title)=>
  '<button data-progress="'+tab+'" data-progress-id="'+esc(x.id)+'" aria-haspopup="dialog" title="'+esc(title)+'">'+
  icon(i)+'<span>'+label+' <b>'+progressCount(n)+'</b></span><small>'+more+' '+progressCount(v)+'</small></button>';
 const stamp=s.turn===x.turn?'':'<span class="progressStamp">记录于 T'+esc(s.turn)+'</span>';
 return '<div class="progressButtons" role="group" aria-label="决策时的进度，第 '+esc(s.turn)+' 回合">'+stamp+
  jump('tomes','book','魔典',countedBooks(s.tomes),'附魔',Array.isArray(s.active)?spellGroups(s.active,d.progress.catalog||{}).enchant:null,'查看当时的魔典、研究与已吟唱附魔')+
  jump('empire','imp','帝权',s.empire?.picked,'待选',s.empire?.available,'查看当时已选择和已解锁未选的帝权技能')+'</div>';
}
function progressCard(x,body){
 const label=readOnlyFilter?'撤销已阅':'已阅';
 const toggle='<button class="decisionRead" data-decision-read="'+esc(x.id)+'" title="'+
  (readOnlyFilter?'恢复到决策簿列表':'收起这项，不发送留言')+'">'+icon(readOnlyFilter?'left':'check')+label+'</button>';
 return '<article class="entry withProgress">'+act('jump',x.id,body,'entryBody')+toggle+progressButtons(x,true)+'</article>';
}
const affinityColors=new Map([['混沌','chaos'],['秩序','order'],['暗影','shadow'],['自然','nature'],
 ['物质','materium'],['星辰','astral'],['星界','astral']]);
function progressIcon(entry){
 const first=Array.from(entry.name||'？')[0];
 const id=entry.icon;
 // Only local identifiers. Use a text seal when the game's art isn't available.
 const root=typeof imagePrefix==='string'?imagePrefix.replace(/image\/$/,'icon/'):'/icon/';
 const art=typeof id==='string'&&/^[a-zA-Z0-9_-]+$/.test(id)?
  '<img alt="" loading="lazy" src="'+esc(root+id)+'">':'';
 return '<span class="progressIcon '+(affinityColors.get(entry.group)||'')+'" aria-hidden="true">'+esc(first)+art+'</span>';
}
function progressEntry(catalog,id){
 const found=Object.hasOwn(catalog,id)?catalog[id]:null;
 return found&&typeof found.name==='string'?found:{name:'条目待核',desc:''};
}
function progressSheet(s,catalog,tab){
 const entries=[],active=new Set(progressIds(s.active));
 function chip(id,status,extra='',style=''){
  const data=progressEntry(catalog,id),index=entries.push({data,status})-1;
  return '<button type="button" data-progress-index="'+index+'" class="progressItem '+style+'" aria-pressed="false" aria-controls="progressDetail">'+
   progressIcon(data)+'<span><strong>'+esc(data.name)+'</strong><small>'+esc(extra||status)+'</small></span></button>';
 }
 function group(label,ids,status,css){
  const keys=progressIds(ids);
  return '<section class="progressGroup"><h3>'+label+' <b>'+progressCount(ids)+'</b></h3>'+
   (keys.length?'<div class="progressGrid">'+keys.map(id=>{
    const e=progressEntry(catalog,id);
    return chip(id,status,e.group||e.kind,css);
   }).join('')+'</div>':'<p class="progressEmpty">'+(Array.isArray(ids)?'暂无条目':'尚未记录')+'</p>')+'</section>';
 }
 let body;
 if(tab==='empire'){
  body=group('已选择',s.empire?.picked,'已选择','acquired')+
    group('已解锁未选',s.empire?.available,'已解锁未选','available');
 }else{
  const {enchant,race,world,other}=spellGroups(s.active,catalog);
  body=group('已吟唱附魔',Array.isArray(s.active)?enchant:null,'已吟唱附魔','acquired');
  if(race.length)body+=group('已施放种族转换',race,'已施放种族转换','acquired');
  if(world.length)body+=group('持续性世界法术',world,'生效中','acquired');
  if(other.length)body+=group('其他已生效法术',other,'生效中','acquired');
  const books=Array.isArray(s.tomes)?s.tomes.filter(t=>t?.id):[];
  body+='<section class="progressGroup"><h3>魔典与研究 <b>'+progressCount(countedBooks(s.tomes))+'</b></h3>';
  if(!books.length)body+='<p class="progressEmpty">'+(Array.isArray(s.tomes)?'暂无魔典':'尚未记录')+'</p>';
  body+=books.filter(t=>t.id!=='general').concat(books.filter(t=>t.id==='general')).map(t=>{
   const e=progressEntry(catalog,t.id),status=t.status==='completed'?'已完成':t.status==='selected'?'已选取':'进度待核';
   const researched=progressIds(t.research),studying=t.researching&&!researched.includes(t.researching);
   const caption=[e.tier?'第 '+e.tier+' 阶':'',e.group,t.id==='general'?'':status,Array.isArray(t.research)?'已研究 '+researched.length+' 项':'研究未记录'].filter(Boolean).join(' · ');
   return '<div class="progressBook">'+chip(t.id,t.id==='general'?'研究项目':status,caption,'bookEntry')+'<div class="progressGrid">'+
    (studying?chip(t.researching,'研究中','','studying'):'')+
    researched.map(id=>active.has(id)?chip(id,'已研究 · 已吟唱','','acquired'):chip(id,'已研究')).join('')+'</div></div>';
  }).join('')+'</section>';
 }
 const notes=Array.isArray(s.notes)?s.notes.filter(n=>typeof n==='string'&&n.trim()):[];
 if(notes.length)body+='<section class="progressNotes"><h3>记录说明</h3>'+notes.map(n=>'<p>'+esc(n)+'</p>').join('')+'</section>';
 return {body,entries};
}
let progressView=null;
function showProgressEntry(button){
 if(!progressView||!button||button===progressView.selected)return;
 const choice=progressView.entries[Number(button.dataset.progressIndex)];
 if(!choice)return;
 if(progressView.selected)progressView.selected.setAttribute('aria-pressed','false');
 button.setAttribute('aria-pressed','true');progressView.selected=button;
 const {data:e,status}=choice;
 const meta=[e.group,e.kind==='general'?'通用研究':e.kind,e.tier?'第 '+e.tier+' 阶':'',status].filter(Boolean).join(' · ');
 html('progressDetail','<div class="progressHeading">'+progressIcon(e)+'<div><h3>'+esc(e.name)+'</h3><p>'+esc(meta)+'</p></div></div>'+
  '<div class="progressSource">游戏原文</div><p class="progressDesc">'+esc(e.desc||'这项的游戏说明暂未收录。')+'</p>');
 $('progressDetail').scrollTop=0;
}
function progressTab(tab){
 if(!progressView)return;
 if(progressView.tab===tab)return;
 progressView.tab=tab;
 const list=$('progressList'),{snapshot,catalog}=progressView;
 const {entries,body}=progressSheet(snapshot,catalog,tab);
 progressView.entries=entries;progressView.selected=null;
 for(const b of $('progressTabs').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.progressTab===tab));
 html('progressList',body);list.scrollTop=0;
 const first=list.querySelector('[data-progress-index]');
 if(first)showProgressEntry(first);
 else html('progressDetail','<p class="progressEmpty">这部分还没有可查看的条目。</p>');
}
function openProgress(tab,decisionId){
 const latest=decisionId===undefined;
 const decision=latest?null:d.items.find(x=>x.id===decisionId);
 const s=progressSnapshot(latest?d.progress?.current:decision?.progressRef);
 if(!s||(!latest&&s.turn>decision.turn))return toast('这条决定暂时没有可查看的进度。');
 // Keep the contents stable while the player reads, even when the live turn advances.
 progressView={snapshot:s,catalog:d.progress.catalog||{}};
 txt('progressTitle',latest?'最新进度':'决策时的进度');
 txt('progressTurn','第 '+s.turn+' 回合');
 txt('progressContext',latest?d.room.name||d.room.title:'T'+decision.turn+' · '+decision.title);
 $('progressDialog').showModal();progressTab(tab);
}
$('progressDialog').addEventListener('error',e=>{if(e.target.tagName==='IMG')e.target.hidden=true},true);
$('progressDialog').onclose=()=>{progressView=null};
for(const type of ['pointerover','focusin','click']){
 $('progressList').addEventListener(type,e=>{
  if(type==='pointerover'&&e.pointerType!=='mouse')return;
  showProgressEntry(e.target.closest('[data-progress-index]'));
 });
}

function header(){
 const r=d.room,l=d.live,t=l.turn||d.chart.at(-1)?.turn||item()?.turn||'—',z=l.resources||{},p=d.chart.find(a=>a.turn===t)||{};
 const liveView=!!r.online&&!d.feedbackOnly&&!d.readOnly;
 $('watchOpen').hidden=!liveView;
 if(!liveView&&$('watchView').open){stopWatch();txt('watchStatus','本局已离线，实况已停止。');}
 txt('pageTitle',r.title);document.title=(d.feedbackOnly?'战局复盘 · ':'')+r.title+' · 第 '+t+' 回合';
 document.querySelectorAll('[data-go]').forEach(b=>b.classList.toggle('chosen',b.dataset.go===page));
 html('bar','<div class="mission"><div class="turn">第 <b>'+esc(t)+'</b> 回合</div><div><strong>'+esc(r.goal)+'</strong><p>'+esc([r.name,r.world,r.stage].filter(Boolean).join(' · '))+latestProgress()+'</p></div></div><div class="rich">'+
  metric('gold','黄金',z.gold?.stock??p.gold,z.gold?.income??p.gpt)+metric('mana','法力',z.mana?.stock??p.mana,z.mana?.income??p.mpt)+metric('imp','帝权',z.imperium?.stock??p.imp,z.imperium?.income??p.ipt)+metric('book','知识',z.knowledge??p.knowledge)+'</div>');
 let m=d.control.mode,on=!d.feedbackOnly&&m!=='free',g=!d.feedbackOnly&&newGuide();
 $('stop').classList.toggle('holding',on);$('stop').disabled=!r.online&&!on;
 html('stop',icon(on?'play':'pause')+'<span>'+(r.online||on?controlNames[m]:'复盘模式')+'</span>'+icon('down'));
 inboxBadge();
 let note=error?'本机连接中断，保留最后一次读数。恢复连接后再提交。':g?'有新指导待确认，后续下令已受保护。 '+act('go','messages','打开留言'):'';
 if(on)note+=(note?'　':'')+({now:'暂停已登记，后续点击和按键将被拦截。',battle:'已预约在下一次战斗预览、选择自动或手动前停下。',turn:'已预约在下次提交战略回合前停下。',held:'已拦截下一次下令。'}[m])+act('hold','free','解除停点');
 if(!note&&focus&&focus!==r.current)note='正在回看第 '+item().turn+' 回合，顶部资源始终显示'+(d.feedbackOnly?'该局最后记录。':'最新战局。')+act('go','live',r.online?'返回当前决定':'返回终局');
 $('appeal').hidden=!note;html('appeal',note);
 let a=d.meter;
 txt('net',a&&d.at-a.at<90000?'整机近 1 小时上行 '+(a.rolling/1e6).toFixed(1)+' MB / 10 GB':'');
 txt('status',error?'本机连接中断':'仅本机 · '+(r.online?'最近画面 '+clock(l.at)+' · 主控最近检查 '+(d.lastCheck?rel(d.lastCheck,d.at):'待接入'):'战局已封存 · 可继续复盘留言'));
}
function drawMenu(){
 let m=d.control.mode;
 const line=(v,iconName,text,sub)=>act('hold',v,icon(iconName)+'<span><b>'+text+'</b><small>'+sub+'</small></span>');
 html('control','<h3>何时暂停下令</h3>'+(m!=='free'?line('free','play','解除停点','允许主控继续，仍需处理待确认的指导'):'')+
   (m!=='held'&&d.room.online?line('now','pause','从现在起暂停','拦住接下来新的游戏点击与按键')+
   line('battle','battle','下次战斗前','留在自动与手动的选择画面')+
   line('turn','turn','提交本回合前','先看城建、移动与剩余资源'):'')+
   '<p>每次设置一个停点。已发出的操作、对手回合和进行中的自动战斗不会被撤回。</p>');
 $('control').dataset.version=d.control.version;
}
function toggleMenu(show){
 let el=$('control');if(show){drawMenu();el.hidden=false;el.showPopover?.()}else{el.hidePopover?.();el.hidden=true}
 $('stop').setAttribute('aria-expanded',String(show));
}
function frames(x){
 let tabs=[{f:x.frame,s:x.labels?.[0]||(x.after?(x.tag==='战斗'?'战前':'行动前'):'决策时')}];
 if(x.after)tabs.push({f:x.after,s:x.labels?.[1]||(x.tag==='战斗'?'战果':'行动后')});
 (x.gallery||[]).forEach((f,i)=>tabs.push({f,s:x.labels?.[tabs.length]||'补充 '+(i+1)}));
 return tabs.filter(a=>a.f);
}
function reviewTextOnly(x){
 return d.feedbackOnly&&(!currentFrame||!$('missing').hidden||!frames(x).some(t=>t.f===currentFrame));
}
const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ';
const validPoint=p=>Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&v>=0&&v<=1);
function pointsOf(m){
 const a=Array.isArray(m?.pins)?m.pins:validPoint(m?.pin)?[m.pin]:[];
 return a.length<=26&&a.every(validPoint)?a:[];
}
function markHTML(a){
 return a.map(([x,y],i)=>'<span class="marker letterPin" role="img" aria-label="标记 '+alphabet[i]+'" style="--x:'+(x*100)+'%;--y:'+(y*100)+'%;--px:'+(x>.92?'-':'')+'15px;--py:'+(y<.13?'':'-')+'16px"><b>'+alphabet[i]+'</b></span>').join('');
}
function paintMarks(){
 const e=markHTML(pins),n=pins.length;
 $('picture').querySelector('.marks').innerHTML=e;
 if(!$('zoom').open||!$('largePin').hidden)$('zoomBox').querySelector('.marks').innerHTML=e;
 for(let x of ['frame','big'])$(x).classList.toggle('pointer',marking);
 for(let x of ['pin','largePin']){
  const b=$(x);
  b.classList.toggle('active',marking);
  b.setAttribute('aria-pressed',String(marking));
  b.querySelector('span').textContent=marking?(x==='largePin'&&n<26?'完成 · 下一点 '+alphabet[n]:'完成'):'标记';
 }
 $('hint').hidden=!marking;
 $('hint').querySelector('[data-undo]').hidden=!n;
 txt('nextMark',n===26?'已标到 Z':'点击画面标记 '+alphabet[n]);
 $('zoomUndo').hidden=!n||$('largePin').hidden;
 txt('zoomUndo',n?'撤销 '+alphabet[n-1]:'撤销');
 $('attach').hidden=!n;
 if(n)html('attach',icon('pin')+'<span>'+(n===1?'标记 A':'标记 A–'+alphabet[n-1]+' · '+n+' 处')+'</span>'+act('undo',1,'撤销 '+alphabet[n-1])+act('unpin',1,'清空'));
}
function showImage(x){
 const live=d.live,following=!focus&&!frozen&&d.room.online, fid=frozen||(following&&live.frame)||x.after||x.frame;
 const shown=frames(x),tab=shown.find(a=>a.f===fid);
 const same=!!fid&&fid===live.frame&&following;
 if(currentFrame!==fid){currentFrame=fid;$('missing').hidden=!!fid;$('frame').style.visibility=fid?'visible':'hidden';
 if(fid){$('frame').alt='第 '+x.turn+' 回合 · '+x.title;$('frame').src=viewUrl(fid)}}
 const t=Number(fid)/1e6;
 html('screenName','<span class="lit '+(same?'':'past')+'">'+(same?'最新画面':frozen?'已锁定':'回看')+'</span><b>'+esc(same?sceneNames[live.screen]||'游戏画面':tab?.s||'留存画面')+'</b><small>'+esc(same?rel(live.at,d.at):'第 '+x.turn+' 回合')+'</small>');
 html('frameProgress',frameProgress(x));
 html('frameTabs','<div class="actions">'+(x.id===d.room.current&&d.room.online?act('follow','1',icon('live')+'跟随现场',following?'chosen':''):'')+
 shown.map(t=>act('frame',t.f,esc(t.s),!following&&t.f===fid?'chosen':'')).join('')+'</div><time title="画面记录时间">'+clock(t)+'</time>');
 if(!$('zoom').open)paintMarks();
}


let reviewed=new Set(),unreviewedOnly=false,reviewOnly=false,pendingOnly=false;
function asksPlayer(x){
 if(d.readOnly||!String(x.question||'').trim())return false;
 if(typeof x.needsAnswer==='boolean')return x.needsAnswer;
 const ids=d.room.reviewIds;
 return isNow(x)||(!Array.isArray(ids)||ids.includes(x.id));
}
const pendingAnswer=x=>asksPlayer(x)&&!reviewed.has(x.id);
function questionLabel(x){
 return !asksPlayer(x)?'复盘思路':pendingAnswer(x)?'请你回答':'你已留言';
}
function countsAsReview(m){
 // A declined suggestion is still feedback. Ignore only explicitly withdrawn misclicks.
 if(m.withdrawn===true||m.status==='withdrawn')return false;
 if(m.kind==='choice'&&m.replies?.some(r=>r.status==='declined'&&
   /(?:撤销|作废)(?:了|这次|本次|该|这条|这一|的){0,3}误(?:点|选|触)|误(?:点|选|触)[，,、 ]*已(?:撤销|作废)/.test(r.body)))return false;
 return Object.hasOwn(kindNames,m.kind)&&!!m.target;
}
function thumb(x){
 const checked=reviewed.has(x.id)?'<span class="reviewed" title="你已在这条决定下留言">'+icon('check')+'已评</span>':'';
 return '<span class="thumb">'+(x.frame?'<img loading="lazy" src="'+viewUrl(x.frame,'small')+'" alt="">':'')+'<b>第 '+x.turn+' 回合</b>'+checked+'</span>';
}
function thread(m,wide=false){
 let replies=m.replies.map((r,i)=>!hasAnswer(r)?'':'<div class="answer" data-answer-key="'+esc(answerKey(m,i))+'"><div class="row"><b>主控 · '+statusNames[r.status]+'</b><time>'+clock(r.ts)+'</time></div><p>'+esc(r.body)+'</p>'+(r.frame?act('reply',r.frame,'查看结果画面'):'')+(d.features?.followup?act('discuss-more',m.id+'.'+i,'继续聊','continueThread'):'')+'</div>').join('');
 const own=m.id+'.message';
 const more=d.features?.messageFollowup&&(!answered(m)||followDraft(own))?
  act('discuss-more',own,answered(m)?'继续补充草稿':'继续聊','continueThread'):'';
 const quote=m.replyTo?'<div class="said"><span>'+(m.replySource==='message'?'接着你的留言':'接着主控的答复')+'</span><p>'+esc(m.quote||'已查看')+'</p>'+act('history',m.id,'查看对话')+'</div>':'';
 const count=pointsOf(m).length;
 const image=m.frame?act('viewmsg',m.id,icon(count?'pin':'expand')+(count?'查看标记 A'+(count>1?'–'+alphabet[count-1]:''):'查看当时画面')):'';
 return '<article class="chatitem"><div class="row">'+(wide?act('jump',m.target,'第 '+m.turn+' 回合 · '+esc(m.title)):'')+'<time>'+clock(m.ts)+'</time></div>'+
 '<div class="row"><strong>'+kindNames[m.kind]+'</strong><small>'+statusNames[m.status]+'</small></div>'+quote+'<p>'+esc(m.body)+'</p>'+
 (more||image?'<div class="messageActions">'+image+more+'</div>':'')+replies+'</article>';
}
let pendingChoice=null;
function validChoice(x){
 const p=pendingChoice;
 return !!p&&isNow(x)&&p.id===x.id&&p.revision===x.revision&&x.options?.[p.index]===p.value;
}
function choiceButtons(x){
 const selected=validChoice(x)?pendingChoice:null;
 const choices=x.options.map((v,j)=>'<button data-choice="'+j+'" aria-pressed="'+(selected?.index===j)+'">'+esc(v)+'</button>').join('');
 return '<div class="quick">'+choices+'</div>'+(selected?
 '<div class="choiceConfirm"><span>已选「'+esc(selected.value)+'」</span>'+act('cancel-choice',1,'取消')+act('confirm-choice',1,'确认提交','gold')+'</div>':
 '<small class="choiceHint">点选后需确认才会提交</small>');
}
function choiceLock(){
 document.querySelectorAll('#brief .question button').forEach(b=>b.disabled=posting||error);
}
function rightPanel(x){
 const own=isNow(x),messages=d.messages.filter(m=>m.target===x.id);
 if(!validChoice(x))pendingChoice=null;
 if(!own||kind!=='guide')kind='ask';
 html('planHead','<span class="capname">'+icon(discuss?'chat':'compass')+'<strong class="label">'+(discuss?'本条讨论':own?'当前决策':'决策回顾')+'</strong></span>'+
 (discuss?act('discuss','0',icon('left')+'回到决定'):'<span class="lit '+(own&&d.control.mode!=='held'?'':'past')+'">'+esc(own?(d.control.mode==='held'||newGuide()?'等待确认':d.room.stage):x.result?'已核对结果':'待复核')+'</span>')+
 '<button type="button" class="decisionRead" id="detailRead"></button>');
 detailReadState(x);
 html('planProgress',progressButtons(x));
 $('brief').hidden=discuss;$('discussion').hidden=!discuss;
 html('brief','<h1>'+esc(x.title)+'</h1><p class="action">'+esc(x.action)+'</p>'+
 (x.facts?.length?'<ul class="facts">'+x.facts.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>':'')+
 '<div class="minor">'+icon('compass')+(own?'我的判断':'判断依据')+'</div><p class="copy">'+esc(x.why)+'</p>'+
 (x.result?'<div class="minor green">'+icon('check')+'实际结果</div><p class="copy">'+esc(x.result)+'</p>':'')+
 (x.alternative||x.refs?.length?'<details><summary>'+[x.alternative?'另一种打法':'',x.refs?.length?'原始依据':''].filter(Boolean).join('与')+'</summary><p>'+esc(x.alternative)+'</p><p class="faint">'+esc(x.refs?.join('　'))+'</p></details>':'')+
 (String(x.question||'').trim()?'<div class="question"><small>'+questionLabel(x)+'</small>'+esc(x.question)+(own&&x.options?.length?choiceButtons(x):'')+'</div>':''));
 choiceLock();
 if(discuss)html('discussion','<h3>'+esc(x.title)+'</h3>'+(messages.length?messages.map(m=>thread(m)).join(''):'<div class="loading">这里还没有留言<br>提问、建议和我的回复都会留在这条决定下。</div>'));
 if(discuss)inboxBadge();
 html('showChat',icon(discuss?'compass':'chat')+(discuss?'回到决定':'讨论 '+messages.length));
 html('kinds',own?['ask','guide'].map(k=>act('kind',k,kindNames[k],kind===k?'chosen':'')).join(''):'<label for="message">留言</label>');
 $('message').placeholder=kind==='guide'?'告诉我接下来该怎么做…':'写下你的问题、建议或想法…';
 $('submit').disabled=posting||error;
 $('pin').disabled=reviewTextOnly(x)||!currentFrame||!$('missing').hidden||!!d.readOnly;
 txt('binding','第 '+x.turn+' 回合 · '+(reviewTextOnly(x)?'只附文字':pins.length?'附图与 '+pins.length+' 处标记':frozen?'已锁定画面':'附当前画面'));
 txt('explain',d.feedbackOnly?'只在该局这条决定下留言，主控查看后可以回复。':kind==='guide'?'发出后先拦住下令，等主控确认。':own?'普通留言不暂停下令。':'留言会保留在这条决定的讨论中。');
}
// Hero records are separate observations. Opening them must not rebind a draft or its map pin.
let heroSelection='';
const heroKey=h=>String(h.id||h.name);
const heroTurn=t=>t?'第 '+esc(t)+' 回合':'回合未记';
const heroFrame=f=>typeof f==='string'&&/^[0-9]{15,23}$/.test(f);
const heroLevel=h=>h.level==null?'等级未核实':esc(h.level)+' 级';
function heroRoster(){
 return (Array.isArray(d?.room?.heroes)?d.room.heroes:[]).filter(h=>typeof h?.name==='string'&&h.name.trim());
}
function heroMark(p){
 return Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&v>=0&&v<=1)?
 '<span aria-hidden="true" class="marker" style="--x:'+p[0]*100+'%;--y:'+p[1]*100+'%"></span>':'';
}
function heroList(label,value){
 const entries=(Array.isArray(value)?value:[value]).filter(v=>typeof v==='string'&&v.trim());
 return '<div class="heroList"><dt>'+label+'</dt><dd>'+(entries.length?entries.map(v=>'<span>'+esc(v)+'</span>').join(''):'<small>未记录</small>')+'</dd></div>';
}
function renderHeroes(){
 const list=heroRoster(),box=$('heroes');
 box.hidden=$('heroJump').hidden=!list.length;
 if(!list.length){heroSelection='';box.open=false;return}
 const hero=list.find(h=>heroKey(h)===heroSelection)||list.find(h=>h.leader)||list[0];
 heroSelection=heroKey(hero);
 const name=esc(hero.name),level=heroLevel(hero),place=esc(hero.location||'位置未核实'),when=heroTurn(hero.mapTurn??hero.turn);
 html('heroHead','<strong>'+icon('imp')+'领袖与英雄</strong><span class="heroName">'+name+' · '+level+'</span>'+
  '<span class="heroPlace">'+icon('pin')+'<span>'+place+'</span><small>'+when+'</small></span>'+icon('down'));
 if(!box.open)return;
 const focused=$('heroTabs').contains(document.activeElement);
 html('heroTabs',list.map((h,i)=>'<button data-hero="'+i+'" aria-pressed="'+(h===hero)+'">'+
  (h.leader?icon('imp')+'<span>领袖</span>':'')+esc(h.name)+'<small>'+heroLevel(h)+'</small></button>').join(''));
 if(focused)$('heroTabs').querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
 const map=heroFrame(hero.map)?act('hero-view','map','<img alt="放大'+name+'的位置图" src="'+viewUrl(hero.map)+'">'+heroMark(hero.pin)+'<span class="heroExpand">'+icon('expand')+'</span>','heroMap'):'';
 const profile=heroFrame(hero.frame)?act('hero-view','frame',icon('expand')+'人物原图'):'';
 const stats=[['生命',hero.hp],['攻击',hero.attack],['防御',hero.defense],['抗性',hero.resistance],['状态抗性',hero.statusResistance],['移动',hero.speed]];
 html('heroCard','<div class="heroLayout'+(map?'':' noMap')+'"><div class="heroLocation">'+map+
  '<div>'+icon('pin')+'<b>'+place+'</b><small>'+when+'</small></div></div>'+
  '<div class="heroData"><div class="heroTitle"><h3>'+name+'</h3><b>'+level+'</b><span>'+esc(hero.role)+'</span></div>'+
  '<div class="heroSource">资料 · '+heroTurn(hero.turn)+profile+'</div>'+
  '<dl class="heroStats">'+stats.map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+esc(v??'—')+'</dd></div>').join('')+'</dl>'+
  '<dl>'+heroList('技能',hero.skills)+heroList('装备',hero.equipment)+'</dl>'+
  (hero.note?'<p>'+esc(hero.note)+'</p>':'')+'</div></div>');
}
$('heroes').ontoggle=renderHeroes;
$('heroJump').onclick=()=>{
 $('heroes').open=true;renderHeroes();
 $('heroHead').focus({preventScroll:true});$('heroes').scrollIntoView({block:'start'});
};
$('heroes').onclick=e=>{
 const b=e.target.closest('button');if(!b)return;
 const heroes=heroRoster(),h=heroes.find(h=>heroKey(h)===heroSelection);
 if(b.dataset.hero!==undefined){
  const next=heroes[Number(b.dataset.hero)];if(next){heroSelection=heroKey(next);renderHeroes()}
  return;
 }
 const k=b.dataset.heroView;
 if(!h||!['map','frame'].includes(k)||!heroFrame(h[k]))return;
 const turn=k==='map'?h.mapTurn??h.turn:h.turn;
 zoom(h[k],false,h.name+(k==='map'?' · 位置':' · 人物资料')+(turn?' · 第 '+turn+' 回合':''));
 if(k==='map')$('zoomBox').querySelector('.marks').innerHTML=heroMark(h.pin);
};
$('heroCard').addEventListener('error',e=>{
 const map=e.target.closest('.heroMap');
 if(map){map.disabled=true;map.textContent='位置图暂不可用'}
},true);

function reviewCases(){
 const ids=d.room.reviewIds;
 if(!Array.isArray(ids))return [];
 const byId=new Map(d.items.map(x=>[x.id,x]));
 return [...new Set(ids)].map(id=>byId.get(id)).filter(Boolean);
}
const reviewHash=()=>/^#review=([a-zA-Z0-9_-]{1,70})$/.exec(location.hash)?.[1]||'';
function syncReviewLink(id=''){
 if(location.hash&&!reviewHash())return;
 const fragment=id&&reviewCases().some(x=>x.id===id)?'#review='+id:'';
 if(fragment!==location.hash)history.replaceState(null,'',location.pathname+location.search+fragment);
}
function reviewLinks(){
 const cases=reviewCases();
 $('reviewLinks').hidden=page!=='live'||!cases.length;
 if($('reviewLinks').hidden)return;
 const selected=item()?.id;
 html('reviewLinks','<strong>'+(d.feedbackOnly?'关键回合':'复盘点 · '+cases.length)+'</strong><div>'+cases.map(x=>{
  const label=(x.shortTitle)||x.title.replace(/^(?:T\d+|第\s*\d+\s*回合)\s*[·｜：:、-]?\s*/i,'')||x.title;
  return '<button data-jump="'+esc(x.id)+'" title="'+esc(x.title)+'" aria-pressed="'+(x.id===selected)+'"><b>T'+esc(x.turn)+'</b><span>'+esc(label)+'</span>'+
   (reviewed.has(x.id)?'<em aria-label="已留言">'+icon('check')+'</em>':'')+'</button>';
 }).join('')+'</div>');
}
window.addEventListener('hashchange',()=>{
 const id=reviewHash();
 if(d&&id&&d.items.some(x=>x.id===id))navigate('live',id);
});
// Only explicit navigation resumes centering after someone scrolls the strip.
const trail=$('trail');
let followMoment=true,centeredLeft=0;
function centerMoment(){
 if(!trail.clientWidth||!followMoment)return;
 const selected=trail.querySelector('.selected');
 if(!selected)return;
 const card=selected.getBoundingClientRect(),edge=trail.getBoundingClientRect().left+trail.clientLeft;
 const target=trail.scrollLeft+card.left-edge+(card.width-trail.clientWidth)/2;
 trail.scrollLeft=Math.max(0,Math.min(target,trail.scrollWidth-trail.clientWidth));
 centeredLeft=trail.scrollLeft;
}
trail.addEventListener('scroll',()=>{
 if(trail.clientWidth&&Math.abs(trail.scrollLeft-centeredLeft)>1)followMoment=false;
},{passive:true});
if(typeof ResizeObserver!=='undefined')new ResizeObserver(centerMoment).observe(trail);
function drawMoments(x,center){
 const markup=ordered().map(t=>act('jump',t.id,thumb(t)+'<span class="one">'+esc(t.title)+'</span>','moment'+(t.id===x.id?' selected':''))).join('');
 if(center)followMoment=true;
 if(markup===trail._prev){if(center)centerMoment();return}
 // Preserve the visible card, even when a new turn is prepended by a poll.
 let anchor,left;
 if(!followMoment&&trail.clientWidth){
  const edge=trail.getBoundingClientRect().left+trail.clientLeft;
  anchor=Array.from(trail.children).find(el=>el.getBoundingClientRect().right>edge);
  if(anchor)left=anchor.getBoundingClientRect().left;
 }
 html('trail',markup);
 if(followMoment)centerMoment();
 else if(anchor){
  const same=Array.from(trail.children).find(el=>el.dataset.jump===anchor.dataset.jump);
  if(same)trail.scrollLeft+=same.getBoundingClientRect().left-left;
 }
}
function draw(center=false){
 if(!d)return;
 $('load').hidden=true;$('main').hidden=false;header();reviewLinks();
 const show=page==='live';$('command').hidden=!show;$('secondary').hidden=show;
 if(!show){secondary();return}
 const x=item();if(!x){$('command').hidden=true;$('load').hidden=false;txt('load','等待主控发布首条决定');return}
 showImage(x);rightPanel(x);renderHeroes();
 drawMoments(x,center);
}
async function refresh(){
 if(checking)return;checking=true;
 try{
  const headers=d?.progress&&d.progressTag?{'X-AoW4-Progress':d.progressTag}:{};
  const response=await fetch('/state',{headers,cache:'no-store',signal:AbortSignal.timeout(6500)});
  if(!response.ok)throw new Error('offline');
  let s=await response.json();
  if(s.progressUnchanged===true&&d?.progressTag&&s.progressTag===d.progressTag)s.progress=d.progress;
  if(d&&d.room.current!==s.room.current&&!focus){
   if($('message').value||frozen||discuss)focus=d.room.current;
   else{kind='ask';pins=[];frozen='';marking=false}
  }
  if(d&&s.seq!==lastAgentSeq&&s.events.some(e=>e.kind==='reply'&&hasAnswer(e.body||{})&&e.ts>d.at))toast('主控有新回复，请查看留言');
  if(!d&&s.items.some(x=>x.id===reviewHash()))focus=reviewHash();
  const initial=!d;
  d=s;if(initial)restoreDraft();
  reviewed=new Set(s.messages.filter(countsAsReview).map(m=>m.target));
  lastAgentSeq=s.seq;error=false;draw();
 }catch(e){
  error=true;if(d){header();$('submit').disabled=true;choiceLock()}else txt('load','未能读取本机战局，稍后会自动重连。');
  console.error(e);
 }finally{checking=false}
}


let retry=null;
let followTarget=null;
const followDrafts=new Map();
// Keep each unfinished supplement in this tab only, even across a reload.
function followDraft(key){
 if(!followDrafts.has(key)){
  let value='';
  try{value=sessionStorage.getItem('aow4:follow:'+key)||''}catch{}
  followDrafts.set(key,value);
 }
 return followDrafts.get(key);
}
function saveFollowDraft(key,text){
 followDrafts.set(key,text);
 try{
  if(text)sessionStorage.setItem('aow4:follow:'+key,text);
  else sessionStorage.removeItem('aow4:follow:'+key);
 }catch{}
}
function followUp(value,historyOnly=false){
 const [key,answer]=value.split('.'),own=answer==='message';
 const index=historyOnly?undefined:own?null:Number(answer);
 const byId=new Map(d.messages.map(m=>[m.id,m]));
 let message=byId.get(key),i=index;
 if(!message||(!historyOnly&&(own?!d.features?.messageFollowup:!message.replies[i])))return;
 const quote=(role,body)=>'<div><strong>'+role+'</strong><p>'+esc(body||'已查看')+'</p></div>';
 let chain=[],seen=new Set();
 while(message&&!seen.has(message.id)){
  seen.add(message.id);
  const answers=i===null?[]:i===undefined?message.replies:message.replies.slice(i,i+1);
  chain.unshift(quote('你',message.body)+answers.map(a=>quote('主控',a.body)).join(''));
  i=message.replySource==='message'?null:message.replyIndex;message=byId.get(message.replyTo);
 }
 const original=byId.get(key);
 txt('followTitle','第 '+original.turn+' 回合 · '+(historyOnly?'对话记录':'继续聊'));
 html('replyChain',chain.join(''));
 followTarget=historyOnly?null:{value,key,index,target:original.target};
 $('followText').value=historyOnly?'':followDraft(value);
 $('followText').placeholder=own?'接着这条留言补充…':'接着这条答复说…';
 txt('followSend',own?'发送补充':'发送续评');
 $('followText').hidden=$('followLabel').hidden=$('followSend').hidden=historyOnly;
 txt('followHint',historyOnly?original.title:own?'补充会单独保存，原留言仍保留。':'沿用原决定和画面。续评不会暂停下令。');
 $('follow').showModal();
 $('replyChain').scrollTop=$('replyChain').scrollHeight;
 if(!historyOnly)$('followText').focus();
}
$('followText').oninput=()=>{if(followTarget)saveFollowDraft(followTarget.value,$('followText').value)};
$('follow').onclose=()=>{followTarget=null};
async function sendFollow(){
 const f=followTarget,body=$('followText').value.trim();
 if(!f||posting)return;
 if(!body){$('followText').focus();return txt('followHint','先写点内容再发送。')}
 if(error)return txt('followHint','本机服务连接中，请稍后再试。');
 const own=f.index===null;
 if(own&&!d.features?.messageFollowup)return txt('followHint','服务正在更新。草稿已保留，请稍后再试。');
 const controls=$('follow').querySelectorAll('button,textarea');
 controls.forEach(b=>b.disabled=true);
 const ref=own?{replySource:'message'}:{replyIndex:f.index};
 const ok=await post({op:'message',kind:'ask',body,target:f.target,replyTo:f.key,...ref});
 controls.forEach(b=>b.disabled=false);
 if(!ok){txt('followHint',$('toast').textContent||'没有收到回执，请重试');return}
 saveFollowDraft(f.value,'');followTarget=null;$('follow').close();messageFilter='all';
 await refresh();draw();
 if(page==='live')$('discussion').scrollTop=$('discussion').scrollHeight;
 toast(own?'补充已保存，原留言仍保留。':'已保存续评，附上原答复和对应画面。');
}
$('follow').oncancel=e=>{if(posting)e.preventDefault()};
$('followSend').onclick=sendFollow;
$('followText').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&(e.ctrlKey||e.metaKey)){e.preventDefault();sendFollow()}};
async function post(payload){
 if(posting||error)return false;
 posting=true;$('submit').disabled=true;choiceLock();
 const finger=JSON.stringify(payload),uid=retry?.finger===finger?retry.uid:id();retry={finger,uid};
 try{
  const res=await fetch('/submit',{method:'POST',headers:{'Content-Type':'application/json','X-AoW4-Desk':'1'},body:JSON.stringify({...payload,uid}),signal:AbortSignal.timeout(6800)});
  const v=await res.json();
  if(!v.ok){if(res.status<500)retry=null;throw new Error(v.error||'未提交')}
  retry=null;return true;
 }catch(e){toast(e.message==='Failed to fetch'||e.name==='TimeoutError'?'未收到回执，可重试同一条消息':e.message,true);return false}
 finally{posting=false;$('submit').disabled=error;choiceLock()}
}
function lock(){if(!frozen)frozen=currentFrame}
function resetScene(){pendingChoice=null;pins=[];marking=false;frozen='';discuss=false;kind='ask';$('brief').scrollTop=0;$('discussion').scrollTop=0}
const draftKey='aow4:drafts:v2';
let drafts=Object.create(null);
try{
 const cache=JSON.parse(sessionStorage.getItem(draftKey)||'{}');
 for(const [k,v] of Object.entries(cache)){
  if(!v||typeof v.text!=='string'||v.text.length>1200||!['ask','guide'].includes(v.kind)||typeof v.frozen!=='string'||!/^([0-9]{15,23})?$/.test(v.frozen))continue;
  drafts[k]={text:v.text,kind:v.kind,pins:pointsOf(v),frozen:v.frozen};
 }
}catch{}
function storeDrafts(){
 try{sessionStorage.setItem(draftKey,JSON.stringify(drafts));return true}catch{return false}
}
function restoreDraft(){
 const saved=drafts[item()?.id];
 if(!saved)return;
 $('message').value=saved.text;kind=saved.kind;pins=pointsOf(saved);frozen=saved.frozen;
}
function preserve(){
 if(!d||!item()||page!=='live')return;
 let k=item().id;
 if($('message').value||pins.length)drafts[k]={text:$('message').value,kind,pins,frozen};
 else delete drafts[k];
 storeDrafts();
}
function navigate(p,ref='',fid=''){
 if(!d||posting)return;
 const withinLive=p==='live'&&page==='live';
 syncReviewLink(p==='live'?ref:'');
 preserve();resetScene();focus=ref;page=p;
 $('message').value='';
 visibleReplies.clear();
 if(p==='live'){
   restoreDraft();
   if(fid&&frozen!==fid){frozen=fid;pins=[]}
 }
 draw(p==='live');
 if(!withinLive)window.scrollTo(0,0);
}
function clearMark(last=false){
 if(posting||!pins.length)return;
 pins=last?pins.slice(0,-1):[];
 if(!last)marking=false;
 paintMarks();rightPanel(item());preserve();
}
function setImage(fid){
 if(posting||fid&&fid===currentFrame&&pins.length)return;
 if(pins.length&&fid!==currentFrame&&!confirm('切换画面会清除当前标记，要切换吗？'))return;
 marking=false;pins=[];frozen=fid;preserve();
 if(!fid&&item().id===d.room.current){focus='';syncReviewLink()}
 draw();
}
async function message(choice){
 if(posting||error)return;
 if(choice!==undefined&&(!validChoice(item())||choice!==pendingChoice.index))return;
 const x=item(),picked=choice!==undefined,body=picked?x.options[choice]:$('message').value.trim();
 if(!body){$('message').focus();return toast('请先写下想说的话')}
 const textOnly=reviewTextOnly(x);
 if(textOnly&&pins.length)return toast('这张画面无法随决定保存，请清除标记后发送文字。',true);
 if(pins.length>1&&!d.features?.multiPin)return toast('服务正在更新，标记和草稿已保留，请稍后发送。',true);
 const coords=d.features?.multiPin?{pins:pins.slice()}:{pin:pins[0]||null};
 const payload={op:'message',target:x.id,kind:picked?'choice':kind,body,revision:x.revision,frame:textOnly?'':currentFrame,...coords};
 lock();
 if(await post(payload)){
  pendingChoice=null;
  if(!picked){$('message').value='';delete drafts[x.id];storeDrafts();pins=[];marking=false}
  discuss=true;focus=x.id;await refresh();draw();
  $('discussion').scrollTop=$('discussion').scrollHeight;
  toast(payload.kind==='guide'?'指导已保存，主控确认前不再下令。':'已保存。可在讨论中查看后续答复。');
 }else await refresh()
}
function flipDiscussion(v){discuss=v;rightPanel(item());(discuss?$('discussion'):$('brief')).scrollTop=0}
function doneMark(){
 marking=false;paintMarks();preserve();
 if($('zoom').open)$('zoom').close();
 $('message').focus({preventScroll:true});
}
function markStart(){
 if(!d||d.readOnly||posting||!currentFrame||reviewTextOnly(item()))return;
 if(marking)return doneMark();
 lock();marking=true;draw();paintMarks();
}
function imageClick(event){
 if(event.target.id==='big'&&$('largePin').hidden)return toggleScale();
 if(!marking){
  if(event.target.id==='big')toggleScale();else zoom(currentFrame);
  return;
 }
 if(posting||pins.length>=alphabet.length)return;
 const r=event.target.getBoundingClientRect();
 if(!r.width||!r.height)return;
 const pt=[(event.clientX-r.left)/r.width,(event.clientY-r.top)/r.height].map(x=>Math.max(0,Math.min(1,Math.round(x*100000)/100000)));
 if(!validPoint(pt))return;
 if(pins.some(p=>Math.hypot((p[0]-pt[0])*r.width,(p[1]-pt[1])*r.height)<4))return;
 pins=[...pins,pt];paintMarks();rightPanel(item());preserve();
}
function zoom(fid,allow=true,label=''){
 if(!fid)return;
 $('big').src=viewUrl(fid,'full');$('largePin').hidden=!allow||!!d.readOnly;
 $('zoomUndo').hidden=true;
 txt('zoomTitle',label||'第 '+item().turn+' 回合 · '+item().title);
 $('zoomBox').classList.remove('raw');txt('scale','原始尺寸');
 if(allow){lock();draw()}else{
  $('big').classList.remove('pointer');
  $('zoomBox').querySelector('.marks').innerHTML='';
 }
 $('zoom').showModal();
}
function toggleScale(){let on=$('zoomBox').classList.toggle('raw');txt('scale',on?'适合窗口':'原始尺寸')}
// The session prelude scopes this browser's flags to the bound room.
// These are neither reviews nor reply receipts and never post to the operator.
let readOnlyFilter=false;
const unsavedReadFlags=new Map(),decisionReadKey=id=>'decision-read:'+id;
function decisionIsRead(id){
 if(unsavedReadFlags.has(id))return unsavedReadFlags.get(id);
 try{return localStorage.getItem(decisionReadKey(id))==='1'}catch{return false}
}
function setDecisionRead(id,read){
 const key=decisionReadKey(id);
 try{if(read)localStorage.setItem(key,'1');else localStorage.removeItem(key)}catch{}
 unsavedReadFlags.delete(id);
 if(decisionIsRead(id)===read)return true;
 unsavedReadFlags.set(id,read);
 return false;
}
// Keep the same button, image, draft and scroll position while the flag changes.
function detailReadState(x){
 const b=$('detailRead');
 if(!x||!b)return;
 const read=decisionIsRead(x.id);
 b.dataset.decisionRead=x.id;
 b.setAttribute('aria-pressed',String(read));
 b.title=read?'恢复到决策簿列表':'在决策簿中收起此条，不发送留言';
 html('detailRead',icon(read?'left':'check')+(read?'撤销已阅':'已阅'));
}
function toggleDecisionRead(id,detail){
 const x=item();
 if(detail?(page!=='live'||x?.id!==id):page!=='archive')return;
 const read=detail?!decisionIsRead(id):!readOnlyFilter;
 const saved=setDecisionRead(id,read);
 if(detail)detailReadState(x);else drawArchive();
 if(!saved)toast('浏览器未保存，本次打开页面期间有效。',true);
 else if(!detail)toast(read?'已收起，可在「只看已阅」中撤销。':'已恢复到决策簿。');
}
window.addEventListener('storage',e=>{
 if(!d||(e.key&&!e.key.includes('decision-read:')))return;
 if(page==='archive')drawArchive();
 if(page==='live')detailReadState(item());
});
function drawArchive(){
 const cases=reviewCases();
 if(!cases.length)reviewOnly=false;
 $('onlyReview').hidden=!cases.length;
 txt('onlyReview',d.feedbackOnly?'只看重点':'复盘点 · '+cases.length);
 $('onlyReview').setAttribute('aria-pressed',String(reviewOnly));
 const matches=(reviewOnly?cases:ordered()).filter(x=>(!filter||x.tag===filter)&&(!query||[x.title,x.why,x.action,x.question,x.result,x.shortTitle,'T'+x.turn,...(x.facts||[])].join(' ').toLowerCase().includes(query.toLowerCase())));
 const read=[],visible=[];
 for(const x of matches)(decisionIsRead(x.id)?read:visible).push(x);
 const left=visible.filter(x=>!reviewed.has(x.id)),pending=left.filter(asksPlayer);
 if(d.readOnly)pendingOnly=false;
 const cards=readOnlyFilter?read:pendingOnly?pending:unreviewedOnly?left:visible;
 txt('onlyRead','只看已阅 · '+read.length);
 $('onlyRead').setAttribute('aria-pressed',String(readOnlyFilter));
 $('onlyPending').hidden=!!d.readOnly;
 txt('onlyPending','只看待答 · '+pending.length);
 $('onlyPending').setAttribute('aria-pressed',String(pendingOnly));
 txt('reviewCount','已留言 '+matches.filter(x=>reviewed.has(x.id)).length+' / '+matches.length);
 txt('onlyNew','只看未评 · '+left.length);
 $('onlyNew').setAttribute('aria-pressed',String(unreviewedOnly));
 const empty=readOnlyFilter?'这里没有已阅的决定。关闭「只看已阅」可返回列表。':
  matches.length&&!visible.length?'这些决定都已阅。点击「只看已阅」可查看或撤销。':pendingOnly?'当前筛选范围内没有待答问题。关闭「只看待答」可查看其他决定。':matches.length?'这些决定你都已留言。关闭「只看未评」可查看全部。':'没有匹配的记录，请换一个关键词。';
 html('entries',cards.length?cards.map(x=>progressCard(x,thumb(x)+'<span class="entrytext"><small>'+(!readOnlyFilter&&pendingAnswer(x)?'<em class="answerTag">请你回答</em>':'')+esc(x.tag)+' · '+(x.result?'结果已核对':'结果待复核')+'</small><b>'+esc(x.title)+'</b><span>'+esc(pendingAnswer(x)?x.question:x.result||x.action)+'</span></span>')).join(''):'<p class="loading">'+empty+'</p>');
}
function archive(){
 const tags=['',...new Set(ordered().map(x=>x.tag).filter(Boolean))];
 if(!tags.includes(filter))filter='';
 if(!$('entries')){
   html('secondary','<div class="row sectitle"><div><h2>决策簿</h2><p>'+(d.readOnly?'只读回看。':'金色「请你回答」标出待答问题。')+'「已评」表示已留言。点击「已阅」可在本浏览器收起这条决定。</p></div><input id="search" aria-label="搜索决定" placeholder="搜索回合、单位、地点…" value="'+esc(query)+'"></div>'+
    '<div class="archiveTools"><div id="filters"></div><div class="reviewTools">'+icon('check')+'<span id="reviewCount"></span><button id="onlyReview" aria-pressed="false" hidden>只看重点</button><button id="onlyPending" aria-pressed="false" hidden></button><button id="onlyNew" aria-pressed="false"></button><button id="onlyRead" aria-pressed="false" title="查看已收起的决定，或撤销已阅"></button></div></div><div id="entries"></div>');
   $('search').oninput=e=>{query=e.target.value.trim();drawArchive()};
   $('onlyRead').onclick=()=>{readOnlyFilter=!readOnlyFilter;pendingOnly=unreviewedOnly=false;drawArchive()};
   $('onlyNew').onclick=()=>{readOnlyFilter=false;unreviewedOnly=!unreviewedOnly;pendingOnly=false;drawArchive()};
   $('onlyPending').onclick=()=>{readOnlyFilter=false;pendingOnly=!pendingOnly;unreviewedOnly=false;drawArchive()};
   $('onlyReview').onclick=()=>{reviewOnly=!reviewOnly;drawArchive()};
 }
 html('filters',tags.map(t=>act('filter',t,esc(t||'全部'),filter===t?'chosen':'')).join(''));
 drawArchive();
}
function secondary(){
 if(page==='archive')return archive();
 if(page==='chart')return chart();
 if(page==='team')return team();
 if(page==='messages'){
  const all=[...d.messages].reverse(),pending=all.filter(waitingForOperator);
  const lastReply=m=>m.replies.filter(hasAnswer).at(-1)?.ts||0;
  const replied=all.filter(answered).sort((a,b)=>lastReply(b)-lastReply(a));
  const feed=messageFilter==='pending'?pending:messageFilter==='replied'?replied:all;
  const tabs=[['all','全部',all.length],['pending','待主控处理',pending.length],['replied','有回复',replied.length]];
  const empty=messageFilter==='replied'?'还没有收到回复。主控回复后，右上角会提醒你。':messageFilter==='pending'?'没有待主控处理的留言。':'这里还没有留言。';
  html('secondary','<div class="row sectitle"><div><h2>留言与答复</h2><p>右上角只提醒未读回复。答复正文出现在屏幕上后，提醒会自动消除。</p></div>'+
   '<div class="row inboxFilters"><button id="nextUnread" data-next-unread="1" hidden></button><div class="switch">'+
   tabs.map(([v,s,n])=>act('bucket',v,s+' '+n,v===messageFilter?'chosen':'')).join('')+'</div></div></div><div class="messages">'+
   (feed.length?feed.map(m=>thread(m,true)).join(''):'<div class="loading">'+empty+'</div>')+'</div>');
  inboxBadge();
 }
}


const series={knowledge:['知识收入','book'],gpt:['黄金收入','gold'],mpt:['法力收入','mana'],ipt:['帝权收入','imp'],gold:['黄金库存','gold'],mana:['法力库存','mana'],imp:['帝权库存','imp']};
function chart(){
 const a=d.chart,k=chartField;
 if(!a.length){html('secondary','<div class="loading">等待首个资源读数</div>');return}
 let values=a.map(q=>q[k]).filter(Number.isFinite);
 let t=a.find(q=>q.turn===chartTurn)||a.at(-1), pts=values.length?values:[0,1],min=Math.min(...pts,0),max=Math.max(...pts,1);
 let interval=Math.max(1,Math.ceil((max-min)/5/10)*10);max=Math.ceil(max/interval)*interval;min=Math.floor(min/interval)*interval;
 const X=v=>58+864*(v-a[0].turn)/(a.at(-1).turn-a[0].turn||1),Y=v=>261-(v-min)*226/(max-min||1);
 let g='',path='',prev=0;
 for(let i=min;i<=max;i+=interval)g+='<path d="M58 '+Y(i)+'H922" class="grid"/><text x="45" y="'+(Y(i)+5)+'" text-anchor="end">'+i+'</text>';
 for(let z of a){
   let x=X(z.turn),v=z[k],y=Y(v);
   if(Number.isFinite(v)){path+=((path&&prev===z.turn-1)?'L':'M')+x+' '+y;prev=z.turn}
   if(z.turn===a[0].turn||z.turn%Math.max(5,Math.ceil(a.length/40)*5)===0)g+='<text x="'+x+'" y="288" text-anchor="middle">T'+z.turn+'</text>';
   if(d.room.saves?.includes(z.turn))g+='<path class="save" d="M'+x+' 26v235"/><path fill="#dfbd85" d="M'+(x-4)+' 17l4-5 4 5-4 5Z"/>';
 }
 const cx=X(t.turn);
 let svg='<svg id="curve" aria-label="选择资源取样的回合" viewBox="0 0 951 303" role="img">'+g+'<path d="'+path+'" stroke="'+colors[series[k][1]]+'" stroke-width="3" fill="none" stroke-linejoin="round"/><path d="M'+cx+' 26V261" stroke="#f6e7bc" stroke-dasharray="5 5"/>'+(Number.isFinite(t[k])?'<circle cx="'+cx+'" cy="'+Y(t[k])+'" r="6" fill="#eac788" stroke="#1b2527" stroke-width="2"/>':'')+'</svg>';
 let related=ordered().filter(q=>q.turn===t.turn);
 let charts='<div class="row sectitle"><div><h2>回合走势</h2><p>取当前分支的回合末读数，最后一轮随新画面更新。金色菱形对应复核存档。</p></div><div class="faint">'+(d.uncertain?'更新失败，保留旧值':'共 '+a.length+' 个回合')+'</div></div>';
 charts+='<div class="chartrow"><section class="block chartbox"><div class="chips">'+Object.entries(series).map(([key,r])=>act('field',key,icon(r[1])+r[0],key===k?'chosen':'')).join('')+'</div>'+svg+
 '<div class="row selector">'+act('step','-1',icon('left')+'上一轮')+'<strong>第 '+t.turn+' 回合 · '+series[k][0]+' '+(t[k]??'—')+'</strong>'+act('step','1','下一轮'+icon('right'))+'</div></section>';
 charts+='<section class="block chartdetail"><h3>第 '+t.turn+' 回合</h3>'+ (t.frame?act('original',t.frame,'<img alt="点击放大资源原图" src="'+viewUrl(t.frame,'small')+'">','inspect'):'')+'<div class="values">'+Object.entries(series).map(([i,row])=>'<div class="row"><small>'+row[0]+'</small><b>'+esc(t[i]??'—')+'</b></div>').join('')+'</div>'+related.map(r=>act('jump',r.id,esc(r.title)+icon('right'))).join('')+'</section></div>';
 html('secondary',charts);
 $('curve').onclick=e=>{
  let svg=$('curve'),p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  chartTurn=a.reduce((q,r)=>Math.abs(X(q.turn)-p.x)<Math.abs(X(r.turn)-p.x)?q:r).turn;chart();
 };
}
function team(){
 const target=(t,text)=>t?act(t==='chart'?'go':'jump',t,esc(text)+icon('right')):'';
 const part=(h,arr)=>'<section class="block part"><h3>'+h+'</h3>'+arr.map(z=>'<div class="line"><div class="row"><strong>'+esc(z.name)+'</strong><small>'+esc(z.level||z.state)+'</small></div><p>'+esc(z.detail)+'</p>'+target(z.target,'查看依据')+'</div>').join('')+'</section>';
 const people=d.crew.map((x,i)=>'<section class="block post"><div class="row"><div class="role">'+icon(['compass','chart','book'][i%3])+esc(x.role)+'</div><span class="lit '+(x.state==='已完成'?'past':'')+'">'+esc(x.state)+'</span></div><h3>'+esc(x.task)+'</h3><p>'+esc(x.result)+'</p><div class="row"><small>登记于 '+clock(x.ts)+'</small>'+target(x.target,'查看工作')+'</div></section>').join('');
 html('secondary','<div class="row sectitle"><div><h2>分工与复核</h2><p>以主控最近一次登记为准。只有主控可以给游戏下令。</p></div></div><div class="crew">'+people+'</div><div class="columns">'+part('战略目标',d.goals)+part('经验与证据',d.claims)+'</div>');
}


$('frame').onerror=()=>{$('frame').style.visibility='hidden';$('missing').hidden=false;if(d&&item())rightPanel(item())};
$('frame').onload=()=>{$('frame').style.visibility='visible';$('missing').hidden=true;if(d&&item())rightPanel(item())};
$('frame').onclick=imageClick;$('big').onclick=imageClick;
$('pin').onclick=markStart;$('largePin').onclick=markStart;
$('expand').onclick=()=>zoom(currentFrame);
$('scale').onclick=toggleScale;
$('how').onclick=()=>$('help').showModal();
$('stop').onclick=()=>d&&toggleMenu($('control').hidden);
$('message').oninput=()=>{if($('message').value)lock();preserve();draw()};
$('message').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&(e.ctrlKey||e.metaKey)){e.preventDefault();message()}};
$('submit').onclick=()=>message();
$('showChat').onclick=()=>flipDiscussion(!discuss);
$('zoom').onclose=()=>{if(!$('largePin').hidden)marking=false;paintMarks();if(page==='live')showImage(item())};
document.addEventListener('keydown',e=>{if(e.key==='Escape'){
 if($('progressDialog').open)return;
 toggleMenu(false);
 if(marking&&(!$('zoom').open||!$('largePin').hidden))doneMark();
}});
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');
 if(!$('control').hidden&&!e.target.closest('.controlwrap'))toggleMenu(false);
 if(!b||!d)return;
 const ds=b.dataset;
 if(ds.close){$(ds.close).close();return}
 if(ds.decisionRead)return toggleDecisionRead(ds.decisionRead,b.id==='detailRead');
 if(ds.progress)return openProgress(ds.progress,ds.progressId);
 if(ds.progressTab)return progressTab(ds.progressTab);
 if(ds.discussMore)return followUp(ds.discussMore);
 if(ds.history)return followUp(ds.history,true);
 if(ds.nextUnread)return nextUnread();
 if(ds.go==='messages'){
  const showAnswers=b.id==='inbox'&&unreadKeys().size>0;
  messageFilter=showAnswers?'replied':'all';
  navigate('messages');
  if(showAnswers)nextUnread();
  return;
 }
 if(ds.go)return navigate(ds.go);
 if(ds.jump)return navigate('live',ds.jump);
 if(ds.slide){
  followMoment=false;
  return trail.scrollBy({left:Number(ds.slide)*trail.clientWidth*.72,behavior:'smooth'});
 }
 if(ds.discuss)return flipDiscussion(false);
 if(ds.frame)return setImage(ds.frame);
 if(ds.follow)return setImage('');
 if(ds.pinDone)return doneMark();
 if(ds.undo)return clearMark(true);
 if(ds.unpin)return clearMark();
 if(ds.kind){kind=ds.kind;preserve();rightPanel(item());$('message').focus();return}
 if(ds.choice!==undefined||ds.cancelChoice||ds.confirmChoice){
  if(posting||error)return;
  const x=item();
  if(ds.confirmChoice)return validChoice(x)&&message(pendingChoice.index);
  const index=Number(ds.choice);
  pendingChoice=!ds.cancelChoice&&isNow(x)&&x.options?.[index]?{id:x.id,revision:x.revision,index,value:x.options[index]}:null;
  rightPanel(x);return;
 }
 if(ds.hold){
   const version=b.closest('#control')?Number($('control').dataset.version):d.control.version;
   toggleMenu(false);
   if(await post({op:'control',mode:ds.hold,version,reason:'由本机页面设置'}))toast(ds.hold==='free'?'已解除停点。请查看待处理的指导。':'已登记停点，在下一次对应操作前生效。');
   return refresh();
 }
 if(ds.viewmsg){
   let m=d.messages.find(m=>m.id===ds.viewmsg);
   if(m?.frame){
    const a=pointsOf(m);
    zoom(m.frame,false,'第 '+m.turn+' 回合 · '+(a.length?'留言标记 A'+(a.length>1?'–'+alphabet[a.length-1]:''):'当时画面'));
    $('zoomBox').querySelector('.marks').innerHTML=markHTML(a);
   }
   return;
 }
 if(ds.reply||ds.original)return zoom(ds.reply||ds.original,false,ds.reply?'回复画面':'资源取样 · 第 '+(chartTurn||d.chart.at(-1).turn)+' 回合');
 if(ds.filter!==undefined){filter=ds.filter;archive();return}
 if(ds.field){chartField=ds.field;chart();return}
 if(ds.step){
  let i=d.chart.findIndex(q=>q.turn===chartTurn);
  i=Math.max(0,Math.min(d.chart.length-1,(i<0?d.chart.length-1:i)+Number(ds.step)));
  chartTurn=d.chart[i].turn;chart();return;
 }
 if(ds.bucket){visibleReplies.clear();messageFilter=ds.bucket;secondary()}
});
// Switch only the viewer. The active command channel is never reassigned.
const roomButton=$('roomSwitch'),rooms=$('rooms');
function hideRooms(){
 rooms.hidden=true;
 roomButton.setAttribute('aria-expanded','false');
}
async function chooseRoom(){
 if(!rooms.hidden)return hideRooms();
 toggleMenu(false);
 rooms.hidden=false;roomButton.setAttribute('aria-expanded','true');
 rooms.textContent='正在核对本机战局…';
 try{
  const res=await fetch('/rooms',{cache:'no-store',signal:AbortSignal.timeout(6400)});
  const data=await res.json();
  if(!res.ok||!Array.isArray(data.rooms)||!data.rooms.length)throw Error('offline');
  rooms.innerHTML='<h3>切换战局</h3>'+data.rooms.map(a=>{
   if(!Number.isInteger(a.port)||a.port<1024||a.port>65535)return '';
   const info='<span><strong>'+esc(a.name)+' · '+esc(a.title)+'</strong><small>'+
     esc(!a.here&&!a.available?'尚未开启 · '+a.label:a.online?'进行中 · 可留言与指导':a.label)+'</small></span>';
   if(a.here)return '<div aria-current="page">'+info+icon('check')+'</div>';
   if(!a.available)return '<div class="offline">'+info+'</div>';
   return '<a href="http://127.0.0.1:'+a.port+'/" rel="noreferrer">'+info+icon('right')+'</a>';
  }).join('');
 }catch{rooms.textContent='暂时无法核对入口，请稍后重试。'}
}
roomButton.onclick=chooseRoom;
rooms.addEventListener('click',e=>{
 if(!e.target.closest('a'))return;
 if(posting){e.preventDefault();toast('正在发送，稍后再切换。');return}
 preserve();hideRooms();
});
document.addEventListener('click',e=>{if(!rooms.hidden&&!e.target.closest('.brandSet'))hideRooms()});
document.addEventListener('keydown',e=>{if(!rooms.hidden&&e.key==='Escape'){hideRooms();roomButton.focus()}});
window.addEventListener('pagehide',preserve);

// A single, cancellable H.264 stream, decoded continuously by the browser.
const viewer=$('watchView'), quality=$('watchQuality');
let playTask=null,watchHeld=false,watchTimer=0;
function watchActive(){
 return viewer.open&&!watchHeld&&!document.hidden&&d?.room.online&&!d.readOnly&&!d.feedbackOnly&&!document.documentElement.dataset.expired;
}
function stopWatch(){
 clearTimeout(watchTimer);
 if(playTask){
  playTask.abort();
  playTask=null;
 }
 const video=$('watchBox').querySelector('video');
 if(video)video.pause();
}
function removeVideo(video){
 video.pause();
 const url=video.src;
 video.removeAttribute('src');
 video.load();
 if(url.startsWith('blob:'))URL.revokeObjectURL(url);
 video.remove();
}
function mediaEvent(obj,event,signal){
 return new Promise((resolve,reject)=>{
  const clear=()=>{obj.removeEventListener(event,done);obj.removeEventListener('error',fail);signal.removeEventListener('abort',fail)};
  const done=()=>{clear();resolve()};
  const fail=()=>{clear();reject(new Error('stopped'))};
  if(signal.aborted)return fail();
  obj.addEventListener(event,done,{once:true});
  obj.addEventListener('error',fail,{once:true});
  signal.addEventListener('abort',fail,{once:true});
 });
}
async function viewGame(){
 stopWatch();
 if(!watchActive())return;
 if(!window.MediaSource){txt('watchStatus','这个浏览器无法播放实时视频，请用新版 Edge 或 Chrome 打开。');return}
 const task=playTask=new AbortController(),signal=task.signal;
 let pending,backoff=1700,failText='视频中断，正在重新连接…',retry=true;
 try{
  const src='/r/'+document.documentElement.dataset.room+'/video/'+quality.value;
  const response=await fetch(src,{signal,cache:'no-store'});
  if(!response.ok){
   if(response.status===429)backoff=480;
   if(response.status===429)failText='游戏窗口正忙，正在重试。若还开着另一个实况，请先暂停那一页。';
   if(response.status===409||response.status===403)retry=false;
   throw Error('video unavailable');
  }
  const type=response.headers.get('Content-Type');
  if(!MediaSource.isTypeSupported(type)){
   failText='浏览器不支持本机的 H.264 视频，请用 Edge 或 Chrome 打开。';
   retry=false;throw Error('codec');
  }
  const source=new MediaSource(),video=pending=document.createElement('video');
  video.playsInline=true;video.muted=true;video.disablePictureInPicture=true;
  video.setAttribute('aria-label','AoW4Agent 游戏视频');
  const open=mediaEvent(source,'sourceopen',signal);
  const old=$('watchBox').querySelector('video');
  if(old)removeVideo(old);
  $('watchBox').replaceChildren(video);
  video.preload='auto';
  video.src=URL.createObjectURL(source);
  await open;
  const buffer=source.addSourceBuffer(type);
  const reader=response.body.getReader();
  const label=response.headers.get('X-Video-Encoder')==='h264_nvenc'?'硬件编码':'软件编码';
  let ready=false,last=performance.now(),count=0,trimAt=12;
  while(watchActive()&&!signal.aborted){
   const {done,value}=await reader.read();
   if(done||video.error)throw Error('closed');
   if(!value.length)continue;
   buffer.appendBuffer(value);
   await mediaEvent(buffer,'updateend',signal);
   const ranges=buffer.buffered;
   if(!ranges.length)continue;
   const end=ranges.end(ranges.length-1);
   if(!ready&&end>=.27){
    ready=true;
    video.play().catch(()=>{if(!signal.aborted)reader.cancel().catch(()=>{})});
    pending=null;
    txt('watchStatus','本机 H.264 视频 · '+label+' · 仅观看游戏窗口');
    last=performance.now();count=0;
   }
   if(!ready)continue;
   // Bound lag and retained media independently of how long the viewer stays open.
   const delay=end-video.currentTime;
   if(delay>1.5&&!video.seeking)video.currentTime=Math.max(0,end-.45);
   const speed=delay>.85?1.08:delay<.20?.96:1;
   if(video.playbackRate!==speed)video.playbackRate=speed;
   if(end>=trimAt&&video.currentTime>7){
    buffer.remove(0,video.currentTime-6);
    await mediaEvent(buffer,'updateend',signal);
    trimAt=end+5;
   }
   const now=performance.now();
   if(now-last>2200){
    const stats=video.getVideoPlaybackQuality?.();
    const frames=stats?stats.totalVideoFrames-stats.droppedVideoFrames:0;
    const fps=Math.max(0,Math.round((frames-count)*1000/(now-last)));
    txt('watchClock',(fps?fps+' 帧/秒 · ':'')+video.videoWidth+' × '+video.videoHeight);
    last=now;count=frames;
   }
  }
 }catch(e){
  if(!signal.aborted&&watchActive()){
   txt('watchStatus',failText);
   if(retry)watchTimer=setTimeout(viewGame,backoff);
  }
 }finally{
  task.abort();
  if(playTask===task)playTask=null;
  if(pending)removeVideo(pending);
 }
}
$('watchOpen').onclick=()=>{
 if(!d?.room.online||d.readOnly||d.feedbackOnly)return;
 watchHeld=false;txt('watchPause','暂停画面');txt('watchClock','');
 const mode=localStorage.getItem('videoPreset');
 quality.value=['light','smooth','fast'].includes(mode)?mode:'smooth';
 txt('watchStatus','正在连接本机视频…');viewer.showModal();viewGame();
};
quality.onchange=()=>{
 localStorage.setItem('videoPreset',quality.value);
 if(!watchHeld){stopWatch();txt('watchClock','');txt('watchStatus','正在切换视频画质…');watchTimer=setTimeout(viewGame,350)}
};
$('watchPause').onclick=()=>{
 watchHeld=!watchHeld;txt('watchPause',watchHeld?'继续观看':'暂停画面');
 txt('watchStatus',watchHeld?'已暂停画面，游戏继续运行':'正在连接本机视频…');
 viewGame();
};
viewer.onclose=()=>{
 stopWatch();
 $('watchBox').querySelectorAll('video').forEach(removeVideo);
};
document.addEventListener('visibilitychange',()=>{if(viewer.open)viewGame()});
window.addEventListener('pagehide',stopWatch);
window.addEventListener('pageshow',()=>{if(viewer.open)viewGame()});
refresh();
setInterval(()=>{if(!document.hidden)refresh()},2600);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});

"""Run the served ES module in a fake DOM. No browser, server, storage or network."""
import shutil
import subprocess
import unittest

try:
    from . import serve
except ImportError:
    import serve


@unittest.skipUnless(shutil.which("node"), "optional JS runtime")
class Client(unittest.TestCase):
    def test_writable_stale_and_archive(self):
        code = serve.bound_script().decode("utf8")
        for archive,feedback in (("true","false"),("false","false"),("false","true")):
            with self.subTest(archive=archive,feedback=feedback):
                fixture = r"""
import assert from 'node:assert/strict';
const sampleKey='a'.repeat(32),readonly=ARCHIVE,reviewing=FEEDBACK;
const crypto={randomUUID:()=>'test-id'},payloads=[];
const elements=new Map(),requests=[],values=new Map([['aow4:follow:test','old']]);
const storage={setItem:(k,v)=>values.set(k,v),getItem:k=>values.get(k),removeItem:k=>values.delete(k)};
const elem=()=>({style:{},dataset:{},classList:{toggle(){},remove(){}},addEventListener(){},
 setAttribute(k,v){this[k]=v},querySelector(k){return this[k]??=elem()},focus(){},
 value:'',textContent:'',querySelectorAll(){return []},replaceChildren(...v){this.children=v}});
const document={documentElement:{dataset:{room:sampleKey,archive:String(readonly),feedback:String(reviewing)}},
 createElement:elem,addEventListener(){},querySelectorAll(){return []},body:{prepend(n){elements.set(n.id,n)}},
 getElementById(k){if(!elements.has(k))elements.set(k,elem());return elements.get(k)}};
const location={hash:'',pathname:'/',reload(){this.reloaded=true}};
const history={replaceState(){}};
const window={location,addEventListener(){},sessionStorage:storage,localStorage:storage};
const setInterval=()=>{},setTimeout=()=>{};
const state={room:{title:'测试',online:!readonly&&!reviewing,current:'first'},readOnly:readonly,feedbackOnly:reviewing,chart:[],live:{},seq:0,
 items:[{id:'first',turn:1,title:'测试决定',frame:'1111111111111111111',options:['甲','乙']}],
 at:1,control:{mode:'free',version:0},events:[],messages:[]};
if(reviewing){
 state.room.reviewIds=['first'];
 state.items[0].shortTitle='第一档';
 state.items[0].question='测试问题';
 state.control.mode='held';
 state.features={followup:true,messageFollowup:true};
 state.messages=[{target:'first',id:'old',replies:[],status:'new',kind:'guide',body:'历史指导'}];
}
state.features={...state.features,multiPin:!readonly};
let switched=false;
window.fetch=async (url,opts)=>{
 assert.equal(opts.headers.get('X-AoW4-Room'),sampleKey);
 requests.push(url);
 if(opts.body)payloads.push(JSON.parse(opts.body));
 if(switched)return Response.json({code:'room_changed'},{status:409});
 return Response.json(url==='/state'?state:{ok:true});
};
""".replace("ARCHIVE",archive).replace("FEEDBACK",feedback)
                checks=r"""
await new Promise(resolve=>setImmediate(resolve));
assert.equal($('pageTitle').textContent,'测试');
{
 const button=$('detailRead'),x=item(),original=JSON.stringify(d),unread=[...unreadKeys()];
 const before=requests.length,image=$('frame').src,strip=$('trail').innerHTML;
 assert.match($('planHead').innerHTML,/id="detailRead"/);
 assert.equal(button.dataset.decisionRead,x.id);
 assert.equal(button['aria-pressed'],'false');
 $('message').value='草稿待保留';pins=[[.4,.5]];marking=true;
 toggleDecisionRead('wrong',true);assert.equal(decisionIsRead('wrong'),false);
 toggleDecisionRead(x.id,true);
 assert.equal(button['aria-pressed'],'true');
 assert.match(button.innerHTML,/撤销已阅/);
 assert.equal(values.get('aow4:'+sampleKey+':decision-read:'+x.id),'1');
 drawArchive();assert.doesNotMatch($('entries').innerHTML,/data-jump="first"/);
 assert.equal($('onlyRead').textContent,'只看已阅 · 1');
 toggleDecisionRead(x.id,true);
 assert.equal(button['aria-pressed'],'false');
 assert.doesNotMatch(button.innerHTML,/撤销/);
 assert.equal(decisionIsRead(x.id),false);
 drawArchive();assert.match($('entries').innerHTML,/data-jump="first"/);
 assert.equal($('message').value,'草稿待保留');assert.equal(marking,true);
 assert.deepEqual(pins,[[.4,.5]]);assert.equal($('frame').src,image);
 assert.equal($('trail').innerHTML,strip);assert.deepEqual([...unreadKeys()],unread);
 assert.equal(JSON.stringify(d),original);assert.equal(requests.length,before);
 $('message').value='';pins=[];marking=false;
}
{
 const saved={...trail},before=d;
 const card=(id,x,width)=>({dataset:{jump:id},getBoundingClientRect(){
  const left=33+x-trail.scrollLeft;return {left,right:left+width,width};
 }});
 let where=420;
 Object.assign(trail,{clientWidth:300,clientLeft:2,scrollWidth:900,scrollLeft:20,
  getBoundingClientRect:()=>({left:31}),querySelector:()=>card('first',where,100)});
 centerMoment();assert.equal(trail.scrollLeft,320);
 where=0;centerMoment();assert.equal(trail.scrollLeft,0);
 where=800;centerMoment();assert.equal(trail.scrollLeft,600);
 where=420;followMoment=false;trail.scrollLeft=137;centerMoment();
 assert.equal(trail.scrollLeft,137);
 trail.children=[card('left',120,100),card('first',where,100)];
 Object.defineProperty(trail,'innerHTML',{configurable:true,set(){
  trail.children=[card('new',0,100),card('left',230,100),card('first',where,100)];
 }});
 d={...before,items:[...before.items,{id:'new',title:'新决定',turn:2}]};
 drawMoments(d.items[0],false);assert.equal(trail.scrollLeft,247);
 drawMoments(d.items[0],false);assert.equal(trail.scrollLeft,247);
 drawMoments(d.items[0],true);assert.equal(trail.scrollLeft,320);
 trail.clientWidth=450;centerMoment();assert.equal(trail.scrollLeft,245);
 for(const k of Object.keys(trail))if(!(k in saved))delete trail[k];
 delete trail.innerHTML;Object.assign(trail,saved);d=before;centeredLeft=0;
}
assert.equal($('frame').src,'/r/'+sampleKey+'/image/1111111111111111111/main');
assert.equal($('roomBanner').hidden,!readonly&&!reviewing);
assert.equal(followDraft('test'),'');
saveFollowDraft('test','draft');
assert.equal(values.get('aow4:follow:test'),'old');
assert.equal(values.get('aow4:'+sampleKey+':aow4:follow:test'),'draft');
assert.deepEqual(pointsOf({pin:[.1,.2]}),[[.1,.2]]);
assert.deepEqual(pointsOf({pins:[[2,0]]}),[]);
assert.equal($('watchOpen').hidden,readonly||reviewing);
{
 const before=d;
 const ids={a:{name:'研究甲',kind:'单位附魔',desc:'法术原文'},c:{name:'研究丙',kind:'单位附魔',desc:'下一项'},b:{name:'魔典乙',tier:2,group:'混沌'},
   e1:{name:'技能一',group:'秩序',desc:'原文 A\nB'}, e2:{name:'技能二',desc:'<strong>原文</strong>'}};
 const then={turn:1,tomes:[{id:'b',status:'selected',research:['a'],researching:'c'}],active:[],empire:{picked:['e1'],available:['e2']}};
 const latest={...then,turn:2,active:['a'],empire:{picked:['e1','e2'],available:[]}};
 const x={...d.items[0],progressRef:'old'};
 d={...d,items:[x],progress:{current:'now',snapshots:{old:then,now:latest},catalog:ids}};
 assert.equal(progressSnapshot(x.progressRef),then);
 assert.match(progressButtons(x),/附魔 0/);
 assert.match(progressButtons({...x,progressRef:'now'}),/未记录/);
 assert.doesNotMatch(progressButtons({...x,progressRef:null}),/data-progress-id/);
 assert.doesNotMatch(progressButtons({...x,progressRef:'bad'}),/附魔 1/);
 assert.match(progressButtons({...x,progressRef:'bad'}),/最新魔典与帝权 · T2/);
 assert.match(progressCard(x,'title'),/data-progress-id="first"/);
 showImage(x);
 assert.match($('frameProgress').innerHTML,/data-progress-id="first".*魔典与帝权 · T1/);
 assert.match(latestProgress(),/最新魔典与帝权 · T2/);
 assert.match(frameProgress({...x,turn:2}),/魔典与帝权 · T1/);
 for(const progressRef of [null,'bad','now']){
  showImage({...x,progressRef});
  assert.match($('frameProgress').innerHTML,/魔典与帝权 · 未记录/);
  assert.doesNotMatch($('frameProgress').innerHTML,/data-progress|最新/);
 }
 const other={...x,id:'other',progressRef:'also'};
 const next={...then,active:['a']};
 d.progress.snapshots.also=next;
 d.items.push(other);
 showImage(other);
 assert.match($('frameProgress').innerHTML,/data-progress-id="other".*魔典与帝权 · T1/);
 assert.equal(progressSnapshot(other.progressRef),next);
 assert.equal(progressSnapshot(x.progressRef),then);
 showImage(x);
 assert.match($('frameProgress').innerHTML,/data-progress-id="first"/);
 assert.equal(progressSnapshot('__proto__'),null);
 assert.doesNotMatch(progressIcon({name:'魔典',icon:'../unsafe'}),/<img/);
 assert.match(progressIcon({name:'魔典',icon:'tech-1'}),new RegExp('/r/'+sampleKey+'/icon/tech-1'));
 const {entries,body}=progressSheet(then,ids,'tomes');
 assert.match(body,/魔典乙/);assert.match(body,/研究中/);assert.match(body,/已研究 1 项/);
 assert.doesNotMatch(body,/已研究 · 已吟唱/);
 assert.equal(entries.find(v=>v.data.name==='研究甲').status,'已研究');
 assert.match(progressSheet(latest,ids,'tomes').body,/已研究 · 已吟唱/);
 const plus={...then,tomes:[...then.tomes,{id:'general',status:'selected',research:['e1']}],active:['a','r','w']};
 const catalog={...ids,general:{name:'通用及文化研究',kind:'general'},r:{name:'种族转换',kind:'次要种族转换'},w:{name:'世界',kind:'持续性世界法术'}};
 const sheet=progressSheet(plus,catalog,'tomes');
 assert.match(sheet.body,/通用及文化研究/);
 assert.match(sheet.body,/魔典与研究 <b>1<\/b>/);
 assert.match(sheet.body,/已吟唱附魔 <b>1<\/b>/);
 assert.match(sheet.body,/已施放种族转换 <b>1<\/b>/);
 assert.match(sheet.body,/持续性世界法术 <b>1<\/b>/);
 const empire=progressSheet(then,ids,'empire');
 assert.deepEqual(empire.entries.map(v=>v.status),['已选择','已解锁未选']);
 assert.equal(empire.entries[0].data.desc,'原文 A\nB');
 progressView={entries:empire.entries};
 showProgressEntry({dataset:{progressIndex:'1'},setAttribute(){}});
 assert.match($('progressDetail').innerHTML,/&lt;strong&gt;原文&lt;\/strong&gt;/);
 progressView=null;d=before;
}
{
 const old=d;
 const sent={target:'first',id:'m0',ts:10,turn:1,title:'复盘',status:'new',kind:'ask',body:'已发送',replies:[]};
 d={...d,messages:Array.from({length:7},(_,i)=>({...sent,id:'m'+i,replies:[]}))};
 inboxBadge();
 assert.equal($('badge').hidden,true);
 const m=d.messages[0];
 m.replies.push({status:'seen',ts:12,body:''});m.status='seen';
 assert.equal(answered(m),false);
 inboxBadge();assert.equal($('badge').hidden,true);
 for(const body of ['第一条答复','第二条答复'])m.replies.push({status:'answered',body,ts:20});
 m.status='answered';
 inboxBadge();assert.equal(String($('badge').textContent),'2');
 page='messages';messageFilter='pending';secondary();
 assert.doesNotMatch($('secondary').innerHTML,/第一条答复/);
 assert.match($('secondary').innerHTML,/待主控处理 6/);
 assert.equal(unreadKeys().size,2);
 messageFilter='replied';secondary();
 assert.match($('secondary').innerHTML,/第二条答复/);
 assert.match($('secondary').innerHTML,/有回复 1/);
 assert.equal(unreadKeys().size,2);
 markRead(answerKey(m,2));inboxBadge();
 assert.equal(String($('badge').textContent),'1');
 assert.equal(unreadKeys().has(answerKey(m,1)),true);
 markRead(answerKey(m,1));readHere.clear();inboxBadge();
 assert.equal($('badge').hidden,true);
 assert.equal(values.get('aow4:'+sampleKey+':reply-read:m0.1.20'),'1');
 d=old;page='live';messageFilter='all';inboxBadge();
}
{
 const prev=d,seen=reviewed;
 const asked={id:'a',turn:1,tag:'路线',title:'城位',question:'城建在哪？',result:'已定'};
 d={...prev,room:{...prev.room,reviewIds:['a','blank']},items:[
  asked,{...asked,id:'b',needsAnswer:false},{...asked,id:'c',title:'为什么？',question:''},
  {...asked,id:'extra',needsAnswer:true},{...asked,id:'blank',question:'   '},
  {...asked,id:'aside',question:'思路？'}]};
 reviewed=new Set();
 assert.equal(asksPlayer({...asked,needsAnswer:false}),false);
 assert.equal(asksPlayer({...asked,id:'first',result:''}),!readonly&&!reviewing);
 drawArchive();
 assert.equal($('onlyPending').hidden,readonly);
 assert.equal(($('entries').innerHTML.match(/answerTag/g)||[]).length,readonly?0:2);
 const badgeBefore=[...unreadKeys()],requestCount=requests.length,source=JSON.stringify(d.items);
 assert.match($('entries').innerHTML,/data-decision-read="a"/);
 assert.equal(setDecisionRead('a',true),true);
 assert.equal(values.get('aow4:'+sampleKey+':decision-read:a'),'1');
 drawArchive();
 assert.doesNotMatch($('entries').innerHTML,/data-jump="a"/);
 assert.equal($('onlyRead').textContent,'只看已阅 · 1');
 assert.equal($('reviewCount').textContent,'已留言 0 / 6');
 assert.equal($('onlyNew').textContent,'只看未评 · 5');
 if(!readonly)assert.equal($('onlyPending').textContent,'只看待答 · 1');
 readOnlyFilter=true;drawArchive();
 assert.equal(($('entries').innerHTML.match(/data-jump=/g)||[]).length,1);
 assert.match($('entries').innerHTML,/撤销已阅/);
 setDecisionRead('a',false);readOnlyFilter=false;drawArchive();
 assert.match($('entries').innerHTML,/data-jump="a"/);
 assert.equal(reviewed.has('a'),false);
 assert.deepEqual([...unreadKeys()],badgeBefore);
 assert.equal(requests.length,requestCount);
 assert.equal(JSON.stringify(d.items),source);
 if(!readonly){
  pendingOnly=true;drawArchive();
  assert.equal($('onlyPending').textContent,'只看待答 · 2');
  assert.equal(($('entries').innerHTML.match(/data-jump=/g)||[]).length,2);
  assert.match($('entries').innerHTML,/城建在哪？/);
  reviewed.add('a');drawArchive();
  assert.equal($('onlyPending').textContent,'只看待答 · 1');
  assert.doesNotMatch($('entries').innerHTML,/data-jump="a"/);
  reviewOnly=true;drawArchive();
  assert.match($('entries').innerHTML,/没有待答/);
  pendingOnly=reviewOnly=false;
 }
 d=prev;reviewed=seen;
}
if(!readonly){
 const rect={left:10,top:10,width:100,height:100};
 const click=(clientX,clientY)=>imageClick({target:{id:'frame',getBoundingClientRect:()=>rect},clientX,clientY});
 markStart();click(35,40);click(80,84);click(102,105);
 assert.equal(marking,true);
 assert.deepEqual(pins,[[.25,.3],[.7,.74],[.92,.95]]);
 assert.match(markHTML(pins),/标记 C/);
 clearMark(true);doneMark();assert.equal(pins.length,2);
 assert.equal(marking,false);
 pins=[];restoreDraft();assert.equal(pins.length,2);
 clearMark();assert.equal(pins.length,0);
}
if(readonly){
 await assert.rejects(fetch('/submit'));
 assert.deepEqual(requests,['/state']);
}else if(reviewing){
 assert.match($('roomBanner').textContent,/战局复盘/);
 assert.match(document.title,/战局复盘/);
 assert.match($('reviewLinks').innerHTML,/关键回合/);
 assert.match($('reviewLinks').innerHTML,/第一档/);
 assert.doesNotMatch($('brief').innerHTML,/data-choice/);
 assert.doesNotMatch($('kinds').innerHTML,/指导/);
 assert.equal($('stop').disabled,true);
 assert.equal($('appeal').hidden,true);
 assert.match($('explain').textContent,/只在该局/);
 assert.doesNotMatch($('frameTabs').innerHTML,/跟随现场/);
 for(const req of [{op:'control',mode:'free'},{op:'message',kind:'choice'},{op:'message',kind:'guide'}]){
  await assert.rejects(fetch('/submit',{body:JSON.stringify(req)}));
 }
 assert.deepEqual(requests,['/state']);
 $('frame').onerror();
 assert.equal($('pin').disabled,true);
 assert.match($('binding').textContent,/只附文字/);
 $('message').value='补充';
 await message();
 assert.equal(payloads[0].frame,'');
 assert.equal(payloads[0].target,'first');
 assert.equal(payloads[0].kind,'ask');
 assert.deepEqual(requests,['/state','/submit','/state']);
 $('frame').onload();
 assert.equal($('pin').disabled,false);
 switched=true;
 await fetch('/state');
 assert.match($('roomBanner').children[0],/战局复盘页/);
}else{
 await fetch('/submit');
 switched=true;
 const reply=await fetch('/submit');
 assert.equal(reply.status,409);
 assert.equal(document.documentElement.dataset.expired,'true');
 assert.equal($('roomBanner').hidden,false);
 await assert.rejects(fetch('/submit'));
 assert.deepEqual(requests,['/state','/submit','/submit']);
 $('roomBanner').children[1].onclick();
 assert.equal(location.reloaded,true);
}
"""
                p=subprocess.run(["node","--input-type=module","-"],input=fixture+code+checks,
                                 encoding="utf8",capture_output=True,timeout=8)
                self.assertEqual(p.returncode,0,p.stderr)


if __name__=="__main__":
    unittest.main()

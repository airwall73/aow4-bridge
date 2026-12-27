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
assert.equal($('frame').src,'/r/'+sampleKey+'/image/1111111111111111111/main');
assert.equal($('roomBanner').hidden,!readonly&&!reviewing);
assert.equal(followDraft('test'),'');
saveFollowDraft('test','draft');
assert.equal(values.get('aow4:follow:test'),'old');
assert.equal(values.get('aow4:'+sampleKey+':aow4:follow:test'),'draft');
assert.deepEqual(pointsOf({pin:[.1,.2]}),[[.1,.2]]);
assert.deepEqual(pointsOf({pins:[[2,0]]}),[]);
assert.equal($('watchOpen').hidden,readonly||reviewing);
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

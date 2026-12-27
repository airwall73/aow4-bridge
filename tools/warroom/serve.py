"""AoW4 field desk. HTTP on 127.0.0.1 only. No game operations, arbitrary files or remote calls."""
from __future__ import annotations
from pathlib import Path
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from threading import Lock
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import threading
from ledger import (getpath,transaction,summary,put,get,submit,now,encode,imagepath,readitem)
from launcher import (BRIDGE,registry_name,ROOT,FEEDBACK_PORT,DEFAULT_PORT,ARCHIVE_PORT,current_run,room_links,DeskError,slot_run)
from trends import collect
import progress

HERE=Path(__file__).resolve().parent
if (BRIDGE/"pydeps").is_dir():
    sys.path.insert(1,str(BRIDGE/"pydeps"))
WEB=HERE / 'web'
FILES={'/':('index.html','text/html; charset=utf-8'),'/room.js':('room.js','text/javascript; charset=utf-8'),
       '/room.css':('room.css','text/css; charset=utf-8'),'/seal.svg':('seal.svg','image/svg+xml'),
       '/session.css':('session.css','text/css; charset=utf-8')}

def bound_page(server):
    # Keep the files served by an already running legacy process intact. The
    # binding belongs to the initial HTML, never to a newer poll or JS fetch.
    html=(WEB/'index.html').read_text('utf8')
    archive='true' if server.read_only else 'false'
    feedback='true' if server.feedback_only else 'false'
    html=html.replace('<html ',f'<html data-room="{server.binding}" data-archive="{archive}" data-feedback="{feedback}" ',1)
    html=html.replace('<script defer src="/room.js"></script>',
                      '<link rel="stylesheet" href="/session.css"><script type="module" src="/desk.js"></script>',1)
    if server.feedback_only:
        html=html.replace('战局记录 · 战局指挥台','战局复盘 · 可留言').replace('回到当前局势','回到该局终局')
        html=html.replace('一起看，一起决策','战局复盘留言')
        html=html.replace('>战局</button>','>复盘</button>')
        html=re.sub(r'<dt>需要我改变下一步时</dt>.*?<dt>本机记录</dt>',
                    '<dt>该局已结束</dt><dd>文字保存在该局对应的决定下。这里不能指导、暂停或改变当前局。</dd><dt>本机记录</dt>',
                    html, flags=re.S)
    return html.encode('utf8')

def bound_script():
    # A single ES module scopes fetch and Web Storage to this page. No global
    # browser hooks. Image paths are scoped too, including the browser cache.
    code=(WEB/'room.js').read_bytes()
    return (WEB/'session.js').read_bytes()+b'\n'+code.replace(b"'/image/'",b"imagePrefix")

def meter(run):
    try:
        with (run/'wlan.csv').open('rb') as stream:
            stream.seek(max(0,stream.seek(0,2)-1024))
            cols=next(csv.reader([stream.read().splitlines()[-1].decode('utf-8-sig')]))
        return {'at':int(cols[0]),'rolling':int(cols[3]),'stopped':(run/'stop-bandwidth.flag').is_file()}
    except (ValueError,IndexError,StopIteration,OSError,csv.Error):return None

def latest(run):
    # Read only already recorded data. Never invoke the bridge or re-observe the game.
    path=run/'game'/'lean-log'
    try:
        names=sorted((e.name for e in os.scandir(path) if re.fullmatch(r'\d{15,23}\.json',e.name)),reverse=True)[:96]
    except OSError:
        return {}
    result={}
    for name in names:
        boundary=False
        try:
            doc=json.loads((path/name).read_bytes())
            boundary=(doc.get('argv') or [''])[0]=='load'
            d=doc['data']
            d=d.get('error') or d
            v=d.get('state') or {}
            if not result:
                match=re.search(r'(?:^|[\\/])lean-([0-9]{15,23})\.png$',str(d.get('image') or ''))
                if not match and not (v and d.get("textOnly") is True):
                    if boundary:break
                    continue
                fid=match[1] if match else ""
                if fid:
                    imagepath(run,fid)
                result={'frame':fid,'at':int(fid or name[:-5])//1_000_000,'screen':v.get('screen') or 'unknown'}
                if isinstance(v.get('army'),dict):
                    result['army']={k:v['army'].get(k) for k in ('strength','movement','max_movement')}
                if isinstance(v.get('battle'),dict):
                    result['battle']={k:v['battle'].get(k) for k in ('left_power','right_power','left_losses','right_losses','stage','outcome')}
            if type(v.get('turn')) is int and result.get('turn') and result['turn']!=v['turn']:break
            if not result.get('turn') and type(v.get('turn')) is int:result['turn']=v['turn']
            if not result.get('resources') and (v.get('resources') or {}).get('gold'):
                result['resources']={k:v['resources'].get(k) for k in ('gold','imperium','mana','knowledge')}
            if boundary or (result.get('turn') and result.get('resources')):break
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            if boundary:break
            continue
    return result

class Feed:
    def __init__(self,run):
        self.run=Path(run).resolve()
        self.last=-1
        self.lock=Lock()
        self.live={}
        self.chart=[]
        self.stale=False
        self.progress_cache={}
    def get(self):
        with self.lock:
            if time.monotonic()-self.last>1.65:
                self.live=latest(self.run)
                try:
                    self.chart=collect(self.run)
                    self.stale=False
                except (OSError,ValueError,TypeError,KeyError,IndexError):
                    self.stale=True
                self.last=time.monotonic()
            with transaction(self.run,False) as c:
                doc=summary(c,self.progress_cache)
            return {**doc,'live':self.live,'chart':self.chart,'uncertain':self.stale,'meter':meter(self.run),'at':now(),
                    'features':{'followup':True,'messageFollowup':True,'multiPin':True}}

@lru_cache(maxsize=32)
def preview(path,stamp,size):
    try:
        from PIL import Image
    except ImportError:
        return 'image/png',path.read_bytes()
    with Image.open(path) as im:
        im.thumbnail((size,size), Image.Resampling.LANCZOS)
        s=io.BytesIO()
        im.convert('RGB').save(s,format='JPEG',quality=90 if size>600 else 82,subsampling=0 if size>600 else 2)
    return 'image/jpeg',s.getvalue()

class Handler(BaseHTTPRequestHandler):
    server_version='AoW4'
    sys_version=''
    def setup(self):
        super().setup()
        self.connection.settimeout(12)
    def log_message(self,format,*args):pass
    def give(self,status,body=b'',mime='application/json; charset=utf-8',cache=False):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','private, max-age=600, immutable' if cache else 'no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        if body and self.command!='HEAD':self.wfile.write(body)
    def j(self,obj,status=200):
        self.give(status,encode(obj).encode('utf-8'))
    def changed(self):
        self.j({'code':'room_changed','error':'战局已切换，本页未提交。请先保存草稿，再刷新页面。'},409)
    def allowed(self):
        host='127.0.0.1:'+str(self.server.server_port)
        if self.headers.get_all('Host')!=[host]:return False
        if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none','cross-site','same-site'):return False
        if self.command=='POST':
            return (self.headers.get('Origin')=='http://'+host and
                self.headers.get('X-AoW4-Desk')=='1' and
                self.headers.get('Sec-Fetch-Site') in (None,'same-origin') and
                self.headers.get_content_type()=='application/json')
        return (self.headers.get('Sec-Fetch-Site') in (None,'same-origin','none') or self.path=='/')
    def stream_movie(self,binding,mode):
        if binding!=self.server.binding or self.headers.get_all('X-AoW4-Room')!=[binding]:
            return self.changed()
        if (self.command!='GET' or self.server.read_only or self.server.feedback_only or
                self.server.server_port!=DEFAULT_PORT or
                self.headers.get('Sec-Fetch-Site') not in (None,'same-origin') or
                self.headers.get('Sec-Fetch-Dest') not in (None,'empty')):
            return self.j({'error':'仅当前局可观看视频'},403)
        sent=False
        try:
            import game_movie
            if self.server.run!=current_run():return self.changed()
            with game_movie.open_stream(self.server.run,self.server.identifier,mode) as (encoder,chunks):
                self.connection.settimeout(2)
                self.protocol_version='HTTP/1.1'
                self.close_connection=True
                self.send_response(200)
                self.send_header('Content-Type',encoder.mime)
                self.send_header('X-Video-Encoder',encoder.name)
                self.send_header('Transfer-Encoding','chunked')
                self.send_header('Connection','close')
                self.send_header('Cache-Control','no-store, no-transform')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Cross-Origin-Resource-Policy','same-origin')
                self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'")
                sent=True
                self.end_headers()
                def write(chunk):
                    self.wfile.write(('%x\r\n'%len(chunk)).encode('ascii')+chunk+b'\r\n')
                write(encoder.init)
                for chunk in chunks:
                    write(chunk)
                write(b'')
        except (ConnectionResetError,ConnectionAbortedError,BrokenPipeError):
            return
        except Exception as exc:
            if sent:return
            if isinstance(exc,BlockingIOError):
                return self.j({'error':'实况正在另一处播放，请先暂停那一页。'},429)
            return self.j({'error':'暂时无法开启游戏视频'},503)

    def do_GET(self):
        try:
            if not self.allowed():return self.j({'error':'只允许本机页面访问'},403)
            k=urlsplit(self.path).path
            if k=='/':return self.give(200,bound_page(self.server),FILES[k][1])
            if k=='/desk.js':return self.give(200,bound_script(),FILES['/room.js'][1])
            if k in FILES:
                f,m=FILES[k]
                return self.give(200,(WEB/f).read_bytes(),m)
            if k=='/state':
                binding=self.headers.get_all('X-AoW4-Room')
                if ((binding or self.headers.get('Sec-Fetch-Mode') in ('cors','same-origin'))
                        and binding!=[self.server.binding]):return self.changed()
                result=self.server.feed.get()
                tag=result.get('progressTag')
                if (tag and binding==[self.server.binding] and
                        self.headers.get_all('X-AoW4-Progress')==[tag]):
                    result.pop('progress',None)
                    result['progressUnchanged']=True
                result['readOnly']=self.server.read_only
                result['feedbackOnly']=self.server.feedback_only
                if self.server.read_only or self.server.feedback_only:
                    result['room']['online']=False
                if self.server.read_only:
                    result['features']={'followup':False,'messageFollowup':False}
                return self.j(result)
            if k=='/rooms':
                if self.headers.get_all('X-AoW4-Room')!=[self.server.binding]:return self.changed()
                try:
                    return self.j({'rooms':room_links(self.server.run,self.server.server_port)})
                except DeskError:
                    return self.j({'error':'暂时无法核实战局入口'},503)
            icon=re.fullmatch(r'/r/([a-f0-9]{32})/icon/([A-Za-z0-9_-]{1,128})',k)
            if icon:
                if icon[1]!=self.server.binding:return self.changed()
                with transaction(self.server.run,False) as c:
                    if get(c,'local_id')!=self.server.identifier:return self.changed()
                    data=progress.icon(c,self.server.run,icon[2])
                return self.give(200,data,'image/png',True)
            movie=re.fullmatch(r'/r/([a-f0-9]{32})/video/(smooth|light|fast)',k)
            if movie:
                return self.stream_movie(*movie.groups())
            watch_key=re.fullmatch(r'/r/([a-f0-9]{32})/watch',k)
            if watch_key:
                if watch_key[1]!=self.server.binding:return self.changed()
                if (self.command!='GET' or self.server.read_only or self.server.feedback_only or
                        self.server.server_port!=DEFAULT_PORT or
                        self.headers.get('Sec-Fetch-Dest') not in (None,'image') or
                        self.headers.get('Sec-Fetch-Site') not in (None,'same-origin')):
                    return self.j({'error':'仅当前局允许观看游戏窗口'},403)
                try:
                    if self.server.run!=current_run():return self.changed()
                    with transaction(self.server.run,False) as c:
                        if get(c,'local_id')!=self.server.identifier:return self.changed()
                        if not get(c,'room',{}).get('online'):return self.give(404)
                    import watch
                    data=watch.frame(self.server.run)
                except (ImportError,DeskError,RuntimeError):
                    data=None
                if not data:return self.give(503)
                return self.give(200,data,'image/jpeg')
            if k=='/health':return self.j({'desk':'aow4','pid':os.getpid(),'id':self.server.identifier,
                                           'readOnly':self.server.read_only,'feedbackOnly':self.server.feedback_only})
            match=re.fullmatch(r'(?:/r/([a-f0-9]{32}))?/image/([0-9]{15,23})/(full|main|small)',k)
            if match:
                binding,fid,sz=match.groups()
                if binding and binding!=self.server.binding:return self.changed()
                if not binding and self.headers.get('Sec-Fetch-Dest')=='image':return self.changed()
                path=imagepath(self.server.run,fid)
                if sz=='full':
                    mime,data='image/png',path.read_bytes()
                else:
                    mime,data=preview(path,path.stat().st_mtime_ns,1480 if sz=='main' else 332)
                if not self.server.read_only and not self.server.feedback_only:
                    with transaction(self.server.run) as c:
                        if not get(c,'seen:'+fid):put(c,'seen:'+fid,now())
                return self.give(200,data,mime,True)
            return self.j({'error':'页面不存在'},404)
        except (BrokenPipeError,ConnectionResetError):return
        except (ValueError,FileNotFoundError):return self.j({'error':'这张画面暂时不可用'},404)
        except (OSError,sqlite3.Error):return self.j({'error':'暂时无法读取记录'},503)
    do_HEAD=do_GET
    def do_POST(self):
        try:
            # Consume the bounded body even when rejecting an origin. On Windows
            # closing with unread bytes may reset instead of delivering a 403.
            length=self.headers.get('Content-Length','')
            n=int(length) if length.isascii() and length.isdecimal() and len(length)<=8 else -1
            body=self.rfile.read(n) if 0<=n<=65536 else b''
            if n<0:
                # Some Windows clients flush a stray body one packet after the
                # invalid headers. Discard it without treating it as a message.
                self.close_connection=True
                self.connection.settimeout(.12)
                try:self.rfile.read1(65536)
                except OSError:pass
                finally:self.connection.settimeout(12)
            if not self.allowed():return self.j({'error':'请在本机指挥台内提交'},403)
            if self.path!='/submit':return self.j({'error':'未知请求'},404)
            if self.server.read_only:return self.j({'error':'这是只读回看，无法留言或设置停点。'},403)
            if self.headers.get_all('X-AoW4-Room')!=[self.server.binding]:return self.changed()
            if len(self.headers.get_all('Content-Length') or [])!=1 or self.headers.get('Transfer-Encoding'):
                raise ValueError('缺少有效的请求长度')
            if not 2<=n<=16400:return self.j({'error':'消息过长'},413)
            try:payload=json.loads(body.decode('utf-8'))
            except (ValueError,UnicodeError,RecursionError):return self.j({'error':'消息格式不正确'},400)
            if type(payload)!=dict:raise ValueError('消息格式不正确')
            feedback=self.server.feedback_only
            if feedback and (payload.get('op')!='message' or payload.get('kind') not in ('ask','note','review')
                    or payload.keys()-{'op','uid','kind','body','target','revision','frame','pin','pins',
                                       'replyTo','replyIndex','replySource'}):
                return self.j({'error':'战局复盘仅接受对已有决定的留言与续评。'},403)
            with transaction(self.server.run) as c:
                if feedback:
                    if get(c,'local_id')!=self.server.identifier:return self.changed()
                    item=readitem(c,'items',payload.get('target'))
                    # There is no live view in a replay. Even a previously seen
                    # live frame cannot be attached to a different decision.
                    if payload.get('frame') and payload['frame'] not in (item.get('frame'),item.get('after'),*item.get('gallery',[])):
                        raise ValueError('请在对应的决定下留言，或从原留言继续聊')
                out=submit(c,self.server.run,payload)
            return self.j({'ok':True,'data':out})
        except (ValueError,FileNotFoundError) as e:
            return self.j({'error':str(e)[:130]},409)
        except (KeyError,TypeError,OverflowError,RecursionError):
            return self.j({'error':'请检查提交内容'},400)
        except (sqlite3.Error,OSError):return self.j({'error':'本地写入失败，稍后再试'},503)

class Server(ThreadingHTTPServer):
    request_queue_size=32
    def __init__(self,run,port,read_only=False,feedback_only=False):
        run=Path(run).resolve()
        if read_only and feedback_only:
            raise RuntimeError('只读与可留言模式互斥')
        if getpath(run).resolve()!=getpath(run):
            raise RuntimeError('战局数据路径不能重定向')
        # The managed slots are the only routes with discovery or video access.
        if run.parent==ROOT or port in (DEFAULT_PORT,ARCHIVE_PORT,FEEDBACK_PORT):
            mode='archive' if read_only else 'feedback' if feedback_only else 'current'
            expected={'archive':ARCHIVE_PORT,'feedback':FEEDBACK_PORT,'current':DEFAULT_PORT}[mode]
            if port!=expected or run.parent!=ROOT or run!=slot_run(mode):
                raise RuntimeError('战局、端口与启动器指定的模式不符')
            if mode!='current' and run==current_run():
                raise RuntimeError('请先将该局切出当前局')
        if not getpath(run).is_file(): raise RuntimeError('请先用 operator_room 初始化这一局')
        self.run=run
        self.feed=Feed(run)
        self.read_only=read_only
        self.feedback_only=feedback_only
        with transaction(run,not (read_only or feedback_only)) as c:
            import secrets
            self.identifier=get(c,'local_id')
            if self.identifier is None and not read_only and not feedback_only:
                self.identifier=secrets.token_hex(8)
                put(c,'local_id',self.identifier)
            if not isinstance(self.identifier,str) or not re.fullmatch('[a-f0-9]{16}',self.identifier):
                raise RuntimeError('缺少有效的战局标识')
        # Copies of one database in two run directories must not share a page.
        identity=encode([str(run),self.identifier,'feedback' if feedback_only else read_only])
        self.binding=hashlib.blake2s(identity.encode('utf8'),digest_size=16).hexdigest()
        super().__init__(('127.0.0.1',port),Handler)
    def service_actions(self):
        marker=self.run/'desk'/('stop-'+str(os.getpid()))
        if marker.is_file():
            marker.unlink()
            threading.Thread(target=self.shutdown,daemon=True).start()
    def handle_error(self,request,client_address):
        import sys
        if not isinstance(sys.exc_info()[1],(BrokenPipeError,ConnectionResetError,ConnectionAbortedError)):
            super().handle_error(request,client_address)

def serve(run,port,read_only=False,feedback_only=False):
    with Server(run,port,read_only,feedback_only) as server:
        url='http://127.0.0.1:'+str(server.server_port)+'/'
        print(url,flush=True)
        cfg=run/'desk'/registry_name(read_only,feedback_only)
        cfg.write_text(encode(dict(url=url,id=server.identifier,pid=os.getpid(),readOnly=read_only,
                                   feedbackOnly=feedback_only)),encoding='utf-8')
        try:
            server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            if cfg.exists() and json.loads(cfg.read_bytes()).get('pid')==os.getpid():cfg.unlink()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--port',type=int,default=DEFAULT_PORT)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--read-only',action='store_true')
    mode.add_argument('--feedback-only',action='store_true')
    args=parser.parse_args()
    serve(args.run.resolve(),args.port,args.read_only,args.feedback_only)

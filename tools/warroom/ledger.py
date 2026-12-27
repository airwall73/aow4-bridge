"""Private local ledger. Only the operator publishes decisions and replies.
The browser never sends a game action. All writes are serialized, including holds.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import json
import math
import re
import sqlite3
import time

def now():
    return time.time_ns() // 1_000_000

def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

def ident(value):
    if not isinstance(value, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,70}', value):
        raise ValueError("记录编号无效")
    return value

def checktext(s, limit=1400, optional=False):
    if not isinstance(s, str) or len(s) > limit or (not optional and not s.strip()) or any(ord(c) < 32 and c not in '\r\n\t' for c in s):
        raise ValueError(f"请填写有效的文字，最长 {limit} 字")
    return s.strip()

def frame_id(s):
    if not isinstance(s,str) or not re.fullmatch('[0-9]{15,23}',s):
        raise ValueError('无效的画面编号')
    return s

def message_pins(fields):
    """Keep A–Z in request order. Old messages and clients have only pin."""
    def point(p):
        return (type(p) is list and len(p)==2 and
                all(type(v) in (int,float) and 0<=v<=1 and math.isfinite(v) for v in p))
    pin=fields.get('pin')
    pins=fields.get('pins',[] if pin is None else [pin])
    if type(pins) is not list or len(pins)>26:
        raise ValueError('每条留言最多标记 26 个位置')
    # Validate the legacy value independently: True == 1 and False == 0 in Python.
    if ((pin is not None and not point(pin)) or not all(point(p) for p in pins)
            or (pins and not fields.get('frame'))):
        raise ValueError('请重新在画面上标记位置')
    if 'pin' in fields and pin!=(pins[0] if pins else None):
        raise ValueError('首个标记位置不一致')
    return pins

def imagepath(run, fid):
    base = run / 'game' / 'frames'
    p = base / ('lean-' + frame_id(fid) + '.png')
    if p.is_symlink() or p.resolve().parent != base.resolve() or not p.is_file():
        raise FileNotFoundError('这张画面未保留')
    return p

def getpath(run):
    return Path(run) / 'desk' / 'room.sqlite3'

def init(run):
    db = getpath(run)
    db.parent.mkdir(exist_ok=True, parents=True)
    with transaction(run,init=True) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY,val TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS log (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL,
          kind TEXT NOT NULL, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS request (uid TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,result TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY,ts INTEGER NOT NULL,body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY,ts INTEGER NOT NULL,body TEXT NOT NULL);
        """)
        if not get(c,'control'):
            put(c,'control',dict(mode='free',version=0,at=now(),reason='',hit=0))
        if not get(c,'room'):
            put(c,'room',dict(title='征战记录',name='奇迹时代 4',stage='归档',online=False,current='',goal=''))

@contextmanager
def transaction(run, write=True, init=False):
    path = getpath(run).resolve()
    mode = 'rwc' if init else 'rw' if write else 'ro'
    conn = sqlite3.connect(path.as_uri()+'?mode='+mode,uri=True,timeout=4,isolation_level=None)
    try:
        conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def get(c,key,default=None):
    r=c.execute('SELECT val FROM kv WHERE key=?',(key,)).fetchone()
    return json.loads(r[0]) if r else default

def put(c,key,value):
    c.execute('INSERT OR REPLACE INTO kv(key,val) VALUES(?,?)',(key,encode(value)))

def event(c,kind,body):
    return c.execute('INSERT INTO log(ts,kind,body) VALUES(?,?,?)',(now(),kind,encode(body))).lastrowid

def readitem(c,table,key):
    assert table in ('items','messages')
    row=c.execute(f'SELECT body FROM {table} WHERE id=?',(ident(key),)).fetchone()
    if not row:
        raise ValueError('没有对应的决定或留言，请刷新页面')
    return json.loads(row[0])

def storeitem(c,table,obj):
    assert table in ('items','messages')
    c.execute(f'INSERT OR REPLACE INTO {table} VALUES(?,?,?)',(ident(obj['id']),obj['ts'],encode(obj)))

def rows(c,table):
    assert table in ('items','messages')
    return [json.loads(r[0]) for r in c.execute(f'SELECT body FROM {table} ORDER BY ts,rowid')]

def hold(c,mode,reason,version):
    old=get(c,'control')
    if type(version) is not int or version!=old['version']:
        raise ValueError('暂停状态刚刚改变，请刷新后再操作')
    if mode not in ('free','now','battle','turn'):
        raise ValueError('请选择暂停时机')
    if old['mode']=='held' and mode!='free':
        raise ValueError('已拦下操作，请先解除暂停')
    st=dict(mode=mode,reason=checktext(reason,180,True),version=old['version']+1,at=now(),hit=0)
    put(c,'control',st)
    event(c,'control',st)
    return st

def intercept(c,kind,scene,turn):
    """Serialize the last check immediately before dispatch. A hold cannot recall sent input."""
    if kind not in ('input','turn','battle'):
        raise ValueError('未知下令类型')
    state=get(c,'control')
    if not state:
        raise ValueError('暂停状态读取失败')
    if state['mode']=='held':
        return '已暂停，本次输入未发送'
    if state['mode'] in ('now',kind):
        st=dict(state,mode='held',requested=state['mode'],hit=now(),turn=turn,scene=scene,version=state['version']+1)
        put(c,'control',st)
        event(c,'blocked',st)
        return '已按玩家要求停下，本次输入未发送'
    pending=[m for m in rows(c,'messages') if m['kind']=='guide' and m['status']=='new']
    if pending:
        return '有新的指导待主控确认，本次输入未发送'
    put(c,'last_input',dict(at=now(),action=kind,scene=scene,turn=turn))
    return None

def submit(c,run,req):
    uid=ident(req.get('uid'))
    before=c.execute('SELECT fingerprint,result FROM request WHERE uid=?',(uid,)).fetchone()
    fingerprint=json.dumps(req,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)
    if before:
        if fingerprint!=before[0]:
            raise ValueError('提交编号已使用')
        return json.loads(before[1])
    room=get(c,'room')
    op=req.get('op')
    if op=='control':
        if req.keys() & {'replyTo','replySource','replyIndex','pins','pin'}:
            raise ValueError('留言和续评不能设置停点')
        if not room.get('online') and req.get('mode')!='free':
            raise ValueError('现在处于复盘模式，不能设置新的停点')
        out=hold(c,req.get('mode'),req.get('reason',''),req.get('version'))
    elif op=='message':
        # A new message can never replace an existing one, including imported
        # records without a request fingerprint. Exact retries returned above.
        if c.execute('SELECT 1 FROM messages WHERE id=?',(uid,)).fetchone():
            raise ValueError('留言编号已使用')
        key=ident(req.get('target'))
        item=readitem(c,'items',key)
        kind=req.get('kind')
        if kind not in ('ask','guide','note','choice','review'):
            raise ValueError('未知的留言类型')
        if kind in ('guide','choice') and (not room.get('online') or key!=room['current'] or item.get('result')):
            raise ValueError('当时的决策已经结束，意见仍可作为复盘建议保存')
        rev=req.get('revision')
        if kind in ('guide','choice') and (type(rev) is not int or rev!=item['revision']):
            raise ValueError('决定已有更新，请先查看最新方案')
        body=checktext(req.get('body'),1200)
        fid=req.get('frame','')
        pins=message_pins(req)
        if fid:
            imagepath(run,fid)
            if fid not in [item.get('frame'),item.get('after'),*item.get('gallery',[])]:
                # A viewer may have frozen a live frame that is no longer latest.
                if not c.execute('SELECT 1 FROM kv WHERE key=?',('seen:'+fid,)).fetchone():
                    raise ValueError('请先查看对应画面')
        msg=dict(id=uid,target=key,ts=now(),kind=kind,body=body,frame=fid,
                 revision=item['revision'],turn=item['turn'],status='new',replies=[],title=item['title'])
        if 'replyTo' in req:
            # The player's message and each indexed operator reply are distinct
            # targets. A reply arriving while typing must not change the target.
            parent=readitem(c,'messages',req['replyTo'])
            source=req.get('replySource','answer')
            i=req.get('replyIndex')
            if kind not in ('ask','note') or key!=parent['target']:
                raise ValueError('请在原决定下继续留言')
            if source=='message' and 'replyIndex' not in req:
                quoted=parent
                msg['replySource']='message'
            elif source=='answer' and type(i) is int and 0<=i<len(parent['replies']):
                quoted=parent['replies'][i]
                msg['replyIndex']=i
            else:
                raise ValueError('请从对应的留言或答复继续聊')
            msg.update(replyTo=parent['id'],rootId=parent.get('rootId',parent['id']),
                       quote=quoted['body'][:260],replyAt=quoted['ts'])
            # Preserve context even after a game has ended or the image was retired.
            if fid and fid!=parent.get('frame'):
                raise ValueError('请在原留言的画面上继续标记')
            if not pins:
                pins=message_pins(parent)
            msg.update(frame=parent.get('frame',''),turn=parent['turn'],
                       revision=parent['revision'],title=parent['title'])
        elif 'replyIndex' in req or 'replySource' in req:
            raise ValueError('请从对应的留言或答复继续聊')
        msg.update(pins=pins,pin=pins[0] if pins else None)
        if kind=='choice':
            if body not in item.get('options',[]): raise ValueError('选项已更新')
        storeitem(c,'messages',msg)
        event(c,'message',msg)
        out={'id':uid,'status':'new','ts':msg['ts']}
    else:
        raise ValueError('未识别的请求')
    c.execute('INSERT INTO request VALUES(?,?,?)',(uid,fingerprint,encode(out)))
    return out

def publish(c,run,item,focus=False):
    key=ident(item['id'])
    for f in ('turn','title','action','why'):
        if not item.get(f): raise ValueError('缺少 '+f)
    if type(item['turn']) is not int or not (0<item['turn']<10000):
        raise ValueError('回合必须是正整数')
    for fid in [item.get('frame'),item.get('after'),*item.get('gallery',[])]:
        if fid: imagepath(run,fid)
    previous=c.execute('SELECT body FROM items WHERE id=?',(key,)).fetchone()
    old=json.loads(previous[0]) if previous else {}
    data={k:v for k,v in item.items() if k not in ('ts','revision','updated','progressRef')}
    # A decision is linked once, by the operator's first successful publish.
    # A correction, result, replayed import or legacy edit cannot move its snapshot.
    if previous:
        ref=old.get('progressRef')
    else:
        from progress import reference
        ref=reference(c,item['turn'])
    if ref:
        data['progressRef']=ref
    record=dict(data,ts=old.get('ts',now()),revision=old.get('revision',0)+1,updated=now())
    if old and all(old.get(k)==v for k,v in data.items()) and old.keys()==record.keys():
        record=old
    else:
        storeitem(c,'items',record)
        event(c,'decision',record)
    if focus:
        meta=get(c,'room')
        meta.update(current=key,updated=now())
        put(c,'room',meta)
        event(c,'focus',{'id':key})
    return record

def respond(c,id,status,words,frame='',run=None):
    msg=readitem(c,'messages',id)
    if status not in {'seen','accepted','answered','done','declined','late','recorded'}: raise ValueError('未知状态')
    if status=='done' and not words.strip(): raise ValueError('需要执行结果')
    if frame: imagepath(run,frame)
    msg['replies'].append(dict(ts=now(),status=status,body=checktext(words,2400,status=='seen'),frame=frame))
    msg['status']=status
    storeitem(c,'messages',msg)
    event(c,'reply',{'id':id,**msg['replies'][-1]})
    return msg

def pending(c):
    return [m for m in rows(c,'messages') if m['status'] in ('new','seen','accepted')]

def summary(c,progress_cache=None):
    from progress import state
    items=rows(c,'items')
    return dict(room=get(c,'room'),control=get(c,'control'),crew=get(c,'crew',[]),
       goals=get(c,'goals',[]),claims=get(c,'claims',[]),items=items,messages=rows(c,'messages'),
       lastInput=get(c,'last_input'),lastCheck=get(c,'check'),
       events=[dict(ts=ts,kind=k,body=json.loads(b)) for ts,k,b in c.execute(
         "SELECT ts,kind,body FROM log WHERE kind IN ('control','blocked','focus','reply') ORDER BY seq DESC LIMIT 25")],
       seq=c.execute('SELECT coalesce(MAX(seq),0) FROM log').fetchone()[0],
       **state(c,items,progress_cache))

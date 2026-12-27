"""Local operator connection. Use JSON over stdin, --file or a single quoted argument."""
from pathlib import Path
import argparse
import sys
import json
from ledger import (encode, init, transaction, get, put, pending, summary, readitem, now,
                    event, respond, publish, hold, rows, ident)

def handle(run,p):
    run=Path(run).resolve()
    op=p['op']
    if op=='init':
        init(run)
        (run/'desk'/'enabled').touch(exist_ok=True)
        return {'ready':True}
    with transaction(run) as c:
        if op=='snapshot':return summary(c)
        if op=='inbox':
            put(c,'check',now())
            return {'pending':pending(c),'control':get(c,'control'),'current':get(c,'room')['current']}
        if op=='list':return [(r['turn'],r['id'],r['title']) for r in rows(c,'items')]
        if op=='get':return readitem(c,'items',p['id'])
        if op=='audit':
            return [{'seq':n,'ts':t,'kind':k,'body':json.loads(d)} for n,t,k,d in c.execute(
                'SELECT seq,ts,kind,body FROM log ORDER BY seq') if not p.get('id') or json.loads(d).get('id')==p['id']]
        if op=='reply':return respond(c,p['id'],p['status'],p.get('text',''),p.get('frame',''),run)
        if op=='state':
            cfg=get(c,'room')
            cfg.update(p.get('room',{}))
            if cfg.get('current'):readitem(c,'items',cfg['current'])
            cfg['updated']=now()
            put(c,'room',cfg)
            for k in ('crew','claims','goals'):
                if k in p: put(c,k,p[k])
            event(c,'state',p)
            return cfg
        if op=='crew':
            crew=get(c,'crew',[])
            i=ident(p['data']['id'])
            it=dict(p['data'],ts=now())
            crew=[it if x['id']==i else x for x in crew] if any(x['id']==i for x in crew) else crew+[it]
            put(c,'crew',crew)
            event(c,'crew',it)
            return it
        if op=='control':return hold(c,p['mode'],p.get('reason',''),p['version'])
        if op=='load':
            src=json.loads(Path(p['file']).read_text('utf-8-sig'))
            return [publish(c,run,x)['id'] for x in src]
        if op in ('publish','update'):
            item=p['data']
            if op=='update':item={**readitem(c,'items',item['id']),**item}
            res=publish(c,run,item,p.get('focus',False))
            return {'turn':res['turn'],'id':res['id'],'revision':res['revision']}
        raise ValueError('unknown operation')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',help='战局编号，@ 代表当前局')
    parser.add_argument('payload',nargs='?')
    parser.add_argument('--file',type=Path)
    args=parser.parse_args()
    raw=args.file.read_text('utf-8-sig') if args.file else (args.payload or sys.stdin.read())
    import launcher
    run=launcher.current_run() if args.run=='@' else launcher.named_run(args.run)
    print(encode(handle(run,json.loads(raw))))

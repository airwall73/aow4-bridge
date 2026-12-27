"""Per-process integration at the local operator, not the game or web server.
No listener, process launch or input of its own. Attach only to opted-in runs.
"""
from functools import wraps
from pathlib import Path
import atexit
import sys
from ledger import transaction, intercept, pending, put, get, getpath, encode, now

def attach(run, controller, fail, verify=None):
    run=Path(run).resolve()
    if getattr(controller,'_room_run',None)==run: return
    if not (run/'desk'/'enabled').is_file(): return
    if not getpath(run).is_file(): raise RuntimeError('STOP 仪表盘已启用但找不到记录，未下令')
    orig_click=controller.click
    orig_key=controller.key
    orig_end=controller.end_turn
    active=[False]
    def gate(obj,kind='input'):
        active[0]=True
        v=getattr(obj,'_view',None) or getattr(obj,'_desk_last_view',None)
        scene=getattr(v,'scene','')
        turn=getattr(v,'turn',None)
        if scene=='battle':kind='battle'
        elif scene=='confirm_turn':kind='turn'
        try:
            if verify and verify()!=run:
                raise RuntimeError("战局已切换")
            with transaction(run) as c:
                message=intercept(c,kind,scene,turn)
        except Exception as e:
            raise fail('desk_unavailable','仪表盘状态无法核对，未继续下令') from e
        if message:
            raise fail('desk_hold',message,scene=scene,phase=kind,blocked=True)
    @wraps(orig_click)
    def click(self,at,*a,**kw):
        gate(self)
        return orig_click(self,at,*a,**kw)
    @wraps(orig_key)
    def key(self,name,*a,**kw):
        is_end=str(name).lower()=='z'
        try:
            gate(self,'turn' if is_end else 'input')
        except Exception:
            # The bridge creates its pending marker just before key Z. Undo only
            # that marker, if we intercepted the unissued key in this very call.
            if is_end and getattr(self,'_desk_fresh_turn',False):
                d=self.session.data
                if d.get('pending_turn') and 'id' not in (d.get('submission') or {}):
                    d.pop('pending_turn',None)
                    d.pop('submission',None)
                    self.session.write()
            raise
        self._desk_fresh_turn=False
        return orig_key(self,name,*a,**kw)
    @wraps(orig_end)
    def end(self,*a,**kw):
        gate(self,'turn')
        self._desk_fresh_turn=self.session.data.get('pending_turn') is None
        try:return orig_end(self,*a,**kw)
        finally:self._desk_fresh_turn=False
    def reminder():
        if not active[0]:return
        try:
            with transaction(run) as c:
                messages=[m for m in pending(c) if m['status']=='new']
                if active[0]:put(c,'check',now())
                control=get(c,'control')
            if control and control['mode']!='free':
                print('DESK 停点',encode(control),flush=True,file=sys.stderr)
            if messages:
                print('DESK 未完成留言，请读取 inbox',len(messages),encode([
                    [m['id'],m['kind'],m['target'],m['status']] for m in messages[-4:]]),flush=True,file=sys.stderr)
        except Exception:
            print('DESK 暂无法读取，请检查后再发指令',flush=True,file=sys.stderr)
    controller.click=click
    controller.key=key
    controller.end_turn=end
    if hasattr(controller,'_input'):
        orig_input=controller._input
        @wraps(orig_input)
        def record(self,*a,**kw):
            if getattr(self,'_view',None) is not None:
                self._desk_last_view=self._view
            return orig_input(self,*a,**kw)
        controller._input=record
    controller._room_run=run
    atexit.register(reminder)

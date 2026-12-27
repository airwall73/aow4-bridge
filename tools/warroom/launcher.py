"""Start or stop an existing AoW4 desk. Only loopback, never a process kill."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
BRIDGE = Path(os.environ.get("AOW4_BRIDGE_DIR", HERE.parents[1])).expanduser().resolve()
ROOT = Path(os.environ.get("AOW4_WARROOM_HOME", Path.home()/".aow4"/"warroom")).expanduser().resolve()
CURRENT = ROOT / "current.txt"
HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("AOW4_WARROOM_PORT","18644"))
if not 1024 <= DEFAULT_PORT <= 65533:
    raise ValueError("AOW4_WARROOM_PORT 应在 1024 到 65533 之间")
ARCHIVE_PORT = DEFAULT_PORT+1
FEEDBACK_PORT = DEFAULT_PORT+2
START_WAIT = 10
STOP_WAIT = 6


class DeskError(RuntimeError):
    pass


@dataclass(frozen=True)
class Session:
    port: int
    pid: int
    identifier: str
    read_only: bool = False
    feedback_only: bool = False

    @property
    def url(self):
        return f"http://{HOST}:{self.port}/"


@contextmanager
def serialized():
    """Serialize double-clicks, including the gap before serve.py writes its PID."""
    if os.name != "nt":
        import fcntl
        with Path(__file__).open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield
        return
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateMutexW.restype = wintypes.HANDLE
    api.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.ReleaseMutex.argtypes = api.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = api.CreateMutexW(None, False, r"Local\AoW4-Warroom-Launcher")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if api.WaitForSingleObject(handle, 15000) not in (0, 0x80):
            raise DeskError("另一次指挥台操作尚未完成，请稍后再试。")
        try:
            yield
        finally:
            api.ReleaseMutex(handle)
    finally:
        api.CloseHandle(handle)


def project_id(desk: Path) -> str | None:
    db = desk / "room.sqlite3"
    if desk.resolve() != desk or db.resolve() != db or not db.is_file():
        raise DeskError("找不到该战局的本地指挥台数据库，请检查目录。")
    # No initialization or automatic creation of a missing room.
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as conn:
        rows = dict(conn.execute("SELECT key,val FROM kv WHERE key IN ('local_id','room')"))
    if "room" not in rows or not isinstance(json.loads(rows["room"]), dict):
        raise DeskError("战局记录尚未初始化。")
    if "local_id" not in rows:
        return None  # serve.py assigns this on first launch
    ident = json.loads(rows["local_id"])
    if not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{16}", ident):
        raise DeskError("战局标识无效，已停止操作。")
    return ident


def registry_name(read_only=False, feedback_only=False):
    if read_only and feedback_only:
        raise DeskError("不能同时指定只读和复盘留言模式。")
    return "feedback.json" if feedback_only else "archive.json" if read_only else "server.json"


def registration(desk: Path, read_only=False, feedback_only=False) -> Session | None:
    cfg = desk / registry_name(read_only,feedback_only)
    if cfg.is_symlink() or cfg.resolve() != cfg:
        raise DeskError("服务登记文件位置异常。")
    try:
        with cfg.open("rb") as f:
            raw = f.read(2049)
        if len(raw) > 2048:
            raise DeskError("服务登记文件过大，已停止操作。")
        doc = json.loads(raw)
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise DeskError("无法读出服务登记，请稍后重试。") from exc
    if (not isinstance(doc, dict) or doc.get("readOnly",False) is not read_only
            or doc.get("feedbackOnly",False) is not feedback_only):
        raise DeskError("服务登记格式无效。")
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/", str(doc.get("url")))
    pid, ident = doc.get("pid"), doc.get("id")
    if (not match or int(match[1]) > 65535 or type(pid) is not int or not 0 < pid <= 0xffffffff
            or not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{16}", ident)):
        raise DeskError("无法确认本机指挥台地址或身份，未执行操作。")
    return Session(int(match[1]), pid, ident, read_only, feedback_only)


def available(port: int) -> bool:
    # A bind probe avoids sending HTTP to an unknown occupant of the default port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return False
        return True


def check_health(owner: Session):
    httpd = http.client.HTTPConnection(HOST, owner.port, timeout=1.8)
    try:
        httpd.request("GET", "/health", headers={"Connection": "close"})
        resp = httpd.getresponse()
        if resp.status != 200 or resp.headers.get_content_type() != "application/json":
            raise DeskError("此端口未返回指挥台身份。")
        raw = resp.read(4097)
        if len(raw) > 4096:
            raise DeskError("本机服务身份响应异常。")
        data = json.loads(raw)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise DeskError("本机服务未响应身份核对，请稍后再试。") from exc
    finally:
        httpd.close()
    if (not isinstance(data, dict) or data.get("desk") != "aow4"
            or data.get("id") != owner.identifier or type(data.get("pid")) is not int
            or data["pid"] != owner.pid or data.get("readOnly",False) is not owner.read_only
            or data.get("feedbackOnly",False) is not owner.feedback_only):
        raise DeskError("端口上的服务与本局登记不符，未执行操作。")


def verify(desk: Path, owner: Session):
    if project_id(desk) != owner.identifier:
        raise DeskError("服务登记属于其他战局，未执行操作。")
    check_health(owner)
    if registration(desk,owner.read_only,owner.feedback_only) != owner:
        raise DeskError("指挥台刚刚重启，请重试。")


def start(desk: Path, port: int, read_only=False, feedback_only=False) -> Session:
    args = [sys.executable, "-B", "-X", "utf8", str(HERE / "serve.py"),
            str(desk.parent), "--port", str(port)]
    if read_only:
        args.append("--read-only")
    if feedback_only:
        args.append("--feedback-only")
    opts = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == "nt" else {"start_new_session": True})
    child = subprocess.Popen(args, cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, **opts)
    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise DeskError(f"指挥台启动失败，请检查数据库和端口 {port}。")
        try:
            owner = registration(desk, read_only, feedback_only)
        except DeskError:  # serve.py can still be writing its registration
            owner = None
        if owner and owner.pid == child.pid and owner.port == port:
            verify(desk, owner)
            return owner
        time.sleep(.08)
    raise DeskError("等待指挥台启动超时，未强行结束进程。请稍后重试。")


def stop(desk: Path, owner: Session):
    # serve.py alone consumes this run-local signal. No OS process is targeted.
    verify(desk, owner)
    flag = desk / f"stop-{owner.pid}"
    if flag.is_symlink() or flag.resolve() != flag:
        raise DeskError("停止标记位置异常，未执行操作。")
    token = secrets.token_bytes(16)
    try:
        with flag.open("xb") as stream:
            stream.write(token)
    except FileExistsError as exc:
        raise DeskError("已经有停止标记，请稍后检查。") from exc
    deadline = time.monotonic() + STOP_WAIT
    while time.monotonic() < deadline:
        if not flag.exists() and not (desk / registry_name(owner.read_only,owner.feedback_only)).exists():
            return
        time.sleep(.08)
    # A server from an earlier version may not consume stop markers. Retract
    # only this request so a future instance with a reused PID cannot see it.
    try:
        if not flag.is_symlink() and flag.stat().st_size == len(token) and flag.read_bytes() == token:
            flag.unlink()
    except FileNotFoundError:
        pass
    raise DeskError("未收到正常关闭的确认，未强行结束进程。")


def open_page(url: str):
    if os.name == "nt":
        os.startfile(url)
    else:
        import webbrowser
        if not webbrowser.open_new_tab(url):
            raise DeskError(f"请在浏览器打开 {url}")


SLOTS = {
    "current": (DEFAULT_PORT, False, False, "当前战局"),
    "archive": (ARCHIVE_PORT, True, False, "只读回看"),
    "feedback": (FEEDBACK_PORT, False, True, "复盘可留言"),
}


def named_run(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", name)
            or re.fullmatch(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])", name)):
        raise DeskError("编号请用小写英文字母或数字开头，可含连字符和下划线，最长 48 字符。")
    run=ROOT/name
    if any(p.is_symlink() or p.resolve()!=p for p in
           (run,run/"desk",run/"agent",run/"game",run/"game"/"frames",run/"game"/"lean-log")):
        raise DeskError("战局路径不能重定向。")
    return run


def marker(mode):
    if mode not in SLOTS:
        raise DeskError("未知的战局模式。")
    p=ROOT/(mode+".txt")
    if p.is_symlink() or p.resolve()!=p:
        raise DeskError("战局标记位置异常。")
    return p


def slot_run(mode, *, required=True):
    try:
        with marker(mode).open("rb") as stream:
            raw=stream.read(65)
    except FileNotFoundError:
        if not required:
            return None
        raise DeskError("请先用 init 和 select 设置战局。") from None
    if len(raw)>64:
        raise DeskError("战局标记过长。")
    return named_run(raw.decode("utf-8-sig").strip())


def current_run():
    return slot_run("current")


def _set(mode, run):
    p=marker(mode)
    before=slot_run(mode,required=False)
    if before==run:
        return
    if not available(SLOTS[mode][0]):
        raise DeskError(f"请先关闭 {mode} 对应的服务，再切换战局。")
    if mode=="current" and before is not None:
        session=before/"agent"/"session.json"
        if session.is_symlink() or session.resolve()!=session:
            raise DeskError("原战局的游戏会话路径异常。")
        if session.exists():
            session_data=json.loads(session.read_bytes())
            if not isinstance(session_data,dict) or session_data.get("restore_pending") is not False:
                raise DeskError("请先退出原战局的游戏，确认 Bridge 已恢复设置，再切换当前战局。")
    # A campaign can be served in only one mode. Inactive markers are harmless.
    if mode!="current" and run==current_run():
        raise DeskError("请先把这局切出当前战局。")
    for other, (_,ro,feedback,_) in SLOTS.items():
        if mode==other:
            continue
        owner=registration(run/"desk",ro,feedback)
        if owner and not available(owner.port):
            raise DeskError(f"请先关闭本局的 {other} 服务。")
    tmp=p.with_name(mode+"-"+secrets.token_hex(8)+".tmp")
    with tmp.open("x",encoding="utf8") as f:
        f.write(run.name+"\n")
    try:
        if slot_run(mode,required=False)!=before:
            raise DeskError("战局标记已变化，请重新核实。")
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)


def initialize(name, title=None):
    from ledger import get, put, transaction
    from operator_room import handle
    with serialized():
        target=named_run(name)
        if title is not None and not (title.strip() and len(title)<=64):
            raise DeskError("标题应为 1 至 64 个字符。")
        db=target/"desk"/"room.sqlite3"
        if db.is_symlink() or db.resolve()!=db:
            raise DeskError("战局数据库不能重定向。")
        new=not db.exists()
        if not new:
            project_id(target/"desk")
        handle(target,{"op":"init"})
        with transaction(target) as conn:
            if not get(conn,"local_id"):
                put(conn,"local_id",secrets.token_hex(8))
            if new or title:
                room=get(conn,"room")
                if new:
                    room.update(name=name,stage="准备中")
                room["title"]=title or name
                put(conn,"room",room)
        if slot_run("current",required=False) is None:
            _set("current",target)
        return target


def select(name):
    with serialized():
        run=named_run(name)
        project_id(run/"desk")
        _set("current",run)
        return run


def manage(action, *, mode="current", name=None, browser=True):
    if action not in ("open","status","stop") or mode not in SLOTS:
        raise DeskError("请检查操作和战局模式。")
    port,ro,feedback,_=SLOTS[mode]
    with serialized():
        if name is not None:
            target=named_run(name)
            project_id(target/"desk")
            if action=="open" and mode!="current":
                _set(mode,target)
            if target!=slot_run(mode):
                raise DeskError("现有服务与指定的战局不符。")
        target=slot_run(mode)
        if mode!="current" and target==current_run() and action=="open":
            raise DeskError("请先把这局切出当前战局。")
        desk=target/"desk"
        ident=project_id(desk)
        owner=registration(desk,ro,feedback)
        if owner and (owner.identifier!=ident or owner.port!=port):
            raise DeskError("服务登记与战局或端口不符。")
        if owner and not available(port):
            if action=="stop":
                stop(desk,owner)
                return owner
            verify(desk,owner)
        else:
            if action!="open":
                return None
            for other,(_,other_ro,other_feedback,_) in SLOTS.items():
                if other!=mode:
                    existing=registration(desk,other_ro,other_feedback)
                    if existing and not available(existing.port):
                        raise DeskError(f"本局已有 {other} 服务。")
            if not available(port):
                raise DeskError(f"端口 {port} 已被其他程序占用。")
            owner=start(desk,port,ro,feedback)
    if action=="open" and browser:
        open_page(owner.url)
    return owner


def room_links(run,port):
    """Only show initialized local slots. Never use a URL supplied by a browser."""
    active=current_run()
    sources=[(mode,slot_run(mode,required=False),*opts) for mode,opts in SLOTS.items()]
    if not any(run==target and port==fixed for _,target,fixed,*_ in sources):
        return []
    rooms=[]
    for mode,target,fixed,ro,feedback,label in sources:
        if not target or (target==active and mode!="current"):
            continue
        desk=target/"desk"
        try:
            ident=project_id(desk)
            if not ident:
                continue
            db=desk/"room.sqlite3"
            with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=.5)) as conn:
                meta=json.loads(conn.execute("SELECT val FROM kv WHERE key='room'").fetchone()[0])
            row=dict(port=fixed,here=fixed==port,label=label,
                     title=str(meta.get("title",""))[:64],name=str(meta.get("name",target.name))[:40],
                     online=bool(meta.get("online")) and mode=="current",available=False)
            owner=registration(desk,ro,feedback)
            if owner and owner.identifier==ident and owner.port==fixed:
                verify(desk,owner)
                row["available"]=True
            rooms.append(row)
        except (DeskError,OSError,sqlite3.Error,ValueError,TypeError,AttributeError):
            continue
    return rooms if current_run()==active else []


def main(argv=None):
    parser=argparse.ArgumentParser(description="AoW4 本机互动指挥台")
    parser.add_argument("action",choices=("init","select","open","status","stop"))
    parser.add_argument("name",nargs="?",help="战局编号，例如 campaign-01")
    parser.add_argument("--title",help="init 时设置的显示名称")
    parser.add_argument("--mode",choices=tuple(SLOTS),default="current")
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args(argv)
    try:
        if args.action in ("init","select"):
            if not args.name or args.mode!="current" or (args.title and args.action!="init"):
                raise DeskError("创建或选择战局需要指定编号，只有 init 可指定标题。")
            if args.action=="init":
                run=initialize(args.name,args.title)
                print("已初始化",run.name,"当前局",current_run().name)
            else:
                print("当前局已设为",select(args.name).name)
            return 0
        if args.title:
            raise DeskError("仅 init 可指定标题。")
        owner=manage(args.action,mode=args.mode,name=args.name,browser=not args.no_browser)
        if not owner:
            print("该服务未运行。")
        elif args.action=="stop":
            print("服务已关闭。")
        else:
            print(owner.url)
    except (DeskError,OSError,sqlite3.Error,ValueError) as e:
        print(f"指挥台操作未完成。{e}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())

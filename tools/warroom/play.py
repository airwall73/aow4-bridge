"""Opt-in local adapter for the unmodified AoW4 Bridge CLI.

The CLI owns all game operations. This process checks the selected desk before
controller input and records selected state fields. Only --shot archives a PNG.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys
import time

import launcher
import connect


def prepare(run):
    if not (run/"desk"/"enabled").is_file() or not launcher.project_id(run/"desk"):
        raise launcher.DeskError("请先用 launcher.py init 初始化当前局。")
    if os.getenv("AOW4_AGENT_DIR") and Path(os.environ["AOW4_AGENT_DIR"]).resolve()!=run/"agent":
        raise launcher.DeskError("AOW4_AGENT_DIR 指向另一份会话。请核对游戏会话后再操作。")
    os.environ["AOW4_AGENT_DIR"]=str(run/"agent")
    bridge=launcher.BRIDGE
    if not (bridge/"python"/"aow4_agent"/"cli.py").is_file():
        raise launcher.DeskError("请在 Bridge 仓库内使用，或将 AOW4_BRIDGE_DIR 设置为仓库根目录。")
    sys.path.insert(0,str(bridge/"python"))
    if (bridge/"pydeps").is_dir():
        sys.path.insert(1,str(bridge/"pydeps"))
    from aow4_agent import cli, GameError
    from aow4_agent.control import Controller
    if Path(cli.__file__).resolve()!=bridge/"python"/"aow4_agent"/"cli.py":
        raise launcher.DeskError("没有加载到指定的 Bridge。")
    connect.attach(run,Controller,GameError,verify=launcher.current_run)
    return cli


def record(run, command, result, fid):
    """Never include command arguments, local paths, message text or raw OCR."""
    source=result if result.get("ok") else result.get("error",{})
    state=source.get("state")
    if not state and command!="load":
        return None
    state=state or {}
    row={k:state[k] for k in ("screen","turn","pending_turn") if k in state}
    for k,fields in (("resources",("gold","mana","imperium","knowledge")),
                     ("army",("strength","movement","max_movement")),
                     ("battle",("left_power","right_power","left_losses","right_losses","stage","outcome"))):
        part=state.get(k)
        if isinstance(part,dict):
            row[k]={s:part[s] for s in fields if s in part}
    payload={"ok":result.get("ok") is True,"state":row}
    frame=run/"game"/"frames"/("lean-"+fid+".png")
    if source.get("image") and frame.is_file() and not frame.is_symlink() and Path(source["image"])==frame:
        payload["image"]=frame.name
    elif row:
        payload["textOnly"]=True
    log=run/"game"/"lean-log"
    log.mkdir(parents=True,exist_ok=True)
    name=str(time.time_ns())
    tmp=log/(name+"-"+secrets.token_hex(5)+".tmp")
    with tmp.open("x",encoding="utf8") as fp:
        json.dump({"argv":[command],"data":payload},fp,ensure_ascii=False,allow_nan=False)
    tmp.replace(log/(name+".json"))
    return {"log":name,"frame":fid if "image" in payload else ""}


def main(argv=None):
    args=sys.argv[1:] if argv is None else argv
    try:
        run=launcher.current_run()
        cli=prepare(run)
        original=cli.execute

        def execute(parsed, paths):
            if paths.local!=run/"agent" or launcher.current_run()!=run:
                raise cli.GameError("desk_changed","战局已切换，未发送指令。")
            # Explicit paths and standalone screenshots are not copied to the room.
            capture=bool(getattr(parsed,"shot",False)) and not getattr(parsed,"image",None)
            fid=str(time.time_ns())
            if capture and parsed.command!="screenshot":
                parsed.image=str(run/"game"/"frames"/("lean-"+fid+".png"))
            data=original(parsed,paths)
            if isinstance(data,dict):
                try:
                    receipt=record(run,parsed.command,dict(data,ok=True),fid)
                    if receipt:
                        data["warroom"]=receipt
                except Exception:
                    data["warroom"]={"warning":"本地存档失败，请勿仅因此重发游戏命令。"}
            return data

        cli.execute=execute
        try:
            return cli.main(args)
        finally:
            cli.execute=original
    except Exception as exc:
        print(json.dumps({"ok":False,"error":{"code":"warroom","message":str(exc)}},ensure_ascii=False))
        return 1


if __name__=="__main__":
    raise SystemExit(main())

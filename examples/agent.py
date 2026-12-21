"""A small JSON-only agent client for an already launched, single-player AoW4 session.

Run without --turns for a read-only decision summary. No retries after uncertain input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ENTRY = Path(__file__).resolve().parents[1] / "python" / "aow4.py"


class CommandFailed(Exception):
    def __init__(self, response):
        super().__init__(response["error"]["message"])
        self.response = response


def command(*tokens: str, state=None):
    """Run without a shell. State preconditions protect against another agent's intervening input."""
    args = [sys.executable, "-X", "utf8", str(ENTRY), *tokens]
    if state:
        args.extend(["--guard", state["guard"], "--if-screen", state["screen"]])
        if state.get("turn") is not None:
            args.extend(["--if-turn", str(state["turn"])])
    proc = subprocess.run(args, capture_output=True, encoding="utf-8")
    try:
        obj = json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("Missing CLI JSON. Inspect the Python installation before retrying.") from exc
    if obj.get("protocol") != "aow4/1":
        raise RuntimeError("Unexpected AoW4 protocol")
    if proc.returncode or not obj["ok"]:
        raise CommandFailed(obj)
    return obj


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def play(args):
    obj = command("observe")
    state = obj["state"]
    emit({"observed": state})
    if not args.turns:
        return 0
    for step in range(args.turns):
        # This example delegates optional exploration/production and major decisions to a human
        # or planning agent. It intentionally does not create, load, close or overwrite games.
        argv = ["advance", "--turns", "1"]
        if args.research_first:
            argv.append("--research-first")
        if args.ack:
            argv.append("--ack")
        if args.greet:
            argv.append("--greet")
        obj = command(*argv, state=state)
        state = obj["state"]
        emit({"step": step+1, "reason": obj["reason"], "advanced": obj["advanced"],
              "trace": obj["trace"], "receipts": obj.get("receipts", []), "state": state})
        if obj["advanced"] != 1 or obj["reason"] != "target":
            break
    return 0


def main():
    p = argparse.ArgumentParser(description="观察已启动的后台单人战局，按需逐回合推进。")
    p.add_argument("--turns", type=int, default=0, choices=range(0, 101), metavar="0..100",
                   help="默认只读。指定回合数将提交回合，可能放弃待办。")
    p.add_argument("--research-first", action="store_true", help="空闲时可选第一个研究")
    p.add_argument("--ack", action="store_true", help="可关闭已识别的信息通知")
    p.add_argument("--greet", action="store_true", help="可在初见其他领袖时说再见")
    try:
        return play(p.parse_args())
    except CommandFailed as exc:
        emit(exc.response)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())

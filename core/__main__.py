"""Command-line entrypoint. Use --help for panel, diagnostic and compatibility commands."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from .base import Problem, SIDES, dumps, get, need, one
from .store import Library


def legacy_cli(lib,cmd,argv):
    from .legacy import call
    p=argparse.ArgumentParser(prog="codex_bridge.py " + cmd)
    if cmd in ("session","guard"):
        p.add_argument("action")
    for flag,key in (("thread","threadId"),("primary","primaryDir"),("mirror","mirrorDir"),("wait","waitSeconds"),
                     ("idle-timeout","idleTimeoutSeconds"),("task-id","taskId"),("prompt-file","promptFile"),
                     ("conversation-id","conversationId"),("state-dir","stateDir"),("poll-interval","pollInterval")):
        p.add_argument("--"+flag,dest=key)
    for k in ("manifest","direction","allowlist","room","paths","files","lines","codex-bin","codex-home",
              "role-mode","readonly-zones","data-dir","sessions-dir","antigravity-skills-dir","plugin-root",
              "handoff-dir","max-inline-chars","queue-timeout","start-line","backup-dir-name"):
        p.add_argument("--"+k)
    p.add_argument("--side",choices=SIDES,default="agy")
    for k in ("json","apply","check-only","no-wait","force","include-locks","no-backup","any-turn","allow-missing-task-id"):
        p.add_argument("--"+k,action="store_true")
    p.add_argument("--file",action="append")
    p.add_argument("--path",action="append")
    a={k:v for k,v in vars(p.parse_args(argv)).items() if v is not None}
    side=a["side"]
    a["noWait"]=a["no_wait"]
    for k in ("file","path"):
        a[k+"s"]=(a.get(k,[])+[x for x in re.split(r"[,;]",a.get(k+"s","")) if x])
    rid=a.get("room") or (lib.find("codex",a["threadId"]) if a.get("threadId") else None) or (
        lib.find("agy",a["conversationId"]) if a.get("conversationId") else None)
    if rid:
        with lib.connect(rid,False) as db:
            a.update(room=rid,epoch=get(db,"room")["epoch"],ref=one(db,"SELECT ref FROM peers WHERE side=?",side)["ref"])
    if cmd=="session" and a["action"]=="unbind" and rid:
        from .service import panel
        return panel(lib,"room_control",{"action":"unbind","room":rid,"epoch":a["epoch"]})
    return call(lib,side,"codex_"+cmd,a)


def main(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("probe","session","guard","sync","dispatch","watch","peek","doctor"):
        return legacy_cli(Library(),argv[0],argv[1:])
    p=argparse.ArgumentParser(description="Codex × Antigravity v4 · 本地双向协作")
    sub=p.add_subparsers(dest="cmd",required=True)
    for n in ("host","sidecar","panel","list","doctor","stop-host"):
        sub.add_parser(n)
    for n in ("mcp","hook"):
        parser=sub.add_parser(n)
        parser.add_argument("side",choices=SIDES)
        if n=="hook":
            parser.add_argument("event")
    for n in ("refresh","snapshot","export","unbind"):
        sub.add_parser(n).add_argument("room")
    pair=sub.add_parser("pair")
    for n in SIDES:
        pair.add_argument("--"+n,required=True)
        pair.add_argument("--"+n+"-root",dest=n+"Root")
    pair.add_argument("--name")
    pair.add_argument("--confirm",action="store_true")
    args=p.parse_args(argv)
    if args.cmd=="hook":
        from .hooks import run
        return run(args.side,args.event)
    lib=Library()
    if args.cmd=="mcp":
        from .mcp import serve
        return serve(lib,args.side)
    if args.cmd in ("host","sidecar","panel","stop-host"):
        from .host import serve,open_panel,running,runtime_call
        if args.cmd=="panel":
            return open_panel(lib)
        if args.cmd=="stop-host":
            info=running(lib)
            return runtime_call(info,"/runtime/shutdown") if info else {"running":False}
        return serve(lib,args.cmd=="sidecar")
    from .service import panel
    if args.cmd=="unbind":
        with lib.connect(args.room,False) as db:
            epoch=get(db,"room")["epoch"]
        return panel(lib,"room_control",{"action":"unbind","room":args.room,"epoch":epoch})
    return panel(lib,{"refresh":"sync"}.get(args.cmd,args.cmd),vars(args))


def run():
    for stream in (sys.stdin,sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="replace")
    try:
        value=main()
        if value is not None:
            print(dumps(value))
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(str(error) if isinstance(error,Problem) else "Dual Agent: "+type(error).__name__,file=sys.stderr)
        raise SystemExit(2)


if __name__=="__main__":
    run()

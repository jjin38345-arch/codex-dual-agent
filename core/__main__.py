"""Command-line entrypoint for the current Dual Agent plugin."""
import argparse
import sys

from .base import Problem, SIDES, dumps, get
from .store import Library


def main(argv=None):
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

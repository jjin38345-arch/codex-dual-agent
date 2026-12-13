"""Bounded opt-in smoke test. Only on a user-selected test pair. No project writes."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.base import (SIDES, Problem, dumps, get, identity, need, now, one, put, rows, scalar)
from core.host import ensure_host, pulse
from core.store import Library,emit
from core.adapters import history_paths,send_native
from core.history import sync
from core.delivery import enqueue
from core.context import checkpoint


def prepare(lib,args):
    ids={s:identity(getattr(args,s),s) for s in SIDES}
    need(args.confirm, "必须由用户选择具体测试会话并确认")
    for side in SIDES:
        need(history_paths(side,ids[side]),"未找到指定聊天的本地记录，未派单")
    matches=[lib.find(s,ids[s]) for s in SIDES]
    if any(matches):
        need(matches[0]==matches[1],"该测试聊天已绑定其他房间")
        rid=matches[0]
        with lib.connect(rid,False) as db:
            need(get(db,"test_pair"),"请选用独立测试配对，不能在日常协作空间派发测试")
    else:
        rid=lib.pair(dict(ids,name="双向连接验证",confirm=True))["id"]
        with lib.connect(rid) as db:
            put(db,"test_pair",True)
    return rid


def launch(lib,rid,targets):
    with lib.connect(rid) as db:
        need(get(db,"test_pair") and get(db,"room")["state"]=="active","测试配对未激活")
        need(not scalar(db,"SELECT count(*) FROM tasks"),"该空间已开始日常任务，取消测试")
        for side in targets:
            if scalar(db,"SELECT count(*) FROM outbox WHERE reason='smoke' AND target=?",side):
                continue
            if side=="agy" and not pulse(lib).get("agentapi"):
                print("Antigravity 消息通道未就绪，暂不派单。",flush=True)
                continue
            peer="agy" if side=="codex" else "codex"
            seq=emit(db,"panel","test","限定连通性验证 · "+peer+" → "+side+" · 仅请求一次短回执")
            enqueue(db,side,seq,"smoke",parent="short-test")


def collect(lib,rid):
    with lib.connect(rid) as db:
        result=[]
        for r in rows(db,"SELECT * FROM outbox WHERE reason='smoke' ORDER BY created"):
            expected="CDA4-ACK-"+(r["id"][:6] if r["parent"]=="short-test" else r["id"])
            hit=one(db,"SELECT seq FROM events WHERE source=? AND kind='assistant' AND trim(text)=? "
                    "AND current=1 AND seq>? LIMIT 1",r["target"],expected,r["seq"])
            if not hit and r["state"] in ("received","queued"):
                short=one(db,"SELECT text FROM events WHERE source=? AND kind='assistant' AND seq>? "
                          "AND current=1 AND text LIKE 'CDA4-ACK-%' ORDER BY seq LIMIT 1",r["target"],r["seq"])
                if short and len(short["text"])>=20 and expected.startswith(short["text"]):
                    db.execute("UPDATE outbox SET state='format_error',detail='已回复，但未完整复制测试编号' WHERE id=?",(r["id"],))
                    r["state"]="format_error"
                    r["detail"]="已回复，但未完整复制测试编号"
            if hit and r["state"]!="verified":
                db.execute("UPDATE outbox SET state='verified',detail='已匹配原生回复',updated=? WHERE id=?",
                           (now(),r["id"]))
                emit(db,"bridge","receipt",r["target"]+" 的测试回执已匹配",origin="test/"+r["id"])
            result.append({"target":r["target"],"state":"verified" if hit else r["state"],
                           "tries":r["tries"],"ack":bool(hit),"detail":"已匹配原生回复" if hit else r["detail"]})
        return result


def new_short_check(lib,rid):
    # Explicit, independent second challenge only after a known malformed test reply.
    with lib.connect(rid) as db:
        need(get(db,"test_pair") and get(db,"room")["state"]=="active","必须是当前启用的测试配对")
        need(not scalar(db,"SELECT count(*) FROM tasks"),"已有日常任务")
        need(scalar(db,"SELECT count(*) FROM outbox WHERE target='codex' AND reason='smoke'")==1
             and scalar(db,"SELECT count(*) FROM outbox WHERE target='codex' AND state='format_error'")==1,
             "仅对已确认回执格式错误的测试提供一次短码核验")
        session=scalar(db,"SELECT session FROM peers WHERE side='codex'")
        seq=emit(db,"panel","test","Codex 独立短码核验 · 仅回复一次")
        oid=enqueue(db,"codex",seq,"smoke",parent="short-test")
        db.execute("UPDATE outbox SET state='sending',tries=1,updated=? WHERE id=?",(now(),oid))
    notice=f"[CDA4:{oid}] Short reply test. No tools or files. Answer with only this exact text: CDA4-ACK-{oid[:6]}"
    state,text=send_native("codex",session,notice)
    with lib.connect(rid) as db:
        db.execute("UPDATE outbox SET state=?,detail=?,updated=? WHERE id=? AND state='sending'",
                   (state,text,now(),oid))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--codex",required=True)
    p.add_argument("--agy",required=True)
    p.add_argument("--confirm",action="store_true")
    p.add_argument("--send",choices=("both",*SIDES))
    p.add_argument("--short-codex",action="store_true")
    p.add_argument("--wait",default=50,type=int)
    args=p.parse_args()
    lib=Library()
    rid=prepare(lib,args)
    ensure_host(lib)
    stats={s:sync(lib,rid,s,force=True) for s in SIDES}
    print(dumps({"room":rid,"history":stats,"relay":bool(pulse(lib).get("agentapi"))}),flush=True)
    if args.send:
        launch(lib,rid,SIDES if args.send=="both" else (args.send,))
    if args.short_codex:
        collect(lib,rid)
        new_short_check(lib,rid)
    start=time.monotonic()
    last=None
    while True:
        for s in SIDES:
            sync(lib,rid,s,native=False)
        data=collect(lib,rid)
        if data!=last:
            print(dumps(data),flush=True)
            last=data
        if (not data or all(r["ack"] or r["state"]=="format_error" for r in data) or time.monotonic()-start>=min(args.wait,180)):
            break
        time.sleep(1.5)
    checkpoint(lib,rid)


if __name__=="__main__":
    try:
        main()
    except Problem as e:
        print(e,file=sys.stderr)
        sys.exit(2)

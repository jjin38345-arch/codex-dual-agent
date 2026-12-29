"""Local, offline comparison fixture. --source points to the core tree to measure.
All data, environment and CLI directories are private to a temporary test directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
import uuid
from unittest.mock import patch


def dataset(lib,root):
    from core.base import now, dumps, scalar
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    stamp=now()-100
    for i in range(5):
        rid=lib.pair(dict(codex=str(uuid.uuid4()),agy=str(uuid.uuid4()),name=f"联合项目 {i+1}",
            confirm=True,codexRoot=str(root),agyRoot=str(root)))["id"]
    with lib.connect(rid) as db:
        # Only the oldest root needs a decision. Long completed task bodies should stay lazy.
        for n in range(156):
            state="approval" if n==0 else "running" if n==155 else "accepted"
            text="第 "+str(n+1)+" 份独立校对清单"
            db.execute("INSERT INTO tasks(id,text,lead,owner,stage,rev,parent,created,updated,proposal,result,spec) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                ("A-"+str(n),text,"agy","codex",state,2,"",stamp-156+n,stamp-156+n,
                 "按授权清单逐项核对交付物，标出问题和对应依据。"*7,
                 ("逐项查验，通过。档案内的备注和交付清单可以单独复查。"*28 if state=="accepted" else ""),
                 dumps({"auto":True,"kind":"team","constraints":"仅供校对","verification":"逐项核对"})))
        vs=[]
        files=[]
        messages=[]
        for n in range(18000):
            k=n*5700//18000
            path=f"交付/分组{k//100:02}/文件{k:04}.txt"
            if files and k==len(files)-1:
                files.pop()
            sha=hashlib.sha256(str(n).encode()).hexdigest()
            when=stamp-3600+n/6
            vs.append((path,"A-155","codex",sha,when,"提交生成物"))
            files.append((path,"A-155","codex",1,2,sha,"-",0,n+1,"committed",sha,when))
            messages.append((when,"codex","file","A-155",path+" · 已提交 · "+sha))
        db.executemany("INSERT INTO versions(path,task,owner,hash,at,note) VALUES(?,?,?,?,?,?)",vs)
        db.executemany("INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",files)
        db.executemany("INSERT INTO events(at,source,kind,task,text,detail) VALUES(?,?,?,?,?,'{}')",messages)
        from core.store import emit
        for i in range(100):
            emit(db,"agy","assistant","逐个核对版本记录，保留现有内容并标出差异。"*16,at=stamp-150+i)
        emit(db,"codex","user","请核对最后一组交付物。",at=stamp)
        assert scalar(db,"SELECT count(*) FROM files")==5700
    return rid


def measures(lib,rid,modern,times):
    from core.service import panel
    from core.base import dumps
    def size(result):
        return len(dumps(result).encode())
    project={"room":rid,"epoch":1}
    work="workbench" if modern else "list"
    def project_view(view):
        return panel(lib,"roomView",{**project,"view":view}) if modern else panel(lib,"snapshot",project)
    def home():
        rooms=panel(lib,work,{})
        return [rooms] if modern else [rooms,project_view("tasks")]
    results={}
    def timeit(key,fn):
        samples=[]
        for n in range(times+1):
            begin=time.perf_counter_ns()
            response=fn()
            by=sum(map(size,response))
            elapsed=(time.perf_counter_ns()-begin)/1e6
            if n==0:
                cold=round(elapsed,2)
            else:
                samples.append(elapsed)
        results[key]=dict(requests=len(response),bytes=by,first_ms=cold,median_ms=round(statistics.median(samples),2))
        return response
    board=timeit("home",home)[0]
    timeit("unchanged",lambda:[panel(lib,work,{"ifMatch":board.get("signature","")})])
    selected=timeit("tasks",lambda:[project_view("tasks")])[0]
    timeit("chat",lambda:[project_view("chat")])
    if modern:
        info=next(r for r in board["rooms"] if r["id"]==rid)
        assert any(item["task"]=="A-0" for item in info["issues"])
        assert project_view("tasks")["total"]==156
        assert panel(lib,"roomView",{**project,"task":"A-0"})["current"]=="A-0"
        oldest=panel(lib,"libraryPage",{**project,"section":"files","offset":5680})
        assert oldest["total"]==5700 and any("文件0000" in f["path"] for f in oldest["items"])
        versions=panel(lib,"libraryPage",{**project,"section":"versions","offset":17960})
        assert versions["total"]==18000 and any(v["id"]==1 for v in versions["items"])
        assert panel(lib,"libraryPage",{**project,"query":"文件0000"})["total"]==1
        results["coverage"]=[selected["total"],oldest["total"],versions["total"]]
    else:
        results["snapshot_rows"]=[len(selected["tasks"]),len(selected["files"]),len(selected["versions"])]
    return results


def handoff(lib,root,modern,count):
    from core.service import dispatch
    from core.base import now,scalar,dumps
    from core.files import digest,LEASE
    root.mkdir(parents=True)
    rid=lib.pair(dict(codex=str(uuid.uuid4()),agy=str(uuid.uuid4()),name="长任务生成物",confirm=True,
                       codexRoot=str(root),agyRoot=str(root)))["id"]
    with lib.connect(rid,False) as db:
        ref=scalar(db,"SELECT ref FROM peers WHERE side='codex'")
    a={"room":rid,"epoch":1,"ref":ref}
    task=dispatch(lib,"codex","room_task",dict(a,text="汇总核验记录",owner="codex"))
    t=dispatch(lib,"codex","room_task",dict(a,action="start",task=task["id"],rev=task["rev"]))
    a.update(task=t["id"],rev=t["rev"])
    calls=traffic=expired=0
    def call(**kwargs):
        nonlocal calls,traffic
        calls+=1
        response=dispatch(lib,"codex","room_claim",dict(a,**kwargs))
        traffic+=len(dumps(dict(a,**kwargs)).encode())+len(dumps(response).encode())
        return response
    begin=time.perf_counter()
    for start in range(0,count,100):
        group=[{"path":f"out/{i:05}.txt","category":"generated"} for i in range(start,min(count,start+100))]
        info=call(action="stage",items=group) if modern else call(action="batch",operation="claim",items=group)
        assert not info["failed"]
        manifest=[]
        for entry in group:
            target=(Path(info["folder"]) if modern else root)/entry["path"]
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_bytes(entry["path"].encode())
            manifest.append({"path":entry["path"],"hash":digest(target)})
        with lib.connect(rid) as db:
            db.execute("UPDATE files SET expires=? WHERE state='claimed'",(now()-LEASE,))
        if modern:
            m=Path(info["manifest"])
            m.write_text(dumps(manifest),encoding="utf8")
            result=call(action="publish",bundle=info["bundle"],hash=digest(m))
            assert result["succeeded"]==len(group) and result["revalidated"]==len(group)
        else:
            failed=call(action="batch",operation="commit",items=[dict(i,base="-",category="generated") for i in manifest])
            expired+=failed["failed"]
            assert failed["failed"]==len(group)
            # Simulate explicit inspection of the exact file bytes after an expired lease.
            renewed=call(action="batch",operation="claim",items=[dict(path=i["path"],base=i["hash"]) for i in manifest])
            assert not renewed["failed"]
            assert not call(action="batch",operation="commit",items=[dict(i,base=i["hash"]) for i in manifest])["failed"]
    with lib.connect(rid,False) as db:
        assert scalar(db,"SELECT count(*) FROM files WHERE state='committed'")==count
        for path,sha in db.execute("SELECT path,hash FROM files"):
            assert digest(root/path)==sha==hashlib.sha256(path.encode()).hexdigest()
        versions=scalar(db,"SELECT count(*) FROM versions")
    return dict(count=count,calls=calls,traffic=traffic,expired=expired,versions=versions,seconds=round(time.perf_counter()-begin,2))


def idle(lib,seconds):
    """Single controller loop, no network, no agents, no active browser."""
    import sqlite3
    import threading
    from types import SimpleNamespace
    from core import host
    from core.history import sync
    from core.base import now
    assert host.OFFLINE
    for room in lib.list():
        for side in ("codex","agy"):
            sync(lib,room["id"],side,native=False)
    server=SimpleNamespace(lib=lib,sidecar=False,done=threading.Event(),seen=now(),issues={})
    connections=0
    connect=sqlite3.connect
    def count(*args,**kwargs):
        nonlocal connections
        connections+=1
        return connect(*args,**kwargs)
    timer=threading.Timer(seconds,server.done.set)
    start=time.perf_counter()
    cpu=time.process_time()
    timer.start()
    try:
        with patch.object(sqlite3,"connect",count):
            host.pump(server)
    finally:
        timer.cancel()
    elapsed=time.perf_counter()-start
    assert not any(server.issues.values()),server.issues
    return dict(seconds=round(elapsed,2),sqlite_opens=connections,
                cpu_ms=round(1000*(time.process_time()-cpu),2))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--repeats",type=int,default=7)
    parser.add_argument("--files",type=int,default=100)
    parser.add_argument("--idle",type=int,default=0)
    args=parser.parse_args()
    if not 1<=args.repeats<=100 or not 0<=args.files<=10000 or not 0<=args.idle<=300:
        parser.error("repeats 1..100; files 0..10000")
    sys.path.insert(0,str(args.source.resolve()))
    with tempfile.TemporaryDirectory(prefix="dual-bench-") as folder:
        base=Path(folder).resolve()
        with patch.dict(os.environ,dict(CDA_OFFLINE="1",CDA_DATA=str(base/"data"),CDA_HOME=str(base/"app"),
                CODEX_HOME=str(base/"codex"),ANTIGRAVITY_APP_DATA_DIR=str(base/"agy"),
                CODEX_THREAD_ID="",ANTIGRAVITY_CONVERSATION_ID="")):
            from core.store import Library
            from core import __version__
            modern=(args.source/"core"/"workbench.py").is_file()
            lib=Library()
            assert lib.root==base/"data"
            rid=dataset(lib,base/"project")
            result=measures(lib,rid,modern,args.repeats)
            if args.idle:
                result["idle"]=idle(lib,args.idle)
            if args.files:
                result["handoff"]=handoff(lib,base/"outputs",modern,args.files)
            print(json.dumps(dict(version=__version__,**result),ensure_ascii=False))


if __name__=="__main__":
    main()

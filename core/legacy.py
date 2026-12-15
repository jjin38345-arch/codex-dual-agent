"""v3 operation names mapped to v4 storage. Never imports or runs a v3 script."""
from __future__ import annotations

import json
from pathlib import Path
import time

from .base import (PANEL, SIDES, Problem, atomic, body, dumps, fingerprint, get, identity, need, now, one,
                   read_json, rows, scalar)
from .files import artifacts, checked, digest, locks, publish, relative, roots, version
from .store import emit, search
from .service import operate


def relative_to(p,root):
    p = Path(p)
    if p.is_absolute():
        need(p.is_relative_to(root), "路径必须在已配对工作区内")
        p = p.relative_to(root)
    return relative(str(p))


def expand(root, values):
    need(isinstance(values,list) and values, "需要指定文件")
    result=set()
    for value in values:
        rel=relative_to(value,root)
        p=checked(root,rel)
        if not p.is_dir():
            result.add(rel)
            continue
        for sub in p.rglob("*"):
            if not sub.is_file():
                continue
            if sub.name.startswith(("~$",".~lock.")):
                continue
            candidate=sub.relative_to(root).as_posix()
            checked(root,candidate)
            result.add(candidate)
    return sorted(result)


def guard(db, folder, actor, a):
    from .access import allow
    allow(db,actor)
    root = roots(db)[actor]
    need(root,"缺少已授权项目目录")
    name = relative_to(a["manifest"],root)
    # Keep guard state in private storage so no personal paths are included in the project.
    manifest = folder/"artifacts"/"guards"/(fingerprint(actor + "/" + name)+".json")
    if a.get("action")=="snapshot":
        saved = {k:digest(checked(root,k)) for k in expand(root,a.get("paths"))}
        atomic(manifest,dumps({"paths":a["paths"],"entries":saved}))
        return {"manifest":name,"file_count":len(saved),"private":True}
    need(a.get("action")=="verify","请选择 snapshot 或 verify")
    record = read_json(manifest)
    need(record,"没有对应快照")
    updated = {k:digest(checked(root,k)) for k in expand(root,record["paths"])}
    changed = sorted(k for k in set(updated)|set(record["entries"]) if updated.get(k)!=record["entries"].get(k))
    return {"manifest":name,"ok":not changed,"changed":changed,"file_count":len(updated)}


def mirror(db, folder, actor, a):
    dirs=roots(db)
    for key,side in (("primaryDir","agy"),("mirrorDir","codex")):
        need(dirs[side], "需绑定两个工作目录")
        if a.get(key):
            need(Path(a[key]).resolve()==Path(dirs[side]), "不能切换到未配对的工作区")
    direction=a.get("direction","primary-to-mirror")
    need(direction in ("primary-to-mirror","mirror-to-primary"),"同步方向无效")
    left,right=(("agy","codex") if direction=="primary-to-mirror" else ("codex","agy"))
    from .access import allow
    allow(db,left)
    allow(db,right,write=a.get("apply") is True)
    allow(db,actor,write=a.get("apply") is True)
    src,dst=dirs[left],dirs[right]
    apply = a.get("apply") is True
    result=[]
    backups=0
    changes=[]
    if apply:
        need(isinstance(a.get("files"),list) and all(not checked(src,relative_to(v,src)).is_dir()
             for v in a["files"]),"请逐个指定交接文件，不能同步整个目录。")
    for rel in expand(src,a.get("files")):
        if apply:
            from .files import check_handoff
            check_handoff(get(db,"room"),rel)
        p=checked(src,rel)
        q=checked(dst,rel,get(db,"room")["readonly"] if apply else [])
        locks(p)
        locks(q)
        h,b=digest(p),digest(q)
        need(h!="-","找不到来源文件")
        if h!=b and apply:
            entry=one(db,"SELECT * FROM files WHERE path=?",rel)
            need(entry and entry["state"]=="committed" and entry["owner"]==left and entry["hash"]==h and entry["epoch"]==get(db,"room")["epoch"],
                 "请先由来源端用 room_claim 登记该文件的提交版本")
            need(entry["mirror"]==b and b in ("-",entry["base"]), "目标已变更或原始版本不同，请先合并")
            artifacts(folder,q,b)
            changes.append((p,q,b,h,entry["task"],rel))
            backups+=int(b!="-")
        result.append({"path":rel,"source":h,"target":b,"match":h==b,
                       "newer_side":("source" if not q.exists() or p.stat().st_mtime_ns>q.stat().st_mtime_ns else "target")})
    for p,q,b,h,tid,rel in changes:
        publish(p,q,b,h)
        version(db,rel,tid,actor,h,"已同步到对端")
        emit(db,actor,"sync",rel+" 已同步",task=tid)
    return {"files":result,"backups_created":backups,"applied":len(changes),
            "all_matched":apply or all(r["match"] for r in result)}


def call(lib,side,name,a,host_session=None):
    from .doctor import doctor
    if name=="codex_doctor":
        return doctor(lib)
    tid=a.get("threadId")
    cid=a.get("conversationId")
    if tid:
        tid=identity(tid,"codex")
        allowed=[x.strip() for x in str(a.get("allowlist") or "").split(",")]
        need(tid in allowed,"线程未在本次 allowlist 中")
    if cid:
        cid=identity(cid,"agy")
    if name=="codex_session" and a.get("action")=="bind":
        need(tid and cid,"请选择两个已有聊天")
        return {"bound":False,"pending_confirmation":True,"hint":"请从共享面板核对链接、目录与历史范围后确认。",
                "codex":tid,"agy":cid}
    rid=a.get("room") or (lib.find(side,host_session) if host_session else None)
    if not rid and name=="codex_session" and a.get("action")=="status":
        return {"bound":False,"hint":"请在已配对聊天调用，或从本机面板查看。"}
    need(rid,"旧工具在 v4 需要传入当前聊天的 room、ref、epoch")
    if host_session:
        need(lib.find(side,host_session)==rid,"绑定与当前会话不符")
    with lib.connect(rid,False) as db:
        peers={p["side"]:p for p in rows(db,"SELECT * FROM peers")}
        meta=get(db,"room")
        need(a.get("ref") == peers[side]["ref"] and meta["state"]=="active","缺少有效配对上下文")
        need(not tid or peers["codex"]["session"]==tid,"线程与房间不符")
        need(not cid or peers["agy"]["session"]==cid,"会话与房间不符")
        if name=="codex_session":
            if a.get("action")=="unbind":
                return {"pending_confirmation":True,"hint":"请在面板中解除配对，或调用 room_control pause 暂停。"}
            return {"bound":True,"room":rid,"session":{"thread_id":peers["codex"]["session"],
                    "conversation_id":peers["agy"]["session"],"role_mode":"dynamic"}}
        if name=="codex_probe":
            return {"thread_id":peers["codex"]["session"],"model":peers["codex"]["model"],
                    "profile":json.loads(peers["codex"]["profile"]),"hook_seen":peers["codex"]["hook_seen"]}
        if name=="codex_peek":
            return {"events":search(db,{"source":"codex","limit":a.get("lines",15)})}
    if name in ("codex_guard","codex_sync"):
        with lib.connect(rid) as db:
            meta=get(db,"room")
            need(meta["epoch"]==a.get("epoch") and meta["state"]=="active","绑定版本已变化")
            return (guard if name=="codex_guard" else mirror)(db,lib.path(rid),side,a)
    need(tid and a.get("taskId"),"需要 threadId 与 taskId")
    if name=="codex_dispatch":
        need(side=="agy","旧派单入口仅接受来自已配对 Antigravity 的请求，反向请用 room_task")
        text=a.get("promptText")
        if not text and a.get("promptFile"):
            # The compatibility switch must not grant new project file access.
            from .access import allow
            with lib.connect(rid,False) as db:
                allow(db,side)
                need(get(db,"room")["epoch"]==a.get("epoch"),"绑定版本已变化")
            root=peers[side]["root"]
            p=checked(root,relative_to(a["promptFile"],root))
            need(p.is_file() and p.stat().st_size<450000 and p.suffix.lower() in (".txt",".md"),
                 "请在工作区使用简短 Markdown 或文本任务单")
            text=p.read_text("utf-8-sig")
        operate(lib,rid,side,"room_task",{"ref":a["ref"],"epoch":a.get("epoch"),
                "task":a["taskId"],"owner":"codex","text":text,"requestId":"v3-"+a["taskId"]})
    need(name in ("codex_dispatch","codex_watch"),"工具不存在")
    end=now()+min(120,max(0,float(a.get("waitSeconds",0)) if not a.get("noWait") else 0))
    while True:
        with lib.connect(rid,False) as db:
            t=one(db,"SELECT * FROM tasks WHERE id=?",a["taskId"])
            need(t,"该任务不在当前 v4 会话，请查看保留的 v3 回执")
            need(get(db,"room")["state"]=="active","房间已停用")
        status={"review":"completed","accepted":"completed","cancelled":"aborted","blocked":"stalled",
                "decision":"stalled"}.get(t["stage"],"running")
        if now()>=end or status!="running" or t["stage"] in ("consult","compose","approval"):
            return {"task_id":t["id"],"stage":t["stage"],"status":status,"reply":t["result"],"rev":t["rev"]}
        time.sleep(.6)

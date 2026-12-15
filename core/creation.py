"""Durable, human-confirmed pairing jobs, shared by the local host and the Sidecar."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from . import native, __version__
from .base import (MODES, SIDES, Problem, agy_home, body, codex_home, database, dumps,
                   fingerprint, get, home, identity, need, now, one, rows, scalar, token)
from .files import PROTECTED, relative
from .spaces import title

DDL = """CREATE TABLE IF NOT EXISTS pair_jobs(
 id TEXT PRIMARY KEY, digest TEXT, state TEXT, job TEXT, updated REAL)"""
FINAL = ("complete","dismissed")
ACTIONS = ("creationOptions","creationStart","creationStatus","creationContinue","creationDismiss","openCodexWorkspace","codexProjects","openCodexChat","desktopConfirmed","desktopStatus","desktopLink")
NAMES = {"codex":"Codex","agy":"Antigravity"}


def available(lib):
    from .host import pulse
    health = pulse(lib)
    return {"codex":bool(native.codex_exe()),"agy":bool(health.get("agentapi") and
            health.get("version") == __version__),"offline":os.getenv("CDA_OFFLINE")=="1"}


def setup(db):
    db.execute(DDL)
    db.execute("CREATE TABLE IF NOT EXISTS recent_dirs(side TEXT PRIMARY KEY,path TEXT)")


def lookup(db, key):
    raw = scalar(db,"SELECT job FROM pair_jobs WHERE id=?",key)
    need(raw, "找不到创建进度，请重新打开协作中心。")
    return json.loads(raw)


def record(db, job):
    db.execute("UPDATE pair_jobs SET state=?,job=?,updated=? WHERE id=?",
               (job["state"],dumps(job),now(),job["key"]))
    return public(job)


def public(job):
    result={k:v for k,v in job.items() if k not in ("lease","expires","first","digest","watchUntil","lastCheck","generation","checkingProject")}
    if job.get("checkingProject") and job["state"]=="working":
        result["state"]="desktopProject"
    return result


def active(db):
    return [json.loads(x[0]) for x in db.execute(
        "SELECT job FROM pair_jobs WHERE state NOT IN ('complete','dismissed') ORDER BY updated")]


def busy(lib):
    with database(lib.index,write=False) as db:
        if scalar(db,"SELECT 1 FROM sqlite_master WHERE type='table' AND name='pair_jobs'"):
            return bool(scalar(db,"SELECT 1 FROM pair_jobs WHERE state='working' LIMIT 1"))
    return False


def options(lib):
    # History and recent_dirs are preferences, never a source of project membership.
    with database(lib.index) as db:
        setup(db)
        saved=dict(db.execute("SELECT side,path FROM recent_dirs"))
        jobs=[public(job) for job in active(db)]
    codex=native.project_catalog()
    catalog={"agy":native.project_dirs(),"codex":codex["projects"] if codex["available"] else []}
    registered={side:{Path(p["path"]) for p in catalog[side]} for side in SIDES}
    active_roots={side:set() for side in SIDES}
    for item in lib.list():
        try:
            with lib.connect(item["id"],False) as db:
                for side,path in db.execute("SELECT side,root FROM peers WHERE root!=''"):
                    root=Path(path)
                    if root in registered.get(side,()):
                        active_roots[side].add(root)
        except (Problem,OSError,sqlite3.Error):
            continue
    recent={s:v for s,v in saved.items() if s in SIDES and isinstance(v,str)
            and Path(v) in active_roots[s] and native.live_directory(v)}
    roots=set().union(*active_roots.values())
    return {"recent":recent,"pending":jobs,"hosts":available(lib),"projects":catalog["agy"],
            "codexProjects":catalog["codex"],"supportsProjects":codex["available"],
            "paths":sorted(str(p) for p in roots if native.live_directory(p)),"models":native.model_choices()}


def directory(lib, value, create=False):
    from .maintenance import folder
    path = folder(value)
    from .backups import separate
    separate(path)
    forbidden = (lib.root,home(),codex_home(),agy_home(),agy_home().parent/"config")
    need(not any(path.is_relative_to(root) or root.is_relative_to(path) for root in forbidden),
         "项目目录须与共享库、插件和原生设置分开。")
    need(not any(part.casefold() in PROTECTED or part.casefold().startswith(".env.") for part in path.parts),
         "请选择独立的项目工作目录。")
    if os.name=="nt":
        for part in path.parts[1:]:
            relative(part)
    if not path.exists():
        need(create,"项目目录尚不存在，请勾选创建文件夹。")
        path.mkdir(parents=True,exist_ok=True)
    need(path.resolve()==path and path.is_dir(),"项目目录已改变，请重新选择。")
    return str(path)


def validate_entry(lib, db, side, raw, replacing=""):
    need(isinstance(raw,dict) and type(raw.get("new")) is bool, "请设置双方的创建方式。")
    result = {"new":raw["new"],"root":str(raw.get("root") or "").strip(),"id":"","verified":False,
              "model":"","title":"","project":""}
    if raw["new"]:
        result["title"] = title(raw.get("title"))
        need(result["root"],"请设置 "+NAMES[side]+" 项目目录。")
        model = str(raw.get("model") or "").strip()
        need(not model or native.MODEL.fullmatch(model), "请使用有效的模型 ID。")
        result["model"] = model
    else:
        uid = lib.resolve(db,side,raw.get("id"))
        need(not scalar(db,f"SELECT 1 FROM rooms WHERE {side}=? AND active=1 AND id<>?",uid,replacing),
             NAMES[side]+" 聊天已配对，请先解绑或选择其他聊天。")
        result["id"] = uid
    if raw.get("project"):
        result["project"] = identity(raw["project"],side)
    if side=="codex" and raw["new"]:
        # Stale panels sometimes sent false after a catalog timeout.
        # Never allow that to turn a project chat into an unassigned thread.
        result["register"]=True
        result["placement"]="desktop"
        result["openChat"]=raw.get("openChat") is True
    return result


def preflight(lib, job):
    for side in SIDES:
        entry = job[side]
        if entry["root"]:
            directory(lib,entry["root"])
        if entry["id"]:
            need(lib.find(side,entry["id"]) in (None,job.get("replace",{}).get("source")),NAMES[side]+" 聊天已在其他共享会话使用。")
    hosts = available(lib)
    for side in SIDES:
        if not hosts[side]:
            return "offline","等待 "+NAMES[side]+" 加载当前版本的插件和创建接口。"
    if (job["codex"]["new"] and not job["codex"].get("projectReady") and not job["codex"]["id"]):
        return "codexProject","准备匹配 Codex 桌面项目。"
    if job["agy"]["root"] and (job["agy"]["new"] or not job.get("replace")):
        entry = job["agy"]
        project = native.project_at(entry["root"],entry["project"])
        if not project:
            if (entry["new"] and not entry["project"] and not entry.get("attempted")
                    and not hosts.get("offline") and job.get("register")):
                return "register","准备在 Antigravity 登记新项目。"
            return "project","请在 Antigravity 新建项目并选择此目录，完成后会自动继续。"
        entry["project"] = project
    return "ready","两端已连接，准备核对聊天。"


def submit(lib, args, *, replacement=None):
    key = args.get("requestId")
    need(isinstance(key,str) and re.fullmatch(r"[\w-]{12,90}",key),"缺少有效的创建请求编号。")
    need(args.get("confirm") is True,"请确认本机归档和双向协作。")
    sig = fingerprint(json.dumps({k:v for k,v in args.items() if k not in ("requestId","room","epoch")},sort_keys=True))
    if replacement:
        sig=fingerprint(sig+dumps(replacement))
    with database(lib.index) as db:
        setup(db)
        old = one(db,"SELECT * FROM pair_jobs WHERE id=?",key)
        if old:
            need(old["digest"]==sig,"请勿使用相同编号提交不同请求。")
            return public(json.loads(old["job"]))
        matching = one(db,"SELECT job FROM pair_jobs WHERE digest=? AND state!='dismissed' "
                       "AND (state!='complete' OR updated>?) ORDER BY updated DESC",sig,now()-60)
        if matching:
            return public(json.loads(matching["job"]))
        job = {"key":key,"name":title(args.get("name")),"mode":args.get("mode","auto"),
               "lead":args.get("lead","codex"),"handoff":args.get("handoff","selected"),
               "register":args.get("register") is True,"state":"waiting","detail":"等待核对项目与连接","side":"","created":now(),
               "first":body(args["first"],20000) if args.get("first") else ""}
        need(job["lead"] in SIDES and job["mode"] in MODES,"牵头方或协商方式无效。")
        need(job["handoff"] in ("selected","local","draft"),"交接方式无效。")
        for name in ("readonly","deliverables"):
            values = args.get(name,[])
            need(isinstance(values,list) and len(values)<=100,"请逐行填写相对路径。")
            job[name] = list(dict.fromkeys(relative(v) for v in values))
        if replacement:
            job["replace"]=replacement
        for side in SIDES:
            job[side]=validate_entry(lib,db,side,args.get(side),(replacement or {}).get("source",""))
        from .access import levels
        job["access"]=levels({s:job[s]["root"] for s in SIDES},args.get("access"))
        # Recheck every previously selected path before creating *either* folder.
        # If the directory vanished while the dialog was open, "mkdir" never restores it.
        for side in SIDES:
            entry=job[side]
            if entry["project"] or args[side].get("suggested") is True:
                need(native.live_directory(entry["root"]),NAMES[side]+" 项目目录已删除或不可用，请刷新项目并重新选择。")
        for side in SIDES:
            entry=job[side]
            if entry["root"]:
                fresh=not entry["project"] and args[side].get("suggested") is not True
                entry["root"] = directory(lib,entry["root"],create=args.get("mkdir") is True and entry["new"] and fresh)
            if not entry["new"]:
                need(not any(j[side].get("id")==entry["id"] for j in active(db)),"此聊天已有创建请求，请继续之前的进度。")
                db.execute("UPDATE offers SET used=1 WHERE side=? AND session=?",(side,entry["id"]))
        db.execute("INSERT INTO pair_jobs VALUES(?,?,?,?,?)",(key,sig,job["state"],dumps(job),now()))
    return public(job)


def manage(lib, name, args):
    if name=="codexProjects":
        return native.project_catalog()
    if name in ("desktopStatus","desktopLink"):
        from .desktop import reconcile
        return reconcile(lib,args,apply=name=="desktopLink")
    if name=="desktopConfirmed":
        rid=args.get("room")
        with lib.connect(rid) as db:
            from .store import emit
            from .base import put
            meta=get(db,"room")
            native_info=meta.get("native",{}).get("codex",{})
            need(meta["state"]=="active" and args.get("epoch")==meta["epoch"] and args.get("confirm") is True
                 and native_info.get("new") and native_info.get("path")==args.get("root")
                 and scalar(db,"SELECT session FROM peers WHERE side='codex'")==args.get("session")
                 and scalar(db,"SELECT root FROM peers WHERE side='codex'")==args.get("root"),
                 "请核对新建的 Codex 会话及工作目录。")
            if not native_info.get("desktopConfirmed"):
                native_info["desktopConfirmed"]=True
                put(db,"room",meta)
                emit(db,"panel","control","已核对 Codex 桌面项目与聊天归属。")
            return {"confirmed":True}
    if name=="openCodexChat":
        with lib.connect(args.get("room"),False) as db:
            meta=get(db,"room")
            need(meta["state"]=="active" and meta["epoch"]==args.get("epoch"),"请刷新当前配对。")
            uid=identity(scalar(db,"SELECT session FROM peers WHERE side='codex'"),"codex")
        need(os.name=="nt" and os.environ.get("CDA_OFFLINE")!="1","请在 Windows 原生客户端打开聊天。")
        try:
            os.startfile("codex://threads/"+uid)
        except OSError:
            raise Problem("请在 Codex 中打开此链接 codex://threads/"+uid) from None
        return {"requested":True}
    if name=="openCodexWorkspace":
        with lib.connect(args.get("room"),False) as db:
            meta=get(db,"room")
            need(meta["state"]=="active" and meta["epoch"]==args.get("epoch"),"请刷新当前配对。")
            root=scalar(db,"SELECT root FROM peers WHERE side='codex'")
        need(root,"此端未设置工作目录。")
        return {"opened":False,"root":directory(lib,root),"hint":"请在 Codex 按 Ctrl+O 添加该目录。"}
    if name=="creationOptions":
        return options(lib)
    if name=="creationStart":
        return submit(lib,args)
    with database(lib.index) as db:
        setup(db)
        job=lookup(db,args.get("key"))
        if name=="creationStatus" or job["state"] in FINAL:
            if job["state"]=="desktopProject":
                job["watchUntil"]=now()+12
                record(db,job)
            return public(job)
        need(job["state"]!="working" or job.get("checkingProject"),"正在等待客户端返回，请稍后核对。")
        if job.get("checkingProject") and job["state"]=="working":
            job.update(state="desktopProject",checkingProject=False)
        if name=="creationDismiss":
            need(args.get("confirm") is True,"请确认停止此创建请求。")
            need(not job.get("replace"),"请回到原共享会话，选择撤回编辑。")
            return record(db,{"key":job["key"],"state":"dismissed","detail":"已停止，原生聊天仍保留。"})
        need(name=="creationContinue" and args.get("confirm") is True,"请确认继续创建。")
        side=args.get("side") or job["side"] or "agy"
        if side not in SIDES:
            side="codex" if side=="codexProject" else "agy"
        need(side in SIDES,"客户端无效。")
        entry=job[side]
        need(not job.get("room"),"共享会话已建立，请在该会话中继续。")
        if args.get("placement") and side=="codex" and job["state"]=="desktopProject":
            need(args["placement"]=="desktop","请先在 Codex 中添加项目，再继续配对。")
            entry["placement"]="desktop"
            entry["register"]=True
        if args.get("recoveredId"):
            need(job.get("uncertain")==side and entry["new"] and not entry["id"],"此端已有明确创建结果。")
            entry["id"]=identity(args.get("recoveredId"),side)
        elif args.get("existing"):
            orig = entry["id"]
            entry = validate_entry(lib,db,side,{"new":False,"id":args["existing"],
                                              "root":args.get("root",entry["root"])},job.get("replace",{}).get("source",""))
            need(not orig or orig==entry["id"] or not job[side]["verified"],"已完成的一端不能替换。")
            db.execute("UPDATE offers SET used=1 WHERE side=? AND session=?",(side,entry["id"]))
            job[side] = entry
        elif "root" in args:
            need(not entry["id"] or not entry["new"],"已创建的聊天不能改到另一个项目。")
            entry["root"] = directory(lib,args["root"],create=args.get("mkdir") is True and entry["new"]
                                          and not args.get("project") and not args.get("suggested"))
            entry["project"] = identity(args["project"],side) if args.get("project") else ""
            entry.pop("projectReady",None)
            if side=="codex" and entry["new"]:
                entry["register"]=True
                entry["placement"]="desktop"
            entry["verified"] = False
            entry.pop("attempted",None)
        if job.get("uncertain"):
            need(job[job["uncertain"]]["id"],"宿主可能已创建，请先填写实际的聊天编号，避免重复创建。")
            job.pop("uncertain")
        job.update(state="waiting",generation=job.get("generation",0)+1,detail="等待复核，已建聊天会保留。")
        return record(db,job)


def claim_step(lib, worker):
    with database(lib.index,write=False) as db:
        if not scalar(db,"SELECT 1 FROM sqlite_master WHERE type='table' AND name='pair_jobs'"):
            return
        candidates = active(db)
    for job in candidates:
        state = job["state"]
        if state=="failed" or (state=="working" and job["expires"]>now()):
            continue
        if job.get("replace") and state!="working":
            link=job["replace"]
            with lib.connect(link["source"],False) as src:
                old=get(src,"room")
                valid=(old["epoch"]==link["epoch"] and old["state"] in ("active","paused")
                       and get(src,"pendingEdit",{}).get("key")==job["key"])
            if not valid:
                with database(lib.index) as db:
                    current=lookup(db,job["key"])
                    if current.get("generation")==job.get("generation") and current["state"]==state:
                        current.update(state="failed",detail="原配对已暂停或授权变更，请重新编辑或撤回。")
                        record(db,current)
                continue
        if state=="ready" and worker=="codex" and (not job["agy"]["verified"] or not job["codex"]["verified"]):
            health=available(lib)
            if not health["agy"] or not health["codex"]:
                with database(lib.index) as db:
                    curr=lookup(db,job["key"])
                    if curr.get("generation")==job.get("generation") and curr["state"]=="ready":
                        curr.update(state="offline",detail="客户端连接中断，进度已保存，加载后自动继续。")
                        record(db,curr)
                continue
        if state=="desktopProject":
            # Re-check using the host API only while the user is following this job.
            if worker!="codex" or job.get("watchUntil",0)<now() or job.get("lastCheck",0)+5>now():
                continue
            job.update(state="working",side="codexProject",checkingProject=True,lease=token(),
                       lastCheck=now(),expires=now()+70)
        elif state=="working":
            side=job["side"]
            if side in SIDES and job[side]["new"] and not job[side]["id"]:
                job["uncertain"]=side
                job.update(state="failed",detail="建连中断，请核对原生聊天并提供已有编号，未重发。")
            else:
                job.update(state="ready" if side=="pair" else "waiting",detail="恢复上次核对位置。")
        elif state in ("waiting","project","offline"):
            if worker!="codex":
                continue
            try:
                job["state"], job["detail"] = preflight(lib,job)
                if job["state"] in ("project","register"):
                    job["side"]="agy"
            except (Problem,OSError) as ex:
                job.update(state="failed",detail=str(ex) if isinstance(ex,Problem) else "请核对项目目录是否可访问。")
            if state==job["state"]:
                continue
        elif state=="codexProject":
            if worker!="codex":
                continue
            job.update(state="working",side="codexProject",lease=token(),expires=now()+70,
                       detail="正在核对 Codex 项目和侧栏归属…")
        elif state=="register":
            if worker!="codex":
                continue
            job["agy"]["attempted"]=True
            job.update(state="working",side="project",lease=token(),expires=now()+35,
                       detail="正在登记 Antigravity 项目…")
        elif state=="ready":
            # A stale build may have queued an ungrouped thread. Check before either side is created.
            if job["codex"]["new"] and not job["codex"]["id"] and not job["codex"].get("projectReady"):
                if worker=="codex":
                    with database(lib.index) as db:
                        current=lookup(db,job["key"])
                        if current["state"]=="ready" and current.get("generation")==job.get("generation"):
                            current.update(state="waiting",detail="升级后重新核对 Codex 项目。")
                            record(db,current)
                continue
            # Verify a supplied existing chat before creating its counterpart.
            order = sorted(("agy","codex"),key=lambda s:job[s]["new"])
            side=next((s for s in order if not job[s]["verified"]),"pair")
            if worker!=("agy" if side=="agy" else "codex"):
                continue
            action = ("验证" if job[side]["id"] else "创建") if side in SIDES else ""
            job.update(state="working",side=side,lease=token(),expires=now()+190,
                       detail="正在"+action+NAMES[side]+" 聊天…" if side in SIDES else "正在建立共享会话…")
        else:
            continue
        with database(lib.index) as db:
            current=lookup(db,job["key"])
            if (current["state"]!=state or current.get("lease")!=job.get("lease") and state=="working"
                    or current.get("generation",0)!=job.get("generation",0)):
                continue
            job["generation"] = job.get("generation",0)+1
            record(db,job)
        if job["state"]=="working":
            return job


def save_progress(lib,job):
    with database(lib.index) as db:
        current=lookup(db,job["key"])
        need(current["state"]=="working" and current["lease"]==job["lease"],"创建记录已更新。")
        return record(db,job)


def finish(lib,job):
    # A persistent creation key closes the crash window between pairing and job completion.
    replacement=job.get("replace")
    existing=lib.find("codex",job["codex"]["id"])
    if replacement and existing==replacement["source"]:
        existing=None
    if existing:
        with lib.connect(existing,False) as db:
            room=get(db,"room")
            need(room.get("creation")==job["key"] and room["state"]=="active","该聊天已被其他请求绑定。")
    else:
        need(not job.get("room"), "上次配对已结束，请重新发起。")
        args={k:job[k] for k in ("name","mode","lead","handoff","readonly","deliverables")}
        for side in SIDES:
            args[side] = job[side]["id"]
            args[side+"Root"] = job[side]["root"]
            need(job[side]["verified"],"请先验证两端聊天。")
            if job[side]["root"]:
                directory(lib,job[side]["root"])
        if job["agy"]["root"] and (job["agy"]["new"] or not replacement):
            need(native.project_at(job["agy"]["root"],job["agy"]["project"]),"项目归属已改变。")
        evidence={side:{"new":job[side]["new"],"requestedTitle":job[side]["title"],
                        "model":job[side].get("model",""),"desktopRequested":job[side].get("openChat",False),
                        **job[side]["evidence"]} for side in SIDES}
        args.update(confirm=True,access=job.get("access"))
        room=lib.pair(args,creation=job["key"],evidence=evidence,prepare=replacement)
        if replacement:
            from .editing import switch
            room=switch(lib,job,room)
            return {"key":job["key"],"room":room["id"],"state":"complete","detail":job["switchDetail"]}
    rid=job["room"]=room["id"]
    save_progress(lib,job)
    detail=job.get("switchDetail","配对完成，等待任务。")
    if (job["codex"]["new"] and job["codex"].get("openChat") and
            not job["codex"].get("opened") and os.getenv("CDA_OFFLINE")!="1"):
        job["codex"]["opened"]=True
        save_progress(lib,job)
        try:
            manage(lib,"openCodexChat",{"room":rid,"epoch":room["epoch"]})
        except (Problem,OSError):
            detail+=" 可从概览打开 Codex 聊天。"
    unverified=job["agy"]["new"] and not job["agy"]["evidence"].get("titleVerified",True)
    if job["first"]:
        from .service import panel
        try:
            from .intent import parse
            solo=parse(job["first"]).get("intent")=="solo"
            result=panel(lib,"room_send" if solo else "room_task",
                         {"room":rid,"epoch":1,"action":"collaborate","text":job["first"],
                          "lead":job["lead"],"to":job["lead"],"requestId":"first-"+job["key"]})
            detail=result.get("detail","配对完成，首个任务已登记。")
        except (Problem,OSError,sqlite3.Error):
            detail="配对成功，首个任务未确认。请核对自主协作视图后再继续。"
    if unverified:
        detail+=" Antigravity 仅返回编号和项目，标题请在原生列表核对。"
    with database(lib.index) as db:
        for side in SIDES:
            if job[side]["root"]:
                db.execute("INSERT OR REPLACE INTO recent_dirs VALUES(?,?)",(side,job[side]["root"]))
        return record(db,{"key":job["key"],"room":rid,"state":"complete","detail":detail})


def step(lib, worker):
    job=claim_step(lib,worker)
    if not job:
        return
    side=job["side"]
    started=False
    try:
        if side=="codexProject":
            entry=job["codex"]
            root=directory(lib,entry["root"])
            entry["project"]=native.register_codex(root,entry["project"],job["key"],register=False)
            job.pop("checkingProject",None)
            if not entry["project"]:
                job.update(state="desktopProject",lastCheck=now(),
                           detail="在 Codex 按 Ctrl+O 选择下方目录。桌面端登记后将自动继续，不需要再新建聊天。")
                return save_progress(lib,job)
            entry["projectReady"]=True
            job.update(state="waiting",detail="已核对 Codex 项目和工作目录。")
            return save_progress(lib,job)
        if side=="project":
            root=directory(lib,job["agy"]["root"])
            try:
                pid=native.register_agy(root)
            except (OSError,subprocess.SubprocessError):
                pid=""
            job["agy"]["project"]=pid
            job.update(state="waiting",detail="重新确认项目归属。")
            return save_progress(lib,job)
        if side=="pair":
            return finish(lib,job)
        entry=job[side]

        def save(uid):
            entry["id"]=identity(uid,side)
            job["detail"]=NAMES[side]+" 已返回编号，正在验证标题和目录。"
            save_progress(lib,job)

        if entry["root"]:
            directory(lib,entry["root"])
        if side=="agy" and entry["root"] and (entry["new"] or not job.get("replace")):
            need(native.project_at(entry["root"],entry["project"]),"项目已变更，请重新选择项目。")
        if side=="codex" and entry.get("new") and entry.get("project") and entry["id"]:
            native.assign_created_thread(entry,job["key"])
        if not entry["id"]:
            need(entry["new"],"请填写已有聊天编号。")
            need(side!="codex" or native.codex_exe(),"请安装可用的 Codex CLI。")
            if side=="codex":
                need(entry.get("projectReady") and entry.get("project"),"请先选择已登记的 Codex 项目。")
            started=True
            create = native.create_agy if side=="agy" else native.create_codex
            entry.update(create(entry,save))
        verify = native.read_agy if side=="agy" else native.read_codex
        # Existing chats keep their original workspace. A separately configured file
        # scope must never reparent them or modify the host's working directory.
        source={**entry,"root":"","project":""} if job.get("replace") and not entry["new"] else entry
        entry["evidence"]=verify(source)
        if side=="codex" and entry["new"]:
            need(entry.get("project") and entry["evidence"].get("project")==entry["project"],
                 "Codex 项目未核实，请不要重新创建聊天。")
        entry["verified"]=True
        job.update(state="ready",detail=NAMES[side]+" 聊天已验证。")
    except Exception as exc:
        if side in SIDES and started and not job[side]["id"]:
            # An unacknowledged creation is never a license to retry.
            job["uncertain"]=side
        message = str(exc) if isinstance(exc,Problem) else "宿主暂未完成核验（"+type(exc).__name__+"）。"
        job.update(state="failed",detail=message)
    return save_progress(lib,job)


def run(server):
    worker="agy" if server.sidecar else "codex"
    while not server.done.wait(1.3):
        try:
            if worker=="codex" or os.getenv("ANTIGRAVITY_LS_ADDRESS"):
                if worker=="codex":
                    from .editing import process
                    process(server.lib)
                step(server.lib,worker)
        except (OSError,sqlite3.Error,ValueError,subprocess.SubprocessError):
            continue

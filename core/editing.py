"""Human-only editing. Prepare a replacement off-index and publish one registry change."""
from pathlib import Path
import json
import re
import sqlite3

from . import creation, spaces
from .access import grants, levels
from .base import (MODES, PANEL, SIDES, Problem, database, dumps, fingerprint, get, home,
                   need, now, one, put, rows, scalar, token)
from .files import relative
from .store import emit


def blocked(db):
    if scalar(db,"SELECT 1 FROM outbox WHERE state='sending'"):
        return "正在投递，等待回执"
    if scalar(db,"SELECT 1 FROM files WHERE state='claimed' LIMIT 1"):
        return "等待当前文件提交、释放或核对移走状态"
    if scalar(db,"SELECT 1 FROM tasks WHERE stage='running' AND "
                 "(parent!='' OR coalesce(json_extract(spec,'$.auto'),0)=0 "
                 "OR json_extract(spec,'$.integrating')=1) LIMIT 1"):
        return "等待当前执行步骤结束"
    if scalar(db,"SELECT 1 FROM tasks WHERE stage IN ('review','compare') LIMIT 1"):
        return "等待本步独立复核完成"
    return ""


def config(db):
    meta=get(db,"room")
    peers=rows(db,"SELECT side,session,root FROM peers")
    options={k:meta.get(k) for k in ("name","lead","mode","readonly","handoff","deliverables")}
    options.update(access=grants(db))
    for p in peers:
        options[p["side"]]={"new":False,"id":p["session"],"root":p["root"]}
    return options


def snapshot(db,idx=None):
    m=get(db,"room")
    need(m["state"] in ("active","paused"),"请先恢复一个有效配对。")
    draft=get(db,"pendingEdit",{})
    base=config(db)
    native=m.get("native",{})
    titles={s:(native.get(s,{}).get("title") or native.get(s,{}).get("requestedTitle") or "") for s in SIDES}
    # Reopening after a partial creation must preserve the host-issued ID. Never
    # issue another create just because the other side failed verification.
    if draft and idx is not None and scalar(idx,"SELECT 1 FROM sqlite_master WHERE name='pair_jobs'"):
        payload=scalar(idx,"SELECT job FROM pair_jobs WHERE id=?",draft["key"])
        if payload:
            progress=json.loads(payload)
            draft["detail"]=progress.get("detail") or draft["detail"]
            draft["uncertain"]=progress.get("uncertain","")
            for s in SIDES:
                entry=progress.get(s) or {}
                if entry.get("id"):
                    draft["config"][s]={"new":False,"id":entry["id"],"root":entry["root"]}
    stamp=fingerprint(dumps([m["id"],m["epoch"],m["state"],base,draft.get("key",""),
                             draft.get("config"),draft.get("uncertain")]))
    return {"stamp":stamp,"epoch":m["epoch"],"room":m["id"],"config":base,"titles":titles,
            "pending":draft or None,"blocked":blocked(db),"state":m["state"]}


def normalized(lib,idx,view,a):
    raw=a.get("config")
    need(isinstance(raw,dict),"请填写共享会话设置")
    result={"name":spaces.title(raw.get("name")),"mode":raw.get("mode"),"lead":raw.get("lead"),
            "handoff":raw.get("handoff"),"register":raw.get("register") is True,
            "mkdir":raw.get("mkdir") is True}
    need(result["lead"] in SIDES and result["mode"] in MODES and result["handoff"] in
         ("local","draft","selected"),"协商、牵头方或交接方式无效。")
    for key in ("readonly","deliverables"):
        values=raw.get(key,[])
        need(isinstance(values,list) and len(values)<=100,"请逐行列出项目相对路径，最多 100 项。")
        result[key]=list(dict.fromkeys(relative(p) for p in values))
    replace=a.get("regenerate") is True
    for side in SIDES:
        entry=creation.validate_entry(lib,idx,side,raw.get(side),view["room"])
        replace |= entry["new"] or entry["id"]!=view["config"][side]["id"]
        if entry["root"]:
            if not (entry["new"] and result["mkdir"] and not Path(entry["root"]).exists()):
                entry["root"]=creation.directory(lib,entry["root"])
        if not entry["new"]:
            entry={k:entry[k] for k in ("new","root","id")}
        else:
            entry["openChat"]=False
            entry["suggested"]=bool(raw[side].get("suggested"))
        result[side]=entry
    result["access"]=levels({s:result[s]["root"] for s in SIDES},raw.get("access",view["config"]["access"]))
    return result,replace


def init(idx):
    idx.execute("CREATE TABLE IF NOT EXISTS edit_log (id TEXT PRIMARY KEY,source TEXT,"
                "digest TEXT,job TEXT,state TEXT,updated REAL)")


def edit(lib,op,a):
    from .host import owner
    rid=a.get("room")
    if op=="editGet":
        with database(lib.index,write=False) as idx,lib.connect(rid,False) as db:
            return snapshot(db,idx)
    key=a.get("requestId","")
    sig=fingerprint(dumps(a))
    with owner(home()/"maintenance.lock"), database(lib.index) as idx:
        init(idx)
        if op=="editSave":
            need(isinstance(key,str) and re.fullmatch(r"[\w-]{12,90}",key),"编辑请求缺少编号")
            existing=one(idx,"SELECT * FROM edit_log WHERE id=?",key)
            if existing:
                need(existing["source"]==rid and existing["digest"]==sig,"请求编号已使用")
                if existing["state"]=="creating":
                    return creation.public(creation.lookup(idx,key))
                return json.loads(existing["job"])
        with lib.connect(rid) as db:
            view=snapshot(db,idx)
            need(view["stamp"]==a.get("stamp") and view["epoch"]==a.get("epoch"),"配置已更新，请重新打开编辑窗口")
            draft=view["pending"]
            if op=="editCancel":
                need(draft and a.get("confirm") is True,"请确认撤回当前编辑。")
                cancel(idx,db,draft)
                resume_steps(db)
                return {"state":"cancelled","room":rid}
            opts,replace=normalized(lib,idx,view,a)
            if draft and draft.get("uncertain") in SIDES:
                need(not opts[draft["uncertain"]]["new"],"此端上次创建结果待核实，请从进度页核对聊天编号或改用已有聊天。")
            changed=any(view["config"][k]!=opts[k] for k in ("access","readonly","deliverables","handoff")) or any(
                opts[s]["root"]!=view["config"][s]["root"] for s in SIDES)
            wait=view["blocked"] if changed or replace else ""
            plan=fingerprint(dumps([view["stamp"],opts,replace]))
            if op=="editPreview":
                return {"replace":replace,"config":opts,"blocked":wait,"plan":plan,
                        "old":spaces.proof(db,get(db,"room"),lib.path(rid)) if replace else None}
            need(op=="editSave" and a.get("confirm") is True and a.get("plan")==plan,"请核对当前变更范围")
            disposition=a.get("disposition")
            if replace:
                need(disposition in ("archive","delete"),"请选择归档或永久删除原共享会话")
                need(disposition!="delete" or a.get("deleteConfirmed") is True,"请确认永久删除原共享记录")
            if draft:
                cancel(idx,db,draft)
            for s in SIDES:
                if not opts[s]["new"] and opts[s]["id"]!=view["config"][s]["id"]:
                    raw=a["config"][s]["id"]
                    if re.fullmatch("[a-fA-F0-9]{10}",str(raw).strip()):
                        idx.execute("UPDATE offers SET used=1 WHERE side=? AND session=?",(s,opts[s]["id"]))
            pending={"key":key,"source":rid,"epoch":view["epoch"],"config":opts,"replace":replace,
                     "rekey":changed,"state":"draft","updated":now(),"detail":wait or "准备应用设置",
                     "dest":token(),"disposition":disposition if replace else None}
            put(db,"pendingEdit",pending)
            result={"state":"draft","detail":pending["detail"],"room":rid,"key":key,"replace":replace}
            idx.execute("INSERT INTO edit_log VALUES(?,?,?,?,?,?)",(key,rid,sig,dumps(result),"draft",now()))
            if not wait and not replace:
                return apply_config(lib,idx,db,pending)
    if not wait:
        return advance(lib,rid) or result
    return result


def cancel(idx,db,draft):
    creation.setup(idx)
    current=one(idx,"SELECT state FROM pair_jobs WHERE id=?",draft["key"])
    if current and current["state"] not in creation.FINAL:
        need(current["state"]!="working","客户端正在核对，请稍后撤回。")
        creation.record(idx,{"key":draft["key"],"state":"dismissed","detail":"编辑已撤回，保留已创建的聊天。"})
    need(not scalar(idx,"SELECT 1 FROM edit_log WHERE id=? AND state IN ('switch','cleanup')",draft["key"]),
         "配对切换已开始，请等待完成。")
    result={"state":"cancelled","key":draft["key"],"room":draft["source"]}
    idx.execute("UPDATE edit_log SET state='cancelled',job=?,updated=? WHERE id=?",(dumps(result),now(),draft["key"]))
    put(db,"pendingEdit",{})


def resume_steps(db):
    from .agenda import dispatch_ready,auto
    if get(db,"room")["state"]!="active":
        return
    for root in rows(db,"SELECT * FROM tasks WHERE parent='' AND stage='running'"):
        if auto(root):
            dispatch_ready(db,root,PANEL)


def apply_config(lib,idx,db,draft):
    from . import agenda
    from .delivery import invalidate
    opts=draft["config"]
    meta=get(db,"room")
    rid=meta["id"]
    need(meta["epoch"]==draft["epoch"] and meta["state"] in ("active","paused"),"旧授权已失效，请重新核对设置")
    if draft["rekey"]:
        need(not blocked(db),"请先完成当前步骤。")
        old=config(db)
        for side in SIDES:
            root=opts[side]["root"]
            if root:
                creation.directory(lib,root)
        # Old baselines belong to the old directory. Keep history in versions and artifacts.
        if any(old[s]["root"]!=opts[s]["root"] for s in SIDES):
            db.execute("DELETE FROM files WHERE state!='claimed'")
        invalidate(db)
        meta["epoch"]+=1
        meta["strictFiles"]=True
        for side in SIDES:
            db.execute("UPDATE peers SET root=?,ref=?,delivered='',hook_seq=0 WHERE side=?",
                       (opts[side]["root"],"cda4_"+token(18),side))
            put(db,"recover:"+side,True)
            db.execute("DELETE FROM meta WHERE key LIKE ?",("parent:"+side+"%",))
        db.execute("UPDATE tasks SET rev=rev+1 WHERE stage NOT IN ('accepted','cancelled')")
    for k in ("name","lead","mode","handoff","deliverables","readonly","access"):
        meta[k]=opts[k]
    put(db,"room",meta)
    put(db,"pendingEdit",{})
    idx.execute("UPDATE rooms SET name=? WHERE id=?",(meta["name"],rid))
    flags=get(db,"display",{})
    flags["revision"]=flags.get("revision",0)+1
    put(db,"display",flags)
    if draft["rekey"]:
        for t in rows(db,"SELECT * FROM tasks WHERE parent!='' AND stage IN ('assigned','checking','blocked','waiting')"):
            if not agenda.auto(t):
                continue
            s=agenda.spec(t)
            if t["stage"]=="blocked" and not (s.get("match") or {}).get("denied"):
                continue
            if (s.get("fixed") and s.get("fixedBy") not in ("assignment","approval") and
                    not agenda.match(db,s["fixed"],s)["ready"]):
                s.pop("fixed",None)
            db.execute("UPDATE tasks SET stage='waiting',spec=? WHERE id=?",(dumps(s),t["id"]))
    resume_steps(db)
    emit(db,PANEL,"control","共享配置已更新。"+("原文件授权已撤销，请按新范围重新核验文件基线。" if draft["rekey"] else ""))
    result={"key":draft["key"],"room":rid,"state":"saved","epoch":meta["epoch"],"detail":"设置已保存"}
    idx.execute("UPDATE edit_log SET state='saved',job=?,updated=? WHERE id=?",(dumps(result),now(),draft["key"]))
    return result


def advance(lib,rid):
    from .host import owner
    with owner(home()/"maintenance.lock"):
        with database(lib.index) as idx, lib.connect(rid) as db:
            draft=get(db,"pendingEdit")
            if not draft or draft["state"]!="draft" or (draft.get("rekey") or draft["replace"]) and blocked(db):
                return
            init(idx)
            if not draft["replace"]:
                return apply_config(lib,idx,db,draft)
            meta=get(db,"room")
            need(meta["epoch"]==draft["epoch"] and meta["state"] in ("active","paused"),
                 "已暂停或授权已变化，请重新核对草稿。")
        replacement={k:draft[k] for k in ("source","epoch","dest","disposition")}
        result=creation.submit(lib,{**draft["config"],"requestId":draft["key"],"confirm":True},
                               replacement=replacement)
        with database(lib.index) as idx,lib.connect(rid) as db:
            if get(db,"pendingEdit",{}).get("key")==draft["key"]:
                idx.execute("UPDATE edit_log SET state='creating',updated=? WHERE id=? AND state='draft'",(now(),draft["key"]))
                draft.update(state="creating",detail="正在核对新配对，原聊天与记录仍保留。")
                put(db,"pendingEdit",draft)
        return result


def switch(lib,job,room):
    """Persist intent before touching the old room. The registry is the only active index."""
    from .history import sync
    from .host import owner
    change=job["replace"]
    rid,dest=change["source"],change["dest"]
    need(room["id"]==dest and room.get("creation")==job["key"],"新配对编号已变化")
    if room["state"]=="staged":
        for side in SIDES:
            stat=sync(lib,dest,side,archive=True,native=False,force=True)
            need(not stat.get("busy") and stat.get("problem")!="部分日志尚未核验，已保留原记录","新会话日志待核对")
    link={**change,"key":job["key"],"ids":{s:job[s]["id"] for s in SIDES}}
    with owner(home()/"maintenance.lock"):
        with database(lib.index) as idx, lib.connect(rid,False) as db:
            pending=get(db,"pendingEdit",{})
            need(pending.get("key")==job["key"] and get(db,"room")["epoch"]==change["epoch"]
                 and not blocked(db),"原配对已更新或当前步骤尚未完成。")
            current=creation.lookup(idx,job["key"])
            need(current["state"]=="working" and current["lease"]==job["lease"],"创建记录已更新。")
            check_destination(idx,link)
            idx.execute("UPDATE edit_log SET state='switch',job=?,updated=? WHERE id=?",(dumps(link),now(),job["key"]))
        room=publish(lib,link)
    job["switchDetail"]=cleanup(lib,link)
    return room


def check_destination(idx,link):
    for side,uid in link["ids"].items():
        need(side in SIDES and not scalar(idx,f"SELECT 1 FROM rooms WHERE {side}=? AND active=1 AND id NOT IN (?,?)",
                     uid,link["source"],link["dest"]),"目标聊天已经用于其他配对。")


def publish(lib,link):
    rid,dest,key=link["source"],link["dest"],link["key"]
    with database(lib.index) as idx:
        check_destination(idx,link)
        with lib.connect(dest) as new:
            room=get(new,"room")
            need(room["state"] in ("staged","active") and room["creation"]==key and
                 dict(new.execute("SELECT side,session FROM peers"))==link["ids"],"新配对身份无法核实")
            with lib.connect(rid) as old:
                prior=get(old,"room")
                if prior.get("replacedBy")!=dest:
                    need(get(old,"pendingEdit",{}).get("key")==key and prior["epoch"]==link["epoch"]
                         and prior["state"] in ("active","paused") and not blocked(old),"原配置发生变化")
                    flags=get(old,"display",{})
                    flags.update(archivedAt=now(),beforeArchive="unbound",pinned=False,
                                 revision=flags.get("revision",0)+1)
                    spaces.detach(old,prior)
                    prior.update(state="archived",replacedBy=dest)
                    put(old,"room",prior)
                    put(old,"display",flags)
                    put(old,"pendingEdit",{})
                    emit(old,PANEL,"archive","已重新配对，原共享会话仅保留历史。")
                if link["disposition"]=="delete":
                    link["proof"]=spaces.proof(old,prior,lib.path(rid))
            room["state"]="active"
            put(new,"room",room)
            idx.execute("UPDATE rooms SET active=0 WHERE id=?",(rid,))
            idx.execute("INSERT INTO rooms(id,name,codex,agy,created,active) VALUES(?,?,?,?,?,1) "
                        "ON CONFLICT(id) DO UPDATE SET active=1",
                       (dest,room["name"],link["ids"]["codex"],link["ids"]["agy"],room["created"]))
        idx.execute("UPDATE edit_log SET state='cleanup',job=?,updated=? WHERE id=?",(dumps(link),now(),key))
    return room


def cleanup(lib,link):
    rid,dest,key=link["source"],link["dest"],link["key"]
    message="新配对已启用，旧共享会话已归档。"
    if link["disposition"]=="delete":
        try:
            with database(lib.index,write=False) as idx:
                exists=scalar(idx,"SELECT 1 FROM rooms WHERE id=?",rid) or spaces.pending_row(idx,rid)
            if exists:
                spaces.manage(lib,"deleteSpace",{**link["proof"],"room":rid,"confirm":True})
            message="新配对已启用，旧共享记录已删除。"
        except (OSError,ValueError,sqlite3.Error):
            message="新配对已启用，旧记录暂未清理。请在归档或待删除列表中核对后重试。"
    with database(lib.index) as idx:
        final={"key":key,"room":dest,"state":"complete","detail":message}
        idx.execute("UPDATE edit_log SET state='complete',job=?,updated=? WHERE id=?",(dumps(final),now(),key))
        creation.record(idx,final)
    return message


def reject_unpublished(lib,link,exc):
    """A validation conflict before retiring the source leaves a cancellable edit.
    After retirement, retain the durable switch intent for forward recovery.
    """
    rid,key=link["source"],link["key"]
    with database(lib.index) as idx,lib.connect(rid) as db:
        if scalar(idx,"SELECT state FROM edit_log WHERE id=?",key)!="switch":
            return
        meta=get(db,"room")
        pending=get(db,"pendingEdit",{})
        if meta.get("replacedBy") or meta["state"] not in ("active","paused") or pending.get("key")!=key:
            return
        pending.update(state="failed",detail=str(exc))
        put(db,"pendingEdit",pending)
        job=creation.lookup(idx,key)
        job.update(state="failed",detail=str(exc))
        result=creation.record(idx,job)
        idx.execute("UPDATE edit_log SET state='failed',job=?,updated=? WHERE id=?",(dumps(result),now(),key))


def process(lib):
    """Recover interrupted publications, then apply eligible drafts before another step starts."""
    from .host import owner
    with database(lib.index,write=False) as idx:
        if not scalar(idx,"SELECT 1 FROM sqlite_master WHERE name='edit_log'"):
            return
        jobs=rows(idx,"SELECT source,state,job FROM edit_log WHERE state IN ('draft','switch','cleanup') ORDER BY updated")
    for row in jobs:
        link=json.loads(row["job"])
        rid=row["source"]
        try:
            if row["state"]=="draft":
                with lib.connect(rid,False) as db:
                    pending=get(db,"pendingEdit",{})
                    if pending.get("state")!="draft" or pending.get("key")!=link.get("key") or blocked(db):
                        continue
                advance(lib,rid)
            else:
                if row["state"]=="switch":
                    with owner(home()/"maintenance.lock"):
                        publish(lib,link)
                cleanup(lib,link)
        except (OSError,Problem,sqlite3.Error) as exc:
            if row["state"]=="switch" and isinstance(exc,Problem):
                reject_unpublished(lib,link,exc)
            if row["state"]=="draft" and isinstance(exc,Problem):
                with lib.connect(rid) as db:
                    draft=get(db,"pendingEdit",{})
                    if draft.get("key")==link["key"]:
                        draft.update(state="failed",detail=str(exc))
                        put(db,"pendingEdit",draft)

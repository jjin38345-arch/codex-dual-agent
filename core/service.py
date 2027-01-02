"""Authorization and transactional actions used by MCP, CLI, and the local panel."""
from __future__ import annotations
import json
from pathlib import Path
import re
import secrets

from . import __version__
from .base import (PANEL, SIDES, Problem, body, dumps, fingerprint, get, need, now, one, opposite,
                   put, rows, scalar, token)
from .context import briefing, checkpoint
from .delivery import enqueue, valid
from .files import roots
from .history import evidence_info, sync
from .store import emit, room_snapshot, search
from .workflow import control, detail, task_action, COMPLEX


def send(db, actor, a):
    target = a.get("to") or ("both" if actor == PANEL else opposite(actor))
    need(target in (*SIDES,"both"), "消息接收方无效")
    targets = SIDES if target == "both" else [target]
    need(actor == PANEL or (target != actor and target != "both"), "不能对自己发起通知")
    text = body(a.get("text"))
    tid = a.get("task") or ""
    mode = get(db,"room")["mode"]
    if actor==PANEL and not tid and a.get("reason","request")=="request":
        from .intent import parse
        from .agenda import begin
        command=parse(text)
        if command.get("intent")=="solo":
            target=target if target in SIDES else get(db,"room")["lead"]
            targets=[target]
            mode="off"
        elif command:
            return begin(db,actor,{"text":text,"lead":target if target in SIDES else get(db,"room")["lead"]},command)
    if (actor==PANEL and not tid and a.get("reason","request")=="request" and
        (mode=="always" or (mode=="auto" and (COMPLEX.search(text) or len(text)>1800)))):
        lead=target if target in SIDES else get(db,"room")["lead"]
        return task_action(db,actor,{"action":"create","text":text,"complex":True,
                                    "lead":lead,"owner":opposite(lead)})
    rev = 0
    if tid:
        task = detail(db,tid)
        rev = task["rev"]
        if actor != PANEL or "rev" in a:
            from .workflow import require_rev
            require_rev(task,a)
    reason = a.get("reason") or ("request" if actor == PANEL else "update")
    need(reason in ("request","update","question","reply","review","blocked"), "消息类型无效")
    wake = reason != "update"
    depth, parent = 0,""
    if actor != PANEL and wake:
        # Only explicit reply chains inherit a hop budget. Independent questions never
        # inherit the preceding task's receipt, even after a context compaction.
        supplied=a.get("replyTo")
        if reason=="reply" or supplied:
            parent=supplied or get(db,"parent:"+actor+":"+tid,"")
            prev=one(db,"SELECT * FROM outbox WHERE id=? AND target=? AND task=?",parent,actor,tid)
            if prev and valid(db,prev) and prev["reason"]!="reply":
                depth=prev["depth"]+1
                wake=depth<=2 and not scalar(db,"SELECT 1 FROM outbox WHERE parent=? AND reason='reply' AND state!='expired'",parent)
            else:
                wake=False
        elif reason in ("question","review"):
            identical=one(db,"SELECT o.id,o.seq,o.state FROM outbox o JOIN events e ON o.seq=e.seq "
                          "WHERE o.target=? AND o.task=? AND o.rev=? AND o.epoch=? AND o.reason=? AND e.source=? AND e.text=? "
                          "AND o.state!='expired' AND (o.created>? OR (o.reason='review' AND o.state!='fetched')) "
                          "ORDER BY o.created DESC LIMIT 1",
                          target,tid,rev,get(db,"room")["epoch"],reason,actor,text,now()-60)
            if identical and (not a.get("requestId") or (reason=="review" and identical["state"]!="fetched")):
                return {"seq":identical["seq"],"notices":[],"state":"synced","duplicate":True}
    seq = emit(db,actor,reason,text,task=tid,detail={"target":target,"notify":wake})
    notices = [enqueue(db,s,seq,reason,task=tid,rev=rev,parent=parent,depth=depth) for s in targets] if wake else []
    return {"seq":seq,"notices":notices,"state":"waiting" if wake else "synced"}


def profile(db, side, a):
    peer = one(db,"SELECT model,profile FROM peers WHERE side=?",side)
    info = json.loads(peer["profile"])
    if a.get("model") and a["model"]!=peer["model"]:
        info={}
    for field in ("web","vision","network","environment"):
        if type(a.get(field)) is bool:
            info[field] = a[field]
    for field in ("effort","write","model"):
        if a.get(field):
            info[field] = body(a[field],120)
    if a.get("window"):
        info["window"] = max(1,int(a["window"]))
    if a.get("skills") is not None:
        need(isinstance(a["skills"],list), "技能字段须为列表")
        info["skills"] = [body(x,100) for x in a["skills"][:150]]
    for key in ("tools","environments"):
        if key in a:
            need(isinstance(a[key],list),"请提供已核实的工具和环境名称列表。")
            info[key]=[body(x,100) for x in a[key][:150]]
    if "load" in a:
        info["load"]=max(0,min(100,int(a["load"])))
    info["reported"] = now()
    db.execute("UPDATE peers SET profile=?,model=? WHERE side=?", (dumps(info),info.get("model",""),side))
    from .agenda import recheck
    recheck(db,side)
    return info


def route(db, folder, actor, name, a, conflicts=(), visibility=None):
    if name == "room_context":
        return briefing(db, actor, a, visibility)
    if name == "room_search":
        if a.get("evidence"):
            return evidence_info(db, a["evidence"])
        summary={}
        events=search(db,a,visibility,summary=summary if actor==PANEL else None)
        return {"events":events,**summary}
    if name == "room_send":
        return send(db,actor,a)
    if name in ("room_task","room_report"):
        if name == "room_report":
            need(a.get("action") in ("opinion","propose","start","progress","block","support","submit","assess","rework","accept"),
                 "请选择报告方式")
        result=task_action(db,actor,a)
        if actor in SIDES and result.get("spec"):
            from .agenda import auto,next_steps
            from .coordination import available
            result={**result,"available":available(db,result,actor)}
            if auto(result):
                return {**result,"next":next_steps(db,actor,result["id"])[:10]}
        return result
    if name == "room_claim":
        from .batches import run
        return run(db,folder,actor,a,conflicts)
    if name == "room_control":
        if a.get("action") == "profile":
            from .agenda import next_steps
            return {**profile(db,actor,a),"next":next_steps(db,actor)[:10]}
        if a.get("action") == "status":
            snap = room_snapshot(db)
            if actor != PANEL:
                from .agenda import redacted, next_steps
                snap["next"]=next_steps(db,actor)
                snap["tasks"]=[redacted(t,actor) for t in snap["tasks"]]
                snap.pop("outbox")
                snap["opinions"] = [o for o in snap["opinions"] if o["side"]==actor or
                                    detail(db,o["task"])["stage"] != "consult"]
                for p in snap["peers"]:
                    p.pop("session")
            return snap
        return control(db,actor,a)
    if name == "redeliver" and actor == PANEL:
        row = one(db,"SELECT * FROM outbox WHERE id=?", a.get("notice"))
        need(row and valid(db,row) and row["state"] in ("uncertain","queued","waiting")
             and a.get("confirm") is True and row["reason"]!="smoke", "需要确认旧消息尚未执行")
        from .delivery import arrived,outstanding
        from .relay import held
        blocked=held(db,row["target"])
        need(not blocked or blocked["id"]==row["id"],"请先核对前一条未投递的提醒。")
        prior=outstanding(db,row["target"])
        if prior:
            need(prior==row["id"] or scalar(db,"SELECT state FROM outbox WHERE id=?",prior) in ("expired","fetched"),
                 "请先核对正在投递的原生提醒")
            arrived(db,row["target"],prior)
        if blocked:
            put(db,"deliveryHold:"+row["target"],{})
            put(db,"preflight:"+row["target"],{})
        db.execute("UPDATE outbox SET state='waiting',updated=?,after=0,detail='用户要求再次投递' WHERE id=?",
                   (now(),row["id"]))
        return {"notice":row["id"]}
    raise Problem("不支持的操作")


def operate(lib,rid,actor,name,a):
    if name=="room_claim" and actor in SIDES:
        from .batches import guarded_paths
        from .generated import paths_for_lock
        from .host import owner
        from .base import home
        conflicts=set()
        with owner(home()/"file-ownership.lock"):
            with lib.connect(rid,False) as db:
                need(a.get("ref")==scalar(db,"SELECT ref FROM peers WHERE side=?",actor),
                     "协作凭据已变化，未执行文件操作。请用当前原聊天的插件提示读取 room_context，核对任务版本再继续。")
                candidates=guarded_paths(db,paths_for_lock(db,actor,a))
            if candidates:
                for item in lib.list():
                    if item["id"]==rid:
                        continue
                    with lib.connect(item["id"],False) as db:
                        leases=rows(db,"SELECT path FROM files WHERE state='claimed' AND expires>?",now())
                        bases=[Path(p) for p in roots(db).values() if p]
                        paths={base/lease["path"] for base in bases for lease in leases}
                        conflicts.update(k for k,v in candidates.items() if v.intersection(paths))
            return execute_op(lib,rid,actor,name,a,conflicts)
    return execute_op(lib,rid,actor,name,a)


def execute_op(lib, rid, actor, name, a, conflicts=()):
    need(actor in (*SIDES,PANEL), "未知来源")
    is_panel = actor == PANEL
    from .pairing import matches,registry
    registered = registry(lib,rid)
    if name in ("room_context","room_task","room_report","room_send"):
        # Do not advance an archive cursor for a cross-window, invalid or retired request.
        with lib.connect(rid,False) as check:
            current=get(check,"room")
            peers={p["side"]:p for p in rows(check,"SELECT side,session,ref FROM peers")}
            supplied=a.get("epoch",current["epoch"])
            ok=(current["state"]=="active" and matches(registered,current,peers) and
                type(supplied) is int and supplied==current["epoch"])
            if not is_panel and ok:
                if name=="room_context" and a.get("notice"):
                    ticket=one(check,"SELECT * FROM outbox WHERE id=? AND target=?",a["notice"],actor)
                    ok=bool(ticket and valid(check,ticket) and ticket["state"] in ("sending","queued","received","uncertain"))
                else:
                    ok=secrets.compare_digest(str(a.get("ref","")).encode(),peers[actor]["ref"].encode())
        if ok:
            for side in SIDES:
                sync(lib,rid,side,native=False)
    result = None
    with lib.connect(rid) as db:
        meta = get(db,"room")
        if meta["state"]=="active" or not is_panel:
            peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
            need(matches(registered,meta,peers),"当前聊天与原配对登记不一致，请在协作中心核对。")
        if not is_panel:
            peer = one(db,"SELECT * FROM peers WHERE side=?",actor)
            if name == "room_context" and a.get("notice"):
                notice = one(db,"SELECT * FROM outbox WHERE id=? AND target=?",a["notice"],actor)
                need(notice,"通知不属于当前客户端")
                if not valid(db,notice) or notice["state"] in ("expired","fetched"):
                    from .delivery import arrived
                    arrived(db,actor,notice["id"])
                    return {"state":"noop","next":[],"brief":"","partial":False,"handled":True}
                need(notice["state"] in ("sending","queued","received","uncertain"),"通知尚未投递")
            else:
                need(secrets.compare_digest(str(a.get("ref","")).encode(), peer["ref"].encode()),
                     "协作凭据未通过校验。请使用原聊天本轮插件提示中的 ref，或在共享面板点「检测配对」。")
            if name=="room_context" and "epoch" in a:
                need(type(a["epoch"]) is int and a["epoch"]==meta["epoch"],"配对版本已变化，请重新获取当前绑定")
            db.execute("UPDATE peers SET last_seen=? WHERE side=?",(now(),actor))
            from .presence import observe
            if meta["state"]=="active":
                observe(db,actor,"busy","tool")
        readonly = name=="room_search" or (name=="room_control" and a.get("action")=="status")
        recovery = is_panel and name=="room_control" and a.get("action") in ("resume","unbind")
        need(meta["state"]=="active" or (readonly and is_panel)
             or (recovery and meta["state"]=="paused"), "会话已暂停或解绑")
        mutation = not readonly and name!="room_context"
        if mutation:
            need(type(a.get("epoch")) is int and a["epoch"]==meta["epoch"], "配对版本已变化，刷新后继续")
        request = a.get("requestId")
        from .review import Visibility
        key = None
        if mutation and request:
            key = actor + "/" + body(request,120)
            sig = fingerprint(name + json.dumps({k:v for k,v in a.items() if k!="ref"},sort_keys=True))
            cached = one(db,"SELECT * FROM requests WHERE id=?",key)
            if cached:
                need(sig == cached["digest"],"同一请求编号不能改变内容")
                return Visibility(db,actor).output(json.loads(cached["value"]))
        if get(db,"pendingEdit") and name=="room_control":
            need(a.get("action") not in ("unbind","mode"),"已有待应用的配置，请先撤回编辑。")
        if get(db,"pendingEdit") and name=="room_task":
            need(a.get("action") not in ("create","collaborate","start","retry","recover","decompose"),
                 "已有待应用配置，请先完成当前步骤或撤回草稿")
        if get(db,"pendingEdit") and name=="room_report":
            need(a.get("action")!="start","请等待配置生效后再开始下一步")
        if mutation and (paused_tasks:=meta.get("pausedTasks")):
            for tid in (a.get("task"),a.get("parent")):
                if tid:
                    main=scalar(db,"SELECT coalesce(nullif(parent,''),id) FROM tasks WHERE id=?",tid)
                    need(main not in paused_tasks or (name=="room_task" and a.get("action")=="status"),
                         "该任务单独暂停中，不会随其他任务启动。")
        view = Visibility(db,actor) if name in ("room_search","room_context") else None
        result = route(db,lib.path(rid),actor,name,a,conflicts,view)
        if not is_panel:
            if name != "room_claim":
                result = (view or Visibility(db,actor)).output(result)
            from .background import bind
            if name in ("room_task","room_report") and a.get("action")=="start":
                bind(db,actor,a["task"])
            elif name=="room_claim" and (a.get("action","claim")=="claim" or
                    (a.get("action")=="stage" and result.get("succeeded")) or
                    any(i.get("ok") and i.get("action")=="claim" for i in result.get("items",[]))):
                bind(db,actor,a["task"])
            elif name=="room_context" and result.get("recover"):
                from .background import running_step
                step=running_step(db,actor)
                if step and (a.get("task")==step["id"] or
                        any(i.get("task")==step["id"] for i in result.get("next",[]))):
                    bind(db,actor,step["id"],recovered=True)
        if key:
            db.execute("INSERT INTO requests VALUES(?,?,?)",(key,sig,dumps(result)))
    if name == "room_control" and a.get("action") == "unbind":
        lib.retire(rid)
    if (mutation or name=="room_context") and not (name=="room_claim" and a.get("action") in ("inspect","preflight")):
        checkpoint(lib,rid)
    return result


def dispatch(lib, side, name, a, *, host_session=None):
    need(side in SIDES and isinstance(a,dict), "请求无效")
    if name=="room_send" and not a.get("task") and not a.get("replyTo") and a.get("reason") in ("question","request"):
        from .intent import link_query
        if link_query(a.get("text")):
            # A plain status question is local. Never echo the question to the other model.
            from .pairing import status
            return {**status(lib,side,host_session,a),"local":True,"notices":[]}
    if name=="room_pair":
        action = a.get("action","status")
        if action == "panel":
            from .host import open_panel
            return open_panel(lib,side=side,session=host_session)
        if action == "code":
            return lib.offer(side, host_session or a.get("session"))
        need(action=="status", "请在本机面板配对")
        from .pairing import status
        return status(lib,side,host_session,a)
    need(name in ("room_context","room_search","room_send","room_task","room_claim","room_report","room_control"),
         "未知协作工具")
    rid = a.get("room")
    # A host-confirmed native thread may recover its own context. Never substitute
    # credentials for a write, a notice, a different room or a stale page.
    if (name=="room_context" and not a.get("notice") and not a.get("page") and
            a.get("recover") is True and host_session and rid and lib.find(side,host_session)==rid):
        with lib.connect(rid,False) as db:
            current=get(db,"room")
            peer=one(db,"SELECT ref,session FROM peers WHERE side=?",side)
            if current["state"]=="active" and peer and peer["session"]==host_session:
                a={"room":rid,"ref":peer["ref"],"epoch":current["epoch"],"recover":True}
    if name=="room_context" and not a.get("notice") and not a.get("ref"):
        need(host_session,"当前工具没有收到原生聊天身份，无法确认配对。请使用本轮插件提示中的 room、ref，或到协作中心检测配对。无需解绑。")
        # Only the session provided by the host can recover the current binding.
        actual=lib.find(side,host_session)
        need(actual,"此原生聊天没有有效绑定，请在管理配对中核对。")
        need(not rid or rid==actual,"仅允许操作当前已配对聊天")
        rid=actual
        with lib.connect(rid,False) as db:
            need(get(db,"room")["state"]=="active","当前配对已暂停，请由用户在共享面板恢复。")
            ref=scalar(db,"SELECT ref FROM peers WHERE side=? AND session=?",side,host_session)
            need(ref,"无法验证宿主配对。")
            a={**a,"room":rid,"ref":ref}
    if name=="room_context" and not rid and a.get("notice"):
        need(re.fullmatch("[a-f0-9]{24}", str(a.get("notice"))), "通知编号格式错误")
        for item in lib.list():
            with lib.connect(item["id"], False) as db:
                if scalar(db,"SELECT 1 FROM outbox WHERE id=? AND target=?",a["notice"],side):
                    rid = item["id"]
                    break
    if name=="room_context" and a.get("notice") and not rid:
        return {"state":"noop","handled":True,"brief":"","next":[],"partial":False}
    if host_session:
        need(lib.find(side,host_session)==rid,"仅允许操作当前已配对聊天")
    return operate(lib, rid, side, name, a)


def _legacy_file():
    from .base import agy_home
    path=agy_home()/"plugin_data"/"codex-dual-agent"/"state.json"
    need(path.resolve()==path and (not path.exists() or (path.is_file() and path.stat().st_nlink==1)),
         "旧版记录位置异常，已保留原文件")
    return path


def _legacy_stamp(cid,record):
    return fingerprint(dumps([cid,record]))


def remove_legacy(a):
    """Forget one v3 pairing only. Do not follow paths stored in legacy data."""
    from .base import atomic,identity
    from .host import owner
    need(a.get("confirm") is True,"请确认只删除所选的旧版配对记录")
    agy=identity(a.get("agy"),"agy")
    codex=identity(a.get("codex"),"codex")
    path=_legacy_file()
    lock=path.with_name("state.json.lock")
    need(path.is_file(),"旧记录已不存在，请刷新")
    need(lock.resolve()==lock and not lock.is_symlink() and
         (not lock.exists() or (lock.is_file() and lock.stat().st_nlink==1)),"旧版记录锁定位置异常")
    with owner(lock):
        original=path.read_bytes()
        def distinct(pairs):
            obj=dict(pairs)
            need(len(obj)==len(pairs),"旧版记录存在重复字段，已保留原文件")
            return obj
        try:
            doc=json.loads(original.decode("utf-8-sig"),object_pairs_hook=distinct)
        except (UnicodeError,json.JSONDecodeError):
            raise Problem("旧版记录无法解析，已保留原文件") from None
        need(isinstance(doc,dict) and doc.get("version",1)==1 and isinstance(doc.get("sessions"),dict),
             "无法识别旧版记录格式，已保留原文件")
        matches=[(cid,rec) for cid,rec in doc["sessions"].items()
                 if isinstance(cid,str) and cid.lower()==agy]
        need(len(matches)==1,"旧记录已变更，请刷新")
        cid,record=matches[0]
        need(isinstance(record,dict) and record.get("active") and
             identity(record.get("thread_id"),"codex")==codex and
             identity(record.get("conversation_id",cid),"agy")==agy and
             _legacy_stamp(cid,record)==a.get("stamp"),"旧记录已变更，请刷新后重新确认")
        del doc["sessions"][cid]
        payload=json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)+"\n"
        need(_legacy_file()==path and path.read_bytes()==original,"旧记录正在被更新，请刷新后重试")
        atomic(path,payload)
    return {"removed":True}


def old_pairs(lib):
    """Explicit panel request. Only v4's own live registry determines binding state."""
    from .base import read_json, identity, database
    from .spaces import summary
    import sqlite3
    current,history,occupied=[],{},{}
    with database(lib.index,write=False) as idx:
        entries=rows(idx,"SELECT id,active,agy,codex FROM rooms ORDER BY created DESC")
    for item in entries:
        key=(item["agy"],item["codex"])
        if item["active"]:
            for side in SIDES:
                occupied[(side,item[side])]=item["id"]
        try:
            with lib.connect(item["id"],False) as db:
                view=summary(db)
                ids=dict(db.execute("SELECT side,session FROM peers"))
                if any(item[s]!=ids.get(s) for s in SIDES):
                    continue
                if item["active"] and view["active"]:
                    current.append({**view,**ids})
                elif view["state"] in ("unbound","archived"):
                    history.setdefault(key,view)
        except (OSError,Problem,sqlite3.Error):
            continue
    live={r["id"]:r for r in current}
    try:
        legacy=read_json(_legacy_file(),{})
        sessions=legacy.get("sessions",{}) if isinstance(legacy,dict) else None
        if not isinstance(sessions,dict):
            raise ValueError
    except (ValueError,OSError):
        return {"current":current,"pairs":[],"warning":"旧版记录暂时无法读取，不影响当前配对。"}
    pairs=[]
    for cid,rec in sessions.items():
        if not isinstance(rec,dict) or not rec.get("active"):
            continue
        try:
            agy=identity(cid,"agy")
            codex=identity(rec.get("thread_id"),"codex")
        except Problem:
            continue
        left=occupied.get(("agy",agy))
        right=occupied.get(("codex",codex))
        bound=left if left and left==right and left in live else None
        prior=history.get((agy,codex))
        state=(live[bound]["state"] if bound else "occupied" if left or right else
               prior["state"] if prior else "legacy")
        pairs.append({"agy":agy,"codex":codex,"agyRoot":rec.get("primary_dir") or "",
                      "codexRoot":rec.get("mirror_dir") or "","readonly":rec.get("readonly_zones") or [],
                      "stamp":_legacy_stamp(cid,rec),
                      "bound":bound,"state":state,"prior":prior["id"] if prior else None,
                      "name":prior["name"] if prior else ""})
    return {"current":current,"pairs":pairs}


def configure_roots(lib,rid,a):
    from .store import normalize_root
    from .delivery import invalidate
    need(a.get("confirm") is True,"请核对项目目录")
    allowed={s:normalize_root(a.get(s+"Root")) for s in SIDES}
    zones=a.get("readonly",[])
    need(isinstance(zones,list) and all(isinstance(x,str) and x.strip() for x in zones),"只读区域无效")
    for p in allowed.values():
        if p:
            from .backups import separate
            separate(Path(p))
            need(not (lib.root.is_relative_to(p) or Path(p).is_relative_to(lib.root)),"项目目录与共享数据须分开")
    with lib.connect(rid) as db:
        meta=get(db,"room")
        need(not get(db,"pendingEdit"),"请先处理待生效的编辑")
        need(meta["state"]=="active" and meta["epoch"]==a.get("epoch"),"需要刷新活动会话")
        need(not scalar(db,"SELECT 1 FROM tasks WHERE stage NOT IN ('accepted','cancelled') LIMIT 1"),
             "请先完成或取消现有任务")
        need(not scalar(db,"SELECT 1 FROM outbox WHERE state IN ('waiting','sending','queued','uncertain') LIMIT 1"),
             "还有投递中的消息，请先核对")
        invalidate(db)
        meta["epoch"]+=1
        meta["readonly"]=zones
        from .access import levels
        old=meta.get("access",{})
        # The legacy directory picker may narrow access but cannot grant more than
        # the user chose in the permission editor.
        meta["access"]=levels(allowed,{s:old.get(s,"edit") if allowed[s] else "chat" for s in SIDES})
        meta["strictFiles"]=True
        if any(allowed[s]!=scalar(db,"SELECT root FROM peers WHERE side=?",s) for s in SIDES):
            db.execute("DELETE FROM files WHERE state!='claimed'")
        from .files import relative
        if "handoff" in a:
            need(a["handoff"] in ("selected","local","draft"),"未知交接策略。")
            meta["handoff"]=a["handoff"]
        if "deliverables" in a:
            need(isinstance(a["deliverables"],list) and len(a["deliverables"])<=100,"请逐行列出交接文件。")
            meta["deliverables"]=[relative(x) for x in a["deliverables"]]
        for side in SIDES:
            db.execute("UPDATE peers SET root=?,ref=?,delivered='',hook_seq=0 WHERE side=?",
                       (allowed[side],"cda4_"+token(18),side))
        put(db,"room",meta)
        put(db,"test_pair",False)
        emit(db,PANEL,"control","用户已确认工作目录与只读区域，旧文件授权已失效。")
    return meta


def panel(lib, name, a):
    if name in ("taskRepair","taskExecute","taskReturn"):
        from .assignment import manage
        return manage(lib,name,a)
    if name in ("workbench","roomRoute","roomView","libraryPage"):
        from . import workbench
        if name=="workbench":
            return workbench.board(lib,a.get("ifMatch"))
        if name=="roomRoute":
            return workbench.route(lib,a)
        return workbench.project(lib,name,a)
    if name in ("notificationHistory","notificationOpen","notificationPrefs"):
        from . import alerts
        if name=="notificationHistory":
            return alerts.history(lib)
        if name=="notificationOpen":
            return alerts.resolve(lib,a.get("key"))
        return alerts.preferences(a)
    if name in ("editGet","editPreview","editSave","editCancel"):
        from .editing import edit
        return edit(lib,name,a)
    rid = a.get("room")
    from .creation import ACTIONS, manage as manage_creation
    if name=="firstTask":
        from .intent import parse
        direct=parse(a.get("text")).get("intent")=="solo"
        return operate(lib,rid,PANEL,"room_send" if direct else "room_task",
                       {**a,"action":"collaborate","to":a.get("lead")})
    if name=="confirmTitle":
        need(a.get("confirm") is True,"请先核对原生标题。")
        with lib.connect(rid) as db:
            room=get(db,"room")
            native=room.get("native",{}).get("agy",{})
            need(room["state"]=="active" and room["epoch"]==a.get("epoch") and native.get("new")
                 and a.get("title")==native.get("requestedTitle"),"请核对当前会话和标题。")
            if not native.get("confirmedByUser"):
                native["confirmedByUser"]=True
                put(db,"room",room)
                emit(db,PANEL,"control","用户已在原生列表核对 Antigravity 标题和项目。")
            return {"confirmed":True}
    if name in ACTIONS:
        return manage_creation(lib,name,a)
    if name in ("spaceChange","deletePreview","deleteSpace"):
        from .spaces import manage
        return manage(lib, name, a)
    if name=="legacyPairs":
        return old_pairs(lib)
    if name=="removeLegacyPair":
        return remove_legacy(a)
    if name=="configureRoots":
        return configure_roots(lib,rid,a)
    if name in ("storage","storageAnalyze","storageClean","storagePolicy","storagePreview","storageApply","backupClean","backupConfigure","pickFolder","updates","updateCheck","updatePrefs","updateApply","updateStatus"):
        from .maintenance import maintenance
        return maintenance(lib,name,a)
    if name=="list":
        from .spaces import catalog
        return {"version":__version__,"rooms":catalog(lib),"data":str(lib.root),"spaceMenu":True}
    if name=="offer":
        return lib.offer(a["side"],a["session"])
    if name=="preview":
        return lib.preview(a)
    if name=="pair":
        return lib.pair(a)
    if name=="export":
        return lib.export(rid)
    if name=="pairLink":
        from .pairing import link_status
        return link_status(lib,rid)
    if (name=="room_send" and not a.get("task") and a.get("to","both")=="both"
            and a.get("reason","request")=="request"):
        from .intent import link_query
        if link_query(a.get("text")):
            from .pairing import check
            return {"pairReport":check(lib,rid)}
    if name in ("pairCheck","pairRepair","pairDeliver"):
        from .pairing import manage
        return manage(lib,name,a)
    if name=="snapshot":
        from .pairing import registry,snapshot
        index=registry(lib,rid)
        with lib.connect(rid,False) as db:
            snap = room_snapshot(db)
            snap["connection"]=snapshot(db,index)
            snap["events"] = list(reversed(search(db,{"limit":60, "timeline":True,"conversation":True,"length":1400})))
            snap["activity"] = rows(db, "SELECT strftime('%Y-%m-%d',at,'unixepoch','localtime') day,"
                "cast(strftime('%H',at,'unixepoch','localtime') as integer) hour,source,count(*) n "
                "FROM events WHERE current=1 AND at>? AND kind NOT IN ('delivery','receipt','pair') "
                "GROUP BY day,hour,source ORDER BY day,hour", now()-14*86400)
            snap["stats"] = rows(db, "SELECT stage,count(*) n FROM tasks GROUP BY stage")
            snap["latest"] = rows(db, "SELECT seq,at,source,kind,task,substr(text,1,120) text FROM events "
                "WHERE current=1 AND kind NOT IN ('receipt','delivery','pair','claim','file') ORDER BY at DESC,seq DESC LIMIT 6")
        from .links import view
        if snap["connection"]["bound"]:
            snap["connection"]["link"]=view(lib,index,snap)
        return snap
    if name=="sync":
        return {s: sync(lib,rid,s,force=True) for s in SIDES}
    if name=="doctor":
        from .doctor import doctor
        return doctor(lib)
    need(name in ("room_send","room_task","room_report","room_control","room_search","redeliver"),
         "面板请求无效")
    need(not (name=="room_control" and a.get("action")=="profile"), "请由客户端上报能力")
    return operate(lib,rid,PANEL,name,a)

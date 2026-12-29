"""Durable, generation-scoped outbox. Ambiguous sends are never auto-replayed."""
from __future__ import annotations

from .base import SIDES, get, need, now, one, put, rows, scalar, token
from .store import emit
from .presence import QUIET,activity
from .adapters import send_native
from . import relay

OPEN = "('waiting','sending','queued','uncertain','received')"


def enqueue(db, target, seq, reason, *, task="", rev=0, parent="", depth=0):
    meta = get(db, "room")
    need(meta["state"] == "active" and target in SIDES, "房间已暂停或目标不正确")
    key = f"{meta['epoch']}:{target}:{seq}:{reason}"
    current = scalar(db, "SELECT id FROM outbox WHERE dedupe=?", key)
    if current:
        return current
    oid = token(12)
    need(depth <= 2, "已达自动往返上限，请在面板继续")
    # Coalesce wakeups, never discard distinct questions or task transitions.
    waiting=scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? AND state IN "+OPEN,target,meta["epoch"])
    status="已合并，等待本轮获取" if waiting else "已登记，等待本轮获取"
    db.execute("INSERT INTO outbox(id,dedupe,target,task,rev,epoch,seq,reason,state,detail,created,updated,parent,depth)"
               " VALUES(?,?,?,?,?,?,?,?,'waiting','等待投递',?,?,?,?)",
               (oid, key, target, task, rev, meta["epoch"], seq, reason, now(), now(), parent, depth))
    db.execute("UPDATE outbox SET detail=? WHERE id=?",(status,oid))
    return oid


def invalidate(db, task=None):
    clause = " AND task=?" if task else ""
    args = (task,) if task else ()
    db.execute(f"UPDATE outbox SET state='expired',updated=?,detail='版本已失效' WHERE state IN {OPEN}" + clause,
               (now(), *args))
    db.execute("UPDATE files SET state='released',expires=0 WHERE state='claimed'" + clause, args)
    # Retire only plugin-side reservations. Never remove drafts or project files.
    db.execute("DELETE FROM meta WHERE key GLOB 'bundle:*'"+
               (" AND json_extract(value,'$.task')=?" if task else ""),args)


def valid(db, row):
    room = get(db, "room")
    return (room["state"] == "active" and room["epoch"] == row["epoch"] and
            (not row["task"] or scalar(db, "SELECT rev FROM tasks WHERE id=?", row["task"]) == row["rev"]))


def notice(row):
    prefix = f"[CDA4:{row['id']}] "
    if row["reason"] == "smoke":
        return prefix + "Dual plugin TEST only. No tools or files. Reply exactly CDA4-ACK-" + row["id"][:6]
    return prefix+"共享会话有新待办"


def outstanding(db,side):
    wake=get(db,"nativeWake:"+side,{})
    return wake.get("id") if wake.get("epoch")==get(db,"room")["epoch"] else None


def arrived(db,side,oid):
    # Fetching work from an already running turn and seeing a queued prompt
    # are separate acknowledgements. Only the latter frees the native slot.
    if outstanding(db,side)==oid:
        put(db,"nativeWake:"+side,{})


def approved_once(db,side,oid):
    permit=get(db,"allowOnce:"+side,{})
    probe=get(db,"probeResult:"+side,{})
    if probe.get("epoch")==get(db,"room")["epoch"] and (probe.get("result")=="mismatch" or
            (probe.get("result")=="checking" and probe.get("next",0)>now())):
        return False
    if not (oid and permit.get("id")==oid and permit.get("epoch")==get(db,"room")["epoch"]
            and permit.get("expires",0)>now() and not get(db,"solo:"+side,False)
            and not get(db,"pendingEdit")):
        return False
    return not scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? AND state IN "+OPEN+
                      " AND seq>? LIMIT 1",side,permit["epoch"],permit["last"])


def ready(db,side, *, sending=None,candidate=None):
    if get(db,"solo:"+side,False) or get(db,"pendingEdit"):
        return False
    state,since=activity(db,side)
    probe=get(db,"probeResult:"+side,{})
    if probe.get("epoch")==get(db,"room")["epoch"] and probe.get("result")=="mismatch":
        return False
    manual=state=="unknown" and approved_once(db,side,sending or candidate)
    if (state!="idle" and not manual) or outstanding(db,side):
        return False
    latest=scalar(db,"SELECT max(created) FROM outbox WHERE target=? AND state='waiting'",side) or 0
    if now()-max(since,latest)<QUIET:
        return False
    if not sending and scalar(db,"SELECT count(*) FROM outbox WHERE target=? AND tries>0 AND updated>?",side,now()-60)>=10:
        return False
    return not scalar(db,"SELECT 1 FROM outbox WHERE target=? AND state IN "
                     "('sending','queued','uncertain','received') AND id!=? LIMIT 1",side,sending or "")


def due_for_worker(db,side):
    """Avoid spawning an OS thread for every idle room on every tick."""
    meta=get(db,"room")
    if meta["state"]!="active":
        return False
    if scalar(db,"SELECT 1 FROM outbox o WHERE target=? AND state IN "+OPEN+
              " AND ((state='sending' AND updated<?) OR epoch!=? OR (task!='' AND NOT EXISTS"
              " (SELECT 1 FROM tasks t WHERE t.id=o.task AND t.rev=o.rev))) LIMIT 1",side,now()-45,meta["epoch"]):
        return True
    first=one(db,"SELECT id,after,reason,detail,updated FROM outbox WHERE target=? AND state='waiting' "
              "ORDER BY created,seq,id LIMIT 1",side)
    if not first or first["after"]>now() or relay.held(db,side):
        return False
    if first["reason"]=="smoke" or ready(db,side,candidate=first["id"]):
        return True
    # Only refresh the human-readable pending reason on arrival or state change.
    last=get(db,"probeResult:"+side,{})
    return ("已登记" in first["detail"] or "本轮获取" in first["detail"] or
            max(activity(db,side)[1],last.get("at",0))>first["updated"] or
            (last.get("attempts",0)>=3 and "仍未确认" not in first["detail"] and
             last.get("result") not in ("checking","mismatch") and activity(db,side)[0]=="unknown"))


def take(lib, rid, side):
    with lib.connect(rid) as db:
        if get(db, "room")["state"] != "active":
            return
        db.execute("UPDATE outbox SET state='uncertain',updated=?,detail='进程中断，需核对回执' "
                   "WHERE state='sending' AND updated<?", (now(), now()-45))
        db.execute("UPDATE outbox SET state='expired',detail='任务已更新',updated=? "
                   "WHERE target=? AND state IN "+OPEN+" AND (epoch!=? OR (task!='' AND NOT EXISTS "
                   "(SELECT 1 FROM tasks WHERE tasks.id=outbox.task AND tasks.rev=outbox.rev)))",
                   (now(),side,get(db,"room")["epoch"]))
        if relay.held(db,side):
            return
        row = one(db, "SELECT * FROM outbox WHERE target=? AND state='waiting' "
                  "ORDER BY created,seq,id LIMIT 1", side)
        if not row or row["after"]>now():
            return
        if not valid(db, row):
            db.execute("UPDATE outbox SET state='expired',updated=? WHERE id=?", (now(), row["id"]))
            return
        if row["reason"]!="smoke" and not ready(db,side,candidate=row["id"]):
            state,_=activity(db,side)
            info={"unknown":"状态待核实，未发送","busy":"忙时静默合并",
                  "user":"原聊天等待用户确认，未发送"}.get(state,"已合并，等待空闲或当前回执")
            probe=get(db,"probeResult:"+side,{})
            if state=="unknown" and probe.get("epoch")==row["epoch"] and probe.get("seq")==row["seq"]:
                if probe.get("result")=="mismatch":
                    info="原生聊天编号不一致，投递已停止"
                elif probe.get("attempts",0)>=3 and probe.get("result")!="checking":
                    info="仍未确认空闲，请点「检测配对」核对待办"
            if state=="idle" and outstanding(db,side):
                info="等待前一条原生提醒回执，未重复发送"
            db.execute("UPDATE outbox SET detail=? WHERE target=? AND state='waiting' AND detail!=?",(info,side,info))
            return
        row["session"] = scalar(db, "SELECT session FROM peers WHERE side=?", side)
        if side=="agy":
            row["route"]=relay.target(db)
        db.execute("UPDATE outbox SET state='sending',detail='正在请求宿主',updated=?,tries=tries+1 WHERE id=?",
                   (now(), row["id"]))
        return row


def deliver(lib, rid, side, *, sidecar=False, send=send_native, alive=None):
    if side == "agy" and not sidecar:
        return
    if alive and not alive():
        return
    row = take(lib, rid, side)
    if not row:
        return
    verified=side=="agy" and sidecar and send is send_native
    if verified:
        started=now()
        status,project=relay.preflight(row["route"])
    from .pairing import matches,registry
    index=registry(lib,rid)
    with lib.connect(rid) as db:
        if not valid(db,row) or scalar(db,"SELECT state FROM outbox WHERE id=?",row["id"])!="sending":
            return
        peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
        if not matches(index,get(db,"room"),peers) or row["session"]!=peers[side]["session"]:
            return relay.defer(db,row,"mismatch")
        if alive and not alive():
            db.execute("UPDATE outbox SET state='waiting',tries=max(0,tries-1),updated=?,"
                       "detail='宿主已切换，等待新连接' WHERE id=?",(now(),row["id"]))
            return
        if verified:
            if row["route"]!=relay.target(db):
                return relay.defer(db,row,"mismatch")
            relay.save(db,row["route"],status,started)
            if status!="verified":
                return relay.defer(db,row,status)
        if row["reason"]!="smoke" and not ready(db,side,sending=row["id"]):
            db.execute("UPDATE outbox SET state='waiting',tries=tries-1 WHERE id=?",(row["id"],))
            return
        if row["reason"]!="smoke":
            if get(db,"allowOnce:"+side,{}).get("id")==row["id"]:
                put(db,"allowOnce:"+side,{})
            put(db,"nativeWake:"+side,{"id":row["id"],"epoch":row["epoch"]})
    try:
        state, detail = send(side, row["session"], notice(row), sidecar=sidecar,
                             **({"project":project} if verified else {}))
    except (TimeoutError,OSError):
        state,detail="uncertain","发送结果不明确，请核对原生聊天，未自动重试"
    with lib.connect(rid) as db:
        if state=="waiting" or (state=="uncertain" and side=="agy" and
                scalar(db,"SELECT state FROM outbox WHERE id=?",row["id"])=="fetched"):
            arrived(db,side,row["id"])
        # A very fast hook may have acknowledged this before the CLI returned.
        changed = db.execute("UPDATE outbox SET state=?,detail=?,updated=?,after=? "
                             "WHERE id=? AND state='sending'",
                             (state, detail, now(), now()+min(60, 2**min(row["tries"]+1, 6)), row["id"]))
        if not changed.rowcount or not valid(db,row):
            return {"id":row["id"],"state":scalar(db,"SELECT state FROM outbox WHERE id=?",row["id"]) or "expired",
                    "detail":"回执已被当前记录取代"}
        if row["reason"]=="smoke" and target_failed_resume(side,state,detail):
            schedule_resume(db,row)
        if state != "waiting" or row["tries"] == 0:
            emit(db, "bridge", "delivery", detail, task=row["task"],
                 detail={"id":row["id"],"target":side,"state":state})
    return {"id": row["id"], "state": state, "detail": detail}


def pending(db, side):
    return rows(db, "SELECT o.id,o.seq,o.task,o.rev,o.reason,o.state,o.target,o.depth,"
                "substr(e.text,1,1100) text FROM outbox o JOIN events e ON e.seq=o.seq "
                f"WHERE o.target=? AND o.state IN {OPEN} AND o.epoch=? AND (o.task='' OR EXISTS "
                "(SELECT 1 FROM tasks WHERE id=o.task AND rev=o.rev)) ORDER BY o.created LIMIT 101",
                side, get(db, "room")["epoch"])


def target_failed_resume(side,state,detail):
    return side=="codex" and state=="queued" and detail=="已排队，宿主未确认唤醒"


def schedule_resume(db, row):
    """Queue success is not delivery. One metadata-only wake per fresh queue item."""
    from .base import put
    if row["target"]=="codex":
        put(db,"resume:"+row["id"],{"due":now()+7,"tried":False})


def recover_queue(lib,rid,*,rpc_server=None,sleep=None,progress=None):
    """Consume a failed --resume without sending, cloning, or replaying the prompt."""
    from .base import put, Problem
    from .native import server, same_path
    import time
    sleep=sleep or time.sleep
    rpc_server=rpc_server or server
    with lib.connect(rid,False) as db:
        if get(db,"room")["state"]!="active":
            return
        candidates=rows(db,"SELECT * FROM outbox WHERE target='codex' AND state='queued' ORDER BY created")
        todo=[r for r in candidates if get(db,"resume:"+r["id"],{}).get("due",float("inf"))<=now() and
              not get(db,"resume:"+r["id"],{}).get("tried") and valid(db,r)]
        if not todo:
            return
    with lib.connect(rid) as db:
        peer=one(db,"SELECT session,root FROM peers WHERE side='codex'")
        pending_ids=[]
        for row in todo:
            key="resume:"+row["id"]
            q=one(db,"SELECT * FROM outbox WHERE id=?",row["id"])
            if q and q["state"]=="queued" and valid(db,q) and not get(db,key,{}).get("tried"):
                put(db,key,{"tried":True,"at":now()})
                pending_ids.append(q["id"])
        if not pending_ids:
            return
    uid=peer["session"]
    note="宿主仍未确认唤醒，请打开原聊天查看。没有重复发送。"
    try:
        with rpc_server(None) as rpc:
            thread=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
            if thread["id"]!=uid or thread.get("ephemeral") or (
                    peer["root"] and not same_path(thread["cwd"],peer["root"])):
                raise Problem("工作区或线程已变化，请在客户端核对。")
            with lib.connect(rid,False) as db:
                if not any(r["id"] in pending_ids and valid(db,r) for r in rows(
                        db,"SELECT * FROM outbox WHERE target='codex' AND state='queued'")):
                    return
            result=rpc.call("thread/resume",threadId=uid,excludeTurns=True)
            need(result["thread"]["id"]==uid,"未恢复指定线程。")
            # Keep the stdio connection until the host completes its own pending turn.
            # No turn/start, user input, or permission approval is generated here.
            active=False
            for _ in range(43200):
                if progress:
                    progress()
                sleep(1.5 if not active else 4)
                info=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
                state=(info.get("status") or {}).get("type")
                if state=="active":
                    active=True
                elif active or _>=7:
                    break
    except Exception as exc:
        if isinstance(exc,Problem):
            note=str(exc)
    with lib.connect(rid) as db:
        for oid in pending_ids:
            db.execute("UPDATE outbox SET detail=?,updated=? WHERE id=? AND state='queued'",(note,now(),oid))
    return len(pending_ids)

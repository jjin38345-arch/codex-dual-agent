"""Durable, generation-scoped outbox. Ambiguous sends are never auto-replayed."""
from __future__ import annotations

from .base import SIDES, get, need, now, one, rows, scalar, token
from .store import emit
from .adapters import send_native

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
    recent = scalar(db, "SELECT count(*) FROM outbox WHERE target=? AND created>?", target, now()-60)
    need(recent < 15, "一分钟内的协作通知过多，请合并任务后继续")
    db.execute("INSERT INTO outbox(id,dedupe,target,task,rev,epoch,seq,reason,state,detail,created,updated,parent,depth)"
               " VALUES(?,?,?,?,?,?,?,?,'waiting','等待投递',?,?,?,?)",
               (oid, key, target, task, rev, meta["epoch"], seq, reason, now(), now(), parent, depth))
    return oid


def invalidate(db, task=None):
    clause = " AND task=?" if task else ""
    args = (task,) if task else ()
    db.execute(f"UPDATE outbox SET state='expired',updated=?,detail='版本已失效' WHERE state IN {OPEN}" + clause,
               (now(), *args))
    db.execute("UPDATE files SET state='released',expires=0 WHERE state='claimed'" + clause, args)


def valid(db, row):
    room = get(db, "room")
    return (room["state"] == "active" and room["epoch"] == row["epoch"] and
            (not row["task"] or scalar(db, "SELECT rev FROM tasks WHERE id=?", row["task"]) == row["rev"]))


def notice(row):
    prefix = f"[CDA4:{row['id']}] "
    if row["reason"] == "smoke":
        return prefix + "Dual plugin TEST only. No tools or files. Reply exactly CDA4-ACK-" + row["id"][:6]
    # Fixed ASCII, no user-supplied text and no credentials in the native dispatch.
    return (prefix + "Paired agent notification. Use room_context with notice " + row["id"] +
            " in this chat. Read only if the room is active. No new permissions. "
            "If the tool is unavailable stop and report plugin offline. Do not echo or forward this notice.")


def take(lib, rid, side):
    with lib.connect(rid) as db:
        if get(db, "room")["state"] != "active":
            return
        db.execute("UPDATE outbox SET state='uncertain',updated=?,detail='进程中断，需核对回执' "
                   "WHERE state='sending' AND updated<?", (now(), now()-45))
        row = one(db, "SELECT * FROM outbox WHERE target=? AND state='waiting' AND after<=? "
                  "ORDER BY created LIMIT 1", side, now())
        if not row:
            return
        if not valid(db, row):
            db.execute("UPDATE outbox SET state='expired',updated=? WHERE id=?", (now(), row["id"]))
            return
        row["session"] = scalar(db, "SELECT session FROM peers WHERE side=?", side)
        db.execute("UPDATE outbox SET state='sending',detail='正在请求宿主',updated=?,tries=tries+1 WHERE id=?",
                   (now(), row["id"]))
        return row


def deliver(lib, rid, side, *, sidecar=False, send=send_native):
    if side == "agy" and not sidecar:
        return
    row = take(lib, rid, side)
    if not row:
        return
    with lib.connect(rid, False) as db:
        if not valid(db, row):
            return
    state, detail = send(side, row["session"], notice(row), sidecar=sidecar)
    with lib.connect(rid) as db:
        # A very fast hook may have acknowledged this before the CLI returned.
        changed = db.execute("UPDATE outbox SET state=?,detail=?,updated=?,after=? "
                             "WHERE id=? AND state='sending'",
                             (state, detail, now(), now()+min(60, 2**min(row["tries"]+1, 6)), row["id"]))
        if changed.rowcount and valid(db,row) and target_failed_resume(side,state,detail):
            schedule_resume(db,row)
        if changed.rowcount and valid(db, row) and (state != "waiting" or row["tries"] == 0):
            emit(db, "bridge", "delivery", detail, task=row["task"],
                 detail={"id":row["id"],"target":side,"state":state})
    return {"id": row["id"], "state": state, "detail": detail}


def pending(db, side):
    return rows(db, "SELECT o.id,o.seq,o.task,o.rev,o.reason,o.state,o.target,o.depth,"
                "substr(e.text,1,1100) text FROM outbox o JOIN events e ON e.seq=o.seq "
                f"WHERE o.target=? AND o.state IN {OPEN} AND o.epoch=? ORDER BY o.created LIMIT 15",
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

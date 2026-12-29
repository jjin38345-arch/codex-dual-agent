"""Local-only evidence of work. A connection, poll or heartbeat never extends a lease."""
from __future__ import annotations

from datetime import datetime

from .base import SIDES, dumps, fingerprint, get, now, one, put, rows, scalar
from .files import LEASE

# The host checks roughly every 35 s. Only work in the last half-lease is fresh.
FRESH = LEASE / 2
AGY_WORK = {"read_file", "run_command", "command_status", "view_file", "list_dir",
            "write_to_file", "edit_file", "write_file", "replace_file_content",
            "multi_replace_file_content", "grep_search", "find_by_name"}


def running_step(db, side):
    """An orchestration parent is not a second executing step. Never guess among siblings."""
    tasks = rows(db, "SELECT t.id,t.rev FROM tasks t WHERE t.owner=? AND t.stage='running' "
                 "AND coalesce(nullif(t.parent,''),t.id) NOT IN (SELECT value FROM json_each(?)) "
                 "AND (t.parent='' OR EXISTS(SELECT 1 FROM tasks p WHERE p.id=t.parent AND p.stage='running')) "
                 "AND (t.parent!='' OR NOT coalesce(json_extract(t.spec,'$.auto'),0) "
                 "OR json_extract(t.spec,'$.integrating')) "
                 "AND NOT EXISTS(SELECT 1 FROM tasks s WHERE s.parent=t.id AND s.stage='running') LIMIT 2", side,
                 dumps(get(db,"room").get("pausedTasks",[])))
    return tasks[0] if len(tasks)==1 else None


def stop(db, side):
    if get(db,"work:"+side):
        put(db,"work:"+side,{})


def boundary(db, side, raw, at, *, ended=False):
    """Store a one-way turn key, never a prompt. Ignore retried or out-of-order edges."""
    key="workTurn:"+side
    old=get(db,key,{})
    turn=fingerprint(str(raw)) if raw else ""
    if at<old.get("at",0) or (turn and old.get("turn")==turn and (old.get("ended") or not ended)):
        return
    if ended and turn and old.get("turn") and old["turn"]!=turn:
        return
    work=get(db,"work:"+side,{})
    if work and at>=work["since"]:
        stop(db,side)
    put(db,key,{"turn":turn,"at":at,"ended":ended})


def bind(db, side, task, *, recovered=False):
    """Bind only on an explicit start/claim or real recovery. Reads are never evidence."""
    meta=get(db,"room")
    step=running_step(db,side)
    if (not step or step["id"]!=task or meta["state"]!="active" or get(db,"solo:"+side)):
        stop(db,side)
        return
    key="work:"+side
    old=get(db,key,{})
    stamp=now()
    if recovered and (old.get("task"),old.get("rev"),old.get("epoch"))==(task,step["rev"],meta["epoch"]):
        return
    edge=get(db,"workTurn:"+side,{})
    turn=edge.get("turn","") if not edge.get("ended") else ""
    put(db,key,{"task":task,"rev":step["rev"],"epoch":meta["epoch"],"turn":turn,
                "since":stamp,"at":0 if recovered else stamp})


def scope(db, side):
    work=get(db,"work:"+side,{})
    if not work:
        return
    meta=get(db,"room")
    if (meta["state"]=="active" and work["epoch"]==meta["epoch"] and not get(db,"solo:"+side)
            and running_step(db,side)=={"id":work["task"],"rev":work["rev"]}):
        return work


def active(db, side):
    work=scope(db,side)
    if not work or not work["at"] or not 0<=now()-work["at"]<=FRESH:
        return
    p=get(db,"presence:"+side,{})
    if p.get("state")=="busy":
        return work


def event_time(value):
    # The display parser intentionally falls back to now(). Activity must never do so.
    try:
        if type(value) in (int,float):
            at=value/1000 if value>1e11 else value
        elif isinstance(value,str):
            at=datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()
        else:
            return
        if 0<=now()-at<=LEASE:
            return at
    except (ValueError, OverflowError, OSError):
        return


def sample(side, row, seq):
    """Inspect type, time, turn and visible message reference only. Never retain raw tool data."""
    if side=="codex":
        if row.get("type")!="event_msg":
            return
        p=row.get("payload") or {}
        kind=p.get("type")
        turn=p.get("turn_id")
        if not turn or not isinstance(turn,str):
            return
        if kind not in ("task_started","task_complete","turn_aborted","item_completed"):
            return
        at=event_time(row.get("timestamp"))
        if not at:
            return
        if kind in ("task_started","task_complete","turn_aborted"):
            return at,"begin" if kind=="task_started" else "end",turn,None
        item=p.get("item") or {}
        typ=item.get("type")
        if typ=="AgentMessage" and item.get("phase")=="commentary" and seq:
            return at,"work",turn,seq
        if item.get("status")!="completed":
            return
        if typ in ("CommandExecution","FileChange"):
            return at,"work",turn,None
        if typ=="McpToolCall":
            name=str(item.get("server") or "").lower().replace("-","_")
            if name and "dual_room" not in name and "dual_agent" not in name and not str(item.get("tool","")).startswith("room_"):
                return at,"work",turn,None
    elif row.get("type")=="USER_INPUT" and row.get("source") in ("USER_EXPLICIT","USER"):
        at=event_time(row.get("created_at"))
        if at:
            return at,"input","",None
    elif row.get("source")=="MODEL" and row.get("type")=="PLANNER_RESPONSE" and row.get("status")=="DONE":
        at=event_time(row.get("created_at"))
        calls=row.get("tool_calls") or []
        if not at or not isinstance(calls,list):
            return
        if calls and not any(isinstance(c,dict) and isinstance(c.get("name"),str) and c["name"] in AGY_WORK for c in calls):
            return
        if seq or calls:
            return at,"work","",seq if "content" not in (row.get("truncated_fields") or []) else None


def record(db,side,samples,previous_seq):
    """Called only on verified new tails. Nothing here sends, marks as read or changes a task."""
    from .presence import observe
    changed=False
    for at,kind,turn,seq in sorted(samples,key=lambda x:x[0]):
        if kind=="input":
            work=get(db,"work:"+side,{})
            if work and at>work["since"]:
                stop(db,side)
            continue
        if kind!="work":
            boundary(db,side,turn,at,ended=kind=="end")
            continue
        work=scope(db,side)
        if not work or at<max(work["since"],work["at"]):
            continue
        p=get(db,"presence:"+side,{})
        if p.get("state")!="busy":
            continue
        if turn:
            key=fingerprint(turn)
            if work["turn"] and key!=work["turn"]:
                continue
            work["turn"]=key
        work["at"]=at
        put(db,"work:"+side,work)
        observe(db,side,"busy","execution",at)
        # An API import can win the insert in this same sync. Only a live tail can
        # identify the visible update. Keep the event itself archived and unprivileged.
        if not seq or not scalar(db,"SELECT 1 FROM events WHERE seq=? AND current=1 AND source=? "
                     "AND kind='assistant' AND (seq>? OR NOT coalesce(json_extract(detail,'$.archive'),0)) "
                     "AND NOT coalesce(json_extract(detail,'$.partial'),0)",seq,side,previous_seq):
            continue
        ref="visible:"+work["task"]
        prev=get(db,ref,{})
        if at>prev.get("at",0) or (at==prev.get("at") and seq>prev.get("seq",0)):
            put(db,ref,{"seq":seq,"at":at,"rev":work["rev"],"epoch":work["epoch"],"source":side})
            changed=True
    return changed


def pause(db,epoch):
    """Carry only visible pointers across this pause's revision bump, never an activity grant."""
    for side in SIDES:
        stop(db,side)
    for task in rows(db,"SELECT id,owner,rev FROM tasks WHERE stage='running'"):
        key="visible:"+task["id"]
        ref=get(db,key,{})
        if (ref.get("epoch")==epoch and ref.get("rev")==task["rev"] and ref.get("source")==task["owner"]):
            put(db,key,{**ref,"epoch":epoch+1,"rev":task["rev"]+1,"paused":True})


def progress(db, task, *, children=False):
    """A pointer to an existing visible update, never an approval, result or independent review."""
    query="SELECT id,owner,rev FROM tasks WHERE stage='running' AND "
    select="(id=? OR parent=?)" if children else "id=?"
    candidates=rows(db,query+select,*([task,task] if children else [task]))
    best=None
    for t in candidates:
        ref=get(db,"visible:"+t["id"],{})
        if (ref.get("epoch")!=get(db,"room")["epoch"] or ref.get("rev")!=t["rev"]
                or ref.get("source")!=t["owner"]):
            continue
        entry=one(db,"SELECT seq,at,source,substr(text,1,420) text FROM events WHERE seq=? "
                  "AND source=? AND kind='assistant' AND current=1",ref["seq"],t["owner"])
        if entry and (not best or entry["at"]>best["at"]):
            best={**entry,"beforePause":bool(ref.get("paused"))}
    return best

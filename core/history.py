"""Incremental import. Only selected message fields enter the shared store."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading
from contextlib import closing
from . import adapters, background, capabilities, volumes
from .base import (Problem, dumps, get, need, now, one, put, rows, scalar, scrub, timestamp)
from .store import emit, current_seq

_MARKER = re.compile(r"\[CDA4:([a-f0-9]{24})\]")
_LOCKS = {}


def accept(db, side, ref, *, receipt=False):
    row = one(db, "SELECT * FROM outbox WHERE id=? AND target=?", ref, side)
    meta = get(db, "room")
    if not row or meta["state"] != "active" or row["epoch"] != meta["epoch"]:
        return False
    from .delivery import arrived
    arrived(db,side,ref)
    if row["task"] and scalar(db, "SELECT rev FROM tasks WHERE id=?", row["task"]) != row["rev"]:
        return False
    if row["state"] in ("sending", "queued", "uncertain"):
        db.execute("UPDATE outbox SET state='received',updated=?,detail=? WHERE id=?",
                   (now(), "目标插件已获取任务" if receipt else "目标会话已出现通知", ref))
        emit(db, side, "receipt", "已接收协作通知", task=row["task"], origin="receipt/" + ref)
    return row["state"] not in ("expired", "waiting")


def ingest(db, side, record, *, full=True, via="log", partial=False, archive=False, immutable=False):
    if not record:
        return
    role, text, origin, at = record
    if not text:
        return
    marker = _MARKER.match(text.lstrip())
    if marker and role == "user":
        if not archive:
            accept(db, side, marker[1])
        return
    if text.lstrip().startswith(("[CDA4-CONTEXT]", "[CDA4:")):
        return
    if role == "user" and re.match(r"\s*\[TASK-ID:", text, re.I):
        role = "legacy"
    previous = one(db,"SELECT seq,at,text,detail FROM events WHERE source=? AND origin=? AND current=1",side,origin)
    if previous and side=="codex":
        prior=json.loads(previous["detail"])
        if immutable and (at<=previous["at"] or previous["text"]==scrub(text)):
            return previous["seq"]
        if prior.get("via")=="App Server" and via=="rollout" and previous["text"]==scrub(text):
            db.execute("UPDATE events SET at=?,detail=? WHERE seq=?",
                       (at,dumps({**prior,"via":"rollout"}),previous["seq"]))
        # Older exports of an already edited message must not supersede the newer revision.
        if via in ("App Server","rollout") and prior.get("via")=="rollout" and at<previous["at"]:
            return
    return emit(db, side, role, text, origin=origin, at=at,
         detail={"full": full, "via": via, "partial": partial, "archive":archive})


def evidence(db, path, row):
    step = row.get("step_index")
    if type(step) is not int or step < 0 or row.get("type") != "GENERIC":
        return
    if "output.txt" not in str(row.get("content", "")) or "saved to:" not in str(row.get("content", "")):
        return
    f = path.parent.parent / "steps" / str(step) / "output.txt"
    if f.resolve() != f or not f.is_file() or f.stat().st_size > 32 * 1024 * 1024:
        return
    key = "agy-step-" + str(step)
    if scalar(db, "SELECT id FROM evidence WHERE id=?", key):
        return
    digest = hashlib.sha256(f.read_bytes()).hexdigest()
    db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
               (key, "agy", "step/" + str(step), str(f), f.stat().st_size, digest, "tool-reference"))


def evidence_info(db, key):
    row = one(db, "SELECT * FROM evidence WHERE id=?", key)
    need(row, "未找到证据")
    path = Path(row["path"])
    valid = (path.is_file() and path.resolve() == path and path.stat().st_size == row["size"]
             and hashlib.sha256(path.read_bytes()).hexdigest() == row["hash"])
    # A raw tool trace can contain internal annotations or credentials.
    return {k: v for k, v in row.items() if k != "path"} | {"verified": valid}


def marker(f, offset):
    f.seek(max(0, offset - 256))
    return hashlib.sha256(f.read(min(offset, 256))).hexdigest()


def scan(db, side, path, profile, *, archive=False, activity=None, samples=None):
    is_agy = side == "agy"
    full = not is_agy or path.name == "transcript_full.jsonl"
    old = one(db, "SELECT * FROM cursors WHERE path=?", str(path))
    pos, count, last, gaps = 0, 0, -1, []
    need(path.resolve()==path and path.stat().st_nlink==1,"日志位置发生变化")
    with path.open("rb") as f:
        if not is_agy:
            session=scalar(db,"SELECT session FROM peers WHERE side='codex'")
            need(volumes.header(f)==session,"日志会话编号不匹配")
            project=scalar(db,"SELECT root FROM peers WHERE side='codex'")
        if old and old["offset"] <= path.stat().st_size and marker(f, old["offset"]) == old["mark"]:
            pos, count, last = old["offset"], old["line"], old["last_step"]
            gaps = json.loads(old["gaps"])
        f.seek(pos)
        history_only = archive or pos==0
        while True:
            raw = f.readline()
            if not raw:
                break
            try:
                row = json.loads(raw)
                if not isinstance(row, dict):
                    raise ValueError
            except (ValueError, UnicodeError):
                if not raw.endswith(b"\n"):
                    break
                count += 1
                pos = f.tell()
                if len(gaps) < 100:
                    gaps.append("无法解析第 " + str(count) + " 行")
                continue
            count += 1
            pos = f.tell()
            if is_agy:
                step = row.get("step_index")
                if isinstance(step, int):
                    if last >= 0 and step > last + 1 and len(gaps) < 100:
                        gaps.append([last + 1, step - 1])
                    if step <= last:
                        gaps = [g for g in gaps if not isinstance(g, list) or not g[0] <= step <= g[1]] + [
                            interval for g in gaps if isinstance(g, list) and g[0] <= step <= g[1]
                            for interval in ([g[0], step-1], [step+1, g[1]]) if interval[0] <= interval[1]]
                    last = max(last, step)
                if row.get("model"):
                    profile["model"] = str(row["model"])[:140]
                partial = "content" in (row.get("truncated_fields") or [])
                if not history_only and row.get("type")=="SYSTEM_MESSAGE":
                    # Native agentapi posts the notification as a system event. Keep only
                    # the known receipt ID; never archive or expose that event's content.
                    match=_MARKER.search(str(row.get("content","")))
                    if match:
                        accept(db,"agy",match[1])
                seq=ingest(db, side, adapters.agy_record(row, count), full=full and not partial, partial=partial,
                       via=path.name,archive=history_only)
                evidence(db, path, row)
            else:
                if row.get("type") == "session_meta":
                    session = scalar(db, "SELECT session FROM peers WHERE side='codex'")
                    need(row["payload"].get("id", session) == session, "日志会话编号不匹配")
                if row.get("type") == "turn_context":
                    p = row.get("payload", {})
                    profile["at"]=capabilities.context_time(row)
                    profile["workspace"]=capabilities.scope(row,session,project)
                    profile.update({"model": p.get("model"), "policy": p.get("sandbox_policy"),
                                    "effort": p.get("effort")})
                if activity is not None and row.get("type")=="event_msg":
                    typ=(row.get("payload") or {}).get("type")
                    if typ in ("task_started","task_complete","turn_aborted") and row.get("timestamp"):
                        at=timestamp(row["timestamp"])
                        if activity.get("at",0)<at:
                            activity.update(at=at,state="busy" if typ=="task_started" else "idle")
                seq=ingest(db,side,adapters.codex_record(row,count),via="rollout",archive=history_only)
            if not history_only and samples is not None:
                event=background.sample(side,row,seq)
                if event:
                    samples.append(event)
        db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,?,?,?,?)",
                   (str(path), pos, marker(f, pos), count, last, dumps(gaps)))
    return gaps


def import_pages(db, pages):
    session=scalar(db,"SELECT session FROM peers WHERE side='codex'")
    cursor = None
    step = 0
    for page in pages:
        need(isinstance(page,dict) and page.get("threadId",session)==session
             and isinstance(page.get("data"),list),"宿主历史页身份或格式不匹配")
        for turn in page.get("data", []):
            need(isinstance(turn,dict) and turn.get("threadId",session)==session and
                 isinstance(turn.get("items"),list),"宿主回合身份或格式不匹配")
            for i, item in enumerate(turn.get("items", [])):
                step += 1
                when = item.get("createdAt") or turn.get("startedAt") or turn.get("completedAt")
                ingest(db, "codex", adapters.visible_item(item, when, f"{turn.get('id', step)}-{i}", turn.get("id")),
                       via="App Server",archive=True)
        cursor = page.get("backwardsCursor") or cursor
    if cursor:
        put(db, "api_cursor", cursor)


def file_signature(paths):
    result=[]
    for p in paths:
        st=p.stat()
        result.append([str(p),st.st_size,st.st_mtime_ns])
    return result


def unchanged(hint,root):
    """Fast negative check for one background worker. Never used to authorize an operation."""
    if not hint or hint["root"]!=root or not 0<=hint["until"]-now()<=30:
        return False
    try:
        return file_signature(hint["paths"])==hint["signature"]
    except OSError:
        return False


def sync(lib, rid, side, *, force=False, native=True, from_hook=False, archive=False, hint=None):
    """Network-free. RPC runs outside transactions and only on initial attach / explicit refresh."""
    lock = _LOCKS.setdefault((rid, side), threading.Lock())
    if not lock.acquire(blocking=False):
        return {"busy": True}
    try:
        with lib.connect(rid, False) as db:
            room = get(db, "room")
            if room["state"] != "active" and not (archive and room["state"]=="staged"):
                return {"state": room["state"]}
            peer = one(db, "SELECT * FROM peers WHERE side=?", side)
            paths = [Path(p) for p in get(db, side + ":paths", [])]
            last_discovery = get(db, side + ":discover", 0)
            signature = get(db, side + ":sig", [])
            cursor = get(db, "api_cursor")
            api_at = get(db, "api_at", 0)
            coverage=get(db,side+":volumes",{}) or {}
            upgrade = not coverage
            # Old clients stored only writable_roots and may already be at EOF.
            migrate=(side=="codex" and not archive and not from_hook and not upgrade and
                     peer["root"] and not get(db,capabilities.SCOPE) and
                     "roots" in json.loads(peer["profile"]))
            previous = get(db,"api_signature",[])
        discovered = force or upgrade or now() - last_discovery > 30 or not all(p.is_file() for p in paths)
        if discovered:
            paths = adapters.history_paths(side, peer["session"])
        sig = file_signature(paths)
        migrated=capabilities.recent(peer["session"],peer["root"],paths) if migrate else None
        use_api = side == "codex" and native and not from_hook and (
            force or not api_at or ((not paths or previous!=sig) and now()-api_at>120))
        def remember():
            if hint is not None:
                hint.update(paths=paths,signature=sig,root=lib.root,
                            until=now()+28 if discovered else min(now()+28,last_discovery+30))

        if (not force and not upgrade and not migrated and sig==signature and not use_api and
                (not discovered or coverage.get("verified")==coverage.get("found")==len(paths))):
            if discovered:
                with lib.connect(rid) as db:
                    fresh=get(db,"room")
                    if fresh["epoch"]!=room["epoch"] or fresh["state"]!=room["state"]:
                        return {"state":fresh["state"]}
                    put(db,side+":discover",now())
            remember()
            return {"unchanged": True}
        # Never decompress an immutable segment on the synchronous host hook.
        archived=[p for p in paths if side=="codex" and volumes.compressed(p)]
        prepared={}
        if archived:
            with lib.connect(rid,False) as db:
                old={row["path"]:row for row in rows(db,"SELECT * FROM cursors WHERE mark LIKE 'compressed-%'")}
            for path in archived:
                try:
                    cache=old.get(str(path))
                    if from_hook and (not cache or cache["mark"]!=volumes.signature(path,peer["session"])):
                        raise Problem("等待后台核验压缩分卷")
                    prepared[path]=volumes.prepare(path,peer["session"],cache)
                except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
                    prepared[path]=exc if isinstance(exc,Problem) else Problem(volumes.CORRUPT)
        pages, fallback = [], ""
        if use_api:
            try:
                with closing(adapters.native_turns(peer["session"], cursor)) as stream:
                    pages = list(stream)
            except (Problem, OSError, ValueError, KeyError, RuntimeError):
                fallback = "官方读取接口未就绪，已切换至本地记录" if paths else "官方读取接口未就绪"
        with lib.connect(rid) as db:
            fresh = get(db, "room")
            if fresh["state"] != room["state"] or fresh["epoch"] != room["epoch"]:
                return {"state": fresh["state"]}
            if discovered:
                put(db, side + ":discover", now())
                put(db, side + ":paths", [str(p) for p in paths])
            if use_api:
                put(db, "api_at", now())
                put(db, "api_fallback", fallback)
                put(db, "api_signature",sig if not fallback else [])
            before = current_seq(db)
            profile = {}
            if pages:
                db.execute("SAVEPOINT host_pages")
                try:
                    import_pages(db, pages)
                except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
                    db.execute("ROLLBACK TO host_pages")
                    pages=[]
                    put(db,"api_fallback","宿主历史未通过核验，已保留本地记录")
                    put(db,"api_signature",[])
                finally:
                    db.execute("RELEASE host_pages")
            gaps = []
            problems = []
            verified=0
            activity={}
            samples=[]
            for idx,p in enumerate(paths):
                db.execute("SAVEPOINT volume")
                try:
                    volume={}
                    events={}
                    tail=[]
                    if p in prepared:
                        if isinstance(prepared[p],Problem):
                            raise prepared[p]
                        missing=volumes.merge(db,p,peer["session"],prepared[p])
                    else:
                        missing=scan(db,side,p,volume,archive=archive or upgrade,activity=events,samples=tail)
                except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
                    db.execute("ROLLBACK TO volume")
                    db.execute("RELEASE volume")
                    if len(paths)==1 and p not in prepared and isinstance(exc,Problem):
                        raise
                    reason=str(exc) if isinstance(exc,Problem) else "无法核验，已跳过"
                    problems.append(reason)
                    gaps.append(f"分卷 {idx+1} {reason}")
                    continue
                db.execute("RELEASE volume")
                samples.extend(tail)
                verified+=1
                if side!="codex" or volume.get("at",0)>=profile.get("at",0):
                    profile.update(volume)
                if events.get("at",0)>activity.get("at",0):
                    activity=events
                if idx == 0 or side == "codex":
                    gaps.extend(missing)
            put(db,side+":volumes",{"found":len(paths),"verified":verified,"compressed":len(archived)})
            changed=background.record(db,side,samples,before) if samples else False
            if activity:
                if activity["at"]>=get(db,"observed:"+side,{}).get("at",0):
                    put(db,"observed:"+side,activity)
                if not archive and not upgrade:
                    from .presence import observe
                    observe(db,side,activity["state"],"rollout",activity["at"])
            if not archive and migrated:
                capabilities.remember(db,migrated)
            if (side=="codex" and not archive and profile.get("workspace") and
                profile["at"]>=(capabilities.current(db) or {}).get("at",0)):
                capabilities.remember(db,profile["workspace"])
            if (profile.get("model") and not archive and not (upgrade and peer["model"])
                    and (side!="codex" or profile.get("at",0)>=(capabilities.current(db) or {}).get("at",0))):
                prev = json.loads(scalar(db,"SELECT profile FROM peers WHERE side=?",side))
                info = adapters.model_profile(side, profile["model"], profile.get("effort"), profile.get("policy"), prev)
                db.execute("UPDATE peers SET profile=?,model=? WHERE side=?",
                           (dumps(info), profile["model"], side))
            put(db, side + ":sig", [] if from_hook and problems else sig)
            adapter = ("完整日志 + 增量" if any(p.name == "transcript_full.jsonl" for p in paths) else "短日志") if side == "agy" else (
                "本地 rollout" if get(db,"api_fallback") or not get(db,"api_at") else "App Server + 本地增量")
            problem = get(db, "api_fallback", "") if side == "codex" else ""
            if paths and verified<len(paths):
                problem="部分日志尚未核验，已保留原记录。"+(problems[0] if problems else "")
            if not paths and not pages:
                problem = "未找到可读的已配对聊天，等待客户端"
                adapter = "等待连接"
            if side == "agy" and paths:
                partial = scalar(db, "SELECT count(*) FROM events WHERE source='agy' AND current=1 "
                                 "AND detail LIKE '%\"partial\":true%'")
                if partial:
                    gaps.append(f"{partial} 条正文仍被截断")
            count = scalar(db, "SELECT count(*) FROM events WHERE source=? AND current=1 AND "
                           "kind IN ('user','assistant','legacy')", side)
            latest=scalar(db,"SELECT MAX(at) FROM events WHERE current=1 AND source=? AND kind IN ('user','assistant')",side)
            put(db,side+":lastVisible",latest or 0)
            db.execute("UPDATE peers SET synced=?,last_sync=?,adapter=?,problem=?,gaps=? WHERE side=?",
                       (count, now(), adapter, problem, dumps(gaps), side))
            result={"count":count,"added":current_seq(db)-before,"gaps":gaps,"adapter":adapter,"problem":problem}
        if changed:
            from .context import checkpoint
            checkpoint(lib,rid)
        remember()
        return result
    finally:
        lock.release()

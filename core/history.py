"""Incremental import. Only selected message fields enter the shared store."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading
from contextlib import closing
from . import adapters
from .base import (Problem, dumps, get, need, now, one, put, rows, scalar, scrub, timestamp)
from .store import emit, current_seq

_MARKER = re.compile(r"\[CDA4:([a-f0-9]{24})\]")
_LOCKS = {}


def accept(db, side, ref, *, receipt=False):
    row = one(db, "SELECT * FROM outbox WHERE id=? AND target=?", ref, side)
    meta = get(db, "room")
    if not row or meta["state"] != "active" or row["epoch"] != meta["epoch"]:
        return False
    if row["task"] and scalar(db, "SELECT rev FROM tasks WHERE id=?", row["task"]) != row["rev"]:
        return False
    if row["state"] in ("sending", "queued", "uncertain"):
        db.execute("UPDATE outbox SET state='received',updated=?,detail=? WHERE id=?",
                   (now(), "目标插件已获取任务" if receipt else "目标会话已出现通知", ref))
        emit(db, side, "receipt", "已接收协作通知", task=row["task"], origin="receipt/" + ref)
    return row["state"] not in ("expired", "waiting")


def ingest(db, side, record, *, full=True, via="log", partial=False):
    if not record:
        return
    role, text, origin, at = record
    if not text:
        return
    marker = _MARKER.search(text)
    if marker and role == "user":
        accept(db, side, marker[1])
        return
    if text.lstrip().startswith(("[CDA4-CONTEXT]", "[CDA4:")):
        return
    if role == "user" and re.match(r"\s*\[TASK-ID:", text, re.I):
        role = "legacy"
    emit(db, side, role, text, origin=origin, at=at,
         detail={"full": full, "via": via, "partial": partial})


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


def scan(db, side, path, profile):
    is_agy = side == "agy"
    full = not is_agy or path.name == "transcript_full.jsonl"
    old = one(db, "SELECT * FROM cursors WHERE path=?", str(path))
    pos, count, last, gaps = 0, 0, -1, []
    with path.open("rb") as f:
        if old and old["offset"] <= path.stat().st_size and marker(f, old["offset"]) == old["mark"]:
            pos, count, last = old["offset"], old["line"], old["last_step"]
            gaps = json.loads(old["gaps"])
        f.seek(pos)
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
                if row.get("type")=="SYSTEM_MESSAGE":
                    # Native agentapi posts the notification as a system event. Keep only
                    # the known receipt ID; never archive or expose that event's content.
                    match=_MARKER.search(str(row.get("content","")))
                    if match:
                        accept(db,"agy",match[1])
                ingest(db, side, adapters.agy_record(row, count), full=full and not partial, partial=partial,
                       via=path.name)
                evidence(db, path, row)
            else:
                if row.get("type") == "session_meta":
                    session = scalar(db, "SELECT session FROM peers WHERE side='codex'")
                    need(row["payload"].get("id", session) == session, "日志会话编号不匹配")
                if row.get("type") == "turn_context":
                    p = row.get("payload", {})
                    profile.update({"model": p.get("model"), "policy": p.get("sandbox_policy"),
                                    "effort": p.get("effort")})
                ingest(db, side, adapters.codex_record(row, count), via="rollout")
        db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,?,?,?,?)",
                   (str(path), pos, marker(f, pos), count, last, dumps(gaps)))
    return gaps


def import_pages(db, pages):
    cursor = None
    step = 0
    for page in pages:
        for turn in page.get("data", []):
            for i, item in enumerate(turn.get("items", [])):
                step += 1
                when = item.get("createdAt") or turn.get("startedAt") or turn.get("completedAt")
                ingest(db, "codex", adapters.visible_item(item, when, f"{turn.get('id', step)}-{i}", turn.get("id")),
                       via="App Server")
        cursor = page.get("backwardsCursor") or cursor
    if cursor:
        put(db, "api_cursor", cursor)


def file_signature(paths):
    return [[str(p), p.stat().st_size, p.stat().st_mtime_ns] for p in paths]


def sync(lib, rid, side, *, force=False, native=True, from_hook=False):
    """Network-free. RPC runs outside transactions and only on initial attach / explicit refresh."""
    lock = _LOCKS.setdefault((rid, side), threading.Lock())
    if not lock.acquire(blocking=False):
        return {"busy": True}
    try:
        with lib.connect(rid, False) as db:
            room = get(db, "room")
            if room["state"] != "active":
                return {"state": room["state"]}
            peer = one(db, "SELECT * FROM peers WHERE side=?", side)
            paths = [Path(p) for p in get(db, side + ":paths", [])]
            last_discovery = get(db, side + ":discover", 0)
            signature = get(db, side + ":sig", [])
            cursor = get(db, "api_cursor")
            api_at = get(db, "api_at", 0)
        discovered = force or now() - last_discovery > 60 or not all(p.is_file() for p in paths)
        if discovered:
            paths = adapters.history_paths(side, peer["session"])
        sig = file_signature(paths)
        use_api = side == "codex" and native and not from_hook and (
            force or not api_at or (not paths and now() - api_at > 30))
        if not force and sig == signature and not discovered and not use_api:
            return {"unchanged": True}
        pages, fallback = [], ""
        if use_api:
            try:
                with closing(adapters.native_turns(peer["session"], cursor)) as stream:
                    pages = list(stream)
            except (Problem, OSError, ValueError, KeyError, RuntimeError):
                fallback = "官方读取接口未就绪，已切换至本地记录" if paths else "官方读取接口未就绪"
        with lib.connect(rid) as db:
            fresh = get(db, "room")
            if fresh["state"] != "active" or fresh["epoch"] != room["epoch"]:
                return {"state": fresh["state"]}
            if discovered:
                put(db, side + ":discover", now())
                put(db, side + ":paths", [str(p) for p in paths])
            if use_api:
                put(db, "api_at", now())
                put(db, "api_fallback", fallback)
            before = current_seq(db)
            profile = {}
            if pages:
                import_pages(db, pages)
            gaps = []
            for idx, p in enumerate(paths):
                missing = scan(db, side, p, profile)
                if idx == 0 or side == "codex":
                    gaps.extend(missing)
            if profile.get("model"):
                prev = json.loads(peer["profile"])
                info = adapters.model_profile(side, profile["model"], profile.get("effort"), profile.get("policy"), prev)
                db.execute("UPDATE peers SET profile=?,model=? WHERE side=?",
                           (dumps(info), profile["model"], side))
            put(db, side + ":sig", sig)
            adapter = ("完整日志 + 增量" if any(p.name == "transcript_full.jsonl" for p in paths) else "短日志") if side == "agy" else (
                "本地 rollout" if get(db,"api_fallback") or not get(db,"api_at") else "App Server + 本地增量")
            problem = get(db, "api_fallback", "") if side == "codex" else ""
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
            db.execute("UPDATE peers SET synced=?,last_sync=?,adapter=?,problem=?,gaps=? WHERE side=?",
                       (count, now(), adapter, problem, dumps(gaps), side))
            return {"count": count, "added": current_seq(db)-before, "gaps": gaps, "adapter": adapter,
                    "problem": problem}
    finally:
        lock.release()

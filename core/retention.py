"""Offline, manifest-bound retirement of explicitly removed versions.

Not exposed to model tools, the scheduler, or the panel. An operator must
supply an independently approved list. Normal storage compaction never calls
this code, even when a project file cannot be found.
"""
from contextlib import closing, contextmanager
from pathlib import Path
import os
import shutil
import sqlite3

from . import backups as b
from .base import (SIDES, atomic, dumps, fingerprint, get, home, need, now, put,
                   read_json, scalar)
from .files import checked, digest, relative
from .host import owner
from .spaces import regular
from .storage import SHA, _context, _plain, _reservations, blob
from .upgrade import patch_in_use


def _validate(items):
    need(items and isinstance(items, list), "需要逐项批准的清单")
    for item in items:
        need(set(item) == {"path", "hash", "bytes", "versions"} and
             relative(item["path"]) == item["path"] and SHA.fullmatch(item["hash"]) and
             type(item["bytes"]) is int and item["bytes"] > 0 and
             item["versions"] and all(type(i) is int for i in item["versions"]), "清单条目无效")
    need(len({x["path"].casefold() for x in items}) == len({x["hash"] for x in items}) == len(items),
         "清单含重复或共享内容，请单独复核")


def _refs(db, rid, items, *, live=False):
    """Check all uses, including previous owners, mirrors and expired reservations."""
    need(get(db, "room")["id"] == rid and not get(db, "pendingEdit"), "配对有变化")
    ctx = _context(db, False)
    hs = {x["hash"] for x in items}
    need(not hs.intersection(ctx["protected"]), "待发布或编辑依赖该内容")
    for x in items:
        rel, h = x["path"], x["hash"]
        refs = ctx["refs"].get(h, [])
        need(rel not in ctx["paths"] and refs and all(
             v["path"] == rel and v["stage"] == "accepted" and v["state"] == "missing" and
             (not v["parent"] or v["parentStage"] == "accepted") and
             v["currentStage"] == "accepted" and v["currentHash"] == "-" and v["owner"] in SIDES
             for v in refs), "有其他版本、未验收的任务或未核实的交接")
        ids = [v["id"] for v in refs]
        need(ids == x["versions"] if live else set(ids) <= set(x["versions"]), "版本范围有变化")
        uses = list(db.execute("SELECT f.path,f.base,f.state,v.note,v.hash FROM files f "
                               "LEFT JOIN versions v ON v.id=f.version WHERE f.hash=? OR f.base=? OR f.mirror=?",
                               (h, h, h)))
        need(len(uses) == 1 and tuple(uses[0][:3]) == (rel, h, "missing") and
             uses[0][3].startswith("已核对原路径缺失 ") and uses[0][4] == "-", "缺少原路径移除记录")
        need(not scalar(db, "SELECT 1 FROM evidence WHERE hash=? LIMIT 1", h), "另有证据引用该文件")
        if live:
            for side in {v["owner"] for v in refs}:
                need(ctx["grants"][side] in ("read", "edit"), "无法核实项目文件")
                p = checked(ctx["roots"][side], rel)
                try:
                    p.lstat()
                except FileNotFoundError:
                    pass
                else:
                    need(False, "项目中已有同路径文件，请重新核对")
    return ctx["roots"]


def _elsewhere(db, items):
    hs = dumps([x["hash"] for x in items])
    for table, field in (("versions", "hash"), ("files", "hash"), ("files", "mirror"),
                         ("files", "base"), ("evidence", "hash")):
        need(not scalar(db, f"SELECT 1 FROM {table} WHERE {field} IN (SELECT value FROM json_each(?)) LIMIT 1", hs),
             "其他会话仍引用该版本")
    need(not _reservations(db)[1].intersection(x["hash"] for x in items), "其他会话仍在交接")


def _paths(rid, items):
    return {f"rooms/{rid}/artifacts/blobs/{x['hash'][:2]}/{x['hash']}": x["hash"] for x in items}


def _verify_dbs(vault, data, rid, items):
    checked_dbs = set()
    for snap in data["snapshots"].values():
        targets = {h for h in snap["hashes"].values() if h in {x["hash"] for x in items}}
        targets.update(snap.get("omitted", {}).get(rid, {}).keys())
        for name, h in snap["hashes"].items():
            if Path(name).name not in ("registry.db", "conversation.db"):
                continue
            key = name, h, tuple(sorted(targets))
            if key in checked_dbs:
                continue
            path = b._object(vault, h)
            need(digest(path) == h, "备份数据库校验失败")
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA trusted_schema=OFF")
                need(scalar(db, "PRAGMA quick_check") == "ok", "快照数据库不可恢复")
                if name == f"rooms/{rid}/conversation.db":
                    subset = [x for x in items if x["hash"] in targets]
                    if subset:
                        _refs(db, rid, subset)
                    _elsewhere(db, [x for x in items if x["hash"] not in targets])
                elif name != "registry.db":
                    _elsewhere(db, items)
            checked_dbs.add(key)


def _rewrite(data, rid, items, source, at):
    paths = _paths(rid, items)
    hs = set(paths.values())
    snaps = {}
    for key, snap in data["snapshots"].items():
        remove = {n: h for n, h in snap["hashes"].items() if h in hs or n in paths}
        if not remove:
            snaps[key] = snap
            continue
        need(all(paths.get(n) == h for n, h in remove.items()) and snap["source"] == source and
             f"rooms/{rid}/conversation.db" in snap["hashes"], "另有快照需要这些文件")
        omitted = dict(snap.get("omitted", {}))
        omitted[rid] = {**omitted.get(rid, {}), **{x["hash"]: {"bytes": x["bytes"], "at": at}
                       for x in items if x["hash"] in remove.values()}}
        snaps[key] = {**snap, "hashes": {n: h for n, h in snap["hashes"].items() if n not in remove},
                      "omitted": omitted}
    return {**data, "snapshots": snaps}


def _assert_objects(lib, vault, rid, items, *, partial):
    expected = set(_paths(rid, items).values())
    for room in lib.list(True):
        if room["id"] != rid:
            with lib.connect(room["id"], False) as db:
                _elsewhere(db, items)
            area = lib.path(room["id"])
            need(not any(os.path.lexists(blob(area, h)) for h in expected), "其他会话保留了同一副本")
    for x in items:
        h = x["hash"]
        for path, base in ((blob(lib.path(rid), h), lib.path(rid)), (b._object(vault, h), vault)):
            if partial and not os.path.lexists(path):
                continue
            _plain(path, base)
            need(path.stat().st_size == x["bytes"] and digest(path) == h, "核准内容与实际文件不符")


def _validate_before(lib, cfg, data, rid, items, *, partial=False):
    current = data["snapshots"].get(b._current())
    paths = _paths(rid, items)
    need(current and current["source"] == str(lib.root) and not data.get("pending"), "请先建立完整的升级快照")
    if not partial:
        need(all(current["hashes"].get(n) == h for n, h in paths.items()), "当前回滚快照缺少核准项")
        b._validate_pointers(data)
    vault = b._root(cfg)
    _assert_objects(lib, vault, rid, items, partial=partial)
    _verify_dbs(vault, data, rid, items)
    b._verify(vault, b._refs(data["snapshots"]))
    need(not patch_in_use(lib), "请先结束文件交接并暂停执行中的协作")
    with lib.connect(rid, False) as db:
        return _refs(db, rid, items, live=True)


def proof(lib, rid, items):
    _validate(items)
    lib.path(rid)
    return fingerprint(dumps([str(lib.root), rid, items]))


def verify(lib, rid, items):
    """Dry run, including verification of every object in retained snapshots."""
    checksum = proof(lib, rid, items)
    cfg = b.settings(lib)
    data = b._catalog(cfg)
    _validate_before(lib, cfg, data, rid, items)
    reduced = _rewrite(data, rid, items, str(lib.root), now())
    return {"proof": checksum, "bytes": 2*sum(x["bytes"] for x in items),
            "snapshots": [k for k, s in reduced["snapshots"].items() if s != data["snapshots"][k]]}


@contextmanager
def _freeze(lib, marker):
    path = lib.root/".switching"
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(dumps(marker))
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        _plain(path, lib.root)
        need(read_json(path) == marker, "其他操作正在切换共享库")
        os.utime(path, None)
    try:
        yield
    finally:
        if read_json(path, {}) == marker:
            path.unlink()


def _pointers(data, before):
    for key, s in data["snapshots"].items():
        path = home()/"backups"/key/"library.json"
        _plain(path, path.parent)
        entry = read_json(path)
        expected = fingerprint(dumps(s))
        need(entry["key"] == key and entry["format"] == b.FORMAT and entry["source"] == s["source"] and
             entry["digest"] in (before[key], expected), "回滚指针被修改，保留文件")
        if entry["digest"] != expected:
            atomic(path, dumps({**entry, "digest": expected}))
    b._validate_pointers(data)


def _destroy(lib, rid, vault, items):
    freed = removed = 0
    for x in items:
        h = x["hash"]
        for path, base in ((blob(lib.path(rid), h), lib.path(rid)), (b._object(vault, h), vault)):
            if not os.path.lexists(path):
                continue
            _plain(path, base)
            need(path.stat().st_size == x["bytes"] and digest(path) == h, "副本校验失败，停止清理")
            _plain(path, base)
            path.unlink()
            removed += 1
            freed += x["bytes"]
    return {"removed": removed, "freed": freed}


def retire(lib, rid, items, *, approved):
    """Retry the exact same manifest on interruption. Never retarget a newer approval."""
    need(approved == proof(lib, rid, items), "批准范围已变化，未删除")
    with owner(home()/"maintenance.lock"), owner(home()/"backup.lock"), owner(home()/"file-ownership.lock"):
        cfg = b.settings(lib)
        vault = b._root(cfg)
        journal = vault/"retirement.json"
        data = b._catalog(cfg, transition=True)
        marker = {"action": "retire", "proof": approved}
        switching = lib.root/".switching"
        resuming = journal.exists() or journal.is_symlink()
        if resuming:
            _plain(journal, vault)
            record = read_json(journal)
            need(record.pop("checksum") == fingerprint(dumps(record)) and record["proof"] == approved
                 and record["current"] == b._current() and record["vault"] == cfg["id"]
                 and fingerprint(dumps(data)) in (record["before"], record["after"]), "请用原清单完成中断的维护")
        else:
            at = now()
            reduced = _rewrite(data, rid, items, str(lib.root), at)
            need(data != reduced, "清单已处理或未找到对应的完整快照")
            record = {"proof": approved, "at": at, "current": b._current(), "vault": cfg["id"],
                      "before": fingerprint(dumps(data)), "after": fingerprint(dumps(reduced)),
                      "pointers": {k: fingerprint(dumps(s)) for k, s in data["snapshots"].items()}}
        frozen = os.path.lexists(switching)
        if frozen:
            _plain(switching, lib.root)
            need(resuming and read_json(switching) == marker, "其他操作正在切换共享库")
        partial = record["after"] == fingerprint(dumps(data))
        roots = _validate_before(lib, cfg, data, rid, items, partial=partial)
        updated = _rewrite(data, rid, items, str(lib.root), record["at"])
        need(fingerprint(dumps(updated)) == record["after"], "快照清单发生变化")
        # Commit the disjoint set and validate it fully before unlink. The old
        # DB objects remain byte-for-byte identical. The journal only stores
        # digests, never a second copy of the retired contents.
        if not partial:
            costs = len(dumps(updated).encode()) * 2 + 8*1024**2
            need(shutil.disk_usage(vault).free > costs and shutil.disk_usage(home()).free > 8*1024**2,
                 "没有足够的空间完成可恢复的清单更新")
            if not journal.exists():
                atomic(journal, dumps({**record, "checksum": fingerprint(dumps(record))}))
        # A crash with our freeze marker already in place means the storage
        # index was committed. Verify it below without re-entering a blocked
        # writer or taking down another operation's lock.
        if not partial and not frozen:
            with lib.connect(rid) as db:
                need(_refs(db, rid, items, live=True) == roots, "项目发生变化")
                for x in items:
                    put(db, "storage:"+x["hash"], {"mode": "removed", "at": record["at"],
                        "bytes": x["bytes"], "roots": roots, "versions": x["versions"]})
        with _freeze(lib, marker):
            need(not patch_in_use(lib) and b._current() == record["current"] and b.settings(lib) == cfg
                 and b._catalog(cfg, transition=True) == data, "现场有变化，暂不清理")
            with lib.connect(rid, False) as db:
                need(_refs(db, rid, items, live=True) == roots, "项目发生变化")
                for x in items:
                    m = get(db, "storage:"+x["hash"], {})
                    need(m.get("mode") == "removed" and m.get("versions") == x["versions"]
                         and m.get("roots") == roots and m.get("bytes") == x["bytes"], "版本索引未完成")
            for r in lib.list(True):
                if r["id"] != rid:
                    with lib.connect(r["id"], False) as db:
                        _elsewhere(db, items)
            if not partial:
                b._write(vault, updated)
            _pointers(updated, record["pointers"])
            need(b._catalog(cfg, transition=True) == updated, "新快照校验失败")
            b._verify(vault, b._refs(updated["snapshots"]))
            need(not b._refs(updated["snapshots"]).intersection(x["hash"] for x in items), "仍有引用")
            with lib.connect(rid, False) as db:
                need(_refs(db, rid, items, live=True) == roots, "项目发生变化")
            result = _destroy(lib, rid, vault, items)
            need(not any(os.path.lexists(blob(lib.path(rid), x["hash"])) or
                         os.path.lexists(b._object(vault, x["hash"])) for x in items), "仍有文件待清理")
        journal.unlink()
        return {**result, "proof": approved, "snapshots": len(updated["snapshots"])}

"""Local-only storage accounting and reversible-by-reclaim project references.

Each physical room object is counted once. A reference is eligible only when
*all* versions for that digest agree. Never walk a project or delete a source.
"""
from collections import Counter, defaultdict
from pathlib import Path
import json
import os
import re
import shutil
import sqlite3

from .access import grants
from .base import (Problem, SIDES, atomic, dumps, fingerprint, get, home, need, now,
                   put, read_json, rows, scalar)
from .files import OFFICE, checked, digest, file_stamp, relative, roots
from .spaces import regular

MIB = 1024**2
SHA = re.compile(r"[0-9a-f]{64}")
MODEL = {".pth", ".pt", ".safetensors", ".onnx", ".ckpt"}
ARRAY = {".npz", ".npy", ".parquet", ".arrow"}
ARCHIVE = {".zip", ".tar", ".gz", ".xz", ".7z", ".zst", ".bz2"}
DOCUMENT = OFFICE | {".pdf", ".md", ".tex", ".rtf", ".txt", ".bib", ".html"}
SOURCE = {".py", ".js", ".css", ".ts", ".c", ".cpp", ".h", ".sh", ".ps1", ".r", ".toml", ".yaml", ".yml"}
CATEGORIES = {"model": "模型权重", "output": "实验生成物", "archive": "压缩包",
              "source": "代码与配置", "document": "文档", "other": "其他文件"}
UNSAFE = 0x400 | 0x1000 | 0x40000 | 0x400000  # reparse, offline or recall-on-access
CACHE = re.compile(r"\.[a-f0-9]{12}")
EXPIRE = 7 * 86400
INTERVAL = 24 * 3600
PREVIEW_TTL = 15 * 60


def category(rel, declared=""):
    ext = Path(rel).suffix.casefold()
    if ext in SOURCE:
        return "source"
    if ext in DOCUMENT:
        return "document"
    if ext in MODEL:
        return "model"
    if ext in ARRAY or (declared == "generated" and ext in {".csv", ".jsonl", ".log", ".tsv"}):
        return "output"
    if ext in ARCHIVE:
        return "archive"
    return "other"


def record_origin(db, version, root, source, declared):
    """Additive metadata, compatible with pre-4.4.2 rooms and rollback."""
    if source and root:
        put(db, "origin:"+str(version), {"root": str(root), "bytes": source.stat().st_size,
                                        "category": declared if declared in ("generated", "archive", "source") else ""})


def blob(folder, sha):
    need(SHA.fullmatch(sha), "存档编号不正确")
    return folder/"artifacts"/"blobs"/sha[:2]/sha


def _plain(path, base):
    need(not regular(path, base) and not getattr(path.lstat(), "st_file_attributes", 0) & UNSAFE,
         "文件不在本机或含链接")


def project_file(root, rel):
    """Read only the registered owner's path. No directory search or cloud recall."""
    base = Path(root)
    need(base.is_absolute() and base != Path(base.anchor) and not str(base).startswith(("//", "\\\\")),
         "项目位置不可核实")
    if os.name == "nt":
        import ctypes
        need(ctypes.windll.kernel32.GetDriveTypeW(str(base.anchor)) in (2, 3, 6), "跳过网络项目")
    parts = relative(rel).split("/")
    need(rel == "/".join(parts) and not any(p.startswith(".") or p.casefold() in
         ("__pycache__", "venv", "site-packages") for p in parts), "跳过隐藏目录或缓存")
    parent = base
    for part in [None, *parts]:
        if part:
            parent = parent/part
        flags = getattr(parent.lstat(), "st_file_attributes", 0)
        need(not (flags & UNSAFE) and not (part and flags & 2) and not parent.is_symlink(),
             "文件离线、隐藏或已重定向")
    return checked(base, rel)


def warning(path):
    try:
        use = shutil.disk_usage(path)
        # 5% on small volumes, capped at 10 GiB on large ones.
        limit = min(10 * 1024**3, max(512*MIB, use.total // 20))
        return {"free": use.free, "low": use.free < limit, "limit": limit}
    except OSError:
        return {"free": None, "low": False, "limit": None}


def _local(lib, name):
    return home()/("storage-"+name+"-"+fingerprint(str(lib.root))[:16]+".json")


def policy(lib):
    path = _local(lib, "policy")
    try:
        if path.exists() or path.is_symlink():
            _plain(path, home())
            value = read_json(path)
            need(value in ("smart", "manual"), "请重新设置精简策略")
            return value
        return "smart"
    except (OSError, ValueError):
        return "manual"


def overview(lib):
    last = _local(lib, "last")
    try:
        info = read_json(last, {})
        if not isinstance(info, dict):
            info = {}
    except (ValueError, OSError):
        info = {}
    return {"policy": policy(lib), "disk": warning(lib.root), "last": info}


def _busy(db, automatic):
    m = get(db, "room")
    if m["state"] not in (("active",) if automatic else ("active", "paused")) or get(db, "pendingEdit"):
        return True
    if scalar(db, "SELECT 1 FROM outbox WHERE state IN ('waiting','queued','sending','received','uncertain') LIMIT 1"):
        return True
    if scalar(db, "SELECT 1 FROM files WHERE state='claimed' AND expires>? LIMIT 1", now()):
        return True
    if automatic or m["state"] == "active":
        return bool(scalar(db, "SELECT 1 FROM tasks WHERE stage='running' LIMIT 1"))
    return False


def _reservations(db):
    protected, hashes = set(), set()
    for row in db.execute("SELECT path,base,hash,mirror FROM files WHERE state='claimed'"):
        protected.add(row[0])
        hashes.update(row[1:])
    for value, in db.execute("SELECT value FROM meta WHERE key GLOB 'bundle:*'"):
        bundle = json.loads(value)
        for rel, item in bundle["files"].items():
            protected.add(rel)
            hashes.update([item.get("base"), item.get("mirror"), bundle.get("done", {}).get(rel)])
    return protected, hashes


def reserved_projects(lib):
    paths = set()
    for room in lib.list(True):
        with lib.connect(room["id"], False) as db:
            paths.update(Path(root)/rel for rel in _reservations(db)[0] for root in roots(db).values() if root)
    return paths


def _context(db, automatic):
    meta = get(db, "room")
    origins = {int(k[7:]): json.loads(v) for k, v in db.execute("SELECT key,value FROM meta WHERE key GLOB 'origin:*'")}
    grouped = defaultdict(list)
    for r in rows(db, """SELECT v.id,v.path,v.hash,v.owner,v.task,t.stage,t.parent,p.stage AS parentStage,
                         f.state,f.version,f.owner AS currentOwner,f.hash AS currentHash,f.task AS currentTask,
                         c.stage AS currentStage FROM versions v LEFT JOIN tasks t ON v.task=t.id
                         LEFT JOIN tasks p ON p.id=t.parent LEFT JOIN files f ON f.path=v.path
                         LEFT JOIN tasks c ON c.id=f.task WHERE length(v.hash)=64 ORDER BY v.id"""):
        r["origin"] = origins.get(r["id"], {})
        grouped[r["hash"]].append(r)
    paths, hashes = _reservations(db)
    hashes.update(h for h, in db.execute("SELECT hash FROM evidence WHERE length(hash)=64"))
    paths.update(meta.get("deliverables", []))
    return {"refs": grouped, "paths": paths, "protected": hashes, "roots": roots(db),
            "grants": grants(db), "epoch": meta["epoch"], "busy": _busy(db, automatic)}


def _kind(refs):
    kinds = {category(v["path"], v["origin"].get("category")) for v in refs}
    return next(iter(kinds)) if len(kinds) == 1 else "other"


def _eligible(ctx, sha, size, reserved):
    refs = ctx["refs"].get(sha, [])
    kind = _kind(refs)
    if not refs:
        return "无版本引用", []
    if kind not in ("model", "output", "archive") or (kind == "archive" and size < 8*MIB):
        return "保留完整版本", []
    if ctx["busy"] or sha in ctx["protected"]:
        return "任务或交接中", []
    sources = set()
    for v in refs:
        rel, side, origin = v["path"], v["owner"], v["origin"]
        if rel in ctx["paths"] or v["state"] not in ("committed", "released"):
            return "状态或交接保护", []
        if v["stage"] != "accepted" or (v["parent"] and v["parentStage"] != "accepted") or v["currentStage"] != "accepted":
            return "任务未验收", []
        root = ctx["roots"].get(side, "")
        if (side not in SIDES or not root or ctx["grants"][side] not in ("read", "edit")
                or v["currentOwner"] != side or v["currentHash"] != sha):
            return "归属或版本不一致", []
        if origin and (origin.get("root") != root or origin.get("bytes") != size or origin.get("category") == "source"):
            return "来源或用途已变化", []
        if not origin and kind == "model":
            return "旧权重保留完整版本", []
        if Path(root)/rel in reserved:
            return "仍有编辑或交接", []
        sources.add((root, rel))
    return "", sorted(sources)


def _check(folder, sha, sources, size):
    obj = blob(folder, sha)
    _plain(obj, folder)
    original = file_stamp(obj)
    need(original and original[2] == size, "副本大小有变化")
    stamps = []
    for root, rel in sources:
        path = project_file(root, rel)
        stamp = file_stamp(path)
        need(stamp and stamp[2] == size and digest(path) == sha and file_stamp(path) == stamp,
             "项目原件已变化")
        stamps.append([str(path), list(stamp)])
    need(digest(obj) == sha and file_stamp(obj) == original, "副本校验失败")
    return [list(original), stamps]


def _signature(ctx, sha, sources, stamps):
    return fingerprint(dumps([ctx["epoch"], ctx["refs"][sha], sources, stamps]))


def _objects(folder, result):
    area = folder/"artifacts"/"blobs"
    if not area.exists():
        return
    need(regular(area, folder), "版本目录无效")
    for group in area.iterdir():
        if not re.fullmatch("[a-f0-9]{2}", group.name) or not regular(group, area):
            result["unknown"] += 1
            continue
        for obj in group.iterdir():
            try:
                st = obj.lstat()
                if not SHA.fullmatch(obj.name) or obj.name[:2] != group.name:
                    if CACHE.fullmatch(obj.name) and now() - st.st_mtime > EXPIRE:
                        _plain(obj, group)
                        result["cache"] += 1
                        result["cacheBytes"] += st.st_size
                    else:
                        result["unknown"] += 1
                    continue
                _plain(obj, group)
                yield obj.name, st.st_size
            except (OSError, ValueError):
                result["unknown"] += 1


def _vault_inventory(lib, result):
    from . import backups
    cfg = backups.settings(lib)
    data = backups._catalog(cfg)
    if not cfg["id"]:
        return
    vault = backups._root(cfg)
    all_refs = backups._refs(data["snapshots"])
    for obj in (vault/"objects").iterdir():
        if backups.SHA.fullmatch(obj.name) and obj.name not in all_refs:
            _plain(obj, vault)
            result["unreferenced"] += 1
            result["unreferencedBytes"] += obj.stat().st_size
    for obj in vault.iterdir():
        if re.fullmatch(r"\.(?:part|db)-[0-9a-f]{24}", obj.name) and now() - obj.lstat().st_mtime > EXPIRE:
            _plain(obj, vault)
            result["cache"] += 1
            result["cacheBytes"] += obj.stat().st_size


def _summary(name):
    return {"name": name, "bytes": 0, "count": 0, "reclaim": 0, "eligible": 0, "indexed": 0}


def _scan(lib, *, automatic=False, start=""):
    result = {**_summary("会话副本"), "projects": [], "types": [], "unknown": 0, "cache": 0, "cacheBytes": 0,
              "unreferenced": 0, "unreferencedBytes": 0, "missing": 0, "at": now()}
    groups = {k: _summary(v) for k, v in CATEGORIES.items()}
    protected = Counter()
    plan = []
    pending = []
    reserved = reserved_projects(lib)
    for r in lib.list(True):
        rid = r["id"]
        folder = lib.path(rid)
        with lib.connect(rid, False) as db:
            ctx = _context(db, automatic)
            marks = {k[8:] for k, in db.execute("SELECT key FROM meta WHERE key GLOB 'storage:*'")}
        row = {**_summary(r["name"]), "busy": ctx["busy"], "id": rid}
        result["projects"].append(row)
        actual = set()
        for sha, size in _objects(folder, result):
            actual.add(sha)
            group = groups[_kind(ctx["refs"].get(sha, []))]
            for total in (row, group, result):
                total["count"] += 1
                total["bytes"] += size
            reason, sources = _eligible(ctx, sha, size, reserved)
            if reason:
                if not ctx["refs"].get(sha):
                    result["unreferenced"] += 1
                    result["unreferencedBytes"] += size
                protected[reason] += 1
                continue
            pending.append((rid, sha, size, sources, row, group, ctx))
        for sha in set(ctx["refs"]) - actual:
            if sha in marks:
                for total in (row, result, groups[_kind(ctx["refs"][sha])]):
                    total["indexed"] += 1
            else:
                result["missing"] += 1
    try:
        _vault_inventory(lib, result)
    except (OSError, ValueError, TypeError, KeyError):
        result["vaultError"] = True
    budget = 0
    for rid, sha, size, sources, row, group, ctx in sorted(pending, key=lambda x: (x[0]+x[1] <= start, x[:2])):
        if automatic and (budget >= 512*MIB or len(plan) >= 64 or now() - result["at"] > 90):
            break
        budget += size
        if automatic:
            result["cursor"] = rid+sha
        try:
            stamps = _check(lib.path(rid), sha, sources, size)
        except (OSError, ValueError):
            protected["原件缺失、变化或无法核实"] += 1
            continue
        for total in (row, group, result):
            total["eligible"] += 1
            total["reclaim"] += size
        plan.append([rid, sha, size, _signature(ctx, sha, sources, stamps)])
    result["projects"].sort(key=lambda r: -r["bytes"])
    result["types"] = sorted((g for g in groups.values() if g["count"] or g["indexed"]), key=lambda g: -g["bytes"])
    result["reasons"] = dict(protected.most_common())
    result["at"] = now()
    return result, plan


def _proof(lib, at, plan):
    return fingerprint(dumps([str(lib.root), at, plan]))


def analyze(lib):
    result, plan = _scan(lib)
    result["proof"] = _proof(lib, result["at"], plan)
    atomic(_local(lib, "preview"), dumps({"at": result["at"], "items": plan}))
    return result


def _confirm(ctx, folder, item, reserved):
    _, sha, size, proof = item
    reason, sources = _eligible(ctx, sha, size, reserved)
    need(not reason, reason)
    obj = blob(folder, sha)
    _plain(obj, folder)
    stamps = [file_stamp(obj), []]
    for root, rel in sources:
        path = project_file(root, rel)
        stamps[1].append([str(path), file_stamp(path)])
    need(_signature(ctx, sha, sources, stamps) == proof, "文件或引用已变化")
    return sources


def _audit(ctx, sha, size, mode):
    return {"mode": mode, "at": now(), "bytes": size, "roots": ctx["roots"],
            "versions": [v["id"] for v in ctx["refs"][sha]]}


def _remove_batch(lib, rid, checked, automatic, stats):
    """Short transactions. Persist provenance first, then test again under the write lock.

    A crash before unlink leaves a normal full copy. After unlink, the durable
    record already names every affected version and its original project.
    """
    from .host import owner
    folder = lib.path(rid)
    with owner(home()/"file-ownership.lock"):
        reserved = reserved_projects(lib)
        safe = []
        with lib.connect(rid) as db:
            ctx = _context(db, automatic)
            for item in checked:
                _, sha, size, _ = item
                try:
                    _confirm(ctx, folder, item, reserved)
                except (ValueError, OSError):
                    continue
                put(db, "storage:"+sha, _audit(ctx, sha, size, "project"))
                safe.append(item)
        if not safe:
            return
        with lib.connect(rid) as db:
            ctx = _context(db, automatic)
            for item in safe:
                _, sha, size, _ = item
                try:
                    _confirm(ctx, folder, item, reserved)
                    blob(folder, sha).unlink()
                    stats["freed"] += size
                    stats["removed"] += 1
                except (OSError, ValueError):
                    continue


def _apply(lib, plan, *, automatic=False):
    stats = {"removed": 0, "freed": 0}
    items = defaultdict(list)
    for item in plan:
        items[item[0]].append(item)
    reserved = reserved_projects(lib)
    for rid, entries in items.items():
        try:
            with lib.connect(rid, False) as db:
                ctx = _context(db, automatic)
            batch = []
            for item in entries:
                _, sha, size, _ = item
                try:
                    sources = _confirm(ctx, lib.path(rid), item, reserved)
                    stamps = _check(lib.path(rid), sha, sources, size)
                    need(_signature(ctx, sha, sources, stamps) == item[3], "原件已变化")
                    batch.append(item)
                except (OSError, ValueError):
                    continue
                if len(batch) == 32:
                    _remove_batch(lib, rid, batch, automatic, stats)
                    batch = []
            if batch:
                _remove_batch(lib, rid, batch, automatic, stats)
        except (ValueError, OSError, sqlite3.Error):
            continue
    stats["skipped"] = len(plan) - stats["removed"]
    return stats


def _clean(lib, args):
    path = _local(lib, "preview")
    need(args.get("confirm") is True and path.is_file(), "请先分析并确认待精简的副本")
    _plain(path, home())
    record = read_json(path)
    at, plan = record["at"], record["items"]
    need(0 <= now() - at <= PREVIEW_TTL and args.get("proof") == _proof(lib, at, plan),
         "分析结果已更新或过期，请重新分析")
    result = _apply(lib, plan)
    path.unlink(missing_ok=True)
    atomic(_local(lib, "last"), dumps({**result, "at": now(), "manual": True}))
    return result


def _maintenance_ready(lib):
    from . import backups
    vault = backups._root(backups.settings(lib))
    return not os.path.lexists(lib.root/".switching") and not os.path.lexists(vault/"retirement.json")


def manage(lib, action, args):
    from .host import owner
    try:
        with owner(home()/"maintenance.lock"), owner(home()/"backup.lock"):
            need(_maintenance_ready(lib), "共享库正在维护，请稍后重试")
            if action == "storagePolicy":
                value = args.get("policy")
                need(value in ("smart", "manual"), "请选择存储策略")
                atomic(_local(lib, "policy"), dumps(value))
                return overview(lib)
            if action == "storageAnalyze":
                return analyze(lib)
            need(action == "storageClean", "不支持的存储操作")
            return _clean(lib, args)
    except OSError as exc:
        raise Problem("存储正在维护或磁盘不可用，请稍后重新分析。") from exc


def _maintain(lib):
    from .host import owner
    with owner(home()/"maintenance.lock"), owner(home()/"backup.lock"):
        info = overview(lib)
        last = info["last"]
        if now()-last.get("at", 0) < INTERVAL or not _maintenance_ready(lib):
            return
        preview = _local(lib, "preview")
        if preview.is_file() and now()-preview.stat().st_mtime < PREVIEW_TTL:
            return
        summary, plan = _scan(lib, automatic=True, start=last.get("cursor", ""))
        result = {"at": now(), "cache": summary["cache"], "unreferenced": summary["unreferenced"],
                  "missing": summary["missing"], "cursor": summary.get("cursor", "")}
        if info["policy"] == "smart" and plan and not summary.get("vaultError"):
            result.update(_apply(lib, plan, automatic=True))
        atomic(_local(lib, "last"), dumps(result))


def if_due(lib):
    try:
        _maintain(lib)
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
        # A busy library, unavailable disk or invalid record is never a reason
        # to relax checks. Let the next idle pass or an explicit preview retry.
        return


def annotate(db, folder, items):
    for item in items:
        sha = item["hash"]
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            continue
        info = get(db, "storage:"+sha, {})
        try:
            obj = blob(folder, sha)
            _plain(obj, folder)
            item.update(storage="full", bytes=obj.stat().st_size)
        except FileNotFoundError:
            if info.get("mode") in ("project", "removed") and item["id"] in info.get("versions", []):
                item.update(storage=info["mode"], bytes=info["bytes"], compacted=info["at"])
            else:
                item.update(storage="missing")
        except (ValueError, OSError):
            item.update(storage="unknown")

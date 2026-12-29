"""Verified snapshots and additive, archive-only repair for already authorized rooms."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import shutil
import sqlite3

from .base import Problem, SIDES, home, dumps, get, need, now, read_json, token
from .files import digest
from .maintenance import relative_files, busy
from .store import Library


def copy_library(source, dest, manifest=None):
    need(source.resolve()==source and dest.resolve()==dest and not dest.exists()
         and not dest.is_relative_to(source) and not source.is_relative_to(dest),"备份目录与共享库必须分开")
    entries=list(relative_files(source,legacy=manifest is not None))
    need(all((source/p).stat().st_nlink==1 for p in entries),"备份文件包含不受支持的硬链接")
    size=sum((source/p).stat().st_size for p in entries)
    need(shutil.disk_usage(dest.parent).free > size*1.1 + 32*1024*1024,"共享库备份磁盘空间不足")
    dest.mkdir()
    hashes={}
    for rel in entries:
        src, target=source/rel,dest/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        need(target.resolve()==target,"备份路径已变化")
        if rel.name in ("registry.db","conversation.db"):
            if manifest is None:
                with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=10)) as db,\
                     closing(sqlite3.connect(target)) as backup:
                    db.backup(backup)
                    need(backup.execute("PRAGMA quick_check").fetchone()[0]=="ok","共享库备份校验失败")
            else:
                shutil.copy2(src,target)
        else:
            shutil.copy2(src,target)
        hashes[rel.as_posix()]=digest(target)
        if manifest is not None or rel.name not in ("registry.db","conversation.db"):
            expected=manifest.get(rel.as_posix()) if manifest is not None else digest(src)
            need(expected==hashes[rel.as_posix()],"快照文件已发生变化，保留现场")
    if manifest is not None:
        need(hashes==manifest,"快照不完整，未切换共享库")
    for name in ("rooms","backups"):
        (dest/name).mkdir(exist_ok=True)
    for db in (dest/"rooms").glob("*/conversation.db"):
        for part in ("exports","artifacts","checkpoints"):
            (db.parent/part).mkdir(exist_ok=True)
    need("registry.db" in hashes,"缺少共享会话索引")
    return hashes


def patch_in_use(lib):
    """A paused room preserves its task stages for resume. Do not change them.
    Active execution, unconfirmed sends, edits and valid leases still block a patch.
    """
    from .base import scalar, database
    with database(lib.index,write=False) as registry:
        for table,where in (("pair_jobs","state NOT IN ('complete','dismissed','failed')"),
                            ("edit_log","state IN ('switch','cleanup')")):
            if scalar(registry,"SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",table):
                if scalar(registry,"SELECT 1 FROM "+table+" WHERE "+where+" LIMIT 1"):
                    return True
    for record in lib.list():
        with lib.connect(record["id"],False) as db:
            meta=get(db,"room")
            if meta.get("state") not in ("active","paused") or get(db,"pendingEdit"):
                return True
            if scalar(db,"SELECT 1 FROM outbox WHERE state IN ('waiting','sending','queued','received','uncertain') LIMIT 1"):
                return True
            if scalar(db,"SELECT 1 FROM files WHERE state='claimed' AND expires>? LIMIT 1",now()):
                return True
            if meta["state"]=="active" and scalar(db,"SELECT 1 FROM tasks WHERE stage='running' LIMIT 1"):
                return True
    return False


@contextmanager
def snapshot_guard(data,backup,*,plugin_only=False):
    lib=Library(data)
    freeze=data/".switching"
    need(not freeze.exists(),"已有共享库切换操作")
    try:
        with freeze.open("x",encoding="utf8") as f:
            f.write(dumps({"at":now(),"action":"snapshot"}))
    except FileExistsError:
        raise Problem("共享库被占用，请稍后再试") from None
    try:
        def check(current):
            return patch_in_use(current) or (not plugin_only and busy(current))
        need(not check(lib),"请等待任务和文件操作结束")
        from .backups import create
        from .host import owner
        with owner(home()/"backup.lock"):
            create(lib,backup)
        need(not check(lib),"协作状态变化，请稍后再试。")
        yield
    finally:
        freeze.unlink(missing_ok=True)


def snapshot(data,backup):
    with snapshot_guard(data,backup):
        pass


def restore_copy(backup,live):
    record=read_json(backup/"library.json",{})
    destination=live.with_name(live.name+"-restored-"+token(5))
    from .backups import FORMAT,restore
    if record.get("format")==FORMAT:
        return restore(Library(live),backup,destination)
    need(record.get("source")==str(live) and record.get("hashes"),"此快照不属于当前共享库")
    copy_library(backup/"library",destination,record["hashes"])
    return destination


def repair(lib):
    from .history import sync
    summary={"active":0,"added":0,"pending":0}
    for room in lib.list():
        rid=room["id"]
        with lib.connect(rid,False) as db:
            if get(db,"room")["state"]!="active":
                continue
        summary["active"]+=1
        for side in SIDES:
            try:
                status=sync(lib,rid,side,archive=True,native=False,force=True)
                summary["added"]+=status.get("added",0)
                summary["pending"]+=int(bool(status.get("busy") or status.get("problem")))
            except (Problem,sqlite3.Error,OSError,ValueError):
                # A locked or incomplete log may be retried later. No native notification.
                summary["pending"]+=1
    return summary

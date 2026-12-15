"""Verified snapshots and additive, archive-only repair for already authorized rooms."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3

from .base import Problem, SIDES, atomic, dumps, get, need, now, read_json, token
from .files import digest
from .maintenance import relative_files, busy
from .store import Library


def copy_library(source, dest, manifest=None):
    need(source.resolve()==source and dest.resolve()==dest and not dest.exists()
         and not dest.is_relative_to(source) and not source.is_relative_to(dest),"备份目录与共享库必须分开")
    entries=list(relative_files(source))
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


def snapshot(data,backup):
    lib=Library(data)
    freeze=data/".switching"
    need(not freeze.exists(),"已有共享库切换操作")
    try:
        with freeze.open("x",encoding="utf8") as f:
            f.write(dumps({"at":now(),"action":"snapshot"}))
    except FileExistsError:
        raise Problem("共享库被占用，请稍后再试") from None
    try:
        need(not busy(lib),"请等待任务和文件操作结束")
        hashes=copy_library(data,backup/"library")
        atomic(backup/"library.json",dumps({"source":str(data),"hashes":hashes}))
    finally:
        freeze.unlink(missing_ok=True)


def restore_copy(backup,live):
    record=read_json(backup/"library.json",{})
    need(record.get("source")==str(live) and record.get("hashes"),"此快照不属于当前共享库")
    destination=live.with_name(live.name+"-restored-"+token(5))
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

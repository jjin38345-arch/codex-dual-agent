"""User-initiated maintenance. No raw WAL copies and no host trust changes."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time

from . import __version__
from .base import (Problem, app_args, atomic, data_root, dumps, get, home, need, now, read_json,
                   scalar, token, codex_home, agy_home)
from .files import digest
from .host import owner

LIBRARY_PARTS = ("registry.db", "settings.json", "rooms", "exports")
DB_SIDECARS = ("-wal", "-shm", "-journal")


def folder(value):
    need(isinstance(value,str) and bool(value.strip()), "请输入文件夹的绝对路径")
    raw=value.strip()
    p=Path(raw).expanduser()
    need(p.is_absolute() and p != Path(p.anchor) and not raw.startswith(("//","\\\\")),
         "请使用本地磁盘上的独立文件夹")
    need(p.resolve()==p and not p.is_symlink() and (not p.exists() or p.is_dir()),
         "不支持符号链接、目录联接或单个文件")
    if os.name=="nt":
        import ctypes
        need(ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) in (2,3,6),
             "SQLite 协作库需要本机磁盘")
    return p


def relative_files(root, *, legacy=False):
    # Only known storage areas are migrated. Never ingest a sibling project.
    for sub in LIBRARY_PARTS+(("backups",) if legacy else ()):
        top=root/sub
        if not top.exists():
            continue
        need(top.resolve()==top and not top.is_symlink(),"归档中含有重定向路径")
        for p in ([top] if top.is_file() else top.rglob("*")):
            need(p.resolve()==p and not p.is_symlink(),"归档中含有重定向路径")
            if not p.is_file() or p.name.endswith(DB_SIDECARS):
                continue
            yield p.relative_to(root)


def busy(lib):
    from .creation import busy as creating
    if creating(lib):
        return "正在创建配对会话"
    for item in lib.list():
        with lib.connect(item["id"],False) as db:
            if get(db,"pendingEdit") or scalar(db,"SELECT 1 FROM tasks WHERE stage='running' LIMIT 1") or scalar(
                db,"SELECT 1 FROM files WHERE state='claimed' AND expires>? LIMIT 1",now()) or scalar(
                db,"SELECT 1 FROM outbox WHERE state='sending' LIMIT 1"):
                return item["name"]
    return ""


def _display_size(root):
    """Estimate visible storage from directory entries, never for migration or deletion."""
    total = 0
    stack = [root]
    while stack:
        folder_path = stack.pop()
        with os.scandir(folder_path) as entries:
            for entry in entries:
                if folder_path == root and entry.name not in LIBRARY_PARTS:
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                need(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                     "共享库中存在重定向路径，请核对存储目录")
                if stat.S_ISDIR(info.st_mode):
                    stack.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode) and not entry.name.endswith(DB_SIDECARS):
                    total += info.st_size
    return total


def library_info(lib, *, display=False):
    from .backups import overview
    try:
        backup=overview(lib, display=display)
    except (ValueError,TypeError,KeyError,OverflowError,OSError,sqlite3.Error) as exc:
        backup={"error":str(exc) if isinstance(exc,Problem) else "备份位置或清单异常。请检查磁盘和备份目录。"}
    size = _display_size(lib.root) if display else sum((lib.root/p).stat().st_size for p in relative_files(lib.root))
    return {"data":str(lib.root),"rooms":len(lib.list(True)),"bytes":size,
            "backup":backup,"busy":busy(lib),"previous":read_json(home()/"location.json",{}).get("previous","")}


def storage_preview(lib,value):
    src=lib.root
    dest=folder(value)
    from .backups import separate
    separate(dest)
    need(not (dest.is_relative_to(src) or src.is_relative_to(dest)), "新旧目录不能相同或互相包含")
    for protected in [home()/"market",home()/"venv",codex_home(),agy_home(), Path(__file__).resolve().parents[1]]:
        need(not (dest.is_relative_to(protected) or protected.is_relative_to(dest)), "请将私有数据放在应用和源码目录之外")
    for room in lib.list():
        with lib.connect(room["id"],False) as db:
            for root, in db.execute("SELECT root FROM peers WHERE root<>''"):
                need(not (dest.is_relative_to(root) or Path(root).is_relative_to(dest)), "不可放在已配对项目目录内")
    need(not dest.exists() or not any(dest.iterdir()),"目标文件夹已包含内容，请选择空目录或新的子目录")
    info=library_info(lib)
    need(not info["busy"],"当前有任务正在运行或持有文件，请等到空闲后再迁移")
    ancestor=next(p for p in (dest,*dest.parents) if p.is_dir())
    need(shutil.disk_usage(ancestor).free>info["bytes"]+8*1024*1024,"目标磁盘可用空间不足")
    return {**info,"target":str(dest)}


def copy_db(src,dest):
    source=sqlite3.connect(src,timeout=10)
    out=sqlite3.connect(dest,timeout=10)
    try:
        source.execute("BEGIN IMMEDIATE")
        source.commit()
        source.backup(out)
        need(out.execute("PRAGMA integrity_check").fetchone()[0]=="ok","新数据库完整性校验失败")
        for table in ("rooms","events","tasks","versions","decisions","outbox"):
            if source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                sql=f"SELECT count(*) FROM {table}"
                need(out.execute(sql).fetchone()==source.execute(sql).fetchone(),"迁移前后记录数不一致")
    finally:
        out.close()
        source.close()


def migrate(lib,args):
    need(args.get("confirm") is True,"请先预览本机存储变更")
    with owner(home()/"maintenance.lock"):
        preview=storage_preview(lib,args.get("target"))
        src=lib.root
        need(str(src)==args.get("source"),"数据位置已变化，请重新核对")
        dst=Path(preview["target"])
        temp=dst.parent/(".dual-agent-copy-"+token(5))
        switch=src/".switching"
        atomic(switch,dumps({"at":now()}))
        try:
            need(not busy(lib),"任务刚刚开始，请稍后再迁移")
            temp.mkdir(parents=True)
            entries=list(relative_files(src))
            for rel in entries:
                p,q=src/rel,temp/rel
                q.parent.mkdir(parents=True,exist_ok=True)
                if rel.name in ("registry.db","conversation.db"):
                    copy_db(p,q)
                else:
                    shutil.copy2(p,q)
                    need(digest(p)==digest(q),"归档文件校验失败")
            for sub in ("rooms","backups"):
                (temp/sub).mkdir(exist_ok=True)
            for r in lib.list(True):
                for sub in ("artifacts","checkpoints","exports"):
                    (temp/"rooms"/r["id"]/sub).mkdir(parents=True,exist_ok=True)
            need(temp.resolve()==temp and temp.parent==dst.parent and not temp.is_symlink(),"暂存目录异常")
            need(not dst.exists() or not any(dst.iterdir()),"目标目录内容已变化")
            if dst.exists():
                dst.rmdir()  # Empty, approved, checked target only.
            temp.rename(dst)
            key=read_json(home()/"location.json",{}).get("serviceKey") or hashlib.sha256(str(src).encode()).hexdigest()[:12]
            atomic(home()/"location.json",dumps({"data":str(dst),"previous":str(src),"changedAt":now(),"serviceKey":key}))
            atomic(src/".moved",dumps({"at":now(),"destination":str(dst)}))
            lib.follow(dst)
            return {"data":str(dst),"previous":str(src),"rooms":preview["rooms"],"files":len(entries)}
        finally:
            switch.unlink(missing_ok=True)
            # A failed staging copy is retained alongside the target for local recovery.


def picked_folder_path(output):
    """Format the Windows picker result without resolving or creating a directory."""
    value=output.rstrip("\r\n")
    if len(value)>=3 and value[0].isascii() and value[0].isalpha() and value[1]==":" and value[2] in "/\\":
        return value.replace("/", "\\")
    return value


def pick_folder(default):
    need(os.name=="nt","请直接填写本地目录")
    # UI libraries require the main thread. Use a short-lived, windowless Python child.
    chooser="""import tkinter as tk
from tkinter import filedialog
import sys
root=tk.Tk()
root.withdraw()
root.attributes('-topmost',True)
try:
    print(filedialog.askdirectory(parent=root,title='选择本地文件夹',initialdir=sys.argv[1]))
finally:
    root.destroy()
"""
    p=subprocess.run([sys.executable,"-B","-X","utf8","-c",chooser,str(default.parent)],
                     capture_output=True,encoding="utf8",timeout=180,**app_args())
    need(p.returncode==0,"当前环境不支持目录选择器，请手动输入路径")
    return {"path":picked_folder_path(p.stdout)}


def maintenance(lib,name,a):
    if name in ("backupClean","backupConfigure"):
        from .backups import manage
        return manage(lib,name,a)
    if name in ("storageAnalyze","storageClean","storagePolicy"):
        from .storage import manage
        return manage(lib,name,a)
    if name=="storage":
        from .storage import overview
        # Only this read-only panel action uses directory metadata. Preview,
        # migration, and backup operations always perform their own checks.
        return {**library_info(lib, display=True),**overview(lib)}
    if name=="storagePreview":
        return storage_preview(lib,a.get("target"))
    if name=="storageApply":
        return migrate(lib,a)
    if name=="pickFolder":
        return pick_folder(lib.root)
    from .updates import manage
    return manage(lib,name,a)

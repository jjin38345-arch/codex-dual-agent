"""Local content-addressed snapshots. Never link or write through a live file."""
from contextlib import closing
from pathlib import Path, PurePosixPath, PureWindowsPath
import os
import stat
import re
import shutil
import sqlite3

from .base import (agy_home, atomic, codex_home, database, dumps, fingerprint, get, home,
                   need, now, put, read_json, token)
from .files import digest, roots
from .host import owner
from .maintenance import folder, relative_files
from .spaces import regular

VAULT="dual-agent-v1"
STAMP=re.compile(r"\d{8}-\d{6}-[a-f0-9]{6}")
SHA=re.compile("[a-f0-9]{64}")
FORMAT="dual-agent/sha256/1"


def _settings():
    return home()/"backup-settings.json"


def separate(path):
    if not _settings().exists() and not _settings().is_symlink():
        return
    regular(_settings(),home())
    record=read_json(_settings())
    need(isinstance(record,dict) and isinstance(record.get("path"),str),"请核对备份位置。")
    base=Path(record["path"])
    need(base.is_absolute() and not (path.is_relative_to(base) or base.is_relative_to(path)),
         "请将项目和共享库与备份位置分开。")


def _location(lib,value):
    p=folder(value)
    if p!=lib.root/"backups" and not (p==home()/"data/backups" and _settings().exists() and
                                      read_json(_settings()).get("path")==str(p)):
        forbidden=[lib.root,home(),codex_home(),agy_home(),agy_home().parent/"config",Path(__file__).resolve().parents[1]]
        for r in lib.list(True):
            with lib.connect(r["id"],False) as db:
                forbidden.extend(Path(row[0]) for row in db.execute("SELECT root FROM peers WHERE root<>''"))
        need(all(not (p.is_relative_to(d) or d.is_relative_to(p)) for d in forbidden),
             "请使用独立的备份目录，不能与工作区、插件或共享库重叠。")
    return p


def settings(lib):
    path=_settings()
    if path.exists() or path.is_symlink():
        need(not regular(path,home()),"备份设置无效。")
        data=read_json(path)
        need(isinstance(data,dict) and isinstance(data.get("path"),str) and type(data.get("keep")) is int and 1<=data["keep"]<=30
             and isinstance(data.get("id"),str) and re.fullmatch("[a-f0-9]{32}",data["id"]),"备份设置无效，请先核对。")
        # The backup location stays pinned if the live library moves.
        return {**data,"path":str(_location(lib,data["path"]))}
    return {"path":str(_location(lib,str(lib.root/"backups"))),"keep":1,"id":""}


def _safe_path(name):
    rel=PurePosixPath(name)
    need(rel.parts and not rel.is_absolute() and rel.as_posix()==name
         and "\\" not in name and ":" not in name and ".." not in rel.parts
         and not PureWindowsPath(name).drive and all(not s.endswith((" ",".")) for s in rel.parts)
         and (name in ("registry.db","settings.json") or rel.parts[0] in ("rooms","exports")),"快照含无效路径，已停止。")
    return Path(*rel.parts)


def _root(cfg):
    return Path(cfg["path"])/VAULT


def _write(root,data):
    atomic(root/"catalog.json",dumps({**data,"checksum":fingerprint(dumps(data))}))


def _catalog(cfg, *, transition=False):
    root=_root(cfg)
    need(transition or not (root/"retirement.json").exists(), "存储维护中断，请先用原清单完成核验。")
    if not cfg["id"]:
        need(not root.exists() and not root.is_symlink(),"备份目录已被使用，请选择其他目录。")
        return {"format":FORMAT,"id":"","snapshots":{}}
    need(root.is_dir() and regular(root,root.parent),"备份位置不可用，未改动原记录。")
    index=root/"catalog.json"
    need(index.is_file() and not regular(index,root),"找不到备份索引。")
    data=read_json(index)
    need(isinstance(data,dict) and data.pop("checksum",None)==fingerprint(dumps(data))
         and isinstance(data.get("pending",[]),list)
         and all(isinstance(h,str) and SHA.fullmatch(h) for h in data.get("pending",[])),
         "备份清单校验失败，已停止操作。")
    need(regular(root/"objects",root),"备份对象目录无效。")
    need(data.get("format")==FORMAT and data.get("id")==cfg["id"]
         and isinstance(data.get("snapshots"),dict),"备份目录身份不匹配。")
    for key,s in data["snapshots"].items():
        need(STAMP.fullmatch(key) and isinstance(s,dict) and isinstance(s.get("at"),(int,float))
             and isinstance(s.get("source"),str) and isinstance(s.get("hashes"),dict) and "registry.db" in s["hashes"],"找不到完整的快照清单。")
        for name,h in s["hashes"].items():
            _safe_path(name)
            need(isinstance(h,str) and SHA.fullmatch(h),"快照校验值无效。")
        omitted=s.get("omitted",{})
        need(isinstance(omitted,dict),"快照清理记录无效。")
        for rid,entries in omitted.items():
            need(re.fullmatch(r"[a-f0-9]{20}",rid or "") and isinstance(entries,dict),"快照清理记录无效。")
            for h,record in entries.items():
                need(SHA.fullmatch(h or "") and isinstance(record,dict) and
                     type(record.get("bytes")) is int and record["bytes"]>0 and
                     isinstance(record.get("at"),(int,float)),"快照清理记录无效。")
    return data


def _refs(snaps):
    return {h for s in snaps.values() for h in s["hashes"].values()}


def _object(root,h):
    need(SHA.fullmatch(h),"对象编号错误")
    need(regular(root/"objects",root),"备份位置已变更。")
    p=root/"objects"/h
    need(p.resolve()==p and root.resolve()==root,"备份位置已变更。")
    if p.exists() or p.is_symlink():
        need(not regular(p,root),"备份对象类型错误。")
    return p


def _verify(root,hashes):
    for h in hashes:
        need(digest(_object(root,h))==h,"备份缺失或已损坏，停止清理或切换。")


def _save_object(root,src,h):
    target=_object(root,h)
    if not target.exists():
        need(shutil.disk_usage(root).free>src.stat().st_size+8*1024*1024,"备份位置空间不足。")
        tmp=root/(".part-"+token(12))
        try:
            with src.open("rb") as inp,tmp.open("xb") as out:
                shutil.copyfileobj(inp,out,1024*1024)
            need(digest(tmp)==h,"写入期间源文件变化或备份校验失败。")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    else:
        _verify(root,{h})


def _initialize(cfg,catalog):
    root=_root(cfg)
    need(not root.exists() and root.resolve()==root,"备份目录已被占用，请选择其他位置。")
    cfg["id"]=catalog["id"]=token(16)
    root.mkdir(parents=True)
    (root/"objects").mkdir()
    _write(root,catalog)
    atomic(_settings(),dumps(cfg))


def _db_copy(source,path):
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=10)) as db,\
         closing(sqlite3.connect(path)) as dest:
        db.backup(dest)
        need(dest.execute("PRAGMA quick_check").fetchone()[0]=="ok","数据库快照校验失败。")


def create(lib,backup):
    """Caller holds the backup lock. Only a complete snapshot enters the index."""
    key=backup.name
    need(STAMP.fullmatch(key) and backup==home()/"backups"/key and backup.resolve()==backup
         and regular(backup,backup.parent) and not (backup/"library.json").exists(),
         "安装备份编号或目录不正确。")
    cfg=settings(lib)
    data=_catalog(cfg)
    if not cfg["id"]:
        _initialize(cfg,data)
    root=_root(cfg)
    snaps=data["snapshots"]
    need(key not in snaps,"重复的备份编号。")
    written=set()
    try:
        hashes=_capture(lib,root,written)
        need(not (backup/"library.json").exists() and not (backup/"library.json").is_symlink(),"快照清单路径冲突。")
        snap={"at":now(),"source":str(lib.root),"hashes":hashes}
        atomic(backup/"library.json",dumps({"format":FORMAT,"key":key,"source":str(lib.root),
                                            "digest":fingerprint(dumps(snap))}))
        _write(root,{**data,"snapshots":{**snaps,key:snap}})
    except Exception:
        # Do not remove any object already referenced by a committed snapshot.
        prior=_refs(_catalog(cfg)["snapshots"])
        for h in written-prior:
            path=_object(root,h)
            if digest(path)==h:
                path.unlink()
        raise
    return key


def _capture(lib,root,written):
    hashes={}
    saved=set()
    def save(source,h):
        if h in saved:
            return
        existed=_object(root,h).exists()
        _save_object(root,source,h)
        if not existed:
            written.add(h)
        saved.add(h)
    for rel in relative_files(lib.root):
        name=rel.as_posix()
        source=lib.root/_safe_path(name)
        need(not regular(source,lib.root),"快照只接受常规文件。")
        if rel.name in ("registry.db","conversation.db"):
            tmp=root/(".db-"+token(12))
            try:
                _db_copy(source,tmp)
                h=digest(tmp)
                save(tmp,h)
            finally:
                tmp.unlink(missing_ok=True)
        else:
            h=digest(source)
            save(source,h)
        hashes[name]=h
    need("registry.db" in hashes,"共享库索引缺失。")
    return hashes


def restore(lib,backup,destination):
    with owner(home()/"backup.lock"):
        cfg=settings(lib)
        data=_catalog(cfg)
        key=backup.name
        need(backup==home()/"backups"/key and regular(backup,backup.parent)
             and not regular(backup/"library.json",backup),"回滚目录无效。")
        info=read_json(backup/"library.json",{})
        snap=data["snapshots"].get(key)
        need(snap and info.get("format")==FORMAT and info.get("key")==key
             and info.get("digest")==fingerprint(dumps(snap)) and info.get("source")==str(lib.root)
             and snap.get("source")==str(lib.root),"快照已过期、来源不符或校验失败。")
        root=_root(cfg)
        _verify(root,set(snap["hashes"].values()))
        need(destination.resolve()==destination and destination.parent==lib.root.parent
             and not destination.exists(),"恢复目录必须独立且不存在。")
        destination.mkdir()
        for name,h in snap["hashes"].items():
            p=destination/_safe_path(name)
            p.parent.mkdir(parents=True,exist_ok=True)
            need(p.resolve()==p and not p.exists(),"恢复路径冲突。")
            with _object(root,h).open("rb") as src,p.open("xb") as out:
                shutil.copyfileobj(src,out,1024*1024)
            need(digest(p)==h,"恢复副本校验失败。")
            if p.name in ("registry.db","conversation.db"):
                with closing(sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
                    need(db.execute("PRAGMA quick_check").fetchone()[0]=="ok","恢复的数据库未通过校验。")
        for sub in ("backups","rooms"):
            (destination/sub).mkdir(exist_ok=True)
        for p in (destination/"rooms").glob("*/conversation.db"):
            for sub in ("artifacts","checkpoints","exports"):
                (p.parent/sub).mkdir(exist_ok=True)
        # A retained snapshot may intentionally omit large file objects while
        # preserving their immutable history rows. Mark those rows only in the
        # independent restored copy so the UI reports "removed" rather than
        # implying an unexplained loss. The content-addressed snapshot itself
        # remains byte-for-byte unchanged.
        for rid,entries in snap.get("omitted",{}).items():
            path=destination/"rooms"/rid/"conversation.db"
            need(path.is_file() and path.resolve()==path,"清理记录对应的会话数据库缺失。")
            with database(path) as db:
                need(get(db,"room",{}).get("id")==rid,"清理记录与会话编号不匹配。")
                registered=roots(db)
                for h,record in entries.items():
                    versions=[row[0] for row in db.execute("SELECT id FROM versions WHERE hash=? ORDER BY id",(h,))]
                    need(versions and not (path.parent/"artifacts"/"blobs"/h[:2]/h).exists(),
                         "清理记录与快照内的版本历史不匹配。")
                    key="storage:"+h
                    entry={"mode":"removed","at":record["at"],"bytes":record["bytes"],
                           "roots":registered,"versions":versions}
                    prior=get(db,key)
                    need(not prior or prior==entry,"恢复库已有冲突的存储记录。")
                    put(db,key,entry)
    return destination


def _display_sizes(root, refs, pending):
    # Pending objects may already have been removed after an interrupted
    # cleanup. Every referenced object, however, must still be present.
    sizes = {}
    wanted = refs | pending
    if wanted:
        with os.scandir(root/"objects") as entries:
            for entry in entries:
                if entry.name in wanted:
                    info = entry.stat(follow_symlinks=False)
                    need(stat.S_ISREG(info.st_mode) and not getattr(info,"st_file_attributes",0) & 0x400
                         and info.st_nlink<=1,
                         "备份对象类型异常，请核对备份位置。")
                    sizes[entry.name] = info.st_size
        need(refs<=sizes.keys(), "备份缺失，请先检查备份位置。")
    return sizes


def _sizes(cfg,data,*,display=False):
    root=_root(cfg)
    snaps=data["snapshots"]
    refs=_refs(snaps)
    pending=set(data.get("pending",[]))-refs
    if display:
        sizes=_display_sizes(root,refs,pending)
    else:
        sizes={h:_object(root,h).stat().st_size for h in refs}
        for h in pending:
            p=_object(root,h)
            if p.is_file():
                sizes[h]=p.stat().st_size
    logical=sum(sizes[h] for s in snaps.values() for h in s["hashes"].values())
    return sizes,max(0,logical-sum(sizes[h] for h in refs))


def _current():
    record=read_json(home()/"installed.json",{})
    need(isinstance(record,dict) and isinstance(record.get("backup",""),str),"安装记录异常。")
    return record.get("backup","")


def _plan(cfg,data,*,display=False):
    snaps=data["snapshots"]
    sizes,saved=_sizes(cfg,data,display=display)
    ordered=sorted(snaps,key=lambda k:snaps[k]["at"],reverse=True)
    current=_current()
    if current in ordered:
        ordered.remove(current)
        ordered.insert(0,current)
    keep=ordered[:cfg["keep"]]
    drop=ordered[cfg["keep"]:]
    unused=set(sizes)-_refs({k:snaps[k] for k in keep})
    reclaim=sum(sizes[h] for h in unused)
    info={"path":cfg["path"],"keep":cfg["keep"],"count":len(snaps),
          "bytes":sum(sizes.values()),"saved":saved,"remove":len(drop),"reclaim":reclaim,
          "omitted":len({h for s in snaps.values() for room in s.get("omitted",{}).values() for h in room}),
          "latest":max((s["at"] for s in snaps.values()),default=0),
          "proof":fingerprint(dumps([cfg,data,current,sorted(unused)]))}
    return info,drop,unused


def overview(lib,*,display=False):
    cfg=settings(lib)
    return _plan(cfg,_catalog(cfg),display=display)[0]


def _validate_pointers(data):
    for key,s in data["snapshots"].items():
        path=home()/"backups"/key/"library.json"
        need(path.is_file() and not regular(path,path.parent),"快照回滚清单缺失。")
        entry=read_json(path,{})
        need(isinstance(entry,dict) and entry.get("format")==FORMAT and entry.get("source")==s["source"]
             and entry.get("digest")==fingerprint(dumps(s)) and entry.get("key")==key,
             "快照与回滚清单不一致，保留原文件。")


def _clean(lib,proof=None):
    cfg=settings(lib)
    data=_catalog(cfg)
    info,drop,unused=_plan(cfg,data)
    if proof is not None:
        need(proof==info["proof"],"备份清单已变化，请重新预览。")
    if not drop and not unused:
        return {"removed":0,"freed":0}
    root=_root(cfg)
    remaining={k:s for k,s in data["snapshots"].items() if k not in drop}
    need(remaining and _current() not in drop,"必须保留最近的完整回滚快照。")
    _validate_pointers(data)
    _verify(root,_refs(remaining)|unused)
    need(_catalog(cfg)==data and _current() not in drop,"备份内容已变化，未清理。")
    # Commit the reduced reference set before unlinking. A crash cannot leave
    # a retained snapshot pointing at a file this operation has removed.
    data.update(snapshots=remaining,pending=sorted(unused))
    _write(root,data)
    for h in unused:
        _object(root,h).unlink()
    data.pop("pending",None)
    _write(root,data)
    return {"removed":len(drop),"freed":info["reclaim"]}


def _configure(lib,args):
    cfg=settings(lib)
    data=_catalog(cfg)
    plan=_plan(cfg,data)[0]
    need(args.get("proof")==plan["proof"],"设置已变化，请刷新后再试。")
    keep=args.get("keep")
    need(type(keep) is int and 1<=keep<=30,"请保留 1 到 30 份快照。")
    dest=_location(lib,args.get("target"))
    old=_root(cfg)
    if dest==Path(cfg["path"]):
        if not cfg["id"]:
            _initialize({**cfg,"keep":keep},data)
        else:
            atomic(_settings(),dumps({**cfg,"keep":keep}))
        return overview(lib)
    new=dest/VAULT
    need(not (dest.is_relative_to(old) or old.is_relative_to(dest)) and new.resolve()==new
         and not new.exists() and not new.is_symlink(),"目标已含备份或与原位置重叠。")
    need(not data.get("pending"),"请先清理上次未完成的备份。")
    _validate_pointers(data)
    refs=_refs(data["snapshots"])
    _verify(old,refs)
    newcfg={"id":cfg["id"] or token(16),"path":str(dest),"keep":keep}
    temp=dest/(".dual-move-"+token(10))
    temp.mkdir(parents=True)
    newdata={**data,"id":newcfg["id"]}
    try:
        (temp/"objects").mkdir()
        for h in refs:
            _save_object(temp,_object(old,h),h)
        _write(temp,newdata)
        need(_catalog(cfg)==data and not new.exists(),"迁移期间目录内容已变化。")
        temp.rename(new)
    except Exception:
        if temp.is_dir() and regular(temp,dest) and (temp/"objects").is_dir():
            for h in refs:
                p=_object(temp,h)
                if digest(p)==h:
                    p.unlink()
        raise
    need(_catalog(newcfg)==newdata,"新目录的索引校验失败。")
    _verify(new,refs)
    atomic(_settings(),dumps(newcfg))
    # The validated destination is now authoritative. Leave unrelated files,
    # including any manually added files, in place.
    warning=""
    if cfg["id"]:
        try:
            need(_catalog(cfg)==data,"旧目录已变化。")
            _verify(old,refs)
            for h in refs:
                _object(old,h).unlink()
            (old/"catalog.json").unlink()
            (old/"objects").rmdir()
            old.rmdir()
        except (OSError,ValueError):
            warning="新位置已生效。旧目录有占用或额外文件，请另行核对。"
    return {**overview(lib),"warning":warning}


def manage(lib,name,args):
    need(args.get("confirm") is True,"请在面板确认备份操作。")
    with owner(home()/"maintenance.lock"),owner(home()/"backup.lock"):
        need(not (lib.root/".switching").exists(),"正在更新共享库，稍后再试。")
        if name=="backupConfigure":
            return _configure(lib,args)
        need(name=="backupClean" and isinstance(args.get("proof"),str),"请重新核对清理范围。")
        return _clean(lib,args["proof"])


def staged_files(path):
    """Capture exact files created by this installer before switching versions."""
    need(path.resolve()==path and ((path.parent==home()/"staging" and STAMP.fullmatch(path.name))
         or (path.parent==home()/"incoming" and re.fullmatch("[a-f0-9]{20}",path.name)))
         and regular(path,path.parent),"安装暂存路径异常。")
    result={}
    for p in path.rglob("*"):
        if not regular(p,path):
            result[p.relative_to(path).as_posix()]=digest(p)
    return result


def discard_stage(path,files):
    need(files and staged_files(path)==files,"暂存目录有外部改动，保留现场。")
    for name in files:
        p=path/name
        need(p.resolve()==p and p.is_relative_to(path) and not regular(p,path),"暂存文件已变化。")
        p.unlink()
    for p in sorted(path.rglob("*"),key=lambda p:len(p.parts),reverse=True):
        if regular(p,path):
            p.rmdir()
    path.rmdir()


def finish(lib,stage,files,*,keep_backups=False):
    """Maintenance failure cannot roll back a successful plugin installation."""
    issues=[]
    try:
        discard_stage(stage,files)
    except (OSError,ValueError):
        issues.append("暂存目录保留")
    if keep_backups:
        return {"removed":0,"freed":0,"issues":issues,"retained":True}
    try:
        with owner(home()/"backup.lock"):
            summary=_clean(lib)
    except (OSError,ValueError,KeyError,TypeError,OverflowError,sqlite3.Error):
        issues.append("备份暂未清理，请在设置中核对")
        summary={"removed":0,"freed":0}
    return {**summary,"issues":issues}

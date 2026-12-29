"""Human-only management of local shared spaces. No native chat or project operations."""
from __future__ import annotations

import re
import sqlite3
import stat
import unicodedata

from .base import (PANEL, ROOM_ID, SIDES, Problem, body, database, dumps, fingerprint,
                   get, home, need, now, one, put, rows, scalar, token)
from .delivery import invalidate
from .store import current_seq, emit


def title(value):
    need(isinstance(value,str),"请填写共享会话名称")
    name=unicodedata.normalize("NFC",value.strip())
    need(not any(unicodedata.category(c) in ("Cc","Zl","Zp") or c in "\u202e\u202d" for c in name),
         "请使用单行名称")
    need(any(not c.isspace() and unicodedata.category(c)!="Cf" for c in name),"名称不能为空")
    return body(name,64)


def summary(db):
    room=get(db,"room")
    flags=get(db,"display",{})
    latest=one(db,"SELECT seq,at FROM events WHERE current=1 AND kind NOT IN "
               "('receipt','delivery','pair','control','rename','archive','restore') "
               "ORDER BY at DESC,seq DESC LIMIT 1") or {}
    return {"id":room["id"],"name":room["name"],"state":room["state"],
            "epoch":room["epoch"],"active":room["state"] in ("active","paused"),
            "created":room["created"],"updated":max(room["created"],latest.get("at",0)),
            "pinned":flags.get("pinned",False),"unread":flags.get("unread",False),
            "archivedAt":flags.get("archivedAt"),"revision":flags.get("revision",0)}


def catalog(lib, enrich=None):
    result=[]
    # A summary and its workbench fields must come from one room snapshot. Native
    # addresses are needed only for validation; never return them, even on failure.
    with database(lib.index,write=False,existing=True) as db:
        indexes=rows(db,"SELECT id,name,created,active,codex,agy FROM rooms ORDER BY created DESC")
        if scalar(db,"SELECT name FROM sqlite_master WHERE type='table' AND name='pending_deletion'"):
            for item in rows(db,"SELECT id,name,created FROM pending_deletion"):
                result.append({**item,"state":"deleting","active":False,"updated":item["created"],
                               "pinned":False,"unread":False,"revision":0,"epoch":0})
    for index in indexes:
        try:
            with lib.connect(index["id"],False) as db:
                item=summary(db)
                if enrich and item["active"]:
                    item.update(enrich(db,index))
                result.append(item)
        except (OSError,sqlite3.Error,Problem):
            # A single offline space must not hide healthy ones.
            result.append({"id":index["id"],"name":index["name"],"created":index["created"],
                           "state":"offline","active":False,"updated":index["created"],
                           "pinned":False,"unread":False,"issues":[]})
    return sorted(result,key=lambda x:(x["pinned"],x["updated"],x["id"]),reverse=True)


def stale_check(meta,flags,args):
    need(type(args.get("epoch")) is int and meta["epoch"]==args["epoch"]
         and type(args.get("revision")) is int and flags.get("revision",0)==args["revision"],
         "会话已更新，请刷新列表后再操作")


def idle(db,room):
    need(not scalar(db,"SELECT 1 FROM outbox WHERE state='sending' LIMIT 1"),
         "正在投递通知，请稍后再试")
    if room["state"]=="active":
        need(not scalar(db,"SELECT 1 FROM tasks WHERE stage='running' LIMIT 1") and
             not scalar(db,"SELECT 1 FROM files WHERE state='claimed' AND expires>? LIMIT 1",now()),
             "会话正在工作。请先保存修改、暂停协作，再继续。")


def detach(db,room):
    invalidate(db)
    room["epoch"]+=1
    db.execute("UPDATE tasks SET rev=rev+1 WHERE stage NOT IN ('accepted','cancelled')")
    for side in SIDES:
        db.execute("UPDATE peers SET ref=?,delivered='',hook_seq=0 WHERE side=?",("cda4_"+token(18),side))
        put(db,"recover:"+side,True)
        put(db,"parent:"+side,"")


def change(db,idx,room,a):
    rid=room["id"]
    flags=get(db,"display",{})
    stale_check(room,flags,a)
    action=a.get("action")
    if get(db,"pendingEdit"):
        need(action in ("unread","pin"),"请先保存或撤回待应用的编辑。")
    if action=="rename":
        value=title(a.get("name"))
        if room["name"]==value:
            return summary(db)
        room["name"]=value
        idx.execute("UPDATE rooms SET name=? WHERE id=?",(value,rid))
    elif action in ("pin","unread"):
        need(type(a.get("value")) is bool,"显示设置须为开或关")
        if action=="pin":
            need(room["state"]!="archived","请先移出归档再置顶")
        flags["pinned" if action=="pin" else "unread"]=a["value"]
    elif action=="unbind":
        need(a.get("confirm") is True,"请先确认要取消的配对")
        need(room["state"] in ("active","paused"),"该共享会话已取消配对或归档")
        peer_ids=dict(db.execute("SELECT side,session FROM peers"))
        need(all(a.get(s)==peer_ids.get(s) for s in SIDES),"配对信息已变化，请重新核对")
        need(idx.execute("UPDATE rooms SET active=0 WHERE id=? AND active=1",(rid,)).rowcount==1,
             "原配对已失效，请刷新")
        detach(db,room)
        room["state"]="unbound"
        emit(db,PANEL,"control","已取消配对。停止跨端同步与通知，保留此共享会话的历史。")
    elif action=="archive":
        need(room["state"] in ("active","paused","unbound"),"此会话已归档")
        idle(db,room)
        flags.update(archivedAt=now(),beforeArchive=room["state"],pinned=False)
        detach(db,room)
        room["state"]="archived"
        idx.execute("UPDATE rooms SET active=0 WHERE id=?",(rid,))
        emit(db,PANEL,"archive","已归档该共享会话，已停止同步并撤销旧通知。")
    elif action=="restore":
        need(room["state"]=="archived","此会话未归档")
        restore=flags.get("beforeArchive") in ("active","paused")
        if restore:
            pair=one(idx,"SELECT codex,agy FROM rooms WHERE id=?",rid)
            occupied=scalar(idx,"SELECT id FROM rooms WHERE active=1 AND (codex=? OR agy=?)",
                            pair["codex"],pair["agy"])
            # Never steal a chat from a newer pair or resume tasks implicitly.
            if occupied:
                need(a.get("historyOnly") is True,
                     "原聊天已用于其他配对，请选择仅恢复历史，或先解除新的配对。")
                restore=False
        if a.get("historyOnly") is True:
            restore=False
        room["state"]="paused" if restore else "unbound"
        flags.pop("beforeArchive",None)
        flags.pop("archivedAt",None)
        detach(db,room)
        idx.execute("UPDATE rooms SET active=? WHERE id=?",(int(restore),rid))
        emit(db,PANEL,"restore","已移出归档，等待手动恢复同步。" if restore else "已移出归档，仅保留历史。")
    else:
        raise Problem("不支持的共享会话操作")
    flags["revision"]=flags.get("revision",0)+1
    put(db,"display",flags)
    put(db,"room",room)
    return summary(db)


# Explicitly owned artifacts only. A path from an event, native log reference,
# project root, original chat, or user-supplied filename never reaches cleanup.
FILES=re.compile(r"(?:conversation\.db(?:-wal|-shm|-journal)?|checkpoints/latest\.json|"
                 r"artifacts/guards/[0-9a-f]{64}\.json|artifacts/blobs/[0-9a-f]{2}/[0-9a-f]{64})")
DIRS=re.compile(r"(?:checkpoints|artifacts|artifacts/guards|artifacts/blobs|artifacts/blobs/[0-9a-f]{2}|exports)")


def regular(path,base):
    need(path.absolute()==path.resolve() and path.is_relative_to(base) and path!=base,
         "共享目录或文件发生重定向，已保留内容")
    st=path.lstat()
    need(not stat.S_ISLNK(st.st_mode) and not (getattr(st,"st_file_attributes",0)&0x400),
         "共享会话内有链接，已停止删除")
    need(stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink==1),
         "发现不属于插件的文件类型，已停止删除")
    return stat.S_ISDIR(st.st_mode)


def owned(folder):
    files=[]
    dirs=[]
    exported=False
    need(folder.resolve()==folder and regular(folder,folder.parent),"共享会话目录有误")
    stack=[folder]
    while stack:
        parent=stack.pop()
        for p in parent.iterdir():
            name=p.relative_to(folder).as_posix()
            try:
                is_dir=regular(p,folder)
            except FileNotFoundError:
                if name in ("conversation.db-wal","conversation.db-shm","conversation.db-journal"):
                    continue
                raise
            if is_dir:
                need(DIRS.fullmatch(name),"存在非插件目录，未删除。请先移出自行添加的内容。")
                dirs.append(p)
                stack.append(p)
            elif re.fullmatch(r"exports/conversation-[a-f0-9]{10}\.json",name):
                exported=True
            else:
                need(FILES.fullmatch(name),"发现非插件文件，未删除。请先移出自行添加的内容。")
                files.append(p)
    return files,dirs,exported


def proof(db,meta,folder):
    flags=get(db,"display",{})
    count=scalar(db,"SELECT count(*) FROM events WHERE current=1 AND kind IN "
                 "('user','assistant','legacy','request','update','question','reply','review','blocked')")
    tasks=scalar(db,"SELECT count(*) FROM tasks")
    values=[meta["id"],meta["name"],meta["epoch"],flags.get("revision",0),
            meta["state"],current_seq(db),tasks,count,str(folder)]
    return {"id":meta["id"],"name":meta["name"],"messages":count,"tasks":tasks,
            "stamp":fingerprint(dumps(values)),"epoch":meta["epoch"],"revision":flags.get("revision",0)}


def pending_row(idx,rid):
    if scalar(idx,"SELECT name FROM sqlite_master WHERE type='table' AND name='pending_deletion'"):
        return one(idx,"SELECT * FROM pending_deletion WHERE id=?",rid)


def finish(lib,rid):
    folder=lib.path(rid)
    retained=lib.root/"exports"/rid
    need(folder.parent==lib.root/"rooms" and ROOM_ID.fullmatch(rid),"共享会话编号不正确")
    with database(lib.index) as idx:
        need(pending_row(idx,rid) and not scalar(idx,"SELECT 1 FROM rooms WHERE id=?",rid),
             "缺少已确认的删除记录")
        if folder.exists():
            files,dirs,exported=owned(folder)
            dbpath=folder/"conversation.db"
            if dbpath.exists():
                # Do not touch a database that replaced the original between attempts.
                with database(dbpath,write=False,existing=True) as db:
                    meta=get(db,"room",{})
                    need(meta.get("id")==rid and meta.get("state")=="deleting","会话已更换，未删除")
            if exported:
                need(retained.resolve()==retained and not retained.exists(),"导出保留目录已存在")
                retained.parent.mkdir(parents=True,exist_ok=True)
                need(retained.parent.resolve()==lib.root/"exports" and
                     (folder/"exports").resolve()==folder/"exports","导出位置已变化")
                (folder/"exports").rename(retained)
            # Read-only validation may have recreated WAL support files.
            files,dirs,_=owned(folder)
            for path in sorted(files,key=lambda f:f==dbpath):
                if path.exists():
                    need(not regular(path,folder) and FILES.fullmatch(path.relative_to(folder).as_posix()),
                         "共享会话文件已变化")
                    path.unlink()
            for d in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
                if d.exists():
                    need(regular(d,folder),"共享会话子目录已变化")
                    d.rmdir()
            need(folder.resolve()==folder,"不会删除目录联接")
            folder.rmdir()
        idx.execute("DELETE FROM pending_deletion WHERE id=?",(rid,))
    return {"deleted":rid,"exports":str(retained) if retained.is_dir() else ""}


def manage(lib,name,a):
    from .host import owner
    rid=a.get("room")
    folder=lib.path(rid)
    if name=="deleteSpace":
        need(a.get("confirm") is True,"永久删除需要在插件面板明确确认")
    # Lock order matches pairing. Do not expose these operations through model tools.
    with owner(home()/"maintenance.lock"):
        with database(lib.index) as idx:
            retry=pending_row(idx,rid)
            if retry:
                need(name in ("deletePreview","deleteSpace"),"此共享会话已停止，请重试删除")
                if name=="deletePreview":
                    return {**retry,"retry":True,"epoch":0,"revision":0}
                need(a.get("stamp")==retry["stamp"],"删除确认不匹配")
            else:
                item=one(idx,"SELECT * FROM rooms WHERE id=?",rid)
                need(item,"共享会话已移除")
                with lib.connect(rid) as db:
                    meta=get(db,"room")
                    peer_ids=dict(db.execute("SELECT side,session FROM peers"))
                    need(all(peer_ids.get(s)==item[s] for s in SIDES),"会话标识不匹配")
                    if name=="spaceChange":
                        return change(db,idx,meta,a)
                    need(name in ("deletePreview","deleteSpace"),"不支持的操作")
                    need(not get(db,"pendingEdit"),"请先撤回待应用的编辑。")
                    stale_check(meta,get(db,"display",{}),a)
                    idle(db,meta)
                    report=proof(db,meta,folder)
                    if name=="deletePreview":
                        return report
                    need(a.get("stamp")==report["stamp"],"会话内容有变化，请重新确认删除范围")
                    owned(folder)
                    detach(db,meta)
                    meta["state"]="deleting"
                    put(db,"room",meta)
                    idx.execute("CREATE TABLE IF NOT EXISTS pending_deletion("
                                "id TEXT PRIMARY KEY,name TEXT,stamp TEXT,created REAL,messages INTEGER,tasks INTEGER)")
                    idx.execute("INSERT INTO pending_deletion VALUES(?,?,?,?,?,?)",
                                (rid,meta["name"],report["stamp"],now(),report["messages"],report["tasks"]))
                    idx.execute("DELETE FROM rooms WHERE id=?",(rid,))
        try:
            return finish(lib,rid)
        except (OSError,sqlite3.Error) as ex:
            raise Problem("本机文件仍被占用，已停止协作。释放后可从侧栏重试删除。") from ex

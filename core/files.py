"""Project-relative write leases and version-checked mirror publishing."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import time
import unicodedata

from .base import SIDES, PANEL, Problem, atomic, body, dumps, get, need, now, one, opposite, put, rows, scalar, token, fingerprint
from .access import access, allow
from .store import emit
from .workflow import detail, require_rev

LEASE = 1800
PROTECTED = {".git", ".codex", ".gemini", ".agents", ".ssh", ".aws", ".env", ".cc-switch",
             ".dual-drafts", ".dual-handoff", "node_modules", ".venv", "_backups"}
OFFICE = {".doc", ".docx", ".docm", ".xlsx", ".xls", ".ppt", ".pptx", ".xlsm", ".pptm", ".odt"}


def digest(p):
    try:
        stream=p.open("rb")
    except FileNotFoundError:
        return "-"
    with stream as f:
        need(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "该路径不是普通文件")
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 512), b""):
            h.update(block)
    return h.hexdigest()


def relative(value):
    need(isinstance(value,str) and 0 < len(value) < 1024 and not value.startswith(("/", "\\")),
         "请使用项目相对文件名")
    value = unicodedata.normalize("NFC", value).replace("\\", "/")
    parts = value.split("/")
    need(all(x and x not in (".","..") and not x.endswith((" ", ".")) and not x.startswith(("~$",".~lock."))
             and x.casefold() not in PROTECTED and not x.casefold().startswith(".env.")
             and not (os.path.isreserved(x) if hasattr(os.path,"isreserved") else PureWindowsPath(x).is_reserved())
             and not any(c in x for c in ':*?"<>|\0') for x in parts),
         "文件名或路径不可用于协作")
    return "/".join(parts)


def checked(root, rel, zones=()):
    need(root, "此侧尚未选择工作目录")
    base = Path(root)
    path = base / relative(rel)
    resolved=path.resolve()
    need(base.is_dir() and resolved == path.absolute() and resolved.is_relative_to(base),
         "禁止跨目录、符号链接或目录联接")
    try:
        info=path.stat()
    except FileNotFoundError:
        pass
    else:
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "不支持目录或硬链接文件")
    for zone in zones:
        z = Path(zone)
        z = z if z.is_absolute() else base / z
        need(not path.is_relative_to(z.resolve()), "文件在只读区域内")
    return path


def locks(p):
    if p.suffix.lower() not in OFFICE or not p.parent.is_dir():
        return
    # Office filenames may replace the first two characters with ~$.
    patterns = {"~$" + p.name, "~$" + p.name[2:], ".~lock." + p.name + "#"}
    need(not any((p.parent / n).exists() for n in patterns), "检测到 Office 编辑锁，请先关闭原文件")


def roots(db):
    return {r["side"]: r["root"] for r in rows(db, "SELECT side,root FROM peers")}


def artifacts(base, source, sha):
    if sha == "-":
        return
    folder = base / "artifacts" / "blobs" / sha[:2]
    path = folder / sha
    need(path.resolve() == path, "版本存档目录被重定向")
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / ("." + token(6))
        try:
            shutil.copyfile(source, tmp)
            need(digest(tmp) == sha, "复制期间来源发生变化")
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)
    need(digest(path) == sha, "存档校验失败")


def publish(source, target, expected, sha):
    need(sha != "-" and digest(source) == sha, "源文件已变化")
    need(digest(target) == expected, "目标版本已变化，已阻止覆盖")
    locks(source)
    locks(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name("." + token(10) + ".tmp")
    try:
        shutil.copyfile(source, tmp)
        need(digest(tmp) == sha and digest(source) == sha, "复制时文件发生变化")
        locks(target)
        need(target.resolve()==target,"目标位置在交接期间发生变化")
        need(digest(target) == expected, "发布时目标发生变化")
        # A new path must still be vacant at the instant of publication.
        if expected!="-":
            os.replace(tmp, target)
        elif os.name=="nt":
            os.rename(tmp,target)
        else:
            os.link(tmp,target)
            tmp.unlink()
        need(digest(target) == sha, "发布后的校验失败")
    finally:
        tmp.unlink(missing_ok=True)


def version(db, rel, tid, actor, sha, note):
    return db.execute("INSERT INTO versions(path,task,owner,hash,at,note) VALUES(?,?,?,?,?,?)",
                      (rel,tid,actor,sha,now(),note)).lastrowid


def check_handoff(meta,rel):
    need(meta.get("handoff")!="local","当前共享会话仅允许各自本地编辑。")
    allowed=meta.get("deliverables",[])
    if allowed or meta.get("creation") or meta.get("strictFiles"):
        need(rel in allowed,"请先在项目设置中列出允许交接的具体文件。")


def lease_paths(db, actor, rel):
    meta=get(db,"room")
    dirs=roots(db)
    p=checked(dirs[actor],rel,meta["readonly"])
    other=opposite(actor)
    dst=dirs[other] if access(db,other)=="edit" else ""
    if (meta.get("handoff")=="local" or
            (meta.get("creation") or meta.get("strictFiles")) and rel not in meta.get("deliverables",[])):
        dst=""
    mirror=(p if Path(dst)==Path(dirs[actor]) else checked(dst,rel,meta["readonly"])) if dst else None
    locks(p)
    if mirror and mirror!=p:
        locks(mirror)
    return p,mirror


def file_stamp(path):
    try:
        st=path.stat()
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_nlink
    except FileNotFoundError:
        return None


def verify_lease(entry,p,mirror):
    """Return the identities checked so the worker can guard against a concurrent edit."""
    checks=[(p,entry["hash"])]
    if mirror and mirror!=p:
        checks.append((mirror,entry["mirror"]))
    stamps={}
    for path,expected in checks:
        stamp=file_stamp(path)
        if stamp is None and expected=="-":
            stamps[path]=None
            continue
        need(digest(path)==expected and file_stamp(path)==stamp,
             "文件已变化，请核对版本后提交、交接或重新领取")
        stamps[path]=stamp
    return stamps


def authorized_task(db,actor,a):
    need(actor in SIDES, "请通过已授权的客户端登记文件")
    allow(db,actor,write=True)
    tid = a.get("task")
    t = detail(db,tid)
    require_rev(t,a)
    need((t["parent"] or tid) not in get(db,"room").get("pausedTasks",[]),"此任务仍暂停，未授予写入权限。")
    need(t["owner"] == actor and t["stage"] in ("assigned","running"), "任务未授权当前执行方写入")
    from .agenda import auto, spec, choose
    if auto(t):
        need(t["stage"]=="running" and (t["parent"] or spec(t).get("integrating")), "仅已开始的执行步骤可以写入。")
        need(not t["parent"] or choose(db,spec(t),actor)["ready"],"当前能力与任务要求不匹配。")
    if t["parent"]:
        need(detail(db,t["parent"])["stage"] in ("assigned","running"), "上级任务已暂停")
    return t


def claim(db, folder, actor, a, *, staged=None, reserve=False, compact=False):
    t=authorized_task(db,actor,a)
    tid=t["id"]
    rel, action = relative(a.get("path")), a.get("action","claim")
    from .capabilities import check_path
    if action not in ("release","reconcile"):
        check_path(db,actor,rel)
    meta = get(db,"room")
    dirs = roots(db)
    if a.get("sync"):
        allow(db,opposite(actor),write=True)
        if dirs[opposite(actor)] and dirs[opposite(actor)]!=dirs[actor]:
            check_handoff(meta,rel)
            check_path(db,opposite(actor),rel)
    p,mirror=lease_paths(db,actor,rel) if staged is None else staged[1]
    entry = one(db, "SELECT * FROM files WHERE path=?", rel)
    active = entry and entry["state"] == "claimed" and entry["expires"] > now()
    owned = (entry and entry["owner"] == actor and entry["task"] == tid and
             entry["epoch"] == meta["epoch"] and entry["revision"] == t["rev"])
    if entry and entry["state"]=="claimed" and staged is None:
        from .generated import staged_version, retire_reservation
        if staged_version(db,entry["version"]):
            if action in ("release","reconcile") or (action=="claim" and not active):
                # Any failed operation below rolls this change back to the caller's savepoint.
                retire_reservation(db,entry["version"])
            elif action!="renew":
                raise Problem("此文件已预留为生成物，请用原清单 publish 核对。")
    if action=="reconcile":
        need(owned and entry["state"]=="claimed" and entry["base"]==a.get("base"),
             "移走核对需要原任务、当前授权和领取时的基线")
        need(entry["base"]!="-" and digest(p)=="-","请确认原文件已经移走")
        target=a.get("movedTo")
        if target:
            target=relative(target)
            dest=checked(dirs[actor],target)
            need(digest(dest)==entry["base"],"目标文件与原基线不符，保留编辑权")
            state="moved"
            note="已核对移走位置 "+target
        else:
            need(a.get("missing") is True and a.get("note"),"请明确确认文件已不存在并填写原授权或核对依据")
            state="missing"
            note="已核对原路径缺失 "+body(a["note"],300)
        vid=version(db,rel,tid,actor,"-",note)
        db.execute("UPDATE files SET version=?,state=?,expires=0,hash='-',updated=? WHERE path=?",(vid,state,now(),rel))
        emit(db,actor,"file",rel+" · "+note,task=tid,detail={"category":a.get("category","source")})
        return {"version":vid,"path":rel,"state":state,"hash":"-","movedTo":target}
    if action in ("claim","renew"):
        need(not active or owned, "已有其他任务持有此文件")
        if active and owned:
            need(not a.get("base") or entry["base"]==a["base"],"领取基线不一致")
            verify_lease(entry,p,mirror)
            need(entry["expires"]>now(),"租约已到期，请核对后重新领取")
            db.execute("UPDATE files SET expires=? WHERE path=?", (now()+LEASE,rel))
        else:
            need(action == "claim", "租约失效，请重新获取文件状态")
            sha = digest(p)
            other = (sha if mirror==p else digest(mirror)) if mirror else "-"
            if a.get("base"):
                need(a["base"] == sha, "文件版本已变化")
            if entry and entry["state"] == "claimed" and not active:
                need(sha == entry["base"] or a.get("base") == sha, "前一租约已过期且文件有变更，请核对版本")
            artifacts(folder, p, sha)
            vid = version(db,rel,tid,actor,sha,"开始编辑")
            if sha != "-":
                from .storage import record_origin
                record_origin(db,vid,dirs[actor],p,a.get("category"))
            db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (rel,tid,actor,meta["epoch"],t["rev"],sha,other,now()+LEASE,vid,"claimed",sha,now()))
            emit(db,actor,"claim","已领取文件 " + rel,task=tid,detail={"category":a.get("category","source")})
        ret = one(db, "SELECT * FROM files WHERE path=?",rel)
        if reserve:
            stamps=verify_lease(ret,p,mirror)
            return {"version":ret["version"],"base":ret["base"],"mirror":ret["mirror"],
                    "stamps":[stamps[p],stamps[mirror] if mirror else None]}
        ret["requireDraft"] = meta.get("handoff")=="draft" or p.suffix.lower() in OFFICE
        if not compact or ret["requireDraft"]:
            ret["draft"] = str(draft_path(dirs[actor],meta["id"],actor,rel))
        return ret
    need(active and owned, "文件所有权已变更或租约到期")
    if action == "release":
        need(digest(p) == entry["base"], "文件已修改，请提交版本后再交接")
        sha = entry["base"]
        state = "released"
    elif action == "commit":
        need(a.get("base") == entry["base"], "缺少本次领取的基线哈希")
        need(a.get("draft") or (meta.get("handoff")!="draft" and p.suffix.lower() not in OFFICE),
             "请使用独立修订副本提交。")
        src=staged[0] if staged is not None else draft_path(dirs[actor],meta["id"],actor,rel) if a.get("draft") else p
        sha = digest(src)
        need(sha != "-", "未找到修订文件")
        need(a.get("hash") == sha, "提交的文件哈希与当前修订不符")
        if mirror and p != mirror:
            need(digest(mirror) == entry["mirror"], "对端文件已发生变化，请先处理冲突")
        artifacts(folder,src,sha)
        if src != p:
            publish(src,p,entry["base"],sha)
        if a.get("sync") and mirror and p != mirror:
            need(entry["mirror"] in ("-",entry["base"],sha), "两端初始版本存在分歧，请另存后合并")
            artifacts(folder,mirror,entry["mirror"])
            publish(p,mirror,entry["mirror"],sha)
        state = "committed"
    else:
        raise Problem("不支持的文件操作")
    note = body(a.get("note") or ("已提交" if state=="committed" else "释放未修改文件"), 300)
    vid = version(db,rel,tid,actor,sha,note)
    if sha != "-":
        from .storage import record_origin
        record_origin(db,vid,dirs[actor],p,a.get("category"))
    db.execute("UPDATE files SET version=?,state=?,expires=0,hash=?,updated=? WHERE path=?",
               (vid,state,sha,now(),rel))
    emit(db,actor,"file",f"{rel} · {note} · {sha}",task=tid,detail={"category":a.get("category","source")})
    return {"version":vid, "path":rel, "hash":sha, "state":state}


def draft_path(root,rid,side,rel):
    p = Path(root) / ".dual-drafts" / rid / side / relative(rel)
    need(p.resolve() == p.absolute() and (not p.is_file() or p.stat().st_nlink == 1), "草稿目录不可重定向")
    return p


def edit_key(actor,rel):
    return "editor:"+actor+":"+fingerprint(rel)


def guard_write(db, actor, filenames, cwd, call=""):
    """Gate declared editor paths. Shell tools cannot be fully mediated by native hooks."""
    meta = get(db,"room")
    allow(db,actor,write=True)
    base = roots(db).get(actor)
    need(meta["state"] == "active" and base, "此房间只允许会话协作，或已暂停")
    for name in filenames:
        path = (Path(cwd or base) / name).absolute()
        need(path.is_relative_to(base), "请在配对项目范围内编辑")
        if path.is_relative_to(Path(base)/".dual-handoff"):
            from .generated import guard_stage
            guard_stage(db,actor,path,base)
            continue
        is_draft = path.is_relative_to(Path(base) / ".dual-drafts" / meta["id"] / actor)
        if is_draft:
            rel = str(path.relative_to(Path(base) / ".dual-drafts" / meta["id"] / actor)).replace("\\","/")
            draft_path(base,meta["id"],actor,rel)
        else:
            rel = path.relative_to(base).as_posix()
        from .capabilities import check_path
        check_path(db,actor,rel)
        source = checked(base,rel,meta["readonly"])
        locks(source)
        q = one(db,"SELECT f.*,t.stage,t.rev FROM files f JOIN tasks t ON t.id=f.task AND t.owner=f.owner WHERE f.path=?",rel)
        need(q and q["owner"]==actor and q["state"]=="claimed" and q["expires"]>now()
             and q["epoch"]==meta["epoch"] and q["stage"] in ("assigned","running")
             and q["revision"]==q["rev"], "请先用 room_claim 领取该文件或使用已授权的独立修订副本")
        from .generated import staged_version
        need(not staged_version(db,q["version"]),"此文件已预留为生成物，请写入该批次的独立暂存目录。")
        if not is_draft:
            need(source.suffix.lower() not in OFFICE and meta.get("handoff")!="draft", "请先写入专用修订副本")
            need(digest(source) == q["hash"], "外部版本已改变，请核对修改后另存草稿")
            put(db,edit_key(actor,rel),{"version":q["version"],"hash":q["hash"],"at":now(),"call":fingerprint(call)})


def guard_after(db, actor, filenames, cwd, call=""):
    meta=get(db,"room")
    base=roots(db).get(actor)
    if not base or meta["state"]!="active" or access(db,actor)!="edit":
        return
    for name in filenames:
        p=(Path(cwd or base)/name).absolute()
        if (not p.is_relative_to(base) or p.is_relative_to(Path(base)/".dual-drafts")
                or p.is_relative_to(Path(base)/".dual-handoff")):
            continue
        rel=p.relative_to(base).as_posix()
        key=edit_key(actor,rel)
        prior=get(db,key,{})
        if not prior or prior["call"]!=fingerprint(call):
            continue
        db.execute("DELETE FROM meta WHERE key=?",(key,))
        if not 0<=now()-prior["at"]<LEASE:
            continue
        p=checked(base,rel,meta["readonly"])
        locks(p)
        db.execute("UPDATE files SET hash=? WHERE path=? AND owner=? AND state='claimed' "
                   "AND epoch=? AND version=? AND hash=? AND expires>? AND EXISTS(SELECT 1 FROM tasks t "
                   "WHERE t.id=files.task AND t.owner=files.owner AND t.rev=files.revision "
                   "AND t.stage IN ('assigned','running'))",
                   (digest(p),rel,actor,meta["epoch"],prior["version"],prior["hash"],now()))

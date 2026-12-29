"""Use host evidence to narrow a room grant. No command, permission change or model call."""
from __future__ import annotations

from datetime import datetime
import json
import math
from pathlib import Path

from .base import fingerprint, get, need, now, one, put

SCOPE = "codex:workspace"
TAIL = 4 << 20
DENIED = {"read-only","readonly","none","denied","false","no"}
CAN_WRITE = {"workspace-write","danger-full-access","project","allowed","true","write"}


def absolute(value):
    if not isinstance(value,str) or not value or "\x00" in value or len(value)>4096:
        return None
    path=Path(value)
    return path if path.is_absolute() and ".." not in path.parts else None


def context_time(row):
    value=row.get("timestamp")
    try:
        at=(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp() if isinstance(value,str)
            else float(value))
        if at>1e11:
            at/=1000
        return at if math.isfinite(at) and 0<at<=now()+60 else 0
    except (ValueError,OverflowError,TypeError,OSError):
        return 0


def scope(row,session,project):
    """A Codex workspace includes the turn cwd. writable_roots lists additional roots.
    A structured filesystem policy can restrict it further. Store only project-local limits.
    """
    p=row.get("payload")
    root=absolute(project)
    if not root or not isinstance(p,dict) or row.get("type")!="turn_context":
        return None
    if not p.get("sandbox_policy") and not p.get("permission_profile"):
        return None
    policy=p.get("sandbox_policy") or {}
    if not isinstance(policy,dict):
        return None
    mode=policy.get("type")
    cwd=absolute(p.get("cwd"))
    extras=policy.get("writable_roots")
    paths=[cwd]+[absolute(x) for x in (extras if isinstance(extras,list) else [])]
    verdict=None
    if mode=="workspace-write":
        verdict=any(parent and root.is_relative_to(parent) for parent in paths) if any(paths) else None
    elif mode=="danger-full-access":
        verdict=True
    elif mode=="read-only":
        verdict=False
    exclusions=set()
    native=p.get("permission_profile")
    if native is not None and verdict is not False:
        fs=native.get("file_system") if isinstance(native,dict) else None
        if isinstance(fs,dict) and fs.get("type")=="restricted":
            matches=[]
            entries=fs.get("entries")
            for rule in entries if isinstance(entries,list) else []:
                if not isinstance(rule,dict):
                    continue
                item=rule.get("path")
                if not isinstance(item,dict) or item.get("type")!="path":
                    continue
                path=absolute(item.get("path"))
                if not path:
                    continue
                write=rule.get("access")=="write"
                if root.is_relative_to(path):
                    matches.append((len(path.parts),write))
                elif not write and path.is_relative_to(root):
                    exclusions.add(path.relative_to(root).as_posix())
            if matches:
                depth=max(length for length,_ in matches)
                verdict=all(ok for length,ok in matches if length==depth)
            else:
                verdict=None
        elif not (isinstance(native,dict) and
                  (native.get("type")=="disabled" or isinstance(fs,dict) and fs.get("type")=="unrestricted")):
            verdict=None
    return {"binding":fingerprint(session+"\n"+project),"at":context_time(row),
            "allowed":verdict,"excluded":sorted(exclusions)}


def current(db):
    item=get(db,SCOPE)
    if item:
        peer=one(db,"SELECT session,root FROM peers WHERE side='codex'")
        if item.get("binding")==fingerprint(peer["session"]+"\n"+(peer["root"] or "")):
            return item
        return {"allowed":None,"at":0}
    return None


def remember(db,item):
    if not item:
        return
    previous=current(db)
    if not previous or item["at"]>=previous.get("at",0):
        put(db,SCOPE,item)


def recent(session,project,paths):
    """Backfill a legacy cursor without replaying the transcript. Caller verifies identity."""
    from .volumes import header
    latest=None
    for path in paths:
        if path.suffix.lower()!=".jsonl":
            continue
        try:
            stat=path.stat()
            if stat.st_nlink!=1 or path.resolve()!=path:
                continue
            with path.open("rb") as f:
                if header(f)!=session:
                    continue
                start=f.tell()
                offset=max(start,stat.st_size-TAIL)
                f.seek(offset)
                block=f.read(TAIL)
            if offset>start:
                block=block.partition(b"\n")[2]
            for line in reversed(block.split(b"\n")):
                if b'"turn_context"' not in line[:256]:
                    continue
                row=json.loads(line)
                if not isinstance(row,dict) or row.get("type")!="turn_context":
                    continue
                item=scope(row,session,project)
                if item and item["at"] and (not latest or item["at"]>latest["at"]):
                    latest=item
                break
        except (OSError,ValueError,TypeError,RecursionError,RuntimeError):
            continue
    return latest


def write_access(db,side,root,grant,profile,*,observed=None):
    """Return True, False or unknown with a concrete explanation for the panel."""
    if grant!="edit":
        return False,"协作权限为"+("仅聊天" if grant=="chat" else "只读")+"，请在「配对与权限」核对"
    project=absolute(root)
    if not project:
        return False,"未设置项目目录"
    try:
        if not project.is_dir() or project.resolve()!=project or project==Path(project.anchor):
            return False,"当前项目目录不可用，请核对项目路径"
    except (RuntimeError,OSError):
        return False,"无法访问当前项目目录"
    for zone in get(db,"room").get("readonly",[]):
        z=Path(zone)
        if project.is_relative_to((z if z.is_absolute() else project/z).resolve()):
            return False,"项目目录位于协作只读区域"
    reported=str(profile.get("write","unknown")).lower()
    if reported in DENIED:
        return False,"原聊天为只读，不能执行写入步骤"
    if side=="codex":
        native=observed if observed is not None else current(db)
        if native is not None:
            if native.get("allowed") is False:
                return False,"原聊天未授权当前项目写入，请核对项目和客户端权限"
            if native.get("allowed") is not True:
                return None,"尚未核实当前项目的原生写入范围"
            if reported in CAN_WRITE:
                return True,""
    if reported not in CAN_WRITE:
        return None,"尚未收到原聊天的写入能力，请核实后上报"
    if side=="codex" and reported=="workspace-write" and "roots" in profile and not profile["roots"]:
        return None,"尚未核实 Codex 工作目录，请核对原聊天的项目"
    if profile.get("roots") and not any(
            (base:=absolute(item)) and project.is_relative_to(base) for item in profile["roots"]):
        return False,"记录的可写目录不包含当前项目，请先核对原聊天的工作目录"
    return True,""


def check_path(db,side,rel):
    """Host read-only subtrees are not writable through a plugin lease."""
    if side!="codex":
        return
    native=current(db)
    if native is not None:
        need(native.get("allowed") is True,"尚未核实 Codex 对当前项目的写入权限。")
        need(not any(Path(rel).is_relative_to(zone) for zone in native.get("excluded",[])),
             "该路径在原聊天的只读范围内。")

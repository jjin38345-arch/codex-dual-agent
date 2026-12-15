"""Bounded file operations. The lease and file checks are shared with the single-file API."""
from pathlib import Path
import sqlite3

from .access import allow, access
from .base import Problem, SIDES, get, need, now, one, scalar, rows, fingerprint, dumps
from .files import claim, checked, digest, relative, roots, locks, LEASE

OPS=("inspect","claim","renew","commit","release","reconcile")
FIELDS={"action","path","base","hash","note","draft","sync","movedTo","missing","category"}


def entries(args):
    batch=args.get("action")=="batch"
    items=args.get("items") if batch else [args]
    need(isinstance(items,list) and 1<=len(items)<=100,"每批需明确列出 1 到 100 个文件")
    seen=set()
    normalized=[]
    for raw in items:
        need(isinstance(raw,dict) and (not batch or set(raw)<=FIELDS),"每项只接受文件操作参数")
        op=raw.get("action") or args.get("operation") or "claim"
        need(op in OPS,"不支持此文件操作")
        rel=relative(raw.get("path"))
        need(rel.casefold() not in seen,"同一批次不允许重复路径")
        seen.add(rel.casefold())
        item={**raw,"action":op,"path":rel,"task":args.get("task"),"rev":args.get("rev")}
        if "category" in item:
            need(item["category"] in ("source","generated","archive"),"文件分类无效")
        for k in ("draft","sync","missing"):
            need(k not in raw or type(raw[k]) is bool,"文件开关值不正确")
        normalized.append(item)
    return normalized


def guarded_paths(db,items):
    bases=[Path(p) for p in roots(db).values() if p]
    return {entry["path"]:{base/entry["path"] for base in bases}
            for entry in items if entry["action"] in ("claim","renew","reconcile")}


def run(db,folder,actor,args,blocked=()):
    items=entries(args)
    batch=args.get("action")=="batch"
    results=[]
    for item in items:
        db.execute("SAVEPOINT file_op")
        path=item["path"]
        try:
            need(path not in blocked,"另一共享会话正在编辑此文件")
            if item["action"]=="inspect":
                allow(db,actor)
                p=checked(roots(db)[actor],path)
                result={"path":path,"hash":digest(p),"entry":one(db,"SELECT * FROM files WHERE path=?",path)}
            else:
                result=claim(db,folder,actor,item)
            if not batch:
                db.execute("RELEASE file_op")
                return result
            compact={k:v for k,v in result.items() if k in ("path","state","version","base","hash","expires","requireDraft","movedTo")}
            if result.get("requireDraft"):
                compact["draft"]=result["draft"]
            if item["action"]=="inspect" and result.get("entry"):
                compact.update({k:result["entry"][k] for k in ("owner","version","state","expires","base")})
            results.append({**compact,"action":item["action"],"ok":True})
        except (ValueError,OSError,sqlite3.Error) as exc:
            db.execute("ROLLBACK TO file_op")
            if not batch:
                raise
            results.append({"path":path,"action":item["action"],"ok":False,
                "error":str(exc) if isinstance(exc,Problem) else "文件暂不可用，请核对占用和访问权限"})
        finally:
            if batch:
                db.execute("RELEASE file_op")
    return {"items":results,"succeeded":sum(x["ok"] for x in results),"failed":sum(not x["ok"] for x in results)}


def clear_before_submit(db,task):
    held=rows(db,"SELECT path,owner,base FROM files WHERE task=? AND state='claimed' ORDER BY path",task)
    if not held:
        return
    dirs=roots(db)
    problems=[]
    for entry in held[:12]:
        try:
            current=digest(checked(dirs[entry["owner"]],entry["path"]))
            action="release" if current==entry["base"] else "reconcile" if current=="-" else "commit"
        except (Problem,OSError):
            action="inspect"
        problems.append(entry["path"]+" → "+action)
    raise Problem(f"还有 {len(held)} 个文件需要交接，请使用 room_claim batch。"+"、".join(problems))


def maintain(lib,rid):
    """Never revive expired leases or leases of stopped, transferred or reconfigured tasks."""
    from .host import owner
    from .base import home
    with lib.connect(rid,False) as db:
        if get(db,"room")["state"]!="active" or not scalar(db,"SELECT 1 FROM files "
             "WHERE state='claimed' AND expires BETWEEN ? AND ? LIMIT 1",now(),now()+LEASE/3):
            return
    with owner(home()/"file-ownership.lock"),lib.connect(rid) as db:
        meta=get(db,"room")
        if meta["state"]!="active":
            return
        for side in SIDES:
            p=get(db,"presence:"+side,{})
            if access(db,side)!="edit" or p.get("state")!="busy" or now()-p.get("at",0)>LEASE:
                continue
            leases=rows(db,"SELECT f.* FROM files f JOIN tasks t ON t.id=f.task "
                "WHERE f.epoch=? AND f.revision=t.rev AND f.owner=t.owner AND t.owner=? AND t.stage='running' "
                "AND f.state='claimed' AND f.expires>? AND f.expires<=? "
                "AND (t.parent='' OR EXISTS(SELECT 1 FROM tasks a WHERE a.id=t.parent AND a.stage='running'))",
                meta["epoch"],side,now(),now()+LEASE/3)
            for row in leases:
                try:
                    p=checked(roots(db)[side],row["path"],meta["readonly"])
                    locks(p)
                    if digest(p)!=row["hash"]:
                        continue
                    db.execute("UPDATE files SET expires=? WHERE path=? AND expires>?",(now()+LEASE,row["path"],now()))
                except (OSError,ValueError):
                    continue


def review_stamp(db,task):
    """Fixed-scope, versioned delivery plus current bytes. Any uncertainty forces a fresh review."""
    meta=get(db,"room")
    scope=[meta["epoch"],meta.get("access"),meta["readonly"],meta.get("handoff"),meta.get("deliverables")]
    versions=rows(db,"SELECT id,path,hash,owner,task FROM versions WHERE task=? OR task=? ORDER BY id",
                  task["id"],task["parent"])
    scope.append(versions)
    parent=one(db,"SELECT text,proposal,spec FROM tasks WHERE id=?",task["parent"])
    if parent:
        import json
        cfg=json.loads(parent["spec"])
        scope.append([parent["text"],parent["proposal"],cfg.get("constraints"),cfg.get("verification")])
    scope.append(rows(db,"SELECT id,text,valid FROM decisions WHERE task IN (?,?,'') ORDER BY id",task["id"],task["parent"]))
    scope.append(scalar(db,"SELECT max(seq) FROM events WHERE current=1 AND kind IN ('user','request') "
                        "AND coalesce(json_extract(detail,'$.archive'),0)=0"))
    current=rows(db,"SELECT * FROM files WHERE task IN (?,?) ORDER BY path",task["id"],task["parent"])
    if {r["path"] for r in current}!={r["path"] for r in versions}:
        return ""
    for row in current:
        if row["state"] not in ("committed","released"):
            return ""
        try:
            p=checked(roots(db)[row["owner"]],row["path"])
            if digest(p)!=row["hash"]:
                return ""
        except (OSError,ValueError):
            return ""
    return fingerprint(dumps(scope))

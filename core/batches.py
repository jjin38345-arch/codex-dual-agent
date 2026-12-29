"""Bounded file operations. The lease and file checks are shared with the single-file API."""
from pathlib import Path
import json
import sqlite3

from .access import allow, access
from .base import Problem, SIDES, get, need, now, one, scalar, rows, fingerprint, dumps
from .files import claim, checked, digest, relative, roots, lease_paths, verify_lease, file_stamp, LEASE

POLICY="执行中按活动自动续期。无需定时 renew、查上下文或重复报进度。过期先核对再领取。"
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
    if args.get("action") in ("stage","publish"):
        from .generated import handoff
        return handoff(db,folder,actor,args,blocked)
    if args.get("action")=="preflight":
        from .files import authorized_task
        authorized_task(db,actor,args)
        return preflight(db,args["task"],args.get("offset",0))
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
                result=claim(db,folder,actor,item,compact=batch)
            if not batch:
                db.execute("RELEASE file_op")
                if item["action"] in ("claim","renew"):
                    result["leasePolicy"]=POLICY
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
    output={"items":results,"succeeded":sum(x["ok"] for x in results),"failed":sum(not x["ok"] for x in results)}
    if any(r["ok"] and r["action"] in ("claim","renew") for r in results):
        output["leasePolicy"]=POLICY
    return output


def preflight(db,task,offset=0,limit=100):
    """Return every outstanding file through bounded pages, never granting an expired write."""
    need(type(offset) is int and 0<=offset<2**31,"文件检查起点无效")
    total=scalar(db,"SELECT count(*) FROM files WHERE task=? AND state='claimed'",task)
    held=rows(db,"SELECT * FROM files WHERE task=? AND state='claimed' ORDER BY path LIMIT ? OFFSET ?",
              task,limit,offset)
    pending={}
    for key,raw in db.execute("SELECT key,value FROM meta WHERE key GLOB 'bundle:*' AND json_extract(value,'$.task')=?",(task,)):
        manifest=json.loads(raw)
        pending.update({value["version"]:key[7:] for name,value in manifest["files"].items() if name not in manifest["done"]})
    items=[]
    for entry in held:
        item={"path":entry["path"],"base":entry["base"],"expired":entry["expires"]<=now()}
        bundle=pending.get(entry["version"])
        action="inspect"
        try:
            p,other=lease_paths(db,entry["owner"],entry["path"])
            current=digest(p)
            if bundle:
                item["bundle"]=bundle
                verify_lease(entry,p,other)
                action="publish"
            elif current=="-" and entry["base"]!="-":
                action="reconcile"
            elif item["expired"]:
                action="claim" if current==entry["base"] else "inspect"
            elif current==entry["base"]:
                action="release"
            else:
                action="commit"
        except (ValueError,OSError) as exc:
            item["error"]=str(exc) if isinstance(exc,Problem) else "文件暂时无法核对"
        items.append({**item,"action":action})
    return {"total":total,"items":items,"nextOffset":offset+limit if total>offset+limit else None}


def clear_before_submit(db,task):
    result=preflight(db,task,limit=12)
    if result["total"]:
        problems=[i["path"]+" → "+i["action"] for i in result["items"]]
        raise Problem(f"还有 {result['total']} 个文件需要交接。room_claim preflight 查看全部，普通文件用 batch。"+
                      "、".join(problems))


def due(db):
    stamp=now()
    return get(db,"room")["state"]=="active" and scalar(db,"SELECT 1 FROM files WHERE state='claimed' "
                  "AND expires>? AND expires<=? LIMIT 1",stamp,stamp+LEASE/3)


def eligible(db):
    from .background import active
    from .agenda import auto, choose, spec
    ready={}
    for side in SIDES:
        work=active(db,side)
        if not work or access(db,side)!="edit":
            continue
        task=one(db,"SELECT * FROM tasks WHERE id=?",work["task"])
        if auto(task) and task["parent"] and not choose(db,spec(task),side)["ready"]:
            continue
        stamp=now()
        leases=rows(db,"SELECT f.* FROM files f JOIN versions v ON f.version=v.id AND f.base=v.hash "
                    "AND f.task=v.task AND f.owner=v.owner AND f.path=v.path "
                    "WHERE f.owner=? AND f.task=? AND f.revision=? AND f.epoch=? AND f.state='claimed' "
                    "AND f.expires>? AND f.expires<=? ORDER BY f.expires",
                    side,work["task"],work["rev"],work["epoch"],stamp,stamp+LEASE/3)
        for row in leases:
            ready[row["path"]]=(row,work["since"])
    return ready


def maintain(lib,rid):
    """Hash without a writer lock, then revalidate each lease and file before extending it."""
    from .host import owner
    from .base import home
    checked_files={}
    with lib.connect(rid,False) as db:
        if not due(db):
            return 0
        for path,(row,since) in eligible(db).items():
            try:
                files=lease_paths(db,row["owner"],path)
                checked_files[path]=(row,since,verify_lease(row,*files))
            except (OSError,ValueError):
                continue
    if not checked_files:
        return 0
    count=0
    with owner(home()/"file-ownership.lock"),lib.connect(rid) as db:
        for path,(row,since) in eligible(db).items():
            saved=checked_files.get(path)
            if not saved or saved[:2]!=(row,since):
                continue
            try:
                files=lease_paths(db,row["owner"],path)
                if saved[2]!={p:file_stamp(p) for p in files if p}:
                    continue
                stamp=now()
                count+=db.execute("UPDATE files SET expires=? WHERE path=? AND expires>?",
                                  (stamp+LEASE,path,stamp)).rowcount
            except (OSError,ValueError):
                continue
    return count


def review_stamp(db,task):
    """Fixed-scope, versioned delivery plus current bytes. Any uncertainty forces a fresh review."""
    meta=get(db,"room")
    scope=[meta["epoch"],meta.get("access"),meta["readonly"],meta.get("handoff"),meta.get("deliverables")]
    versions=rows(db,"SELECT id,path,hash,owner,task FROM versions WHERE task=? OR task=? ORDER BY id",
                  task["id"],task["parent"])
    scope.append(versions)
    parent=one(db,"SELECT text,proposal,spec FROM tasks WHERE id=?",task["parent"])
    if parent:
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

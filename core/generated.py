"""Bounded manifests for generated outputs. The project stays untouched until publish."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .base import Problem, get, need, now, one, put, rows, scalar, token
from .files import (LEASE, authorized_task, claim, digest, lease_paths, locks,
                    relative, roots, verify_lease)

MAX_ITEMS=100
MAX_BYTES=512*1024
SHA=r"[0-9a-f]{64}"
BUNDLE=r"[0-9a-f]{24}"


def _path(root,rel=""):
    path=root/relative(rel) if rel else root
    need(path.resolve()==path and (not path.exists() or path.stat().st_nlink==1),
         "暂存文件或目录被重定向，请核对路径")
    return path


def directory(db,actor,bundle):
    meta=get(db,"room")
    root=roots(db).get(actor)
    need(root and re.fullmatch(BUNDLE,bundle or ""),"请提供 stage 返回的批次编号")
    path=Path(root)/".dual-handoff"/meta["id"]/actor/bundle
    need(path.resolve()==path,"暂存目录不可重定向")
    return path


def staged_version(db,version):
    # Only unfinished bundles have a record. Each path is bound to one exact version.
    return scalar(db,"SELECT 1 FROM meta AS m,json_each(m.value,'$.files') AS f "
                  "WHERE m.key GLOB 'bundle:*' AND json_extract(f.value,'$.version')=? LIMIT 1",version)


def retire_reservation(db,version):
    """Forget released or superseded entries without touching other drafts in the batch."""
    key=scalar(db,"SELECT m.key FROM meta AS m,json_each(m.value,'$.files') AS f "
               "WHERE m.key GLOB 'bundle:*' AND json_extract(f.value,'$.version')=? LIMIT 1",version)
    if key:
        data=get(db,key)
        data["files"]={k:v for k,v in data["files"].items() if v["version"]!=version}
        if data["files"].keys()-data["done"].keys():
            put(db,key,data)
        else:
            db.execute("DELETE FROM meta WHERE key=?",(key,))


def load_bundle(db,actor,a):
    key=a.get("bundle")
    need(isinstance(key,str) and re.fullmatch(BUNDLE,key),"请提供 stage 返回的批次编号")
    record=get(db,"bundle:"+key)
    need(record and record["actor"]==actor and record["task"]==a.get("task")
         and record["rev"]==a.get("rev") and record["epoch"]==a.get("epoch"),
         "暂存批次已完成、已失效或不属于此任务。请核对当前任务和文件记录。")
    return record


def unique_object(pairs):
    data=dict(pairs)
    need(len(data)==len(pairs),"清单字段重复")
    return data


def read_manifest(path,expected,record):
    need(isinstance(expected,str) and re.fullmatch(SHA,expected),"请提供清单文件的 SHA-256")
    need(path.is_file() and path.stat().st_size<=MAX_BYTES,"请在 manifest 路径写入不超过 512 KiB 的 JSON 清单")
    with path.open("rb") as stream:
        raw=stream.read(MAX_BYTES+1)
    need(len(raw)<=MAX_BYTES and hashlib.sha256(raw).hexdigest()==expected,"清单已变更，请重新核对")
    try:
        data=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique_object)
    except (ValueError,RecursionError):
        raise Problem("清单格式无效，请使用由 path、hash 两个字段组成的 JSON 数组。") from None
    need(isinstance(data,list) and 1<=len(data)<=MAX_ITEMS,"请列出本批次的生成物")
    found={}
    for item in data:
        need(isinstance(item,dict) and set(item)=={"path","hash"} and isinstance(item["hash"],str)
             and re.fullmatch(SHA,item["hash"]),"每项只接受 path 与小写 SHA-256 hash")
        rel=relative(item["path"])
        need(rel not in found and rel in record["files"] and rel==item["path"],"清单路径重复或超出本次预留范围")
        found[rel]=item["hash"]
    need(record["files"].keys()-record["done"].keys()<=found.keys(),"清单缺少未交接文件，未执行提交")
    need(all(found.get(path,sha)==sha for path,sha in record["done"].items()),
         "清单试图改变已交接项，请为新的修订单独领取")
    return found


def paths_for_lock(db,actor,a):
    """Called under the shared ownership lock. Recheck the grant in the write transaction."""
    from .batches import entries
    op=a.get("action")
    if op=="preflight":
        return []
    if op=="publish":
        if a.get("requestId") and not get(db,"bundle:"+str(a.get("bundle"))):
            # The final successful request retired the reservation. execute_op must
            # still verify caller, epoch and request digest before returning the receipt.
            return []
        info=load_bundle(db,actor,a)
        return [{"action":"claim","path":p} for p in info["files"] if p not in info["done"]]
    if op=="stage":
        data=a.get("items")
        need(isinstance(data,list) and 1<=len(data)<=MAX_ITEMS,"每批需明确列出 1 到 100 个文件")
        need(all(isinstance(i,dict) and set(i)<={"path","base","category"} and
                 i.get("category","generated")=="generated" and
                 (i.get("base","-")=="-" or isinstance(i["base"],str) and re.fullmatch(SHA,i["base"]))
                 for i in data),"stage 只接受具体生成物路径和可核实的原版本 base")
        return entries({**a,"action":"batch","operation":"claim"})
    return entries(a)


def _stage_one(db,folder,actor,a,rel,item):
    current=one(db,"SELECT state,expires,version FROM files WHERE path=?",rel)
    if current and current["state"]=="claimed":
        need(current["expires"]<=now() and not staged_version(db,current["version"]),
             "文件已领取，请核对原批次或先完成交接")
    return claim(db,folder,actor,{"action":"claim","task":a["task"],"rev":a["rev"],
                 "path":rel,"base":item.get("base","-"),"category":"generated"},reserve=True)


def _reservation(db,info,rel):
    row=one(db,"SELECT f.* FROM files f JOIN versions v ON v.id=f.version AND f.base=v.hash "
            "AND f.owner=v.owner AND f.task=v.task AND f.path=v.path WHERE f.path=?",rel)
    proof=info["files"][rel]
    need(row and row["task"]==info["task"] and row["owner"]==info["actor"] and row["path"]==rel
         and row["state"]=="claimed" and row["revision"]==info["rev"] and row["epoch"]==info["epoch"]
         and row["version"]==proof["version"] and row["base"]==row["hash"]==proof["base"]
         and row["mirror"]==proof["mirror"],"版本、基线或编辑权已变化，请核对原任务")
    return row


def guard_stage(db,actor,path,base):
    top=Path(base)/".dual-handoff"/get(db,"room")["id"]/actor
    need(path.is_relative_to(top) and path.resolve()==path,"只能写入当前批次的独立暂存目录")
    parts=path.relative_to(top).parts
    need(len(parts)>=2 and re.fullmatch(BUNDLE,parts[0]),"请先领取暂存批次")
    info=get(db,"bundle:"+parts[0])
    need(info and info["actor"]==actor and info["epoch"]==get(db,"room")["epoch"],"暂存批次已失效")
    authorized_task(db,actor,info)
    if parts[1:]==("manifest.json",):
        _path(top/parts[0],"manifest.json")
        need(any(_reservation(db,info,p)["expires"]>now() for p in info["files"] if p not in info["done"]),
             "编辑权已到期，请核对暂存批次")
        return
    need(parts[1]=="files" and len(parts)>2,"请写入指定的 files 子目录")
    rel=relative("/".join(parts[2:]))
    need(rel in info["files"] and rel not in info["done"],"不属于当前未交付的生成物")
    _path(top/parts[0]/"files",rel)
    row=_reservation(db,info,rel)
    need(row["expires"]>now(),"编辑权已到期，请先核对")
    verify_lease(row,*lease_paths(db,actor,rel))


def _publish_one(db,folder,actor,info,rel,sha,root):
    entry=_reservation(db,info,rel)
    p,mirror=lease_paths(db,actor,rel)
    stamps=verify_lease(entry,p,mirror)
    current=[list(stamps[x]) if x and stamps[x] else None for x in (p,mirror)]
    need(info["files"][rel]["stamps"]==current,"项目文件身份或时间已改变，请人工核对")
    source=_path(root/"files",rel)
    locks(source)
    if entry["base"]!="-":
        original=folder/"artifacts"/"blobs"/entry["base"][:2]/entry["base"]
        need(original.resolve()==original and digest(original)==entry["base"],"原版存档未通过校验")
    expired=entry["expires"]<=now()
    # Renew *only* this exact verified reservation while both locks are held.
    # No ordinary expired lease is extended. Roll back the renewal on any failure.
    db.execute("UPDATE files SET expires=? WHERE path=? AND version=?",(now()+LEASE,rel,entry["version"]))
    claim(db,folder,actor,{"action":"commit","task":info["task"],"rev":info["rev"],"path":rel,"draft":True,
          "base":entry["base"],"hash":sha,"category":"generated","note":"生成物清单交付"},staged=(source,(p,mirror)))
    return expired


def handoff(db,folder,actor,a,blocked):
    authorized_task(db,actor,a)
    need(not (set(a)-{"action","task","rev","epoch","room","ref","requestId"}-
              ({"items"} if a["action"]=="stage" else {"bundle","hash"})),
         "清单仅用于本地生成物，请勿混用同步或普通文件参数")
    publishing=a["action"]=="publish"
    key=a.get("bundle") if publishing else token(12)
    root=directory(db,actor,key)
    if publishing:
        info=load_bundle(db,actor,a)
        files=read_manifest(_path(root,"manifest.json"),a.get("hash"),info)
    else:
        info={"actor":actor,"epoch":a["epoch"],"task":a["task"],"rev":a["rev"],"files":{},"done":{}}
        files={item["path"]:item for item in paths_for_lock(db,actor,a)}
        need(not root.exists(),"暂存目录已存在，请重新申请")
    result={"bundle":key,"failed":0,"succeeded":0,"skipped":0,"issues":[]}
    if publishing:
        result["revalidated"]=0
    else:
        result.update(folder=str(root/"files"),manifest=str(root/"manifest.json"),
                      format='[{"path":"相对路径","hash":"小写 SHA-256"}]')
    for rel,item in files.items():
        if rel in info["done"]:
            result["skipped"]+=1
            continue
        db.execute("SAVEPOINT generation")
        try:
            need(rel not in blocked,"另一共享会话正在编辑此文件")
            if publishing:
                result["revalidated"]+=int(_publish_one(db,folder,actor,info,rel,item,root))
                info["done"][rel]=item
            else:
                info["files"][rel]=_stage_one(db,folder,actor,a,rel,item)
            result["succeeded"]+=1
        except (Problem,OSError) as exc:
            db.execute("ROLLBACK TO generation")
            result["failed"]+=1
            result["issues"].append({"path":rel,"error":str(exc) if isinstance(exc,Problem) else "文件被占用或暂不可用，请核对后重试"})
        finally:
            db.execute("RELEASE generation")
    key="bundle:"+key
    if len(info["done"])<len(info["files"]):
        put(db,key,info)
    elif publishing:
        db.execute("DELETE FROM meta WHERE key=?",(key,))
    else:
        result={"succeeded":0,"failed":result["failed"],"issues":result["issues"]}
    return result

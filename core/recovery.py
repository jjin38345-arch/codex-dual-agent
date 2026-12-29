"""Repair only a provably absent handoff, without invoking a model or creating work."""
import json

from .base import SIDES, dumps, fingerprint, get, one, put, rows, scalar
from .coordination import routes
from .delivery import enqueue, outstanding, OPEN
from .presence import activity
from .relay import held

# A receipt, retry, progress, ordinary chat, archive import, or acknowledgement
# is never a reason to create work, even if the client has been offline for days.
STAGES = {"assignment":"assigned", "rework":"assigned", "handover":"assigned",
          "integrate":"assigned", "evidence":"review", "result":"review", "compose":"compose"}


def scope(db):
    meta = get(db,"room")
    peers = rows(db,"SELECT side,session,root FROM peers ORDER BY side")
    return fingerprint(dumps([meta.get(k) for k in ("id","epoch","access","readonly","deliverables","handoff")]+[peers]))


def intent(db, kind, targets):
    if kind not in STAGES or not targets:
        return {}
    return {"recipients":sorted(set(targets)), "epoch":get(db,"room")["epoch"], "binding":scope(db)}


def permitted(db, task, route, event, binding):
    from .agenda import choose, spec
    if task["stage"] != STAGES[event["kind"]] or len(route["actors"])!=1:
        return False
    side = route["actors"][0]
    meta = get(db,"room")
    detail = json.loads(event["detail"])
    if (side not in SIDES or event["source"]==side or detail.get("recipients")!=[side] or
            detail.get("epoch")!=meta["epoch"] or detail.get("binding")!=binding or
            detail.get("rev")!=task["rev"] or detail.get("stage")!=task["stage"]):
        return False
    if (get(db,"solo:"+side) or get(db,"solo:"+task["owner"]) or outstanding(db,side) or
            held(db,side) or activity(db,side)[0] not in ("idle","busy")):
        return False
    proof = get(db,"probeResult:"+side,{})
    if proof.get("epoch")==meta["epoch"] and proof.get("result") in ("mismatch","checking"):
        return False
    if scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? AND "
              "(state IN "+OPEN+" OR (task=? AND rev=?) OR seq=?) LIMIT 1",
              side,meta["epoch"],task["id"],task["rev"],event["seq"]):
        return False
    ctx=get(db,"context:"+side,{})
    if (ctx.get("epoch")==meta["epoch"] and ctx.get("scan",0)>=event["seq"] or
            scalar(db,"SELECT read_seq FROM peers WHERE side=?",side)>=event["seq"]):
        return False
    if task["stage"]=="assigned" and task["parent"] and not choose(db,spec(task),side)["ready"]:
        return False
    if any(scalar(db,"SELECT stage FROM tasks WHERE id=? AND parent=?",k,task["parent"])!="accepted"
           for k in route["dependencies"]):
        return False
    return True


def supplement(lib,rid):
    from .pairing import registry, matches
    index = registry(lib,rid)
    repaired = []
    with lib.connect(rid) as db:
        meta=get(db,"room")
        if meta["state"]!="active" or get(db,"pendingEdit"):
            return []
        peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
        if not matches(index,meta,peers):
            return []
        tasks=rows(db,"SELECT * FROM tasks t WHERE stage IN ('assigned','review','compose') "
                   "AND NOT EXISTS(SELECT 1 FROM outbox o WHERE o.task=t.id AND o.rev=t.rev AND o.epoch=?)",
                   meta["epoch"])
        if not tasks:
            return []
        routing=routes(db,tasks)
        binding=scope(db)
        for task in tasks:
            route=routing[task["id"]]
            event=one(db,"SELECT seq,source,kind,detail FROM events WHERE current=1 AND task=? "
                      "AND json_extract(detail,'$.rev')=? AND json_extract(detail,'$.recipients') IS NOT NULL "
                      "ORDER BY seq DESC LIMIT 1",task["id"],task["rev"])
            if not event or event["kind"] not in STAGES:
                continue
            key=f"restored:{meta['epoch']}:{task['id']}:{task['rev']}"
            if get(db,key) or not permitted(db,task,route,event,binding):
                continue
            target=route["actors"][0]
            oid=enqueue(db,target,event["seq"],event["kind"],task=task["id"],rev=task["rev"])
            put(db,key,{"seq":event["seq"],"target":target,"id":oid})
            repaired.append(oid)
    return repaired

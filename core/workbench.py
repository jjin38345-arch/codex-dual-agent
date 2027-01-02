"""Read models used only by the authenticated panel. Never sync, wake or mark read here."""
from __future__ import annotations

import json
import uuid

from . import __version__, pairing
from .access import grants
from .base import SIDES, dumps, fingerprint, get, need, one, rows, scalar
from .coordination import DECISIONS, FINISHED, routes
from .spaces import catalog
from .store import current_seq, search

PAGE=24
ORDER="(stage IN ('accepted','cancelled')), updated DESC, id"
# No task bodies, old reviews, native IDs or file lists travel in the global summary.
HEAD = ("id,lead,owner,parent,stage,rev,updated,substr(text,1,120) AS text,"
        "json_object('auto',json_extract(spec,'$.auto'),'integrating',json_extract(spec,'$.integrating'),"
        "'fixed',json_extract(spec,'$.fixed'),'dependencies',coalesce(json_extract(spec,'$.dependencies'),json('[]'))) AS spec")
PRIORITY={"approval":0,"decision":0,"blocked":1,"manual":2,"review":3,"compare":3,"running":4,
          "compose":5,"consult":5,"assigned":6,"checking":6,"waiting":7,"accepted":8,"cancelled":9}


def route(lib,args):
    """A host conversation is an entry hint only. The panel must already be authenticated."""
    side=args.get("side")
    try:
        session=str(uuid.UUID(str(args.get("session"))))
    except (ValueError,TypeError):
        return {"state":"choose"}
    if side not in SIDES:
        return {"state":"choose"}
    rid=lib.find(side,session)
    if not rid:
        return {"state":"unbound"}
    index=pairing.registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
        if not pairing.matches(index,meta,peers) or index[side]!=session:
            return {"state":"choose"}
        return {"state":meta["state"],"room":rid,"epoch":meta["epoch"],"view":"chat"}


def focus(root,children,routing):
    steps=[x for x in children if x["stage"]!="cancelled"]
    pending=[x for x in steps if x["stage"] not in FINISHED]
    current=root
    if root["stage"]=="running" and pending:
        current=min(pending,key=lambda t:(PRIORITY.get(t["stage"],8),-t["updated"],t["id"]))
    status=routing[current["id"]]
    return {"root":root["id"],"task":current["id"],"text":current["text"],"stage":current["stage"],
            "owner":current["owner"],"lead":root["lead"],"actors":status["actors"],"action":status["action"],
            "count":len(steps),"done":sum(x["stage"]=="accepted" for x in steps),
            "updated":max(root["updated"],current["updated"])}


def incident(kind,task="",reason="",**extra):
    return {"kind":kind,"reason":reason,"root":task and (task["parent"] or task["id"]),
            "task":task and task["id"],"rev":task["rev"] if task else 0,
            "text":task["text"] if task else "",**extra}


def classify(db, index):
    """An approval belongs to its step. A hold and an ambiguous receipt share one incident."""
    meta=get(db,"room")
    tasks=rows(db,f"SELECT {HEAD} FROM tasks WHERE stage NOT IN ('accepted','cancelled') ORDER BY updated DESC,id")
    tasks=[t for t in tasks if (t["parent"] or t["id"]) not in meta.get("pausedTasks",[])]
    active={t["id"]:t for t in tasks}
    roots=[t for t in tasks if not t["parent"]]
    children={}
    for t in tasks:
        if t["parent"]:
            children.setdefault(t["parent"],[]).append(t)
    total=scalar(db,"SELECT count(*) FROM tasks WHERE parent=''")
    overview={"roots":total,"ongoing":len(roots),"focus":None,"issues":[]}
    selected=roots or rows(db,f"SELECT {HEAD} FROM tasks WHERE parent='' AND stage IN ('accepted','cancelled') "
                              "ORDER BY updated DESC,id LIMIT 1")
    if selected:
        parent_ids=dumps([x["id"] for x in selected])
        complete=rows(db,f"SELECT {HEAD} FROM tasks WHERE parent IN (SELECT value FROM json_each(?)) "
                           "AND stage='accepted'",parent_ids)
        for t in complete:
            children.setdefault(t["parent"],[]).append(t)
        routing=routes(db,(tasks or selected)+complete)
        items=[focus(root,children.get(root["id"],[]),routing) for root in selected]
        overview["focus"]=min(items,key=lambda x:(PRIORITY.get(x["stage"],9),-x["updated"]))
    if meta["state"]!="active":
        return overview
    peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
    issues={}
    if not pairing.matches(index,meta,peers):
        overview["issues"]=[incident("check",reason="binding")]
        return overview
    for t in tasks:
        if t["parent"] and (t["parent"] not in active or active[t["parent"]]["stage"] in ("manual","approval","decision","consult")):
            continue
        if t["stage"] in DECISIONS:
            issues[t["id"]]=incident("decision",t,t["stage"])
        elif t["stage"]=="blocked":
            issues[t["id"]]=incident("check",t,"blocked")
    draft=get(db,"pendingEdit",{})
    if draft.get("state")=="failed":
        issues["draft"]=incident("check",reason="draft",stamp=draft.get("updated",0))
    for side in SIDES:
        # Route trouble is actionable only when there is real work. Idle or busy by itself is normal.
        queue=pairing.queue(db,side,meta["epoch"])
        if not queue:
            continue
        channel=pairing.channel(db,side,meta["epoch"])
        unresolved=next((r for r in queue if r["id"]==channel["pendingNotice"]),queue[0])
        reason=("uncertain" if channel["uncertain"] else "hold" if channel["hold"] else
                "identity" if channel["probe"]=="mismatch" else "idle" if channel["needsIdle"] else
                "user" if channel["activity"]=="user" else "")
        if reason:
            key=unresolved["task"] or side
            issues.setdefault(key,incident("check",active.get(unresolved["task"],""),reason,
                                        side=side,seq=unresolved["seq"]))
    overview["issues"]=sorted(issues.values(),key=lambda v:v["kind"]!="decision")
    return overview


def board(lib, previous=None):
    view={"rooms":catalog(lib,classify),"version":__version__,"spaceMenu":True,"data":str(lib.root)}
    from .storage import warning
    view["storageLow"]=warning(lib.root)["low"]
    stamp=fingerprint(dumps(view))[:24]
    return {"unchanged":True} if previous==stamp else {**view,"signature":stamp}


def check(meta,a):
    need(type(a.get("epoch")) is int and a["epoch"]==meta["epoch"],"配对已更新，请刷新后再查看。")


def task_page(db, args):
    target=args.get("task")
    # Open a selected step and its parent on their actual page, including old approvals.
    where="parent=''"
    search_text=str(args.get("query") or "").strip()[:200]
    params=[]
    if search_text:
        where+=" AND (instr(lower(text),lower(?)) OR instr(lower(id),lower(?)) OR EXISTS("
        where+="SELECT 1 FROM tasks s WHERE s.parent=tasks.id AND (instr(lower(s.text),lower(?)) OR instr(lower(s.id),lower(?))))"
        params=[search_text]*4
    ids=[r[0] for r in db.execute(f"SELECT id FROM tasks WHERE {where} ORDER BY {ORDER}",params)]
    offset=max(0,int(args.get("offset") or 0))
    offset=min(offset,max(0,len(ids)-1))//PAGE*PAGE
    current=ids[offset] if ids else ""
    if target:
        root=scalar(db,"SELECT coalesce(nullif(parent,''),id) FROM tasks WHERE id=?",target)
        need(root in ids,"任务已更新，请重新选择。")
        offset=ids.index(root)//PAGE*PAGE
        current=root
    heads=rows(db,f"SELECT {HEAD} FROM tasks WHERE id IN (SELECT value FROM json_each(?)) ORDER BY {ORDER}",
               dumps(ids[offset:offset+PAGE]))
    tasks=rows(db,"SELECT * FROM tasks WHERE id=? OR (parent=? AND stage!='cancelled') "
               "ORDER BY parent,created,rowid",current,current) if current else []
    routing=routes(db,tasks)
    from .assignment import resumable_step, observation, preview
    from .agenda import explain,match,spec
    meta=get(db,"room")
    main=next((t for t in tasks if not t["parent"]),None)
    if main and main["id"] not in meta.get("pausedTasks",[]) and not get(db,"pendingEdit"):
        needs=[t for t in tasks if t["parent"] and spec(t).get("auto") and
               t["stage"] in ("blocked","checking","assigned","running","waiting")]
        observed=observation(db) if any(resumable_step(db,main,t) and "write" in spec(t)["requires"] for t in needs) else None
        for step in needs:
            info=preview(db,main,step,observed)
            if info:
                info["checked"]=get(db,"assignmentCheck:"+step["id"])==info["stamp"]
                step["repair"]=info
            elif step["stage"]!="waiting" or main["stage"]=="approval":
                step["limits"]={s:explain(match(db,s,spec(step),observed=observed)) for s in SIDES}
    for t in tasks:
        t["direction"]=routing[t["id"]]
        t["handoff"]=one(db,"SELECT seq,at,source,kind,substr(text,1,320) AS text FROM events WHERE task=? AND "
                         "current=1 AND kind IN ('assignment','evidence','result','integrate','accepted','handover',"
                         "'rework','proposal','final','blocked','support','decision_needed','restore','progress','transfer') "
                         "ORDER BY seq DESC LIMIT 1",t["id"])
        t["lastDelivery"]=one(db,"SELECT seq,state,target,reason,updated,detail FROM outbox WHERE task=? AND rev=? "
                               "AND epoch=? AND state!='expired' ORDER BY seq DESC LIMIT 1",
                               t["id"],t["rev"],get(db,"room")["epoch"])
    keys=dumps([x["id"] for x in tasks])
    decisions=rows(db,"SELECT * FROM decisions WHERE valid=1 AND (task='' OR task IN (SELECT value FROM json_each(?))) "
                   "ORDER BY id DESC LIMIT 4",keys)
    artifacts=rows(db,"SELECT path,task,owner,version,state,updated FROM files WHERE task IN "
                   "(SELECT value FROM json_each(?)) ORDER BY updated DESC,path LIMIT 4",keys)
    pending=scalar(db,"SELECT count(*) FROM files WHERE state='claimed' AND task IN "
                   "(SELECT value FROM json_each(?))",keys)
    opinions=rows(db,"SELECT * FROM opinions WHERE task IN (SELECT value FROM json_each(?))",keys)
    return {"total":len(ids),"offset":offset,"pageSize":PAGE,"roots":heads,"current":current,"tasks":tasks,
            "decisions":decisions,"artifacts":artifacts,"pendingFiles":pending,"opinions":opinions}


def library_page(db,args):
    section=args.get("section","files")
    columns={"files":"path","decisions":"text","versions":"path","evidence":"origin","outbox":"detail"}
    need(section in columns,"此资料类型不存在。")
    fields={"evidence":"id,source,origin,size,hash,kind",
            "outbox":"id,seq,task,rev,state,reason,target,detail,created,updated,epoch,tries"}.get(section,"*")
    order={"files":"updated DESC,path","decisions":"id DESC","versions":"id DESC",
           "evidence":"rowid DESC","outbox":"updated DESC,seq DESC"}[section]
    clauses,params=[],[]
    if section=="decisions" and not args.get("withdrawn"):
        clauses.append("valid=1")
    if section=="files" and args.get("pendingOnly"):
        clauses.append("state='claimed'")
    if section=="versions" and args.get("path"):
        clauses.append("path=?")
        params.append(args["path"])
    if section!="evidence" and args.get("task"):
        clauses.append("(task=? OR task IN (SELECT id FROM tasks WHERE parent=?))")
        params.extend([args["task"]]*2)
    if args.get("query"):
        clauses.append("instr(lower("+columns[section]+"),lower(?))")
        params.append(str(args["query"]).strip()[:200])
    sql=" FROM "+section+(" WHERE "+" AND ".join(clauses) if clauses else "")
    total=scalar(db,"SELECT count(*)"+sql,*params)
    offset=min(max(0,int(args.get("offset") or 0)),max(0,(total-1)//40*40))
    return {"section":section,"items":rows(db,"SELECT "+fields+sql+" ORDER BY "+order+" LIMIT 40 OFFSET ?",*params,offset),
            "total":total,"offset":offset,"pageSize":40}


def project(lib,op,args):
    rid=args.get("room")
    index=pairing.registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        check(meta,args)
        if op=="libraryPage":
            page=library_page(db,args)
            if page["section"]=="versions":
                from .storage import annotate
                annotate(db,lib.path(rid),page["items"])
            return page
        view=args.get("view","tasks")
        need(view in ("tasks","chat","library"),"请选择项目视图。")
        meta.update(seq=current_seq(db),access=grants(db),connection=pairing.snapshot(db,index))
        meta["peers"]=rows(db,"SELECT side,session,root,synced,read_seq,last_seen,model,profile,last_sync,adapter,problem,"
                            "gaps,hook_seen,hook_seq FROM peers ORDER BY side")
        for peer in meta["peers"]:
            side=peer["side"]
            context=get(db,"context:"+side,{})
            peer.update(volumes=get(db,side+":volumes",{}),lastVisible=get(db,side+":lastVisible",0),
                        pendingContext=context.get("count",0),deferred=context.get("deferred",0),
                        profile=json.loads(peer["profile"]),gaps=json.loads(peer["gaps"]))
        if change:=get(db,"pendingEdit",{}):
            meta["editPending"]={key:change.get(key) for key in ("key","replace","state","detail","updated")}
        if view=="tasks":
            meta.update(task_page(db,args))
        elif view=="chat":
            meta["focus"]=classify(db,index)["focus"]
            meta["events"]=list(reversed(search(db,{"limit":45,"timeline":True,"conversation":True,"length":1400})))
            meta["outbox"]=library_page(db,{"section":"outbox"})["items"][:6]
        else:
            meta["library"]=library_page(db,args)
    if meta["connection"]["bound"]:
        meta["connection"]["link"]=pairing.links.view(lib,index,meta)
    return meta

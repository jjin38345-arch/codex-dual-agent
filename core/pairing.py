"""Pairing evidence and recovery for an explicitly selected local panel room."""
from __future__ import annotations

from collections import Counter
import json
import os
import secrets
from pathlib import Path
import sqlite3
import subprocess

from . import __version__, adapters, native, links, relay as route_check
from .base import (Problem, SIDES, database, dumps, fingerprint, get, home, identity,
                   need, now, one, put, rows, scalar, token)
from .delivery import OPEN, outstanding
from .host import owner, pulse
from .presence import activity

SLOT="codex-dual-agent@dual-agent-local"
EXPECTED={"preToolUse","postToolUse","preCompact","postCompact",
          "sessionStart","userPromptSubmit","stop","interrupt"}
ERRORS=(OSError,ValueError,RuntimeError,TypeError,AttributeError,KeyError,sqlite3.Error,subprocess.SubprocessError)


def registry(lib,rid):
    with database(lib.index,write=False,existing=True) as db:
        return one(db,"SELECT id,codex,agy,active FROM rooms WHERE id=?",rid)


def matches(index,meta,peers):
    if not index or index["id"]!=meta["id"] or not index["active"] or meta["state"] not in ("paused","active"):
        return False
    if set(peers)!=set(SIDES):
        return False
    try:
        return all(identity(peers[s]["session"],s)==index[s]==peers[s]["session"] for s in SIDES)
    except Problem:
        return False


def status(lib,side,session,args):
    """No ambient session is not evidence of an unpaired chat. Never trust args.session."""
    version={"version":__version__}
    if not session and not args.get("ref"):
        return {**version,"paired":None,"state":"identity_required",
                "hint":"宿主未提供本聊天身份，配对状态未知。使用本轮插件提示中的 room 和 ref，或在协作中心点「检测配对」。无需解绑。"}
    if session:
        session=identity(session,side)
        rid=lib.find(side,session)
        if not rid:
            return {**version,"paired":False,"state":"unbound","hint":"当前原生聊天没有有效绑定，请在管理配对中核对。"}
        need(not args.get("room") or args["room"]==rid,"请使用当前聊天的绑定。")
    else:
        rid=args.get("room")
        need(rid,"请同时提供本轮插件提示中的 room 和 ref。")
    index=registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        peers={p["side"]:p for p in rows(db,"SELECT side,session,ref FROM peers")}
        if args.get("epoch") is not None:
            need(type(args["epoch"]) is int and args["epoch"]==meta["epoch"],"配对版本已变化，请重新获取当前绑定。")
        if args.get("ref"):
            need(side in peers and secrets.compare_digest(str(args["ref"]).encode(),peers[side]["ref"].encode()),
                 "协作凭据已变化，请在原聊天重新获取本轮提示。不要重新配对。")
        if session and meta["state"] in ("archived","unbound"):
            return {**version,"paired":False,"state":meta["state"],"hint":"当前聊天没有启用配对。"}
        need(matches(index,meta,peers) and (not session or peers[side]["session"]==session),
             "配对记录不一致，请在协作中心检测配对。")
        state=meta["state"]
        current={s:get(db,"context:"+s,{}).get("epoch")==meta["epoch"] for s in SIDES}
        pending={s:len(queue(db,s,meta["epoch"])) for s in SIDES}
        unconfirmed=any(scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? "
                "AND state='uncertain' LIMIT 1",s,meta["epoch"]) or route_check.held(db,s) for s in SIDES)
    linked=links.view(lib,index,meta)
    return {**version,"state":state,"paired":True,"active":state=="active",
            "epoch":meta["epoch"],"pluginsOnline":linked["both"],"contextCurrent":current,
            "pending":pending,"deliveryUnconfirmed":unconfirmed,
            "hint":"配对已保留，仅用户可在面板恢复。" if state=="paused" else
                   "配对有效，但有投递待核对。请在目标原聊天读取待办，无需重新配对。" if unconfirmed else
                   "已配对，仍有待办。上下文版本一致不代表已读完所有消息。" if any(pending.values()) else
                   "已配对，插件通道已确认。" if linked["both"] else "已配对，插件通道待确认。"}


def log_check(side,uid):
    """Read only the selected chat's local file metadata and Codex identity headers."""
    try:
        paths=adapters.history_paths(side,uid)
    except ERRORS:
        return {"found":0,"verified":0,"mismatch":False,"error":True}
    verified=0
    mismatch=False
    for path in paths:
        try:
            with path.open("rb") as f:
                if side=="codex":
                    head=json.loads(f.readline(4*1024*1024))
                    if head.get("type")!="session_meta":
                        continue
                    if head["payload"].get("id")!=uid:
                        mismatch=True
                        continue
                elif not f.read(1):
                    continue
                verified+=1
        except ERRORS:
            continue
    return {"found":len(paths),"verified":verified,"mismatch":mismatch}


def _hooks(items,root):
    groups=[g for g in items if g.get("cwd") and native.same_path(g["cwd"],root)]
    hooks=[h for g in groups for h in g.get("hooks",[])
           if h.get("pluginId")==SLOT or str(h.get("key","")).startswith(SLOT+":")]
    trust=[h.get("trustStatus",h.get("trust")) for h in hooks]
    if any(t in ("modified","untrusted","notTrusted","pending","unreviewed") for t in trust):
        result="review"
    elif any(h.get("enabled") is False for h in hooks):
        result="disabled"
    elif not hooks:
        result="missing" if groups else "unknown"
    elif not EXPECTED.issubset({h.get("eventName") for h in hooks}):
        result="partial"
    elif all(t=="trusted" and h.get("enabled") is True for h,t in zip(hooks,trust)):
        result="trusted"
    else:
        result="unknown"
    return {"state":result,"count":len(hooks),"enabled":sum(h.get("enabled") is True for h in hooks)}


def codex_check(peer):
    result={"thread":"unknown","hooks":{"state":"unknown"}}
    if os.getenv("CDA_OFFLINE")=="1":
        return result
    try:
        with native.server(8,projects=True) as rpc:
            # No thread/start, thread/resume or turn/start. An isolated server commonly
            # returns notLoaded even while the desktop is active.
            try:
                th=rpc.call("thread/read",threadId=peer["session"],includeTurns=False)["thread"]
                actual=th.get("id")
                if actual:
                    result["thread"]="verified" if actual==peer["session"] else "mismatch"
                if result["thread"]=="verified" and th.get("cwd") and peer["root"]:
                    result["differentRoot"]=not native.same_path(th["cwd"],peer["root"])
            except ERRORS:
                th={}
            root=peer["root"] or (th.get("cwd") if result["thread"]=="verified" else "")
            if root and Path(root).is_absolute() and Path(root).is_dir():
                result["hooks"]=_hooks(rpc.call("hooks/list",cwds=[root])["data"],root)
    except ERRORS:
        pass
    return result


def transport(lib):
    relay=pulse(lib)
    return {"online":bool(relay),"ready":bool(relay.get("agentapi") and relay.get("version")==__version__),
            "version":relay.get("version","")}


def queue(db,side,epoch):
    return rows(db,"SELECT id,seq,state,tries,reason,task,rev,created,after,detail FROM outbox o WHERE target=? "
                "AND epoch=? AND state IN "+OPEN+" AND (task='' OR EXISTS "
                "(SELECT 1 FROM tasks t WHERE t.id=o.task AND t.rev=o.rev)) ORDER BY created,id",side,epoch)


def channel(db,side,epoch):
    items=queue(db,side,epoch)
    states=Counter(r["state"] for r in items)
    state,since=activity(db,side)
    context=get(db,"context:"+side,{})
    signal=get(db,"repair:"+side,{})
    probe=get(db,"probeResult:"+side,{})
    wake=outstanding(db,side)
    attempts=probe.get("attempts",0) if items and probe.get("epoch")==epoch and probe.get("seq")==items[0]["seq"] else 0
    prior=scalar(db,"SELECT count(*) FROM outbox WHERE target=? AND state='expired' AND tries>0 AND "
                 "updated>? AND epoch<?",side,now()-86400,epoch)
    blocked=route_check.held(db,side)
    unresolved=next((row for row in items if row["state"]=="uncertain"),None)
    diagnostic=route_check.health(db) if side=="agy" else {}
    problem=blocked or unresolved
    return {"activity":state,"since":since,"contextCurrent":context.get("epoch")==epoch,
            "route":diagnostic,"hold":bool(blocked),"receipts":states["received"],
            "refreshNeeded":bool(context.get("epoch") and context["epoch"]!=epoch and items),
            "pendingNotice":problem["id"] if problem and problem["reason"]!="smoke" else "",
            "issue":problem["detail"] if problem else "",
            "checks":attempts,"needsIdle":bool(states["waiting"] and state=="unknown" and attempts>=3
                    and probe.get("result")!="checking"),
            "contextAt":context.get("at",0),"waiting":states["waiting"],
            "inFlight":len(items)-states["waiting"],"uncertain":states["uncertain"],
            "outstanding":bool(wake),"prior":prior,"latest":max((i["seq"] for i in items),default=0),
            "repair":signal.get("state","") if signal.get("epoch")==epoch and
                     (items or signal.get("state")=="verified") else "",
            "probe":probe.get("result","") if probe.get("epoch")==epoch else ""}


def snapshot(db,index):
    meta=get(db,"room")
    peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
    return {"bound":matches(index,meta,peers),
            "channels":{s:channel(db,s,meta["epoch"]) for s in SIDES}}


def link_status(lib,rid):
    """Small status refresh for an open panel. Never starts either native client."""
    index=registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        result=snapshot(db,index)
        result.update(room=rid,epoch=meta["epoch"],state=meta["state"],edit=bool(get(db,"pendingEdit")))
        relay=transport(lib)
        for row in rows(db,"SELECT side,read_seq,hook_seen,last_sync,synced FROM peers"):
            s=row["side"]
            c=result["channels"][s]
            c.update(hook=row["hook_seen"],read=row["read_seq"],count=row["synced"],sync=row["last_sync"])
            c["manual"]=_manual(db,s,meta["epoch"],relay) if (result["bound"] and not result["edit"]
                and meta["state"]=="active" and c["waiting"] and c["activity"]=="unknown") else None
    result["relay"]=relay
    result["link"]=links.view(lib,index,meta) if result["bound"] else links.empty()
    return result


def _proof(db,index):
    meta=get(db,"room")
    return fingerprint(dumps([index,meta["id"],meta["epoch"],meta["state"],get(db,"pendingEdit",{}),
                              get(db,"repairGeneration",0),
                              rows(db,"SELECT side,session,root FROM peers ORDER BY side")]))


def _manual(db,side,epoch,relay):
    """One pending original request only. This is separate from the silent repair."""
    items=queue(db,side,epoch)
    probe=get(db,"probeResult:"+side,{})
    if probe.get("epoch")==epoch and (probe.get("result")=="mismatch" or
            (probe.get("result")=="checking" and probe.get("next",0)>now())):
        return None
    if (not items or activity(db,side)[0]!="unknown" or outstanding(db,side) or route_check.held(db,side) or
            any(i["state"]!="waiting" or i["tries"] or i["reason"]=="smoke" for i in items)
            or get(db,"solo:"+side,False) or (side=="agy" and not relay["ready"])
            or now()-items[-1]["created"]<5 or items[0]["after"]>now()):
        return None
    permit=get(db,"allowOnce:"+side,{})
    if permit.get("epoch")==epoch and permit.get("expires",0)>now():
        return None
    return {"seq":items[0]["seq"],"count":len(items),
            "stamp":fingerprint(dumps([side,epoch,[i["id"] for i in items],permit.get("key")]))}


def check(lib,rid):
    start=registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        proof=_proof(db,start)
        peers={p["side"]:p for p in rows(db,"SELECT side,session,root FROM peers")}
        bound=matches(start,meta,peers)
    logs={}
    codex={"thread":"unknown","hooks":{"state":"unknown"}}
    if bound:
        logs={s:log_check(s,peers[s]["session"]) for s in SIDES}
        codex=codex_check(peers["codex"])
    relay=transport(lib)
    index=registry(lib,rid)
    with lib.connect(rid,False) as db:
        need(_proof(db,index)==proof,"配对已变化，请重新检测。")
        meta=get(db,"room")
        active=bound and meta["state"]=="active"
        conflict=codex["thread"]=="mismatch" or any(v["mismatch"] for v in logs.values())
        summary=snapshot(db,index)
        conflict=conflict or any(c["probe"]=="mismatch" for c in summary["channels"].values())
        can=active and not conflict and not get(db,"pendingEdit")
        result={"room":rid,"name":meta["name"],"epoch":meta["epoch"],"state":meta["state"],
                "bound":bound,"conflict":conflict,"proof":proof,"at":now(),"canRepair":bool(can),
                "edit":bool(get(db,"pendingEdit")),"relay":relay,"codex":codex,"channels":{}}
        for p in rows(db,"SELECT side,session,synced,last_sync,hook_seen,read_seq,problem FROM peers"):
            s=p["side"]
            c=summary["channels"][s]
            c.update(short=(p["session"] or "")[:8],hook=p["hook_seen"],sync=p["last_sync"],read=p["read_seq"],
                     count=p["synced"],logs=logs.get(s,{}),syncWarning=bool(p["problem"]))
            if can and c["logs"].get("verified"):
                c["manual"]=_manual(db,s,meta["epoch"],relay)
            result["channels"][s]=c
    result["link"]=links.view(lib,index,meta) if bound and not conflict else links.empty()
    return result


def _approved(lib,args):
    rid=args.get("room")
    need(args.get("confirm") is True and type(args.get("epoch")) is int and args.get("proof"),
         "请先检测这组配对并在面板确认。")
    index=registry(lib,rid)
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        peers={p["side"]:p for p in rows(db,"SELECT side,session,root FROM peers")}
        need(matches(index,meta,peers) and meta["state"]=="active" and not get(db,"pendingEdit")
             and args["epoch"]==meta["epoch"] and _proof(db,index)==args["proof"],
             "配对已变更、已暂停或有待应用编辑，请重新检测。")
    for side,p in peers.items():
        need(not log_check(side,p["session"])["mismatch"],"原生聊天编号不一致，已停止修复。")
    return index


def _repair(lib,args):
    from .history import sync
    from .context import next_notice
    rid=args["room"]
    result={}
    for side in SIDES:
        _approved(lib,args)
        try:
            # Do not consume acknowledgements, move model read positions or invoke models.
            info=sync(lib,rid,side,force=True,native=False,archive=True)
            result[side]={"added":info.get("added",0),"pending":bool(info.get("problem") or info.get("busy"))}
        except ERRORS:
            result[side]={"added":0,"pending":True}
    index=_approved(lib,args)
    with lib.connect(rid) as db:
        need(_proof(db,index)==args["proof"],"配对已变更，请重新检测。")
        meta=get(db,"room")
        epoch=meta["epoch"]
        for side in SIDES:
            latest=next_notice(db,side)
            signal=get(db,"repair:"+side,{})
            # Repair only an outstanding piece of work. An idle client owes no model turn.
            if latest and not (signal.get("epoch")==epoch and signal.get("seq")==latest
                               and signal.get("state") in ("pending","hinted")):
                put(db,"repair:"+side,{"epoch":epoch,"seq":latest,"state":"pending","at":now()})
                put(db,"recover:"+side,True)
                put(db,"hinted:"+side,0)
                db.execute("UPDATE peers SET delivered='' WHERE side=?",(side,))
            elif not latest and signal.get("state") in ("pending","hinted"):
                # Ignore obsolete 4.3.4 probes. Preserve paging and any real recovery flag.
                put(db,"repair:"+side,{})
            # Only clear slots left over from a different binding generation.
            old=get(db,"nativeWake:"+side,{})
            if old and old.get("epoch")!=epoch:
                put(db,"nativeWake:"+side,{})
            # A fresh metadata check is not permission to infer idle.
            if latest and activity(db,side)[0]=="unknown":
                probe=get(db,"probeResult:"+side,{})
                if probe.get("result") not in ("checking","mismatch") and now()-probe.get("at",0)>10:
                    put(db,"probeResult:"+side,{})
        put(db,"repairGeneration",token(10))
    links.view(lib,index,meta,renew=True)
    return result


def _allow_once(lib,args):
    side=args.get("side")
    need(side in SIDES and args.get("idleConfirmed") is True,"请先在原生窗口确认该客户端空闲。")
    index=_approved(lib,args)
    need(log_check(side,index[side])["verified"],"无法核对原生聊天。")
    with lib.connect(args["room"]) as db:
        need(_proof(db,index)==args["proof"],"配对已变化，请重新检测。")
        current=_manual(db,side,args["epoch"],transport(lib))
        need(current and current["stamp"]==args.get("stamp"),"待办、通道或忙闲状态已变化，未重复投递。")
        items=queue(db,side,args["epoch"])
        put(db,"allowOnce:"+side,{"epoch":args["epoch"],"id":items[0]["id"],
            "key":token(),"expires":now()+30,"last":max(i["seq"] for i in items)})
        put(db,"repairGeneration",token(10))


def manage(lib,name,args):
    rid=args.get("room")
    if name=="pairCheck":
        return check(lib,rid)
    need(name in ("pairRepair","pairDeliver"),"未知的配对操作。")
    try:
        with owner(home()/"maintenance.lock"):
            _approved(lib,args)
            before=check(lib,rid)
            need(before["canRepair"] and before["proof"]==args["proof"],"请重新核对当前配对。")
            if name=="pairRepair":
                repaired=_repair(lib,args)
                if before["relay"]["ready"]:
                    route_check.request(lib,rid,args["epoch"])
            else:
                _allow_once(lib,args)
                repaired=None
    except (BlockingIOError,PermissionError):
        raise Problem("插件正在维护或被占用，请稍后重新检测。") from None
    after=check(lib,rid)
    if repaired is not None:
        after["repairResult"]=repaired
    else:
        after["allowed"]=args["side"]
    return after

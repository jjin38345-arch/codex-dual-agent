"""Local user attention. No calls into the agent outbox, native chat, or model tools."""
from __future__ import annotations

import os
import re
import sqlite3
import threading

from .base import Problem, atomic, dumps, fingerprint, get, home, need, now, put, read_json, rows, token
from .pairing import registry
from .workbench import classify, incident

LEDGER="panelAlerts"
TITLES={"decision":"协作方案等你决定","check":"有一项协作需要核对","complete":"主任务已验收"}
LIMIT=60
STATES={"decision":"请在工作台查看方案或分歧。","check":"请打开工作台核对，原待办已保留。",
        "complete":"可在工作台查看交付内容和验收依据。"}
ERRORS=(OSError,sqlite3.Error,Problem,ValueError)


def preferences(args=None):
    path=home()/"alerts.json"
    if args is not None and "enabled" in args:
        need(type(args["enabled"]) is bool,"请选择是否使用系统提醒。")
        atomic(path,dumps({"enabled":args["enabled"]}))
    enabled=read_json(path,{}).get("enabled",True) is True
    return {"enabled":enabled,"supported":os.name=="nt","offline":os.environ.get("CDA_OFFLINE")=="1"}


def signature(meta,item):
    # Completion is once per root, even after reconnecting. Other situations are per incident.
    if item["kind"]=="complete":
        return "done:"+item["root"]
    return fingerprint(dumps([meta["id"],meta["epoch"],item["kind"],item["task"],item["rev"],
                              item.get("side"),item.get("seq"),item.get("stamp"),
                              item["reason"] if not item.get("seq") else "delivery"]))


def state(db,index):
    meta=get(db,"room")
    if meta["state"]!="active":
        return meta,{}
    items=classify(db,index)["issues"]
    if not any(x["reason"]=="binding" for x in items):
        for t in rows(db,"SELECT id,parent,rev,substr(text,1,120) AS text FROM tasks "
                       "WHERE parent='' AND stage='accepted'"):
            items.append(incident("complete",t,"accepted"))
    return meta,{signature(meta,x):x for x in items}


def collect(lib,rid,*,baseline=False):
    """Commit before attempting the OS channel. A crash must never replay an alert."""
    index=registry(lib,rid)
    with lib.connect(rid) as db:
        meta,active=state(db,index)
        if meta["state"]!="active":
            return []
        previous=get(db,LEDGER,{})
        old=set(previous.get("current",[]))
        completed=set(previous.get("completed",[]))
        current=sorted(k for k in active if not k.startswith("done:"))
        done=sorted(completed.union(k for k in active if k.startswith("done:")))
        if previous and previous.get("current")==current and previous.get("completed")==done:
            return []
        entries=previous.get("items",[])
        fresh=[]
        for sig,item in active.items():
            if sig in old or sig in completed or baseline:
                continue
            event={"key":token(16),"kind":item["kind"],"at":now(),"epoch":meta["epoch"],
                   "sig":sig,"task":item["task"],"rev":item["rev"],"reason":item["reason"]}
            entries.insert(0,event)
            fresh.append({"key":event["key"],"kind":event["kind"]})
        put(db,LEDGER,{"current":current,"completed":done,"items":entries[:LIMIT]})
        return fresh


def publish(lib,rid,send,*,baseline=False):
    events=collect(lib,rid,baseline=baseline)
    if not events or not preferences()["enabled"]:
        return 0
    count=0
    for event in events:
        try:
            # No project name, file paths, credentials, or chat text on the lock screen.
            if send(event) is not False:
                count+=1
        except OSError:
            continue
    return count


def resolve(lib,key):
    expired={"state":"stale","detail":"这条提醒已处理或配对已变化。请在工作台查看当前进度。"}
    if not isinstance(key,str) or not re.fullmatch("[0-9a-f]{32}",key):
        return expired
    for item in lib.list():
        try:
            index=registry(lib,item["id"])
            with lib.connect(item["id"],False) as db:
                record=next((x for x in get(db,LEDGER,{}).get("items",[]) if x["key"]==key),None)
                if not record:
                    continue
                meta,active=state(db,index)
                event=active.get(record["sig"])
                if (not event or record["epoch"]!=meta["epoch"] or record["rev"]!=event["rev"]
                        or event["reason"]=="binding" or event.get("reason")!=record["reason"]):
                    return expired
                return {"state":"open","room":meta["id"],"epoch":meta["epoch"],"view":"tasks",**event}
        except ERRORS:
            continue
    return expired


def history(lib):
    items=[]
    for item in lib.list():
        try:
            index=registry(lib,item["id"])
            with lib.connect(item["id"],False) as db:
                meta,active=state(db,index)
                for rec in get(db,LEDGER,{}).get("items",[]):
                    event=active.get(rec["sig"])
                    current=bool(event and rec["epoch"]==meta["epoch"] and rec["rev"]==event["rev"]
                                 and event["reason"]==rec["reason"])
                    items.append({"key":rec["key"],"at":rec["at"],"kind":rec["kind"],"name":meta["name"],
                                  "current":current,"text":event["text"] if current else ""})
        except ERRORS:
            continue
    return {"items":sorted(items,key=lambda x:-x["at"])[:LIMIT]}


def run(server):
    """Only the existing local controller owns notifications. Never start a new daemon."""
    if os.environ.get("CDA_OFFLINE")=="1" or server.sidecar:
        return
    from .win_notice import notify
    from .host import open_panel
    first=True
    showing=None
    def show(event):
        nonlocal showing
        if showing and showing.is_alive():
            # Do not fill a native queue. Other items remain on the workbench.
            return False
        def worker():
            if server.done.is_set():
                return
            try:
                if notify(TITLES[event["kind"]],STATES[event["kind"]],server.done):
                    # Revalidate in the authenticated panel even if the notification is old.
                    if not server.done.is_set():
                        open_panel(server.lib,alert=event["key"])
            except (OSError,RuntimeError,ValueError):
                return
        showing=threading.Thread(target=worker,daemon=True,name="dual-user-notice")
        showing.start()
        return True
    while not server.done.is_set():
        try:
            for item in server.lib.list():
                if server.done.is_set():
                    return
                try:
                    publish(server.lib,item["id"],show,baseline=first)
                except ERRORS:
                    continue
            first=False
        except ERRORS:
            pass
        server.done.wait(10)

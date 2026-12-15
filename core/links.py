"""In-memory, room-scoped link checks between the two installed plugin processes.

No prompt, outbox event, model receipt, task or file lease participates in a probe.
The existing authenticated loopback service coordinates both sides. Its disposable
challenges are liveness evidence only, never authorization for any room operation.
"""
from __future__ import annotations

import http.client
import os
import re
import secrets
import sqlite3
import threading
import time

from . import __version__
from .base import SIDES, database, dumps, fingerprint, get, identity, need, now, rows, token

INTERVAL=5
ROUND=15
EXPIRE=27
BATCH=64
HASH=re.compile(r"[0-9a-f]{64}")
ERRORS=(OSError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error,http.client.HTTPException)


def scope(lib,index,meta):
    """Only the digest leaves the process. No conversation identifiers on the wire."""
    return fingerprint(dumps([__version__,os.path.normcase(str(lib.root)),meta["id"],meta["epoch"],
                              index["codex"],index["agy"]]))


def bindings(lib,side,session=None):
    from .pairing import matches
    need(side in SIDES,"无效的插件端。")
    root=lib.root
    if (root/".switching").exists() or (root/".moved").exists():
        return []
    if session:
        session=identity(session,side)
    with database(lib.index,write=False,existing=True) as db:
        sql="SELECT id,codex,agy,active FROM rooms WHERE active=1"
        entries=rows(db,sql+" AND "+side+"=?",session) if session else rows(db,sql)
    keys=[]
    for index in entries:
        try:
            with lib.connect(index["id"],False) as db:
                meta=get(db,"room")
                peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
                if meta["state"]=="active" and matches(index,meta,peers):
                    keys.append(scope(lib,index,meta))
        except ERRORS:
            continue
    return keys if root==lib.root else []


def answer(key,side,challenge):
    return fingerprint(dumps([__version__,key,side,challenge]))


def empty():
    return {"available":False,"both":False,"confirmedAt":0,"codex":False,"agy":False}


class Broker:
    """One independent challenge per side and round. Only matching rounds confirm both."""
    def __init__(self):
        self.lock=threading.Lock()
        self.rooms={}

    @staticmethod
    def rotate(slot,t):
        slot.update(start=t,nonces={s:token(16) for s in SIDES})

    def handle(self,args):
        need(args.get("version")==__version__,"插件版本不同，请重新加载。")
        op=args.get("op")
        keys=args.get("keys")
        need(isinstance(keys,list) and 1<=len(keys)<=BATCH and all(
            isinstance(k,str) and HASH.fullmatch(k) for k in keys),"无效的握手范围。")
        side=args.get("side")
        need((op in ("poll","ack") and side in SIDES) or
             (op in ("view","renew") and len(keys)==1),"无效的握手请求。")
        replies=args.get("replies",{})
        need(isinstance(replies,dict),"无效的握手回执。")
        with self.lock:
            t=time.monotonic()
            for k in list(self.rooms):
                if t-self.rooms[k]["last"]>EXPIRE*3:
                    del self.rooms[k]
            result={}
            for k in keys:
                slot=self.rooms.get(k)
                if not slot and op=="poll":
                    slot={"seen":{},"last":t,"confirmedAt":0,"confirmed":None}
                    self.rotate(slot,t)
                    self.rooms[k]=slot
                if op in ("view","renew"):
                    if not slot:
                        return {**empty(),"available":True}
                    if op=="renew" and t-slot["start"]>=INTERVAL:
                        # Preserve still-fresh evidence while rechecking.
                        self.rotate(slot,t)
                    online={s:s in slot["seen"] and t-slot["seen"][s]<EXPIRE for s in SIDES}
                    both=all(online.values()) and slot["confirmed"] is not None and t-slot["confirmed"]<EXPIRE
                    return {"available":True,**online,"both":both,"confirmedAt":slot["confirmedAt"]}
                if not slot:
                    continue
                if t-slot["start"]>=ROUND:
                    self.rotate(slot,t)
                challenge=slot["nonces"].get(side)
                if not challenge:
                    continue
                if op=="poll":
                    result[k]=challenge
                else:
                    proof=replies.get(k)
                    if not isinstance(proof,str) or not HASH.fullmatch(proof):
                        continue
                    if not secrets.compare_digest(proof,answer(k,side,challenge)):
                        continue
                    del slot["nonces"][side]
                    slot["last"]=slot["seen"][side]=t
                    if not slot["nonces"]:
                        slot.update(confirmed=t,confirmedAt=now())
                    result[k]=True
            return result


def _connection(lib):
    from .base import read_json
    from .host import host_file,runtime_call
    info=read_json(host_file(lib),{}) or {}
    if info.get("version")!=__version__ or not info.get("port") or not info.get("secret"):
        return None
    def call(data):
        return runtime_call(info,"/runtime/link",{**data,"version":__version__})
    return call


def beat(lib,side,session=None,*,request=None):
    """Run inside an initialized MCP process or the real native Sidecar, never in the panel."""
    call=request or _connection(lib)
    if not call:
        return 0
    keys=bindings(lib,side,session)
    count=0
    for i in range(0,len(keys),BATCH):
        batch=keys[i:i+BATCH]
        offers=call({"op":"poll","side":side,"keys":batch})
        replies={k:answer(k,side,offers[k]) for k in batch if k in offers}
        if replies:
            result=call({"op":"ack","side":side,"keys":list(replies),"replies":replies})
            count+=sum(result.get(k) is True for k in replies)
    return count


def heartbeat(lib,side,done,session=None):
    """Run without holding stdin, model or pump locks. Stop when the parent connection ends."""
    from .adapters import agentapi
    if side=="codex" and done.wait(1.0):
        return  # Skip short-lived discovery clients.
    while not done.is_set():
        try:
            if side=="codex" or (os.getenv("ANTIGRAVITY_LS_ADDRESS") and agentapi()):
                beat(lib,side,session)
        except ERRORS:
            pass  # A missing/upgrading service is an offline indication, not a reason to wake a host.
        done.wait(INTERVAL)


def view(lib,index,meta,*,renew=False):
    if os.getenv("CDA_OFFLINE")=="1" or not index or meta.get("state")!="active":
        return empty()
    try:
        call=_connection(lib)
        if call:
            return call({"op":"renew" if renew else "view","keys":[scope(lib,index,meta)]})
    except ERRORS:
        pass
    return empty()

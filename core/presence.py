"""Runtime hints only. Never run a turn to find out whether one is active."""
from .base import get, now, put, scalar

QUIET=5
STALE=3600


def observe(db, side, state, source, at=None):
    at=now() if at is None else at
    current=get(db,"presence:"+side,{})
    if at<current.get("at",0) or at>now()+30:
        return
    if source=="tool" and current.get("state")=="busy" and now()-current["at"]<8:
        return
    started=at if current.get("state")!=state else current.get("since",at)
    put(db,"presence:"+side,{"state":state,"at":at,"since":started,"via":source})


def activity(db,side):
    p=get(db,"presence:"+side,{})
    observed=get(db,"observed:"+side,{})
    if observed.get("at",0)>p.get("at",0):
        p={**observed,"since":observed["at"]}
    age=now()-p.get("at",0)
    if not p or (p["state"]=="busy" and age>STALE):
        return "unknown",0
    if p["state"]=="idle" and age>86400:
        return "unknown",0
    return p["state"],p["since"]


def probe(lib,rid,side):
    """Resolve unknown hosts sparingly. An unloaded thread is not evidence of idle."""
    with lib.connect(rid,False) as db:
        meta=get(db,"room")
        if meta["state"]!="active" or not scalar(db,
          "SELECT 1 FROM outbox WHERE target=? AND state='waiting' AND epoch=? LIMIT 1",side,meta["epoch"]):
            return
        if activity(db,side)[0]!="unknown" or now()-get(db,"probe:"+side,0)<45:
            return
        uid=scalar(db,"SELECT session FROM peers WHERE side=?",side)
    start=now()
    with lib.connect(rid) as db:
        put(db,"probe:"+side,start)
    try:
        from . import native
        if side=="codex":
            with native.server(6) as rpc:
                info=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
            if info.get("id")!=uid:
                return
            state=(info.get("status") or {}).get("type")
        else:
            raw=native.metadata(native.agy_api("","get-conversation-metadata",uid))
            if (raw.get("conversationId") or raw.get("id") or raw.get("conversation_id"))!=uid:
                return
            state=raw.get("status") or raw.get("state")
            if type(raw.get("isRunning"))==bool:
                state="busy" if raw["isRunning"] else "idle"
        state=str(state).lower()
        if state not in ("active","running","busy","idle","completed","done","waiting_for_user"):
            return
        with lib.connect(rid) as db:
            if get(db,"room")["epoch"]==meta["epoch"] and get(db,"room")["state"]=="active":
                observe(db,side,"busy" if state in ("active","running","busy") else "idle","host",start)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError):
        return

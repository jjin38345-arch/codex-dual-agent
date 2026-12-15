"""Runtime hints only. Never run a turn to find out whether one is active."""
import subprocess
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
    if state=="busy" and get(db,"allowOnce:"+side):
        put(db,"allowOnce:"+side,{})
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


def explicit_activity(info,side,uid):
    """A thread existing in a project or a completed step is not an idle signal."""
    if side=="codex":
        actual=info.get("id")
        state=(info.get("status") or {}).get("type")
    else:
        actual=(info.get("conversationId") or info.get("conversation_id") or info.get("rootConversationId")
                or info.get("root_conversation_id") or info.get("id"))
        state=info.get("status") or info.get("state")
        if isinstance(state,dict):
            state=state.get("type") or state.get("state")
        running=info.get("isRunning",info.get("is_running"))
        if type(running) is bool:
            # Contradictory evidence must never open the idle delivery gate.
            if not running and str(state).lower() in ("active","running","busy"):
                return "unknown"
            state="busy" if running else "idle"
    if not actual:
        return "unverified"
    if actual!=uid:
        return "mismatch"
    state=str(state).lower()
    if state in ("active","running","busy"):
        return "busy"
    if state in ("idle","completed","done","waiting_for_user"):
        return "idle"
    return "unknown"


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
        project=(meta.get("native",{}).get(side) or {}).get("project","")
    start=now()
    with lib.connect(rid) as db:
        current=get(db,"room")
        if current["state"]!="active" or current["epoch"]!=meta["epoch"] or start-get(db,"probe:"+side,0)<45:
            return
        put(db,"probe:"+side,start)
    try:
        from . import native
        if side=="codex":
            with native.server(6) as rpc:
                info=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
        else:
            info=native.metadata(native.agy_api(project,"get-conversation-metadata",uid))
        state=explicit_activity(info,side,uid)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
        state="unavailable"
    with lib.connect(rid) as db:
        if get(db,"room")["epoch"]!=meta["epoch"] or get(db,"room")["state"]!="active":
            return
        put(db,"probeResult:"+side,{"epoch":meta["epoch"],"at":start,"result":state})
        if state in ("busy","idle"):
            observe(db,side,state,"host",start)

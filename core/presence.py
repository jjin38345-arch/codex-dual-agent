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
    if state=="idle":
        from .background import stop
        stop(db,side)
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
        if type(running) is bool and str(state).lower() not in ("waiting_for_user","waiting_for_approval"):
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
    if state in ("waiting_for_user","waiting_for_approval"):
        return "user"
    if state in ("idle","completed","done"):
        return "idle"
    return "unknown"


def probe_due(db,side,t):
    """Three metadata-only attempts for the head of a real waiting batch."""
    from .delivery import outstanding
    meta=get(db,"room")
    epoch=meta["epoch"]
    if meta["state"]!="active" or outstanding(db,side) or activity(db,side)[0]!="unknown":
        return
    if scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? AND state IN "
              "('sending','queued','uncertain','received') LIMIT 1",side,epoch):
        return
    seq=scalar(db,"SELECT seq FROM outbox o WHERE target=? AND state='waiting' AND epoch=? "
               "AND reason!='smoke' AND (task='' OR EXISTS (SELECT 1 FROM tasks t WHERE t.id=o.task "
               "AND t.rev=o.rev)) ORDER BY created,id LIMIT 1",side,epoch)
    if not seq:
        return
    last=get(db,"probeResult:"+side,{})
    same=last.get("epoch")==epoch and last.get("seq")==seq
    if same and last.get("result")=="mismatch":
        return
    count=last.get("attempts",0) if same else 0
    due=last.get("next",0) if same else 0
    if same and last.get("result")=="checking" and t>=due:
        # An interrupted metadata query did not send a prompt. Recover the probe only.
        count=max(0,count-1)
    if count>=3 or t<due:
        return
    return epoch,seq,count+1


def due(lib,rid,side):
    with lib.connect(rid,False) as db:
        return bool(probe_due(db,side,now()))


def probe(lib,rid,side):
    """A responding plugin is not evidence of an idle model."""
    start=now()
    with lib.connect(rid) as db:
        job=probe_due(db,side,start)
        if not job:
            return
        epoch,seq,n=job
        uid=scalar(db,"SELECT session FROM peers WHERE side=?",side)
        project=(get(db,"room").get("native",{}).get(side) or {}).get("project","")
        record={"epoch":epoch,"seq":seq,"at":start,"attempts":n,"result":"checking","next":start+20}
        put(db,"probeResult:"+side,record)
    try:
        from . import native
        if side=="codex":
            with native.server(6) as rpc:
                info=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
        else:
            info=native.metadata(native.agy_api(project,"get-conversation-metadata",uid,timeout=7))
        state=explicit_activity(info,side,uid)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
        state="unavailable"
    with lib.connect(rid) as db:
        meta=get(db,"room")
        if (meta["epoch"]!=epoch or meta["state"]!="active" or get(db,"probeResult:"+side)!=record
                or scalar(db,"SELECT session FROM peers WHERE side=?",side)!=uid):
            return
        if not scalar(db,"SELECT 1 FROM outbox o WHERE target=? AND epoch=? AND seq=? AND state='waiting' "
                      "AND (task='' OR EXISTS (SELECT 1 FROM tasks t WHERE t.id=o.task AND t.rev=o.rev))",side,epoch,seq):
            put(db,"probeResult:"+side,{})
            return
        if state in ("busy","idle","user"):
            observe(db,side,state,"host",start)
        # A fresher hook or log always wins. No backdating an idle signal.
        record.update(result=state,next=now()+(6 if n==1 else 12))
        put(db,"probeResult:"+side,record)

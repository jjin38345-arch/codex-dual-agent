"""Antigravity Sidecar diagnostics. Only fixed, non-sensitive categories leave this module."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

from .base import Problem, app_args, get, identity, now, one, put, scalar, token
from . import native

DIAG={
    "offline":"Antigravity 的消息接口尚未就绪，请重新加载本插件。",
    "connection":"无法连接 Antigravity 消息服务，请检查客户端是否已就绪。",
    "timeout":"Antigravity 消息接口响应超时。",
    "permission":"宿主拒绝访问，请核对插件权限和登录状态。",
    "project":"目标项目无法确认，请核对原聊天所属项目。",
    "mismatch":"宿主返回的聊天编号或项目与配对不符，请核对原配对。",
    "missing":"未找到目标聊天，请在 Antigravity 核对原聊天。",
    "format":"宿主未返回可核实的聊天身份，请核对原聊天。",
    "unsupported":"当前客户端不支持此消息命令，请检查版本。",
    "busy":"宿主表示聊天仍在工作，请等当前步骤结束。",
    "user":"原聊天正在等待用户确认，请先处理原聊天中的请求。",
    "limit":"宿主限制了请求频率或用量，请稍后核对。",
    "failed":"宿主命令失败，未提供可识别的原因。",
    "verified":"已核对目标聊天和消息接口。"
}
TRANSIENT={"offline","timeout","connection","busy"}
RULES=(
    ("permission",r"unauthenticated|unauthori[sz]ed|permission.?denied|access denied|forbidden|invalid (?:auth|token)|not logged in|sign in|\b40[13]\b"),
    ("unsupported",r"unknown (?:command|flag|option)|unrecognized (?:command|flag)|usage: agentapi|unsupported command|not implemented"),
    ("limit",r"rate.?limit|resource.?exhausted|quota|too many requests|\b429\b"),
    ("busy",r"already (?:busy|running)|conversation is busy|turn in progress"),
    ("connection",r"unavailable|failed to connect|connection (?:refused|reset)|no connection|dial tcp|unreachable|transport is closing|connection could not be made|\b50[234]\b"),
    ("timeout",r"timed? ?out|deadline.?exceeded"),
    ("project",r"project.?id|project not found|unknown project|no project|workspace mismatch"),
    ("missing",r"not.?found|no such conversation|unknown (?:recipient|conversation)|does not exist|invalid recipient"),
    ("offline",r"not (?:a |in a )?sidecar|outside .{0,12}sidecar|antigravity_ls_address|not initialized")
)


def classify(output):
    # No stderr, paths, command lines, request data or host credentials in the database.
    return next((name for name,pattern in RULES if re.search(pattern,output[:8192],re.I)),"failed")


def host_error(result):
    raw=(result.stdout or "").strip()
    try:
        parsed=json.loads(raw) if raw.startswith("{") else {}
    except ValueError:
        parsed={}
    error=parsed.get("error") if isinstance(parsed,dict) else None
    if result.returncode or error or (isinstance(parsed,dict) and
             (parsed.get("success") is False or parsed.get("ok") is False)):
        return classify(str(error or "")+" "+(result.stderr or "")+" "+raw)
    return ""


def target(db):
    peer=one(db,"SELECT session,root FROM peers WHERE side='agy'")
    meta=get(db,"room")
    entry=meta.get("native",{}).get("agy") or {}
    return {"session":peer["session"],"epoch":meta["epoch"],"project":entry.get("project") or "",
            "root":peer["root"] or ""}


def env_for(project):
    env=dict(os.environ)
    # The panel may have been opened in a different project. Scope only this child.
    env.pop("ANTIGRAVITY_PROJECT_ID",None)
    if project:
        env["ANTIGRAVITY_PROJECT_ID"]=identity(project,"agy")
    return env


def preflight(rec,*,execute=None):
    """A read-only host call. It is safe to retry this call, never an ambiguous send."""
    execute=execute or subprocess.run
    binary=os.environ.get("ANTIGRAVITY_AGENTAPI_EXE","")
    if (not os.environ.get("ANTIGRAVITY_LS_ADDRESS") or not binary or not Path(binary).is_file()
            or Path(binary).suffix.lower() in (".cmd",".bat")):
        return "offline",""
    try:
        session=identity(rec["session"],"agy")
        project=identity(rec["project"],"agy") if rec.get("project") else ""
        def query(pid):
            return execute([binary,"agentapi","get-conversation-metadata",session],
                           capture_output=True,stdin=subprocess.DEVNULL,timeout=7,encoding="utf8",
                           errors="replace",env=env_for(pid),**app_args())
        proc=query(project)
        code=host_error(proc)
        # Previous manually paired rooms may lack a stored project ID. Only a
        # unique, single-directory project can scope another read-only lookup.
        if code=="project" and not project and rec.get("root"):
            try:
                project=native.project_at(rec["root"])
            except Problem:
                return "project",""
            if project:
                proc=query(project)
                code=host_error(proc)
        if code:
            return code,""
        info=native.metadata(json.loads(proc.stdout))
        actual=info.get("conversationId") or info.get("conversation_id") or info.get("id")
        root=info.get("rootConversationId") or info.get("root_conversation_id")
        if not (actual or root):
            return "format",""
        if any(identity(s,"agy")!=session for s in (actual,root) if s):
            return "mismatch",""
        if info.get("parentConversationId") or info.get("parent_conversation_id"):
            return "mismatch",""
        value=info.get("project")
        pid=info.get("projectId") or info.get("project_id") or (
            value.get("id") if isinstance(value,dict) else value)
        pid=identity(pid,"agy") if pid else ""
        if project and project!=pid:
            return ("mismatch" if pid else "project"),""
        from .presence import explicit_activity
        activity=explicit_activity(info,"agy",session)
        if activity in ("busy","user"):
            return activity,""
        return "verified",pid
    except subprocess.TimeoutExpired:
        return "timeout",""
    except (FileNotFoundError,PermissionError):
        return "offline",""
    except OSError:
        return "connection",""
    except (ValueError,TypeError,AttributeError,KeyError):
        return "format",""


def health(db):
    result=get(db,"relayHealth",{})
    if (result.get("epoch")!=get(db,"room")["epoch"] or result.get("status") not in DIAG
            or not 0<=now()-result.get("at",0)<300):
        return {}
    return {"at":result["at"],"status":result["status"],"detail":DIAG[result["status"]]}


def save(db,rec,status,started):
    if get(db,"room")["state"]!="active" or rec!=target(db) or status not in DIAG:
        return False
    if get(db,"relayHealth",{}).get("started",0)>started:
        return False
    put(db,"relayHealth",{"status":status,"at":now(),"started":started,"epoch":rec["epoch"]})
    return True


def request(lib,rid,epoch):
    """Issued by the authenticated pair check. No task, application state or model changes."""
    with lib.connect(rid) as db:
        meta=get(db,"room")
        if meta["state"]!="active" or meta["epoch"]!=epoch or get(db,"pendingEdit"):
            return
        last=get(db,"relayCheck",{})
        if last.get("epoch")==epoch and 0<=now()-last.get("at",0)<15:
            return
        put(db,"relayCheck",{"id":token(8),"epoch":epoch,"at":now(),"state":"pending"})


def requested(db):
    item=get(db,"relayCheck",{})
    meta=get(db,"room")
    if (item.get("state")=="pending" and item.get("epoch")==meta["epoch"] and
            meta["state"]=="active" and not get(db,"pendingEdit") and 0<=now()-item["at"]<60):
        return item


def diagnose(lib,rid):
    with lib.connect(rid) as db:
        req=requested(db)
        if not req:
            return
        rec=target(db)
        started=now()
        req["state"]="checking"
        put(db,"relayCheck",req)
    status,_=preflight(rec)
    with lib.connect(rid) as db:
        if get(db,"relayCheck")==req:
            save(db,rec,status,started)
            put(db,"relayCheck",{**req,"state":"done"})


def held(db,side):
    marker=get(db,"deliveryHold:"+side,{})
    if marker.get("epoch")!=get(db,"room")["epoch"]:
        return None
    return one(db,"SELECT seq,id,detail,reason FROM outbox o WHERE id=? AND target=? AND epoch=? AND state='waiting' "
               "AND (task='' OR EXISTS(SELECT 1 FROM tasks t WHERE t.id=o.task AND t.rev=o.rev))",
               marker.get("id"),side,marker["epoch"])


def defer(db,row,status):
    """Only preflight failed. Keep the original pending ID and preserve the true send count."""
    key="preflight:"+row["target"]
    last=get(db,key,{})
    n=last.get("attempts",0)+1 if last.get("id")==row["id"] else 1
    put(db,key,{"id":row["id"],"attempts":n})
    again=n<3 and status in TRANSIENT
    if not again:
        put(db,"deliveryHold:"+row["target"],{"id":row["id"],"epoch":row["epoch"]})
    message="未发送 · "+DIAG[status]+(" 稍后再检查。" if again else " 待核对。")
    db.execute("UPDATE outbox SET state='waiting',tries=max(0,tries-1),detail=?,updated=?,after=? "
               "WHERE id=? AND state='sending'",(message,now(),now()+(6*n if again else 0),row["id"]))
    if not again:
        from .store import emit
        emit(db,"bridge","delivery",message,task=row["task"],detail={"id":row["id"],"target":row["target"],"state":"waiting"})
    return {"id":row["id"],"state":"waiting","detail":message}

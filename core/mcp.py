"""Stdio JSON-RPC server. The actor is fixed by the plugin entrypoint, never by tool input."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import threading

from . import __version__
from .base import Problem, dumps, need
from .service import dispatch

DEFAULTS = "room ref epoch"
MUT = DEFAULTS + " requestId"
TASK = MUT + " action task rev text"
NAMES = {
"room_pair":("查配对、开面板或生成配对码。paired=null 表示身份待核实。",
             "action session "+DEFAULTS,"panel code status"),
"room_context":("按需取增量，勿轮询。版本变化用 recover=true。通知传 notice，handled 即停。按 next 执行，page 续读。",
                "room ref epoch notice task recover page",""),
"room_search":("检索可见历史，按 seq、offset 读原文。",DEFAULTS+
               " query task seq offset length limit after before from to source kind versions origin evidence",""),
"room_send":("对端消息。update 静默，question 提问，reply 用 replyTo。",MUT+" to text reason task rev replyTo",""),
"room_task":("collaborate 建单，decompose 拆步骤。assign 换执行方，transfer 转主任务牵头。",
             TASK+" lead owner parent goal constraints verification cost complex scopeChange steps",
             "collaborate recover decompose create status start assign transfer cancel retry replan"),
"room_claim":("相对路径。批量 batch，生成物 stage → publish，阻塞查 preflight。",
              MUT+" action task rev path base hash note draft sync items operation movedTo missing category bundle offset",
              "inspect claim renew commit release reconcile batch stage publish preflight"),
"room_report":("普通进度自动记录。交付与复核附 verification，先 assess 再验收。",
               TASK+" differences cost risks verification cause","opinion propose start progress block support submit assess rework accept"),
"room_control":("查状态、报能力、记决策或暂停。审批仅限用户。",
                MUT+" action task text decision model effort window vision web network write skills tools load environments environment",
                "status decision invalidate pause profile"),
}
TYPES = {"integer":"rev epoch seq offset length limit after before decision window load",
         "number":"from to",
         "boolean":"missing recover versions complex scopeChange draft sync vision web network environment",
         "array":"items skills tools environments steps"}
REQUIRED = {"room_send":["text"],"room_report":["action","task","rev"],"room_task":["action"],
            "room_control":["action"],"room_claim":["action"],"room_pair":["action"]}
ENUMS = {"to":["codex","agy"],"lead":["codex","agy"],"owner":["codex","agy"],
         "cause":["capability","failure","blocked"],
         "reason":["update","question","reply","review","blocked","request"]}


def tools():
    result=[]
    for name,(description,fields,actions) in NAMES.items():
        props={}
        for key in fields.split():
            typ=next((n for n,names in TYPES.items() if key in names.split()),"string")
            entry={"type":typ}
            if typ=="array":
                entry["items"]={"type":"string"}
            if key=="items" and name=="room_claim":
                from .batches import OPS
                fieldspec={k:{"type":"string"} for k in ("path","base","hash","note","movedTo","category")}
                fieldspec.update({k:{"type":"boolean"} for k in ("draft","sync","missing")})
                fieldspec["action"]={"type":"string","enum":list(OPS)}
                entry.update(minItems=1,maxItems=100,items={"type":"object","properties":fieldspec,
                             "required":["path"],"additionalProperties":False})
            if key=="steps":
                fieldspec={k:{"type":"string"} for k in ("key","text","output","input","verification","preferred")}
                fieldspec["preferred"]["enum"]=["codex","agy"]
                fieldspec["owner"]=fieldspec["preferred"]
                fieldspec.update({k:{"type":"array","items":{"type":"string"}} for k in ("after","requires","skills")})
                entry["items"]={"type":"object","properties":fieldspec,"additionalProperties":False,
                                "required":["key","text","output","verification","after"]}
            if key=="action" and actions:
                entry["enum"]=actions.split()
            if key in ENUMS:
                entry["enum"]=ENUMS[key]
            props[key]=entry
        result.append({"name":name,"description":description,"inputSchema":{"type":"object",
                       "properties":props,"additionalProperties":False,"required":REQUIRED.get(name,[])}})
    return result


def result(request,lib,side,session,app=None):
    rid=request.get("id")
    if rid is None:
        return None
    out={"jsonrpc":"2.0","id":rid}
    method,params=request.get("method"),request.get("params") or {}
    if method=="initialize":
        if app:
            app.negotiate(params)
        protocol=params.get("protocolVersion")
        supported=("2024-11-05","2025-03-26","2025-06-18","2025-11-25")
        data={"protocolVersion":protocol if protocol in supported else supported[-1],
              "serverInfo":{"name":"dual-agent","version":__version__},"capabilities":{"tools":{},"resources":{}}}
    elif method=="tools/list":
        data={"tools":tools() + (app.tools() if app else [])}
    elif method in ("resources/list","resources/read"):
        if not app or not app.enabled:
            return dict(out,result={"resources":[]} if method=="resources/list" else {"contents":[]})
        try:
            data=app.resource(request)
        except Problem:
            return dict(out,error={"code":-32602,"message":"Invalid UI resource"})
    elif method=="resources/templates/list":
        data={"resourceTemplates":[]}
    elif method=="ping":
        data={}
    elif method=="tools/call":
        try:
            name=params.get("name")
            a=params.get("arguments",{})
            if app and name in ("room_center","room_ui"):
                return dict(out,result=app.handle(lib,name,a,host_session=session))
            need(name in NAMES and isinstance(a,dict),"工具名或参数无效")
            need(set(a).issubset(set(NAMES[name][1].split())),"传入了未定义的参数")
            resp=dispatch(lib,side,name,a,host_session=session)
            data={"content":[{"type":"text","text":dumps(resp)}],"isError":False}
        except Exception as error:
            message=str(error) if isinstance(error,Problem) else "调用失败：" + type(error).__name__
            data={"content":[{"type":"text","text":message}],"isError":True}
    else:
        return dict(out,error={"code":-32601,"message":"Method not found"})
    return dict(out,result=data)


def serve(lib,side):
    session=os.getenv("CODEX_THREAD_ID") if side=="codex" else os.getenv("ANTIGRAVITY_CONVERSATION_ID")
    from .appview import AppView
    app=AppView(side)
    lock=threading.Lock()

    def answer(req):
        params=req.get("params")
        name=params.get("name") if isinstance(params,dict) else None
        if (req.get("method")=="tools/call" and isinstance(name,str) and not os.getenv("CDA_OFFLINE") and
                (name in NAMES or name=="room_center")):
            from .host import ensure_host
            try:
                ensure_host(lib)
            except (Problem,OSError):
                pass
        response=result(req,lib,side,session,app)
        if response is not None:
            with lock:
                print(dumps(response),flush=True)
    done=threading.Event()
    initialized=False
    connected=False
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for line in sys.stdin:
                try:
                    req=json.loads(line)
                    if not isinstance(req,dict):
                        raise ValueError
                except ValueError:
                    with lock:
                        print(dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}}),flush=True)
                    continue
                method=req.get("method")
                if (initialized and not connected and side=="codex" and os.getenv("CDA_OFFLINE")!="1"
                        and method in ("notifications/initialized","tools/list","tools/call")):
                    # Do not send any extra JSON-RPC messages or wake a chat for a heartbeat.
                    from .links import heartbeat
                    threading.Thread(target=heartbeat,args=(lib,side,done,session),
                                     name="dual-codex-link",daemon=True).start()
                    connected=True
                if method=="tools/call":
                    pool.submit(answer,req)
                else:
                    answer(req)
                    if method=="initialize" and req.get("id") is not None:
                        initialized=True
    finally:
        done.set()

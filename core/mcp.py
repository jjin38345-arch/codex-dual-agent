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
"room_pair":("打开本机面板、从当前聊天生成十分钟一次性配对码或检查配对状态。",
             "action session "+DEFAULTS,"panel code status"),
"room_context":("首次收到 [CDA4] 用 notice，否则传 room 和 ref。handled 时停止。按 next 执行本端步骤，需要续读时传 page=nextPage。",
                "room ref epoch notice task recover page",""),
"room_search":("查可见历史。按 seq 及 offset 分段读，按 task、时间、来源或关键词搜索。",DEFAULTS+
               " query task seq offset length limit after before from to source kind versions origin evidence",""),
"room_send":("发给对端，update 仅归档。需要答复用 question 或 review，回复用 reply 和对应的 replyTo 通知号。",MUT+" to text reason task rev replyTo",""),
"room_task":("用户要求共同完成时用 collaborate。先查 next 避免重复。recover 恢复，decompose 用 steps 细化，修改传 task 和 rev。",
             TASK+" lead owner parent goal constraints verification cost complex scopeChange steps",
             "collaborate recover decompose create status start assign transfer cancel retry replan"),
"room_claim":("按项目相对路径领取或交接文件。多文件首选 action=batch、items 数组，每批 1–100 项，逐项指定 action 和 path。",
              MUT+" action task rev path base hash note draft sync items operation movedTo missing category","inspect claim renew commit release reconcile batch"),
"room_report":("自主任务 submit 写证据 verification。复核先 assess，再 accept 或 rework，均传 text 与 verification。block 说明 cause。",
               TASK+" differences cost risks verification cause","opinion propose start progress block support submit assess rework accept"),
"room_control":("查看任务与能力，记录或撤回决定、暂停协作。用户审批、恢复、解绑只在面板进行。",
                MUT+" action task text decision model effort window vision web network write skills tools load environments environment",
                "status decision invalidate pause profile"),
"codex_doctor":("检查双端插件、Sidecar 和本地服务，不读取聊天。","codexHome sessionsDir",""),
"codex_probe":("读取配对线程最近报告的能力。",DEFAULTS+" threadId allowlist conversationId sessionsDir",""),
"codex_session":("旧绑定入口。配对及解绑需在共享面板核对。",
                 DEFAULTS+" action conversationId threadId allowlist primaryDir mirrorDir readonlyZones roleMode",
                 "bind status unbind"),
"codex_guard":("在私有库登记并核对文件快照。",DEFAULTS+" action manifest paths includeLocks","snapshot verify"),
"codex_sync":("比较已授权目录，写入须有提交版本。",DEFAULTS+" primaryDir mirrorDir files direction apply noBackup",""),
"codex_dispatch":("兼容旧任务编号的派单。仅从 AGY 向已配对的 Codex。",
                  DEFAULTS+" threadId taskId allowlist promptText promptFile stateDir handoffDir waitSeconds "
                  "idleTimeoutSeconds noWait force conversationId sessionsDir",""),
"codex_watch":("按原任务号查状态，不重新派单。",
               DEFAULTS+" threadId taskId allowlist stateDir waitSeconds idleTimeoutSeconds pollInterval anyTurn sessionsDir",""),
"codex_peek":("查看配对线程最近可见消息。",DEFAULTS+" threadId allowlist lines sessionsDir","")
}
TYPES = {"integer":"rev epoch seq offset length limit after before decision lines window load",
         "number":"from to waitSeconds idleTimeoutSeconds pollInterval",
         "boolean":"missing recover versions complex scopeChange draft sync includeLocks apply noBackup noWait force anyTurn vision web network environment",
         "array":"items skills tools environments paths files readonlyZones steps"}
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
                return dict(out,result=app.handle(lib,name,a))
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
        if req.get("method")=="tools/call" and not os.getenv("CDA_OFFLINE") and req.get("params",{}).get("name")!="room_ui":
            from .host import ensure_host
            try:
                ensure_host(lib)
            except (Problem,OSError):
                pass
        response=result(req,lib,side,session,app)
        if response is not None:
            with lock:
                print(dumps(response),flush=True)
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
            if req.get("method")=="tools/call":
                pool.submit(answer,req)
            else:
                answer(req)

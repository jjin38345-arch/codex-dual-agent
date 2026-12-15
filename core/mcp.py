"""Stdio JSON-RPC server. The actor is fixed by the plugin entrypoint, never by tool input."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import threading

from . import __version__
from .base import Problem, atomic, dumps, home, need, read_json
from .service import dispatch

DEFAULTS = "room ref epoch"
MUT = DEFAULTS + " requestId"
TASK = MUT + " action task rev text"
NAMES = {
"room_pair":("打开面板、生成配对码或查询配对。",
             "action session "+DEFAULTS,"panel code status"),
"room_context":("取协作增量。通知传 notice，handled 即停。按 next 执行，page 续读。",
                "room ref epoch notice task recover page",""),
"room_search":("检索可见历史，按 seq、offset 读原文。",DEFAULTS+
               " query task seq offset length limit after before from to source kind versions origin evidence",""),
"room_send":("对端消息。update 静默，question 提问，reply 用 replyTo。",MUT+" to text reason task rev replyTo",""),
"room_task":("协作建单用 collaborate，recover 恢复，steps 拆解。",
             TASK+" lead owner parent goal constraints verification cost complex scopeChange steps",
             "collaborate recover decompose create status start assign transfer cancel retry replan"),
"room_claim":("按相对路径管理文件。多文件用 batch 和 items。",
              MUT+" action task rev path base hash note draft sync items operation movedTo missing category","inspect claim renew commit release reconcile batch"),
"room_report":("报告、交付与复核。先 assess 再验收，须附 verification。",
               TASK+" differences cost risks verification cause","opinion propose start progress block support submit assess rework accept"),
"room_control":("查状态、报能力、记决策或暂停。审批仅限用户。",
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


def legacy_enabled():
    """Shared by the two plugin adapters. Malformed preferences stay in core mode."""
    path=home()/"tool-visibility.json"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>4096:
            return False
        prefs=read_json(path,{})
        return isinstance(prefs,dict) and prefs.get("legacy") is True
    except (OSError,ValueError):
        return False


def preferences(args=None):
    if args is not None:
        need(args.get("confirm") is True and type(args.get("legacy")) is bool,
             "请在协作中心确认旧版工具设置。")
        path=home()/"tool-visibility.json"
        need(path.resolve()==path and not path.is_symlink(),"插件设置路径异常，未修改。")
        atomic(path,dumps({"legacy":args["legacy"]}))
    legacy=legacy_enabled()
    return {"legacy":legacy,"count":len(NAMES) if legacy else len(CORE)}


CORE=frozenset(name for name in NAMES if name.startswith("room_"))


def tools():
    legacy=legacy_enabled()
    result=[]
    for name,(description,fields,actions) in NAMES.items():
        if name not in CORE and not legacy:
            continue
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
            need(name in CORE or legacy_enabled(),"旧版工具未启用。请在设置 → 协作与诊断中按需开启。")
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
                (name in CORE or name=="room_center" or (name in NAMES and legacy_enabled()))):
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

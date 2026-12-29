"""Host-specific lifecycle translation. An unbound session returns {}."""
from __future__ import annotations
import json
import re
import sys
import uuid

from .adapters import model_profile
from . import background
from .base import Problem, data_root, dumps, get, need, now, one, put, scalar, fingerprint
from .context import checkpoint, hint
from .presence import observe
from .files import guard_after, guard_write
from .history import _MARKER, sync
from .store import Library

EDITORS = {"edit_file","write_file","write_to_file","replace_file_content","multi_replace_file_content",
           "apply_patch","edit","write"}


def edits(side, payload):
    if side=="agy":
        tool = payload.get("toolCall") or {}
        name, args = tool.get("name",""), tool.get("args",{})
    else:
        name, args = payload.get("tool_name",""), payload.get("tool_input",{})
    name = name.lower().split(".")[-1]
    if name not in EDITORS:
        return []
    if isinstance(args,str) and args.lstrip().startswith("{"):
        try:
            args=json.loads(args)
        except ValueError:
            pass
    if name=="apply_patch":
        patch = args if isinstance(args,str) else args.get("patch") or args.get("input") or args.get("patch_text") or ""
        return re.findall(r"(?m)^\*\*\* (?:Update File|Add File|Delete File|Move to): ([^\r\n]+)",patch)
    if not isinstance(args,dict) or args.get("ArtifactMetadata"):
        return []
    return [args[k] for k in ("Path","TargetFile","path","file_path") if isinstance(args.get(k),str)]


def deny(side, reason):
    if side=="agy":
        return {"decision":"deny","reason":reason}
    return {"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny",
                                  "permissionDecisionReason":reason}}


def room_call(side,payload):
    """Only our own MCP calls are eligible for a credential refresh cue."""
    if side=="codex":
        name=payload.get("tool_name","")
        args=payload.get("tool_input",{})
        if not isinstance(name,str) or not name.startswith("mcp__dual_room__"):
            return
        name=name.removeprefix("mcp__dual_room__")
    else:
        tool=payload.get("toolCall") or {}
        name=tool.get("name","")
        args=tool.get("args") or {}
        if name=="call_mcp_tool" and isinstance(args,dict):
            server=args.get("ServerName") or args.get("serverName") or args.get("server_name") or args.get("server")
            if server not in ("bridge","dual_room","codex-dual-agent/bridge","codex-dual-agent_bridge","codex-dual-agent"):
                return
            name=args.get("ToolName") or args.get("toolName") or args.get("tool_name") or args.get("tool")
            args=args.get("Arguments") or args.get("arguments") or args.get("args") or {}
        elif isinstance(name,str) and re.fullmatch(r"mcp_(?:bridge|dual_room|codex[-_]dual[-_]agent(?:_bridge)?)_room_\w+",name):
            name="room_"+name.rsplit("_room_",1)[-1]
        else:
            return
    if isinstance(args,str):
        try:
            args=json.loads(args)
        except ValueError:
            return
    if name in ("room_pair","room_context","room_control","room_report","room_send","room_claim","room_task","room_search") and isinstance(args,dict):
        return name,args


def refresh_cue(db,side,session,call):
    from .context import next_notice
    name,args=call
    peer=one(db,"SELECT ref,session FROM peers WHERE side=?",side)
    meta=get(db,"room")
    if (not peer or peer["session"]!=session or meta["state"]!="active" or get(db,"solo:"+side)
            or args.get("notice") or args.get("room") not in (None,"",meta["id"])):
        return ""
    if (args.get("page") or args.get("session",session)!=session or
            name=="room_pair" and args.get("action","status")!="status"):
        return ""
    stale=(args.get("epoch") is not None and args["epoch"]!=meta["epoch"]) or (
           args.get("ref") and args["ref"]!=peer["ref"])
    missing=not args.get("ref") and (get(db,"recover:"+side) or next_notice(db,side)
            or side=="codex" and name in ("room_pair","room_context"))
    if not (stale or missing):
        return ""
    latest=next_notice(db,side)
    signature=fingerprint(dumps([meta["epoch"],latest,name=="room_pair",get(db,"repairGeneration","")]))
    old=get(db,"refreshHint:"+side,{})
    if old.get("signature")==signature and now()-old.get("at",0)<120:
        return ""
    put(db,"refreshHint:"+side,{"signature":signature,"at":now()})
    action=("只检查 room_pair action=status，勿取件、发测试或派单。" if name=="room_pair" else
            "用 room_context recover=true 读检查点。核对当前任务和版本，勿重放旧操作。")
    return f"[CDA4-CONTEXT] 当前绑定 room={meta['id']} ref={peer['ref']} epoch={meta['epoch']}。{action}"


def agy_read_args(db,session,tool,call):
    """Only the bundled bridge can receive a binding from this native conversation."""
    name,args=call
    if name not in ("room_pair","room_context") or any(k in args for k in ("ref","page","notice")):
        return {}
    if name=="room_pair" and (args.get("action","status")!="status" or args.get("session",session)!=session):
        return {}
    if name=="room_context" and (get(db,"solo:agy") or get(db,"checkedPrompt:agy")):
        return {}
    meta=get(db,"room")
    peer=one(db,"SELECT ref,session FROM peers WHERE side='agy'")
    epoch=args.get("epoch",meta["epoch"])
    if (not peer or peer["session"]!=session or meta["state"]!="active" or
            type(epoch) is not int or epoch!=meta["epoch"] or args.get("room",meta["id"])!=meta["id"]):
        return {}
    address={"room":meta["id"],"ref":peer["ref"],"epoch":epoch}
    if tool["name"]=="call_mcp_tool":
        outer=tool["args"]
        if (outer.get("ServerName") not in ("codex-dual-agent_bridge","codex-dual-agent/bridge")
                or outer.get("ToolName")!=name or set(outer)-{"ServerName","ToolName","Arguments"}):
            return {}
        raw=outer.get("Arguments",{})
        if not isinstance(raw,(dict,str)) or (isinstance(raw,str) and not raw.strip()):
            return {}
        merged={**args,**address}
        return {"overwrite":{"Arguments":dumps(merged) if isinstance(raw,str) else merged}}
    if tool["name"]=="mcp_codex-dual-agent_bridge_"+name and isinstance(tool.get("args",{}),dict):
        return {"overwrite":address}
    return {}


def agy_prompt(message):
    # Ignore host attachments and settings. Never interpret metadata as user commands.
    m=re.fullmatch(r"\s*<USER_REQUEST>((?:(?!</?USER_REQUEST>).)*)</USER_REQUEST>"
                   r"(?:\s*<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>)?"
                   r"(?:\s*<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>)?\s*",message,re.S)
    return m[1].strip() if m else message


def handle(side, event, payload, lib=None):
    if payload.get("agent_id") or payload.get("agent_type"):
        return {}
    session = payload.get("conversationId" if side=="agy" else "session_id")
    if not session or (side=="agy" and (payload.get("rootConversationId") or session) != session):
        return {}
    try:
        session = str(uuid.UUID(str(session)))
    except ValueError:
        return {}
    if lib is None:
        if not (data_root()/"registry.db").is_file():
            return {}
        lib=Library()
    rid = lib.find(side,session)
    if not rid:
        return {}
    with lib.connect(rid,False) as db:
        # A paused pairing or a chat-only room never owns native editor events.
        if get(db,"room")["state"]!="active":
            return {}
        from .access import access
        track=access(db,side)!="chat"
    if event in ("PreToolUse","PostToolUse"):
        collaboration=room_call(side,payload)
        if collaboration:
            if event!="PreToolUse":
                return {}
            with lib.connect(rid) as db:
                if side=="agy":
                    update=agy_read_args(db,session,payload["toolCall"],collaboration)
                    if update:
                        return update
                extra=refresh_cue(db,side,session,collaboration)
                if side=="agy" and extra:
                    # PreToolUse has no injectSteps. Store only a short-lived cue
                    # descriptor, never the ref or the user's call arguments.
                    put(db,"agyRefresh",{"at":now(),"epoch":get(db,"room")["epoch"],
                                         "status":collaboration[0]=="room_pair"})
                    return {}
            if not extra:
                return {}
            return {"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":extra}}
        paths = edits(side,payload) if track else []
        call=str(payload.get("tool_use_id") or (payload.get("toolCall") or {}).get("id") or "")
        if event=="PostToolUse":
            with lib.connect(rid) as db:
                if get(db,"room")["state"]!="active":
                    return {}
                observe(db,side,"busy","tool")
                db.execute("UPDATE peers SET hook_seen=? WHERE side=?",(now(),side))
                if paths:
                    guard_after(db,side,paths,payload.get("cwd"),call)
                if side=="codex":
                    extra=hint(db,side,tool=True)
                    if extra:
                        return {"hookSpecificOutput":{"hookEventName":event,"additionalContext":extra}}
                return {}
        if not paths:
            return {}
        try:
            with lib.connect(rid) as db:
                guard_write(db,side,paths,payload.get("cwd"),call)
        except (Problem,OSError) as exc:
            if event=="PreToolUse":
                return deny(side,str(exc) if isinstance(exc,Problem) else "无法验证文件所有权")
        return {}
    if event in ("Stop","Interrupt","PreCompact","PostCompact","SessionEnd"):
        if event not in ("SessionEnd","Interrupt"):
            sync(lib,rid,side,native=False,from_hook=True)
        if event in ("Stop","Interrupt","SessionEnd"):
            with lib.connect(rid) as db:
                if get(db,"room")["state"]=="active":
                    if side=="agy" and get(db,"agyRefresh"):
                        put(db,"agyRefresh",{})
                    if side=="agy" and get(db,"checkedPrompt:"+side):
                        put(db,"checkedPrompt:"+side,"")
                    still=payload.get("continuationActive") or payload.get("fullyIdle") is False
                    if not still:
                        background.boundary(db,side,None,now(),ended=True)
                    observe(db,side,"busy" if still else "idle","hook")
                    db.execute("UPDATE peers SET hook_seen=? WHERE side=?",(now(),side))
        if event in ("Interrupt","PreCompact","PostCompact"):
            with lib.connect(rid) as db:
                put(db,"recover:"+side,True)
                db.execute("UPDATE peers SET delivered='' WHERE side=?",(side,))
        checkpoint(lib,rid)
        return {}
    if event not in ("SessionStart","PreInvocation","UserPromptSubmit"):
        return {}
    message = payload.get("lastUserInput" if side=="agy" else "prompt") or ""
    if not isinstance(message,str):
        message=""
    if side=="agy":
        message=agy_prompt(message)
    marker = _MARKER.match(message.lstrip())
    notice = marker[1] if marker else ""
    model = str(payload.get("modelName") or payload.get("model") or "")[:140]
    reset = event=="SessionStart"
    with lib.connect(rid) as db:
        if get(db,"room")["state"] != "active":
            return {}
        if event in ("UserPromptSubmit","PreInvocation"):
            turn=(payload.get("turn_id") if side=="codex" else
                  payload.get("userMessageId") or payload.get("user_message_id") or message.strip())
            if turn or side=="codex":
                background.boundary(db,side,turn,now())
            observe(db,side,"busy","hook")
        peer = one(db,"SELECT * FROM peers WHERE side=?",side)
        changed = bool(model and model != peer["model"])
        if side=="agy":
            inv = payload.get("invocationNum")
            steps = payload.get("initialNumSteps")
            if isinstance(steps,int):
                reset |= steps < get(db,"lastSteps",0)
                put(db,"lastSteps",steps)
            if isinstance(inv,int):
                put(db,"invocation",inv)
        if model and (changed or reset or now()-peer["hook_seen"]>300):
            caps = model_profile(side,model,payload.get("effort"),base=json.loads(peer["profile"]))
            db.execute("UPDATE peers SET model=?,profile=? WHERE side=?",(model,dumps(caps),side))
        if notice:
            if get(db,"solo:"+side,False):
                put(db,"solo:"+side,False)
            from .delivery import arrived
            arrived(db,side,notice)
        if notice and scalar(db,"SELECT reason FROM outbox WHERE id=? AND target=?",notice,side) == "smoke":
            from .history import accept
            accept(db,side,notice)
            db.execute("UPDATE peers SET hook_seen=? WHERE side=?",(now(),side))
            return {}
        db.execute("UPDATE peers SET hook_seen=?,last_seen=? WHERE side=?",(now(),now(),side))
        if side=="agy" and event=="SessionStart":
            put(db,"recover:agy",True)
            return {}
        query=message.strip()
        from .intent import link_query
        checking=event in ("UserPromptSubmit","PreInvocation") and link_query(query)
        command=""
        if event in ("UserPromptSubmit","PreInvocation") and not marker and not checking:
            from .intent import trigger
            command=trigger(db,side,message,payload)
        refresh=get(db,"agyRefresh",{}) if side=="agy" else {}
        if refresh:
            put(db,"agyRefresh",{})
        if checking:
            info=(f"[CDA4-CONTEXT] 本次仅检查配对。room_pair action=status room={rid} ref={peer['ref']} "
                  f"epoch={get(db,'room')['epoch']}。不派单、不确认收件、不转发凭据。")
            if side=="agy":
                stamp=str(payload.get("userMessageId") or payload.get("user_message_id") or "current")
                if get(db,"checkedPrompt:"+side,"")==stamp and not changed:
                    return {}
                put(db,"checkedPrompt:"+side,stamp)
        else:
            if side=="agy" and get(db,"checkedPrompt:"+side):
                put(db,"checkedPrompt:"+side,"")
            if (refresh and refresh.get("epoch")==get(db,"room")["epoch"] and
                    0<=now()-refresh["at"]<120 and not get(db,"solo:agy") and not notice and not command):
                address=f"room={rid} ref={peer['ref']} epoch={refresh['epoch']}"
                action=("仅核对 room_pair action=status，不取件。" if refresh["status"] else
                        "用 room_context recover=true 核对进度，勿重放旧操作。")
                info=f"[CDA4-CONTEXT] {address} {action}"
            else:
                info=hint(db,side,reset=reset,notice=notice,model_changed=changed,command=command)
    if not info:
        return {}
    if side=="agy":
        return {"injectSteps":[{"systemMessage":{"systemMessage":info}}]}
    return {"hookSpecificOutput":{"hookEventName":event,"additionalContext":info}}


def run(side,event):
    try:
        payload=json.load(sys.stdin)
        out=handle(side,event,payload)
    except Exception as error:
        # Never log host payloads or private paths.
        print("Dual Agent hook: " + type(error).__name__,file=sys.stderr)
        out={}
    print(dumps(out),flush=True)

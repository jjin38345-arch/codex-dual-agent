"""Host-specific lifecycle translation. An unbound session returns {}."""
from __future__ import annotations
import json
import re
import sys
import uuid

from .adapters import model_profile
from . import background
from .base import Problem, data_root, dumps, get, need, now, one, put, scalar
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
                extra=hint(db,side,tool=True)
                if extra:
                    if side=="codex":
                        return {"hookSpecificOutput":{"hookEventName":event,"additionalContext":extra}}
                    return {"injectSteps":[{"systemMessage":{"systemMessage":extra}}]}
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
        query=message.strip()
        if side=="agy":
            query=query.removeprefix("<USER_REQUEST>").removesuffix("</USER_REQUEST>").strip()
        from .intent import link_query
        checking=event in ("UserPromptSubmit","PreInvocation") and link_query(query)
        command=""
        if event in ("UserPromptSubmit","PreInvocation") and not marker and not checking:
            from .intent import trigger
            command=trigger(db,side,message,payload)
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

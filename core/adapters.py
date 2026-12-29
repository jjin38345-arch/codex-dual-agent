"""Read-only, selected-conversation adapters. Never resume a thread to load history."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading

from .base import (Problem, agy_home, app_args, codex_home, dumps, fingerprint, identity,
                   need, read_json, scrub, timestamp)
from . import __version__


def _codex_binary(path, *, desktop=False):
    if not path:
        return None
    p=Path(path)
    try:
        if p.is_absolute() and p.name.lower() in ("codex.exe","codex") and p.is_file():
            if not desktop or p.resolve()==p:
                return str(p)
    except (OSError,ValueError,RuntimeError):
        pass
    return None


def codex_exe(configured=None):
    """Re-resolve on every use. Desktop keeps old builds alongside the current one."""
    selected=_codex_binary(configured or os.environ.get("CDA_CODEX_CLI"))
    if os.name!="nt":
        return selected or shutil.which("codex.exe") or shutil.which("codex")
    local=Path(os.environ.get("LOCALAPPDATA") or Path.home()/"AppData/Local")
    directory=local/"OpenAI/Codex/bin"
    if selected and Path(selected).parent!=directory and Path(selected).parent.parent!=directory:
        return selected  # Respect a custom installation outside the managed tree.
    builds=[]
    try:
        for p in directory.glob("*/codex.exe"):
            if not re.fullmatch("[0-9a-fA-F]{16}",p.parent.name) or not _codex_binary(p,desktop=True):
                continue
            try:
                builds.append((p.stat().st_mtime_ns,str(p)))
            except OSError:
                continue  # The updater can remove a build during discovery.
    except OSError:
        pass
    for _,path in sorted(builds,reverse=True):
        if _codex_binary(path,desktop=True):
            return path
    return (_codex_binary(directory/"codex.exe",desktop=True) or
            _codex_binary(shutil.which("codex.exe")) or _codex_binary(shutil.which("codex")))


def native_turns(session, cursor=None):
    identity(session, "codex")
    cli = codex_exe()
    need(cli, "未找到 Codex CLI")
    child = subprocess.Popen([cli, "app-server", "--stdio"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             encoding="utf-8", errors="replace", **app_args())
    timer = threading.Timer(18, child.kill)
    timer.daemon = True
    timer.start()

    def request(num, method, params):
        req = {"method": method, "params": params}
        if num:
            req["id"] = num
        child.stdin.write(dumps(req) + "\n")
        child.stdin.flush()
        if not num:
            return
        for line in child.stdout:
            data = json.loads(line)
            if data.get("id") != num:
                continue
            if "error" in data:
                raise Problem("App Server 未加载该聊天或接口不可用")
            return data["result"]
        raise Problem("App Server 未返回历史")

    try:
        request(1, "initialize", {"clientInfo": {"name": "codex_dual_agent", "title": "Dual Agent",
                                                "version": __version__}})
        request(None, "initialized", {})
        info=request(2, "thread/read", {"threadId": session, "includeTurns": False})
        need(isinstance(info,dict) and isinstance(info.get("thread"),dict)
             and info["thread"].get("id")==session,"宿主返回的聊天身份无法确认")
        seen = set()
        while True:
            page = request(3 + len(seen), "thread/turns/list",
                           {"threadId": session, "sortDirection": "asc", "itemsView": "full",
                            "cursor": cursor, "limit": 25})
            yield page
            cursor = page.get("nextCursor")
            if not cursor:
                break
            need(cursor not in seen, "历史游标重复")
            seen.add(cursor)
    finally:
        timer.cancel()
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=4)
        child.stdin.close()
        child.stdout.close()


def history_paths(side, session):
    session = identity(session, side)
    if side == "agy":
        root = agy_home() / "brain" / session / ".system_generated" / "logs"
        candidates = [root / "transcript_full.jsonl", root / "transcript.jsonl"]
    else:
        root = codex_home() / "sessions"
        candidates = sorted(root.rglob("*" + session + "*.jsonl*")) if root.is_dir() else []
    return [p for p in candidates if p.is_file() and p.resolve() == p.absolute() and p.stat().st_nlink == 1 and
            (side == "agy" or re.fullmatch(r"(?:rollout-(?:[0-9T:-]+-)?)?" + session +
             r"(?:_[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12})?\.jsonl(?:\.(?:zst|zstd|gz|bz2|xz|lz4|zip|br))?", p.name))]


def model_profile(side, model, effort=None, policy=None, base=None):
    """Use reported capability evidence. Unknown is different from denied."""
    result = dict(base or {})
    if model and model != result.get("model"):
        result = {"model": model, "window": None, "vision": None, "network": None,
                  "write": "unknown", "web": None, "effort": None, "skills": []}
    if effort:
        result["effort"] = str(effort)[:50]
    if isinstance(policy,dict) and policy:
        result.update({"write": policy.get("type", "unknown"), "network": policy.get("network_access"),
                       "roots": [str(p) for p in (policy.get("writable_roots") or [])][:12]})
    if side == "codex" and model:
        for name in ("cc-switch-model-catalog.json", "models_cache.json", "models_cache.codex_work_desktop.json"):
            try:
                catalog = read_json(codex_home() / name, {})
                entry = next((x for x in catalog.get("models", []) if x.get("slug") == model), None)
                if entry:
                    modalities = entry.get("input_modalities")
                    result.update({"window": entry.get("context_window"),
                                   "vision": "image" in modalities if modalities else None})
                    break
            except (OSError, ValueError, AttributeError):
                continue
    dirs = [codex_home() / "skills"] if side == "codex" else [
        agy_home() / "skills", agy_home().parent / "config" / "skills"]
    result["skills"] = sorted({p.parent.name for folder in dirs for p in folder.glob("*/SKILL.md")
                               if not p.parent.name.startswith(".")})[:150]
    return result


def visible_item(item, when, index, turn=None):
    kind = str(item.get("type", "")).lower()
    if kind not in ("usermessage", "agentmessage"):
        return
    role = "user" if kind == "usermessage" else "assistant"
    parts = item.get("content") or []
    text = item.get("text") or "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and
                                        str(p.get("type", "")).lower() in ("text", "input_text", "output_text"))
    if role == "user" and re.match(r"\s*(?:# AGENTS.md instructions|<environment_context>|"
                                   r"<INSTRUCTIONS>|<permissions instructions>|<user_instructions>|"
                                   r"<subagent_notification>|<turn_aborted>|<collaboration_mode>|"
                                   r"<system-reminder>|<developer_instructions>|<external_codex_apps_|<app-context>|<skills_instructions>)", text, re.I):
        return
    if not text and any(isinstance(p, dict) and "image" in p.get("type","").lower() for p in parts):
        text = "〔图片附件，原件保留在客户端〕"
    item_id = str(item.get("id") or index).removeprefix("msg_")
    if role == "user" and turn:
        # App Server, response_item and item_completed can use three different IDs.
        item_id = str(turn) + "/" + fingerprint(text.strip())[:24]
    return role, text, "item/" + item_id, timestamp(when)


def codex_record(row, line):
    p = row.get("payload")
    if not isinstance(p, dict):
        return
    if row.get("type") == "event_msg" and p.get("type") == "item_completed":
        return visible_item(p.get("item", {}), row.get("timestamp"), line, p.get("turn_id"))
    if row.get("type") == "response_item" and p.get("type") == "message" and p.get("role") in ("user","assistant"):
        return visible_item({**p, "type": "userMessage" if p["role"] == "user" else "agentMessage"},
                            row.get("timestamp"), line,
                            (p.get("internal_chat_message_metadata_passthrough") or {}).get("turn_id"))


def agy_record(row, line):
    kind, source = row.get("type"), row.get("source")
    text = row.get("content") or ""
    if not isinstance(text, str):
        return
    if kind == "USER_INPUT" and source in ("USER_EXPLICIT", "USER"):
        request = re.search(r"<USER_REQUEST>(.*?)(?:</USER_REQUEST>|\Z)", text, re.S)
        text = request[1] if request else text
        if not text.strip() and row.get("media"):
            text = "〔图片附件，原件保留在客户端〕"
        role = "user"
    elif kind == "PLANNER_RESPONSE" and source == "MODEL":
        role = "assistant"
    else:
        return
    return role, text, "step/" + str(row.get("step_index", line)), timestamp(row.get("created_at"))


def agentapi():
    # Only the host's own Sidecar is allowed to invoke this adapter.
    exe = os.environ.get("ANTIGRAVITY_AGENTAPI_EXE")
    if exe and Path(exe).is_file():
        return exe
    return shutil.which("agentapi.exe") or shutil.which("agentapi") or shutil.which("agentapi.bat")


def send_native(target, session, notice, *, sidecar=False, execute=subprocess.run, project=""):
    session = identity(session, target)
    # Never pass arbitrary project/user content through the host command line.
    need(re.fullmatch(r"[A-Za-z0-9 _:.,\[\]/-]{1,520}", notice) or
         re.fullmatch(r"\[CDA4:[a-f0-9]{24}\] 共享会话有新待办",notice), "通知格式无效")
    binary = codex_exe() if target == "codex" else (agentapi() if sidecar else None)
    if not binary:
        return "waiting", "客户端适配器尚未就绪"
    cmd = ([binary, "queue", "--thread", session, "--resume", "--message", notice]
           if target == "codex" else [binary, "send-message", session, notice])
    if target == "agy" and binary == os.environ.get("ANTIGRAVITY_AGENTAPI_EXE"):
        cmd.insert(1,"agentapi")
    from .relay import env_for,host_error,DIAG
    options={"env":env_for(project)} if target=="agy" else {}
    try:
        completed = execute(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                            timeout=18, encoding="utf-8", errors="replace", **options, **app_args())
    except FileNotFoundError:
        return "waiting", "未安装客户端命令"
    except subprocess.TimeoutExpired:
        return "uncertain", "宿主响应超时，结果不明，请核对原聊天。未自动重发。"
    except OSError:
        return "uncertain", "启动宿主命令时出错，结果待核实。未自动重发。"
    output = (completed.stderr or "") + (completed.stdout or "")
    if "was queued" in output.lower() or "could not resume" in output.lower():
        return "queued", "已排队，宿主未确认唤醒"
    error=host_error(completed)
    if error:
        prefix=f"宿主返回 {completed.returncode}" if completed.returncode else "宿主报告错误"
        return "uncertain", prefix+" · "+DIAG[error]+" 请核对原聊天，未自动重发。"
    return "queued", "已提交，等待目标客户端回执"

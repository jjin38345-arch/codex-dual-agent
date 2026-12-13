"""Minimal official clients for panel-initiated creation. No writes to host metadata."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import shutil
import time
from urllib.parse import unquote, urlsplit

from . import __version__
from .adapters import codex_exe
from .base import (Problem, agy_home, app_args, codex_home, dumps, identity, need,
                   read_json, scrub, token)

# Neither a project title nor a user's first task becomes an initialization prompt.
STANDBY = ("Dual Agent pairing setup. Reply only READY. No tools, no file access, "
           "no delegation. Wait for a separate user task.")
MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_./:+-]{0,119}")


def local_path(uri):
    parts=urlsplit(uri)
    drive=unquote(parts.netloc)
    if (parts.scheme!="file" or (drive and not re.fullmatch(r"[A-Za-z]:",drive))
            or parts.query or parts.fragment or parts.path.startswith("//")):
        return None
    local=drive+unquote(parts.path)
    return Path(local[1:] if re.match(r"^/[a-zA-Z]:/",local) else local)


def project_dirs():
    """Only explicit folder resources. Never infer project identity from names."""
    directory = agy_home().parent / "config" / "projects"
    result = []
    for f in sorted(directory.glob("*.json")):
        try:
            if f.resolve() != f or f.stat().st_size > 2_000_000:
                continue
            info = read_json(f)
            project_id = identity(info["id"], "agy")
            folders = []
            for item in info["projectResources"]["resources"]:
                uri = item.get("folderUri") or (item.get("gitFolder") or {}).get("folderUri")
                if not uri:
                    continue
                # The CLI writes file://D:/... and Desktop writes file:///d%3A/...
                path=local_path(uri)
                if (path and path.is_absolute() and path != Path(path.anchor) and path.is_dir()
                        and path.resolve() == path and path not in folders):
                    folders.append(path)
            for path in folders:
                result.append({"id":project_id, "name":scrub(info.get("name") or path.name)[:100],
                               "path":str(path), "folders":len(folders)})
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            continue
    return result


def project_at(root, selected=""):
    matches = [x for x in project_dirs() if Path(x["path"]) == Path(root)
               and (not selected or x["id"] == selected)]
    need(len(matches) <= 1, "有多个项目包含此目录，请在项目列表中指定一个项目。")
    if matches:
        need(matches[0]["folders"] == 1, "该项目有多个工作目录，无法确定对话目录。请选择单目录项目或使用已有聊天。")
        return matches[0]["id"]
    return ""


def model_choices():
    found = {"codex":[], "agy":["flash_lite","flash","pro"]}
    for name in ("cc-switch-model-catalog.json","models_cache.json","models_cache.codex_work_desktop.json"):
        try:
            for entry in read_json(codex_home()/name,{}).get("models",[]):
                model = entry.get("slug")
                if model and MODEL.fullmatch(model) and model not in found["codex"]:
                    found["codex"].append(model)
        except (OSError,ValueError,TypeError,AttributeError):
            pass
    return found


class Rpc:
    def __init__(self, child):
        self.child, self.num, self.events = child, 0, []

    def read(self):
        line = self.child.stdout.readline()
        need(line, "Codex App Server 未返回结果，请检查客户端连接。")
        answer = json.loads(line)
        if "method" in answer:
            if "id" in answer:
                # Never approve requests for access on behalf of the user.
                self.write({"id":answer["id"],"error":{"code":-32601,"message":"Interactive request unsupported"}})
            elif answer["method"] == "turn/completed":
                self.events.append(answer["params"])
        return answer

    def write(self, value):
        self.child.stdin.write(dumps(value)+"\n")
        self.child.stdin.flush()

    def call(self, method, **args):
        timer=threading.Timer(45,self.child.kill)
        timer.daemon=True
        timer.start()
        try:
            return self._call(method,**args)
        finally:
            timer.cancel()

    def _call(self, method, **args):
        self.num += 1
        self.write({"method":method,"id":self.num,"params":args})
        while True:
            value = self.read()
            if "method" in value or value.get("id") != self.num:
                continue
            need("result" in value, "Codex 未确认 "+method+"，请检查项目、模型和客户端版本。")
            return value["result"]

    def wait_turn(self, session, turn):
        while True:
            for event in self.events:
                if event.get("threadId") == session and event["turn"]["id"] == turn:
                    need(event["turn"]["status"] == "completed", "Codex 建连未完成，请核对该聊天后继续。")
                    return
            self.read()


@contextmanager
def server(timeout=25, *, projects=False):
    exe = codex_exe()
    need(exe and Path(exe).suffix.lower() not in (".cmd",".bat"),"请安装可用的 Codex CLI。")
    child = subprocess.Popen([exe,"app-server","--stdio"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL,encoding="utf8",errors="replace",**app_args())
    timer = threading.Timer(timeout, child.kill) if timeout else None
    if timer:
        timer.daemon = True
        timer.start()
    try:
        rpc = Rpc(child)
        rpc.call("initialize",clientInfo={"name":"codex_dual_agent","version":__version__},
                 **({"capabilities":{"experimentalApi":True}} if projects else {}))
        rpc.write({"method":"initialized","params":{}})
        yield rpc
    finally:
        if timer:
            timer.cancel()
        try:
            child.stdin.close()
            child.wait(timeout=3)
        except (OSError,subprocess.TimeoutExpired):
            child.kill()
            child.wait(timeout=4)
        finally:
            child.stdout.close()


def same_path(a,b):
    return bool(a and b and Path(a).is_absolute() and Path(a).resolve()==Path(b).resolve())


def create_codex(entry, save):
    with server(125,projects=bool(entry.get("project"))) as rpc:
        args = {"cwd":entry["root"], "ephemeral":False}
        if entry.get("project"):
            args["projectId"]=project_for(rpc,entry["root"],selected=entry["project"])
        if entry.get("model"):
            args["model"] = entry["model"]
        result = rpc.call("thread/start", **args)
        thread = result["thread"]
        uid = identity(thread["id"],"codex")
        save(uid)
        need(thread.get("ephemeral") is False and same_path(thread["cwd"],entry["root"]),
             "Codex 返回的工作目录或持久化标志不符，已停止建连。")
        # Empty local threads may be transient. Materialize exactly one minimal turn.
        turn = rpc.call("turn/start",threadId=uid,input=[{"type":"text","text":STANDBY}])["turn"]
        rpc.wait_turn(uid,turn["id"])
        rpc.call("thread/name/set", threadId=uid, name=entry["title"])
        return {"model":result.get("model",""),"turns":1}


def read_codex(entry):
    uid = identity(entry["id"], "codex")
    with server() as rpc:
        thread = rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
        need(thread["id"] == uid and thread.get("ephemeral") is False,"Codex 未确认该持久化聊天。")
        need(not entry["root"] or same_path(thread["cwd"],entry["root"]), "Codex 聊天项目目录与选择不符。")
        need(not entry.get("project") or thread.get("projectId")==entry["project"],"Codex 项目归属尚未确认。")
        need(not entry["new"] or thread.get("name") == entry["title"],"Codex 标题尚未匹配，请核对原聊天。")
        listed = None
        try:
            listing = rpc.call("thread/list",includedThreadIds=[uid],limit=1)
            listed = any(t["id"] == uid for t in listing["data"])
        except Problem:
            pass
        return {"title":scrub(thread.get("name") or "")[:120], "path":thread["cwd"],
                "project":thread.get("projectId") or "", "listed":listed, "persistent":True, "titleVerified":bool(thread.get("name"))}


def agy_api(project, *args):
    exe = os.getenv("ANTIGRAVITY_AGENTAPI_EXE")
    need(exe and os.getenv("ANTIGRAVITY_LS_ADDRESS") and Path(exe).is_file()
         and Path(exe).suffix.lower() not in (".cmd",".bat"), "等待 Antigravity 加载原生 Sidecar。")
    env = dict(os.environ)
    if project:
        env["ANTIGRAVITY_PROJECT_ID"] = identity(project,"agy")
    out = subprocess.run([exe,"agentapi",*args],capture_output=True,stdin=subprocess.DEVNULL,
                         timeout=65,env=env,encoding="utf8",errors="replace",**app_args())
    need(out.returncode == 0, "Antigravity 未确认操作，请检查项目、模型及原生通知。")
    try:
        return json.loads(out.stdout)
    except ValueError:
        if args[0]=="new-conversation":
            try:
                return {"conversationId":identity(out.stdout.strip(),"agy")}
            except Problem:
                return {}
        raise Problem("Antigravity 元数据格式无法识别。") from None


def metadata(raw):
    if isinstance(raw,str):
        return {"conversationId":raw}
    need(isinstance(raw,dict),"无效的 Antigravity 返回。")
    result = dict(raw)
    wrappers=("result","data","payload","response","newConversation","newConversationResult",
              "getConversationMetadata","conversation","metadata","conversationMetadata",
              "getConversationMetadataResult","conversationInfo","conversationSummary")
    for _ in range(4):
        changed=False
        for key in wrappers:
            if isinstance(result.get(key),dict):
                result.update(result.pop(key))
                changed=True
        if not changed:
            break
    return result


def creation_event(prompt, start, *, finish=None):
    # Only the invoking plugin's own Sidecar event journal, matched by one-time prompt.
    folder=agy_home()/"sidecar_data/codex-dual-agent/room/events"
    if folder.resolve()!=folder or not folder.is_dir():
        return ""
    finish=finish or time.time()+1
    candidates=set()
    for path in folder.glob("*.json"):
        try:
            if not (start-.5<=path.stat().st_mtime<=finish) or path.resolve()!=path or path.stat().st_size>32000:
                continue
            event=read_json(path)
            req=event.get("payload",{}).get("newConversation",{})
            if (not event.get("error") and req.get("prompt")==prompt and
                start-.5<=int(event["timestampMs"])/1000<=finish):
                candidates.add(identity(req.get("conversationId"),"agy"))
        except (OSError,TypeError,KeyError,ValueError,AttributeError):
            continue
    return candidates.pop() if len(candidates)==1 else ""


def create_agy(entry, save):
    project = project_at(entry["root"],entry["project"])
    need(project,"Antigravity 项目发生变化，请重新选择。")
    args = ["new-conversation","--title="+entry["title"]]
    if entry.get("model"):
        args.append("--model="+entry["model"])
    start=time.time()
    prompt="Pairing "+token(8)+". "+STANDBY
    response=agy_api(project,*args,prompt)
    event=metadata(response) if isinstance(response,(dict,str)) else {}
    session=event.get("conversationId") or event.get("conversation_id")
    for _ in range(12):
        if session:
            break
        session=creation_event(prompt,start)
        if not session:
            time.sleep(.18)
    session=session or event.get("id")
    need(session,"宿主已接收创建请求，未返回聊天编号。请在原生应用核对后改用已有聊天。")
    save(identity(session,"agy"))
    return {"turns":1}


def read_agy(entry):
    uid, project = identity(entry["id"],"agy"), entry.get("project","")
    info = metadata(agy_api(project,"get-conversation-metadata",uid))
    entry["metadataKeys"]=[k for k in info if re.fullmatch("[A-Za-z_]{1,50}",k)][:36]
    actual = (info.get("conversationId") or info.get("conversation_id") or info.get("rootConversationId")
              or info.get("root_conversation_id") or info.get("id"))
    need(not actual or identity(actual,"agy")==uid, "Antigravity 返回的聊天编号不符。")
    name = info.get("title") or info.get("name") or info.get("summary")
    project_value=info.get("project")
    pid = (info.get("projectId") or info.get("project_id") or
           (project_value.get("id") if isinstance(project_value,dict) else project_value))
    need(name or pid or actual, "Antigravity 暂未返回可验证的聊天信息。")
    if entry["new"]:
        need(not name or name==entry["title"],"Antigravity 标题与指定名称不符，请核对原聊天。")
        need(name or (actual and pid and info.get("createdAt") and info.get("workspaceUris")),
             "未收到足够的 Antigravity 身份与目录证据，请继续核对。")
    uris=info.get("workspaceUris") or info.get("workspace_uris") or []
    listed=not (info.get("sourceMetadata") or {}).get("hideFromConversationList",False)
    if entry["root"]:
        need(pid and pid == project_at(entry["root"],project),"未核实 Antigravity 聊天项目归属，请核对对应项目。")
        need(not uris or any(same_path(local_path(uri),entry["root"]) for uri in uris),
             "Antigravity 实际工作目录不匹配。")
    return {"title":scrub(name or "")[:120],"project":pid or "","path":entry["root"],
            "titleVerified":bool(name),"persistent":True,"listed":listed if "sourceMetadata" in info else None}


def register_agy(root, *, timeout=12, environment=None):
    """Register via the public CLI with a closed, empty input stream. Never send a prompt."""
    prior=project_at(root)
    if prior:
        return prior
    exe=shutil.which("agy.exe") or shutil.which("agy")
    if not exe or Path(exe).suffix.lower() in (".cmd",".bat"):
        return ""
    p=subprocess.Popen([exe,"--new-project","--input-format=stream-json","--output-format=stream-json"],
                       cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       env=environment,**app_args())
    try:
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            found=project_at(root)
            if found:
                return found
            if p.poll() is not None:
                break
            time.sleep(.18)
        return project_at(root)
    finally:
        if p.poll() is None:
            try:
                p.wait(timeout=1)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait(timeout=4)


def open_codex_workspace(root):
    """Ask the installed Desktop app to open a directory. Does not assert sidebar membership."""
    cli=codex_exe()
    need(cli and Path(root).is_dir() and Path(root).resolve()==Path(root),"请核对客户端和 Codex 工作目录。")
    if os.name=="nt":
        # codex app may otherwise offer a download. Only invoke against a registered app.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,"codex") as uri:
                winreg.QueryValueEx(uri,"URL Protocol")
        except OSError:
            powershell=Path(os.environ.get("SystemRoot",""))/"System32/WindowsPowerShell/v1.0/powershell.exe"
            if not powershell.is_file():
                return False
            try:
                result=subprocess.run([str(powershell),"-NoProfile","-NonInteractive","-Command",
                        "if (Get-AppxPackage -Name OpenAI.Codex) {exit 0} else {exit 1}"],
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                        timeout=12,**app_args())
                if result.returncode:
                    return False
            except (OSError,subprocess.TimeoutExpired):
                return False
    else:
        return False
    try:
        r=subprocess.run([cli,"app",root],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,timeout=16,**app_args())
        return r.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


def codex_projects(rpc):
    """Use the host's project registry. An unsupported list is not an empty list."""
    cursor=None
    seen=set()
    items=[]
    while True:
        page=rpc.call("project/list",limit=80,**({"cursor":cursor} if cursor else {}))
        for p in page["data"]:
            roots=p.get("roots") or []
            for entry in roots:
                if isinstance(entry,dict) and entry.get("path") and Path(entry["path"]).is_absolute():
                    items.append({"id":p["id"],"name":scrub(p["name"])[:100],
                                  "path":entry["path"],"folders":len(roots),"hasChats":p.get("recencyAt") is not None})
        cursor=page.get("nextCursor")
        if not cursor:
            return items
        need(cursor not in seen and len(seen)<100,"Codex 项目清单读取不完整。")
        seen.add(cursor)


def project_catalog():
    if os.getenv("CDA_OFFLINE")=="1":
        return {"available":False,"projects":[]}
    try:
        with server(projects=True) as rpc:
            return {"available":True,"projects":codex_projects(rpc)}
    except (Problem,KeyError,TypeError,OSError,subprocess.SubprocessError):
        return {"available":False,"projects":[]}


def project_for(rpc, root, *, selected="", register=False, request_id=""):
    import uuid
    path=Path(root)
    need(path.is_absolute() and path.is_dir() and path.resolve()==path,"请确认 Codex 项目工作目录。")
    items=codex_projects(rpc)
    matching=[i for i in items if Path(i["path"])==path and (not selected or selected==i["id"])]
    need(len(matching)<=1,"存在多个同目录的 Codex 项目，请选择其中一个。")
    if selected:
        need(matching,"所选 Codex 项目与工作目录不符，请重新选择。")
    if matching:
        pid=matching[0]["id"]
    else:
        if not register:
            return ""
        need(request_id and not selected,"请指定创建请求。")
        key=str(uuid.uuid5(uuid.NAMESPACE_URL,"dual-agent/"+request_id+"/"+os.path.normcase(str(path))))
        pid=rpc.call("project/create",name=path.name,roots=[{"path":str(path)}],idempotencyKey=key)["project"]["id"]
    item=rpc.call("project/read",projectId=pid)["project"]
    need(item["id"]==pid and any(Path(r["path"])==path for r in item["roots"]),
         "Codex 项目登记与目标目录不一致。")
    return pid


def register_codex(root, selected, request_id, *, register=True):
    with server(projects=True) as rpc:
        return project_for(rpc,root,selected=selected,register=register,request_id=request_id)


def assign_created_thread(entry,request_id):
    """Only for a new, verified plugin thread. Never move a pre-existing or assigned chat."""
    uid=identity(entry.get("id"),"codex")
    need(entry.get("new") is True and entry.get("title") and entry.get("root"),"只能修复本插件新建的聊天。")
    root=entry["root"]
    with server(projects=True) as rpc:
        t=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
        need(t["id"]==uid and t.get("name")==entry["title"] and same_path(t["cwd"],root)
             and t.get("ephemeral") is False,"聊天或工作目录已变化，请先核对。")
        current=t.get("projectId")
        if current:
            return project_for(rpc,root,selected=current)
        pid=project_for(rpc,root,selected=entry.get("project",""),register=True,request_id=request_id)
        rpc.call("thread/metadata/update",threadId=uid,projectId=pid)
    with server(projects=True) as rpc:
        t=rpc.call("thread/read",threadId=uid,includeTurns=False)["thread"]
        need(t["id"]==uid and t["projectId"]==pid and same_path(t["cwd"],root) and
             t.get("name")==entry["title"],"未能核实 Codex 项目分组，请在桌面端核对。")
    return pid

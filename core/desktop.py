"""Panel-only reconciliation of a plugin-created thread with its existing project.

Codex App Server IDs and desktop sidebar IDs are distinct. Never put one into the
other registry or mark the desktop verified from an App Server response.
"""
from pathlib import Path
from . import native
from .base import get, identity, need, one, put, scalar
from .store import emit


def binding(db,args):
    room=get(db,"room")
    need(room["state"]=="active" and args.get("epoch")==room["epoch"],"配对已变化，请刷新。")
    created=room.get("native",{}).get("codex",{})
    peer=one(db,"SELECT root,session FROM peers WHERE side='codex'")
    need(room.get("creation") and created.get("new") is True and created.get("requestedTitle"),
         "此聊天不是插件新建的，请在 Codex 桌面端核对项目。")
    need(peer["root"] and peer["root"]==created.get("path"),"工作目录已更改，请在桌面端核对。")
    return {"id":identity(peer["session"],"codex"),"new":True,"title":created["requestedTitle"],
            "root":peer["root"],"confirmed":bool(created.get("desktopConfirmed"))}


def inspect(entry):
    with native.server(projects=True) as rpc:
        t=rpc.call("thread/read",threadId=entry["id"],includeTurns=False)["thread"]
        need(t["id"]==entry["id"] and not t.get("ephemeral") and t.get("name")==entry["title"]
             and native.same_path(t.get("cwd"),entry["root"]),
             "原生名称或工作目录已变化。请在 Codex 中核对，插件不会移动该聊天。")
        projects=[p for p in native.codex_projects(rpc) if Path(p["path"])==Path(entry["root"])]
    current=t.get("projectId") or ""
    if current:
        state="linked" if any(p["id"]==current for p in projects) else "other"
    elif not projects:
        state="missing"
    elif len(projects)>1:
        state="ambiguous"
    else:
        state="available"
    return {"state":state,"current":current,"matches":projects,**entry}


def reconcile(lib,args,*,apply=False):
    from .creation import directory
    rid=args.get("room")
    with lib.connect(rid,False) as db:
        entry=binding(db,args)
    directory(lib,entry["root"])
    status=inspect(entry)
    if not apply:
        return status
    need(args.get("confirm") is True and args.get("session")==entry["id"] and args.get("root")==entry["root"],
         "请先核对当前聊天与项目目录。")
    pid=args.get("project")
    need(status["state"] in ("available","linked") and len(status["matches"])==1
         and status["matches"][0]["id"]==pid,"项目已变化或有多条匹配，已保留原分组。")
    with lib.connect(rid) as db:
        need(binding(db,args)==entry,"绑定已更新。")
        need(not scalar(db,"SELECT 1 FROM tasks WHERE stage='running' LIMIT 1"),"请等执行中的任务结束后再关联。")
        if status["state"]=="available":
            actual=native.assign_created_thread({**entry,"project":pid},get(db,"room")["creation"])
            need(actual==pid,"Codex 已有不同的项目归属，未重新分组。")
        meta=get(db,"room")
        c=meta["native"]["codex"]
        if c.get("project")!=pid or not c.get("desktopRequested"):
            c.update(project=pid,desktopRequested=True)
            put(db,"room",meta)
            put(db,"desktopHint",False)
            emit(db,"panel","control","已核实已有 Codex 项目和原聊天，待核对桌面分组。")
    return {**status,"state":"linked","current":pid}

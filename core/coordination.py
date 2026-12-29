"""Common routing for tool results, the workbench and durable handoffs."""
from __future__ import annotations

import json
import re

from .base import PANEL, SIDES, Problem, get, now, opposite, rows, scalar

DECISIONS = {"approval", "decision"}
FINISHED = {"accepted", "cancelled"}


def direction(task, opinions=(), *, parent=None, pending=False, paused=False):
    """Compute the next actor from the live step, never from a preferred model."""
    stage, owner, lead = task["stage"], task["owner"], task["lead"]
    s = json.loads(task["spec"])
    auto = s.get("auto")
    child = bool(task["parent"])
    frozen = bool(parent and parent not in (("running",) if auto else ("assigned","running","review")))
    next_actor = []
    action = ""
    if paused or frozen or stage in FINISHED:
        pass
    elif stage in DECISIONS:
        next_actor, action = [PANEL], "approve" if stage == "approval" else "resolve"
    elif stage == "manual":
        next_actor, action = [PANEL], "return"
    elif pending and stage not in ("running", "review", "compare"):
        pass
    elif stage in ("review", "compare"):
        next_actor = [opposite(owner)]
        action = "assess" if auto and stage == "review" else "accept/rework"
    elif stage in ("assigned", "checking"):
        next_actor, action = [owner], "profile" if stage == "checking" else "start"
    elif stage == "running" and (not auto or child or s.get("integrating")):
        next_actor, action = [owner], "submit"
    elif stage == "compose":
        next_actor, action = [lead], "propose"
    elif stage == "consult":
        next_actor, action = [s for s in SIDES if s not in opinions], "opinion"
    return {"actors":next_actor, "action":action, "reviewer":opposite(owner),
            "root":task["parent"] or task["id"], "fixed":s.get("fixed",""),
            "dependencies":s.get("dependencies",[])}


def routes(db, tasks):
    parents = {t["id"]:t["stage"] for t in tasks if not t["parent"]}
    votes = {}
    if any(t["stage"]=="consult" for t in tasks):
        for tid,side in db.execute("SELECT task,side FROM opinions"):
            votes.setdefault(tid, set()).add(side)
    pending = bool(get(db,"pendingEdit"))
    meta=get(db,"room")
    paused=meta["state"]!="active"
    result = {}
    for t in tasks:
        if t["parent"] and t["parent"] not in parents:
            parents[t["parent"]] = scalar(db,"SELECT stage FROM tasks WHERE id=?",t["parent"]) or "gone"
        result[t["id"]] = direction(t, votes.get(t["id"],()), parent=parents.get(t["parent"]),
                                      pending=pending, paused=paused or
                                      (t["parent"] or t["id"]) in meta.get("pausedTasks",[]))
    return result


def available(db, task, actor):
    """Explain legal moves. The transactional handlers still enforce every check."""
    route = routes(db,[task])[task["id"]]
    stage = task["stage"]
    s = json.loads(task["spec"])
    actions = route["action"].split("/") if actor in route["actors"] else []
    if (get(db,"room")["state"]!="active" or stage in FINISHED or
            (task["parent"] or task["id"]) in get(db,"room").get("pausedTasks",[])):
        return []
    if task["parent"] and scalar(db,"SELECT stage FROM tasks WHERE id=?",task["parent"])!="running":
        return actions
    if (s.get("auto") and actor in SIDES and stage in ("assigned","running","checking","blocked")
            and not get(db,f"help:{task['id']}:{task['rev']}:{actor}")):
        actions.append("support")
    if actor in (task["lead"],PANEL):
        if not task["parent"]:
            if stage in ("running","assigned","blocked") and not s.get("integrating"):
                actions.append("transfer")
            if (s.get("auto") and not s.get("refined") and not s.get("integrating")
                    and (stage=="compose" or (stage=="running" and not task["consult"]))
                    and (actor==PANEL or not scalar(db,"SELECT 1 FROM tasks WHERE parent=? AND "
                       "stage!='cancelled' AND json_extract(spec,'$.fixed') IS NOT NULL",task["id"]))
                    and not scalar(db,"SELECT 1 FROM tasks WHERE parent=? AND stage NOT IN "
                                   "('waiting','checking','assigned','cancelled')",task["id"])
                    and not scalar(db,"SELECT 1 FROM files f JOIN tasks t ON t.id=f.task WHERE t.parent=?",task["id"])):
                actions.append("decompose")
        if ((task["parent"] or not s.get("auto")) and stage in ("waiting","running","assigned","checking","blocked")
                and not s.get("handoffHold") and (actor==PANEL or not s.get("fixed"))):
            actions.append("assign")
        if not task["parent"]:
            actions.append("replan")
    return actions


def file_problem(db, task, target):
    """Do not transfer an uncommitted edit, even after its lease expires."""
    from .files import lease_paths, verify_lease
    from .access import access
    leases = rows(db,"SELECT * FROM files WHERE task=? AND state='claimed'",task["id"])
    for entry in leases:
        path = entry["path"]
        if (entry["owner"] != task["owner"] or entry["revision"] != task["rev"] or
                entry["epoch"] != get(db,"room")["epoch"] or entry["expires"] <= now() or
                access(db,entry["owner"])!="edit" or access(db,target)!="edit"):
            return path+" 的版本或授权需要核对"
        try:
            source,mirror = lease_paths(db, entry["owner"], path)
            verify_lease(entry,source,mirror)
            if entry["base"] != entry["hash"]:
                return path+" 仍有改动需要提交"
        except (OSError, Problem):
            return path+" 发生变化，请由原执行方核对并交接"
    return ""


def risk(db, task, reason):
    """No duplicate processes. External work requires affirmative evidence it stopped."""
    if get(db,"pendingEdit"):
        return "等待配置生效"
    text = task["text"]+" "+reason
    if re.search(r"排队|等回复|响应慢|回复慢|等待消息|耗时|运行中|仍在运行|还在运行|未退出|"
                 r"未停止|可能在跑|状态不明|queued|slow reply|still running|timeout|超时",reason,re.I):
        return "请先确认原步骤是否仍在执行"
    s = json.loads(task["spec"])
    if (task["stage"]=="running" and ("environment" in s.get("requires",[]) or
            re.search(r"实验|进程|训练|计算任务|后台运行|外部命令|运行脚本|subprocess|training|job\b",text,re.I))):
        if not re.search(r"进程已退出|进程已停止|未启动进程|未启动实验|process (?:exited|stopped)|never started",reason,re.I):
            return "尚未核实外部进程已停止"
    return file_problem(db,task,opposite(task["owner"]))

"""Task, consultation and handover transitions inside a single room transaction."""
from __future__ import annotations

import json
import re

from .base import (SIDES, MODES, PANEL, TASK_ID, body, dumps, get, need, now, one, opposite,
                   put, rows, scalar, token)
from .delivery import enqueue, invalidate
from .store import emit

DONE = ("accepted", "cancelled")
COMPLEX = re.compile(r"大修|重构|新建系统|从零|新开发|开发.*(?:插件|工具|系统)|设计.*方案|"
                     r"研究设计|实验设计|变更.*(?:协议|预算|权限|范围)|重大|高成本|付费|部署到生产|"
                     r"redesign|refactor|new (?:app|plugin|system)|methodology|budget|costly", re.I)


def detail(db, tid):
    task = one(db, "SELECT * FROM tasks WHERE id=?", tid)
    need(task, "未找到任务")
    return task


def require_rev(task, args):
    need(type(args.get("rev")) is int, "缺少有效 rev。请先用 room_task status 获取当前步骤版本。")
    need(args["rev"] == task["rev"], "任务版本已变化，请核对 room_task status 中的负责人、阶段和版本，勿重放旧操作。")


def update(db, tid, **fields):
    fields["updated"] = now()
    db.execute("UPDATE tasks SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
               (*fields.values(), tid))
    return detail(db, tid)


def notify(db, t, actor, targets, kind, text, *, wake=True):
    from .recovery import intent
    recipients=(set(targets) & set(SIDES)) - {actor} if wake else set()
    seq = emit(db, actor, kind, text, task=t["id"], detail={"rev": t["rev"], "stage": t["stage"],
               **intent(db,kind,recipients)})
    for side in recipients:
        enqueue(db, side, seq, kind, task=t["id"], rev=t["rev"])
    return t


def decide(db, actor, tid, text):
    did = db.execute("INSERT INTO decisions(task,text,author,at) VALUES(?,?,?,?)",
                     (tid, text, actor, now())).lastrowid
    emit(db, actor, "decision", text, task=tid, detail={"id": did})
    return did


def create(db, actor, a):
    meta = get(db, "room")
    tid = a.get("task") or "T-" + token(5)
    need(isinstance(tid, str) and TASK_ID.fullmatch(tid), "任务编号格式无效")
    title = body(a.get("text"))
    lead = a.get("lead") or meta["lead"] if actor == PANEL else actor
    owner = a.get("owner") or opposite(lead)
    need(lead in SIDES and owner in SIDES, "请选择牵头方与执行方")
    old = one(db, "SELECT * FROM tasks WHERE id=?", tid)
    if old:
        need(old["text"] == title and old["lead"] == lead and old["owner"] == owner, "任务编号已被其他内容使用")
        return old
    parent = a.get("parent") or ""
    complex_job = bool(a.get("complex") or COMPLEX.search(title) or a.get("scopeChange"))
    if parent:
        original = detail(db, parent)
        need(original["stage"] in ("assigned", "running", "review"), "上级任务尚未获准执行")
        need(actor in (PANEL, original["lead"], original["owner"]), "不属于该任务")
        need(not original["parent"], "请在同一主任务下拆分工作，避免递归派单")
    consult = (meta["mode"] == "always" and not parent) or (
        meta["mode"] == "auto" and (complex_job or (not parent and len(title) > 1800)))
    consult = bool(consult or a.get("scopeChange") or (parent and complex_job and meta["mode"] != "off"))
    stage = "consult" if consult else "assigned"
    spec = {k: body(a[k], 4000) for k in ("goal","constraints","verification","cost") if a.get(k)}
    db.execute("INSERT INTO tasks(id,text,lead,owner,stage,parent,consult,created,updated,spec) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (tid, title, lead, owner, stage, parent, int(consult), now(), now(), dumps(spec)))
    meta["lead"] = lead
    put(db, "room", meta)
    return notify(db, detail(db, tid), actor, SIDES if consult else [owner],
                  "consult" if consult else "assignment", title)


def task_action(db, actor, a):
    from . import agenda
    action = a.get("action","create")
    if action=="collaborate":
        return agenda.begin(db,actor,a)
    if action=="recover":
        return agenda.resume(db,actor,a) or {"state":"select"}
    if action=="create":
        if a.get("parent"):
            need(not agenda.auto(detail(db,a["parent"])),"请在主任务中细化步骤。")
        return create(db,actor,a)
    t=detail(db,a.get("task"))
    if action=="status":
        return agenda.redacted(t,actor)
    if agenda.auto(t):
        return agenda.act(db,t,actor,a)
    return manual(db,actor,a)


def manual(db, actor, a):
    action = a.get("action", "create")
    if action == "create":
        return create(db, actor, a)
    t = detail(db, a.get("task"))
    if action == "status":
        return t
    require_rev(t, a)
    tid, lead, owner, stage = (t[k] for k in ("id","lead","owner","stage"))
    need(stage not in DONE, "任务已结束")
    is_lead = actor in (PANEL, lead)
    reviewer = lead if lead != owner else opposite(owner)
    rev = t["rev"] + 1
    if t["parent"]:
        need(detail(db, t["parent"])["stage"] in ("assigned","running","review"), "上级任务已暂停或结束")
    if action == "opinion":
        need(stage == "consult" and actor in SIDES, "当前不接收独立方案")
        text = body(a.get("text"))
        existing = one(db, "SELECT text FROM opinions WHERE task=? AND side=?", tid, actor)
        need(not existing or existing["text"] == text, "已提交独立意见")
        db.execute("INSERT OR IGNORE INTO opinions VALUES(?,?,?)", (tid, actor, text))
        emit(db, actor, "opinion", "已提交独立可行性意见", task=tid, origin="opinion/" + tid + "/" + str(t["rev"]))
        if scalar(db, "SELECT count(*) FROM opinions WHERE task=?", tid) == 2:
            invalidate(db, tid)
            t = update(db, tid, stage="compose", rev=rev)
            for side, text in db.execute("SELECT side,text FROM opinions WHERE task=?", (tid,)):
                emit(db, side, "analysis_summary", text, task=tid)
            return notify(db, t, actor, [lead], "compose", "两份意见已齐，请牵头方综合并列明分歧、成本、风险和验收标准。")
        return t
    if action == "propose":
        need(actor == lead and stage == "compose", "须由牵头方汇总双方意见")
        parts = [("方案","text"),("分歧","differences"),("成本","cost"),("风险","risks"),("验收","verification")]
        proposal = "\n".join(label + "　" + body(a.get(k), 8000) for label, k in parts)
        invalidate(db, tid)
        t = update(db, tid, stage="approval", rev=rev, proposal=proposal)
        return notify(db, t, actor, [], "proposal", proposal)
    if action == "approve":
        need(actor == PANEL and stage == "approval" and t["proposal"], "请由用户在面板核准当前版本")
        invalidate(db, tid)
        decide(db, actor, tid, "用户批准方案第 " + str(t["rev"]) + " 版")
        t = update(db, tid, stage="assigned", rev=rev)
        return notify(db, t, actor, [owner, lead], "approved", "方案已批准，请按本版验收标准执行。")
    if action == "replan":
        need(is_lead or actor == owner, "只有当前任务参与方可报告范围变化")
        reason = body(a.get("text"), 4000)
        invalidate(db, tid)
        db.execute("DELETE FROM opinions WHERE task=?", (tid,))
        db.execute("UPDATE decisions SET valid=0 WHERE task=?", (tid,))
        t = update(db, tid, stage="consult", rev=rev, consult=1, proposal="", result="", round=0,
                   text=t["text"] + "\n范围变更：" + reason)
        freeze_children(db, tid)
        return notify(db, t, actor, SIDES, "consult", "重新协商：" + reason)
    if action in ("transfer","assign","takeover","retry"):
        need(is_lead or (actor == owner and action=="assign"), "当前身份不能重新分工")
        need(stage in ("assigned","running","review","blocked","decision"), "请先完成方案审批")
        need(stage != "decision" or actor == PANEL, "两次返工后仅用户可以决定继续")
        changes = {"rev":rev}
        if action == "transfer":
            need(a.get("lead") in SIDES, "请选择新牵头方")
            changes["lead"] = a["lead"]
        else:
            new_owner = a.get("owner") or owner
            need(new_owner in SIDES, "请选择执行方")
            changes.update(owner=new_owner, stage="assigned", result="")
            if stage == "decision":
                changes["round"] = 0
        invalidate(db, tid)
        t = update(db, tid, **changes)
        return notify(db, t, actor, [t["owner"], t["lead"]], "reassign", "分工变更，原版本已失效。")
    if action == "cancel":
        need(is_lead, "只有牵头方或用户可取消")
        invalidate(db, tid)
        freeze_children(db, tid, cancel=True)
        return notify(db, update(db, tid, stage="cancelled", rev=rev), actor, [], "cancelled", "任务已取消")
    if action == "start":
        need(actor == owner and stage in ("assigned","running"), "尚未获准执行或分工已变化")
        if stage == "running":
            return t
        return notify(db, update(db,tid,stage="running"), actor, [], "running", "开始执行")
    if action == "progress":
        need(actor in (owner,lead) and stage in ("assigned","running","review"), "任务未开始")
        return notify(db,t,actor,[],"progress",body(a.get("text")))
    if action == "block":
        need(actor in (owner,lead) and stage in ("assigned","running","review"), "任务不在执行阶段")
        invalidate(db, tid)
        return notify(db,update(db,tid,stage="blocked",rev=rev),actor,[opposite(actor)],"blocked",body(a.get("text")))
    if action == "submit":
        need(actor == owner and stage in ("assigned","running"), "请由执行方提交当前任务")
        from .batches import clear_before_submit
        clear_before_submit(db,tid)
        need(not scalar(db,"SELECT count(*) FROM tasks WHERE parent=? AND stage NOT IN ('accepted','cancelled')",tid),
             "请先完成子任务验收")
        text = body(a.get("text"))
        invalidate(db, tid)
        return notify(db,update(db,tid,stage="review",result=text,rev=rev),actor,[reviewer],"result",text)
    if action in ("accept","rework"):
        need(stage == "review" and actor in (PANEL,reviewer), "等待独立复核方或用户验收")
        comment = body(a.get("text") or ("验收通过" if action=="accept" else ""))
        invalidate(db,tid)
        if action == "accept":
            t = update(db,tid,stage="accepted",accepted=comment,rev=rev)
            return notify(db,t,actor,[lead],"accepted",comment)
        if t["round"] >= 2:
            return notify(db,update(db,tid,stage="decision",rev=rev),actor,[],"decision_needed",comment)
        t = update(db,tid,stage="assigned",round=t["round"]+1,rev=rev)
        return notify(db,t,actor,[owner],"rework",comment)
    raise ValueError("未知任务操作")


def freeze_children(db, tid, cancel=False):
    for c in rows(db, "SELECT id,stage FROM tasks WHERE parent=? AND stage NOT IN ('accepted','cancelled')", tid):
        invalidate(db, c["id"])
        db.execute("UPDATE tasks SET stage=?, rev=rev+1,updated=? WHERE id=?",
                   ("cancelled" if cancel or c["stage"] in ("consult","compose","approval") else "blocked", now(), c["id"]))


def control(db, actor, a):
    meta = get(db, "room")
    action = a.get("action")
    if action == "decision":
        text = body(a.get("text"), 4000)
        tid = a.get("task","")
        if tid:
            detail(db,tid)
        return {"decision":decide(db,actor,tid,text)}
    if action == "invalidate":
        row = one(db, "SELECT * FROM decisions WHERE id=? AND valid=1", a.get("decision"))
        need(row and actor in (row["author"], PANEL), "仅原记录者或用户可更新决策")
        db.execute("UPDATE decisions SET valid=0 WHERE id=?", (row["id"],))
        emit(db,actor,"withdraw","已撤回决策 " + str(row["id"]),task=row["task"])
        return {"invalidated":row["id"]}
    if action == "pause" and meta["state"] == "paused":
        return meta
    if action == "pause":
        from .background import pause
        pause(db,meta["epoch"])
        meta["state"] = "paused"
        draft=get(db,"pendingEdit",{})
        if draft:
            draft.update(state="failed",detail="配对已暂停。请重新核对草稿或撤回编辑。")
            put(db,"pendingEdit",draft)
    else:
        need(actor == PANEL, "该操作需要用户在本机面板执行")
        if action == "mode":
            need(a.get("mode") in MODES, "协商模式无效")
            meta["mode"] = a["mode"]
        elif action == "resume":
            need(meta["state"] == "paused", "房间未暂停")
            meta["state"] = "active"
        elif action == "unbind":
            meta["state"] = "unbound"
        else:
            raise ValueError("未知房间操作")
    if action in ("pause", "unbind"):
        meta["epoch"] += 1
        invalidate(db)
        db.execute("UPDATE tasks SET rev=rev+1 WHERE stage NOT IN ('accepted','cancelled')")
        db.execute("UPDATE peers SET delivered='',hook_seq=0")
        for s in SIDES:
            db.execute("UPDATE peers SET ref=? WHERE side=?", ("cda4_"+token(18),s))
    put(db,"room",meta)
    if action=="resume":
        # Earlier capabilities were invalidated on pause. Recover on the next real turn.
        for side in SIDES:
            put(db,"recover:"+side,True)
            put(db,"hinted:"+side,0)
        from . import agenda
        for t in rows(db,"SELECT * FROM tasks WHERE parent='' AND stage NOT IN ('cancelled','accepted')"):
            if agenda.auto(t) and t["id"] not in meta.get("pausedTasks",[]):
                agenda.resume(db,actor,{"task":t["id"]})
    emit(db,actor,"control",{"mode":"协商模式已设为 " + meta["mode"],"pause":"已暂停协作并撤销旧通知",
        "resume":"已恢复协作，自主任务按最新版本继续","unbind":"已解除配对，历史保留"}[action])
    return meta

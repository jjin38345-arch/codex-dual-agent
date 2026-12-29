"""Keep explicit roles through planning. Only a panel action can correct a frozen assignment."""
from __future__ import annotations

import json
import re

from .base import PANEL, SIDES, dumps, fingerprint, get, need, one, opposite, put, rows, scalar

ROLE = re.compile(r"(?<![a-z0-9_./\\])(?:owner\s*[=:：]\s*|执行(?:人|方)\s*(?:为|是|[=：:])\s*)"
                  r"(codex|agy|antigravity|反重力)(?![a-z0-9_-])",re.I)
WRITER = re.compile(r"(?<![a-z0-9_./\\])(codex|agy|antigravity|反重力)\s*(?:为|是|作为|担任|负责)?\s*"
                    r"(?:唯一(?:允许的?)?写入|独占写入|独自写入)",re.I)
NON_INSTRUCTION = re.compile(r"示例|例如|假如|如果|假设|曾经|原来|之前|不要|不让|不再|禁止|并非|不是|不得|不能|不可|不允许|不设|"
                             r"不应|不由|并不|未授权|撤回|取消|旧版|引用|[?？]|example|formerly|instead of|\bnot\b",re.I)
NAMES={"codex":"Codex","agy":"Antigravity"}


def intended_owner(text):
    """Only a planning hint. Never grants access, approves, or starts a step."""
    plain=re.sub(r'~~~[\s\S]*?(?:~~~|$)|“[^”]*”|「[^」]*」|“[^”]*$|"[^"]*"', '', text.replace(chr(96)*3,"~~~"))
    hints={}
    for line in re.split(r"[。；;\n]",plain):
        if line.lstrip().startswith(">") or NON_INSTRUCTION.search(line):
            continue
        for pattern in (ROLE,WRITER):
            for match in pattern.finditer(line):
                side="codex" if match[1].lower()=="codex" else "agy"
                start=0 if match.start()<=32 else match.start()
                snippet=line[start:match.end()+65].strip()
                hints[side]=re.sub(r"^\s*[-•]?\s*\d+[)）.、]\s*","",snippet)
    return next(iter(hints.items())) if len(hints)==1 else ("","")


def preserve(plan,previous):
    """Do not copy an approval or a role across unrelated steps with similar titles."""
    before={s.get("key"):s for s in (json.loads(t["spec"]) for t in previous)}
    for node in plan:
        prior=before.get(node["key"],{})
        owner=prior.get("fixed")
        same=(node["text"]==prior.get("text") or
              (len(plan)==len(previous)==1 and node["key"]=="work" and
               node["text"].startswith(prior.get("text","")+"\n变更请求 ")))
        if (same and owner in SIDES and not node.get("fixed") and
            prior.get("fixedBy")=="assignment" and prior.get("after",[])==node["after"]):
            node.update(preferred=owner,fixed=owner,fixedBy="assignment",inherited=True)
    return plan


def proposal_owners(db,root):
    """Refresh suggested owners *before* the proposal is displayed for approval."""
    from .agenda import choose,parts,spec
    from .workflow import update
    children=parts(db,root["id"])
    if spec(root).get("kind")=="review":
        return
    suggested,_=intended_owner(root["proposal"])
    for child in children:
        s=spec(child)
        if child["stage"]!="waiting" or s.get("fixed"):
            continue
        direct=suggested if len(children)==1 else ""
        if direct:
            s["fromProposal"]=direct
        # A load change alone is no reason to undo a negotiated assignment.
        match=choose(db,s,direct or child["owner"])
        if not direct and not match["ready"]:
            match=choose(db,s)
        s["match"]=match
        update(db,child["id"],owner=match["side"],spec=dumps(s),rev=child["rev"]+1)


def approval(db,root):
    """The latest submitted proposal and its still-valid panel decision must agree."""
    if not root or root["parent"] or not root["consult"] or not root["proposal"]:
        return None
    row=one(db,"SELECT seq,text,detail FROM events WHERE current=1 AND task=? AND kind='proposal' "
               "ORDER BY seq DESC LIMIT 1",root["id"])
    if not row or row["text"]!=root["proposal"]:
        return None
    version=json.loads(row["detail"]).get("rev")
    if type(version)!=int or not 0<version<root["rev"]:
        return None
    record=one(db,"SELECT d.id,d.valid FROM events e JOIN decisions d ON d.id=json_extract(e.detail,'$.id') "
                  "AND d.task=e.task AND d.text=e.text AND d.author=e.source "
                  "WHERE e.current=1 AND e.task=? AND e.kind='decision' AND e.source=? AND e.seq>? AND e.text=? "
                  "ORDER BY e.seq LIMIT 1",root["id"],PANEL,row["seq"],f"用户已批准方案第 {version} 版")
    if not record or not record["valid"]:
        return None
    return {"version":version,"decision":record["id"],"proposal":fingerprint(row["text"])}


def capability_wait(t):
    s=json.loads(t["spec"])
    if not s.get("auto") or not t["parent"] or s.get("handoffHold"):
        return False
    if t["stage"]=="checking":
        return True
    # Older clients used only the match and reason. Never infer this from a model's free text.
    return t["stage"]=="blocked" and bool(s.get("capabilityWait") or (
        s.get("reason","").startswith("当前缺少能力 ") and (s.get("match") or {}).get("denied")))


def can_adapt(db,root,child,s):
    """Only an unstarted, unpinned role in the current, explicitly approved automatic plan."""
    from .delivery import OPEN
    from .recovery import scope
    from .agenda import spec
    if (not s.get("adaptive") or s.get("roleLocked") or s.get("transfers") or
        s.get("fixedBy")!="approval" or s.get("handoffHold") or
        spec(root).get("kind")=="review" or get(db,"pendingEdit") or
        any(get(db,"solo:"+x) for x in SIDES) or child["stage"] not in ("checking","blocked","waiting","assigned")):
        return False
    if s["adaptive"]!=scope(db) or not approval(db,root) or previously_started(db,child["id"]):
        return False
    if scalar(db,"SELECT 1 FROM outbox WHERE task=? AND state IN "+OPEN+" AND state!='waiting'",child["id"]):
        return False
    return not any(p.get("epoch")==get(db,"room")["epoch"] and p.get("result")=="mismatch"
                   for p in (get(db,"probeResult:"+side,{}) for side in SIDES))


def proposed_correction(db,root,t,observed=None):
    from .agenda import explain,match,spec
    s=spec(t)
    current=t["owner"]
    desired,snippet=intended_owner(root["proposal"])
    if scalar(db,"SELECT count(*) FROM tasks WHERE parent=? AND stage!='cancelled'",root["id"])!=1:
        desired,snippet="",""
    candidates={side:match(db,side,s,observed=observed) for side in SIDES}
    peer=opposite(current)
    target=current
    pinned=(s.get("fixedBy") in ("assignment","recovery") or
            s.get("roleLocked") or spec(root).get("kind")=="review")
    if not pinned:
        if desired:
            target=desired
        elif candidates[current]["denied"] and candidates[peer]["ready"]:
            target=peer
    return {"owner":target,"reviewer":opposite(target),"ready":candidates[target]["ready"],
            "reason":explain(candidates[current]),"problem":explain(candidates[target]),
            "basis":snippet if desired==target else "","pinned":bool(pinned),
            "options":{s:explain(c) for s,c in candidates.items()}}


def resumable_step(db,root,t):
    if not root or not t["parent"] or root["id"]!=t["parent"] or root["stage"]!="running":
        return False
    if capability_wait(t):
        return True
    return (get(db,"room")["state"]=="paused" and t["stage"]=="assigned"
            and root["consult"] and root["proposal"] and json.loads(t["spec"]).get("auto")
            and not previously_started(db,t["id"]))


def previously_started(db,tid):
    return bool(scalar(db,"SELECT 1 FROM events WHERE task=? AND kind IN "
                           "('running','progress','claim','file','rework','evidence','result','assess') LIMIT 1",tid)
                or scalar(db,"SELECT 1 FROM files WHERE task=? LIMIT 1",tid)
                or scalar(db,"SELECT 1 FROM versions WHERE task=? LIMIT 1",tid))


def preview(db,root,t,observed=None):
    """No grants or side effects. Pin user consent to the displayed action and version."""
    from .recovery import scope
    from .delivery import OPEN
    from .agenda import spec
    if not resumable_step(db,root,t):
        return None
    meta=get(db,"room")
    if meta["state"] not in ("active","paused") or get(db,"pendingEdit"):
        return None
    plan=proposed_correction(db,root,t,observed)
    proof=approval(db,root)
    target=plan["owner"]
    problem=plan["problem"]
    if not proof:
        problem="缺少有效的方案审批。请先核对主任务和现行决定。"
    elif meta["state"]=="paused" and scalar(db,"SELECT 1 FROM tasks WHERE parent=? AND id!=? "
                    "AND stage IN ('running','review','compare','manual','decision') LIMIT 1",root["id"],t["id"]):
        problem="同一任务还有进行中的步骤，请先核对原进程和交接状态。"
    elif previously_started(db,t["id"]) or spec(t).get("transfers"):
        problem="该步骤已有执行或交接记录，请先核对进程和文件，避免重复执行。"
    elif any(scalar(db,"SELECT stage FROM tasks WHERE parent=? AND id=?",root["id"],dep)!="accepted"
             for dep in spec(t).get("dependencies",[])):
        problem="等待前置步骤通过验收。"
    elif scalar(db,"SELECT 1 FROM outbox WHERE task=? AND state IN "+OPEN+" AND state!='waiting' LIMIT 1",t["id"]):
        problem="上次投递还在等待回执，请先核对原聊天。"
    elif scalar(db,"SELECT 1 FROM outbox WHERE target=? AND epoch=? AND state IN ('uncertain','sending')",
                target,meta["epoch"]):
        problem="接收方有投递结果待核对，请先检查原聊天，避免重复唤醒。"
    elif get(db,"solo:"+target) or get(db,"solo:"+opposite(target)):
        problem="原聊天要求单独处理，请先在原聊天恢复协作。"
    elif (probe:=get(db,"probeResult:"+target,{})).get("epoch")==meta["epoch"] and probe.get("result")=="mismatch":
        problem="原聊天身份不匹配，请先检测配对。"
    elif spec(root).get("integrating"):
        problem="已进入整合阶段，请刷新。"
    proof=proof or {}
    stamp=fingerprint(dumps([scope(db),meta["state"],root["id"],root["rev"],root["lead"],proof,
              [(s["id"],s["rev"],s["owner"],s["stage"]) for s in rows(db,
               "SELECT id,rev,owner,stage FROM tasks WHERE parent=? AND stage!='cancelled' ORDER BY id",root["id"])],
              t["id"],t["rev"],t["owner"],t["stage"],spec(t).get("requires"),target,plan["ready"],problem]))
    return {**plan,"problem":problem,"approved":proof.get("version"),"canExecute":not problem,
            "stamp":stamp,"rootRev":root["rev"],"paused":meta["state"]=="paused"}


def observation(db,*,refresh=False):
    """Read only validated Codex metadata. A cached conversation is never a project guess."""
    from . import adapters,capabilities
    cached=capabilities.current(db)
    if not refresh and cached and cached.get("binding"):
        return cached
    peer=one(db,"SELECT session,root,profile FROM peers WHERE side='codex'")
    if not peer["root"] or not peer["session"]:
        return cached
    try:
        paths=adapters.history_paths("codex",peer["session"])
        latest=capabilities.recent(peer["session"],peer["root"],paths)
    except OSError:
        latest=None
    if latest and (not cached or latest["at"]>=cached["at"]):
        return latest
    return cached


def guard(db,root,t,a):
    from .workflow import require_rev
    require_rev(t,a)
    need(root and root["id"]==t["parent"] and root["rev"]==a.get("rootRev") and
         root["stage"]=="running" and root["id"] not in get(db,"room").get("pausedTasks",[]),
         "主任务已变化，请刷新后核对。")
    need(resumable_step(db,root,t),"步骤已变化，未重复派发。")


def activate(db,root):
    """Resume this graph only. Do not touch the stages, approvals or queues of other graphs."""
    from .store import emit
    meta=get(db,"room")
    if meta["state"]=="paused":
        meta["pausedTasks"]=[x[0] for x in db.execute("SELECT id FROM tasks WHERE parent='' AND "
                              "id!=? AND stage NOT IN ('cancelled','accepted')",(root["id"],))]
        meta["state"]="active"
        put(db,"room",meta)
        for side in SIDES:
            put(db,"recover:"+side,True)
            put(db,"hinted:"+side,0)
        emit(db,PANEL,"control","仅恢复所选主任务，其他任务继续暂停。",task=root["id"])


def execute(db,root,t,plan):
    from .agenda import handover,match,spec,wake,resume
    from .workflow import update
    from .delivery import invalidate
    activate(db,root)
    target=plan["owner"]
    reason=(f"按主任务 {root['id']} 已批准的第 {plan['approved']} 版方案继续。"
            f"{NAMES[target]} 执行，{NAMES[opposite(target)]} 独立复核。"
            "先用 room_task status 核对主任务 proposal 全文、授权范围和已有进度。"
            "不要执行旧方案，不恢复其他任务，重大变化需重新确认")
    if target!=t["owner"]:
        new=handover(db,t,PANEL,reason,target)
    else:
        s=spec(t)
        fresh=match(db,target,s)
        need(fresh["ready"],"能力已变化，请重新核对。")
        s.update(reason="",capabilityWait=False,match=fresh)
        invalidate(db,t["id"])
        new=update(db,t["id"],stage="assigned",rev=t["rev"]+1,spec=dumps(s))
        wake(db,new,PANEL,"assignment",reason,[target])
    if plan["paused"]:
        # Remaining eligible siblings belong to the same approved graph. Existing
        # assignments already have a current outbox entry and will not be duplicated.
        resume(db,PANEL,{"task":root["id"]})
    return {"state":"assigned","task":new["id"],"rev":new["rev"],"owner":target,
            "detail":f"已交给 {NAMES[target]}，等待取件。原方案和进度已保留。"}


def unpark(db,root,a):
    from .agenda import resume,spec
    from .store import emit
    from .workflow import require_rev
    meta=get(db,"room")
    require_rev(root,a)
    need(not root["parent"] and meta["state"]=="active" and root["id"] in meta.get("pausedTasks",[])
         and a.get("confirm") is True,"该任务的暂停状态已变化，请重新核对。")
    meta["pausedTasks"].remove(root["id"])
    put(db,"room",meta)
    if spec(root).get("auto"):
        resume(db,PANEL,{"task":root["id"]})
    emit(db,PANEL,"control","用户恢复该任务的原进度。",task=root["id"])
    return {"state":"resumed","detail":"已恢复该任务，保留其他任务的状态。"}


def manage(lib,name,a):
    """Panel only. Mutations are transactional and duplicate clicks are harmless."""
    from . import capabilities,pairing
    from .context import checkpoint
    from .workflow import detail
    from .base import body
    rid=a.get("room")
    key=PANEL+"/"+body(a.get("requestId"),120)
    signature=fingerprint(name+dumps(sorted(a.items())))
    def check(db,index):
        meta=get(db,"room")
        peers={p["side"]:p for p in rows(db,"SELECT side,session FROM peers")}
        need(type(a.get("epoch")) is int and meta["epoch"]==a["epoch"] and
             pairing.matches(index,meta,peers) and not get(db,"pendingEdit"),
             "配对或授权已变化，请刷新后重新核对。")
        prior=one(db,"SELECT digest,value FROM requests WHERE id=?",key)
        if prior:
            need(prior["digest"]==signature,"请勿复用其他请求的编号。")
            return json.loads(prior["value"])
    index=pairing.registry(lib,rid)
    with lib.connect(rid,False) as db:
        cached=check(db,index)
        if cached:
            return cached
        task=detail(db,a.get("task"))
        observed=None
        if name!="taskReturn":
            guard(db,detail(db,task["parent"]),task,a)
            observed=observation(db,refresh=True) if "write" in json.loads(task["spec"])["requires"] else None
    index=pairing.registry(lib,rid)
    with lib.connect(rid) as db:
        cached=check(db,index)
        if cached:
            return cached
        t=detail(db,a.get("task"))
        if name=="taskReturn":
            result=unpark(db,t,a)
        else:
            root=detail(db,t["parent"])
            guard(db,root,t,a)
            if observed and observed.get("binding"):
                capabilities.remember(db,observed)
            plan=preview(db,root,t)
            need(plan,"步骤已更新，请查看最新状态。")
            if name=="taskRepair":
                put(db,"assignmentCheck:"+t["id"],plan["stamp"] if plan["canExecute"] else "")
                result={"state":"ready" if plan["canExecute"] else "held","task":t["id"],
                        "detail":plan["problem"] or f"已核实 {NAMES[plan['owner']]} 可执行。尚未派发。"}
            else:
                need(name=="taskExecute" and a.get("confirm") is True and plan["canExecute"],
                     plan["problem"] or "请先确认本次执行。")
                need(a.get("stamp")==plan["stamp"] and a.get("owner")==plan["owner"],
                     "任务分工或权限已变化，请核对最新执行人。")
                result=execute(db,root,t,plan)
        db.execute("INSERT INTO requests VALUES(?,?,?)",(key,signature,dumps(result)))
    if name!="taskRepair":
        checkpoint(lib,rid)
    return result

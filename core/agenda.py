"""A bounded two-party work graph, committed with the task actions and the outbox."""
from __future__ import annotations

import json
import re
from .base import (PANEL, SIDES, Problem, body, dumps, get, need, now, one, opposite,
                   put, rows, scalar, token)
from .delivery import enqueue, invalidate
from .intent import parse
from .store import emit
from .workflow import COMPLEX, DONE, detail, notify, require_rev, update

ACTIVE = "stage NOT IN ('accepted','cancelled')"
CAPS = {"write","vision","web","network","environment"}
CAP_LABELS = {"write":"写入","vision":"视觉","web":"检索","network":"网络","environment":"项目环境"}
REASONS = {"blocked":"阻塞","failure":"执行失败","capability":"能力受限"}
BIG = re.compile(r"复现|系统综述|共同研究|实验分析|迁移|全面改造|reproduc|systematic review",re.I)
TOOLS = re.compile(r"(?:skill|tool|env):[\w.-]{1,80}")


def spec(t):
    return json.loads(t["spec"])


def auto(t):
    return bool(spec(t).get("auto"))


def parts(db, tid):
    return rows(db,"SELECT * FROM tasks WHERE parent=? AND stage!='cancelled' ORDER BY created,id",tid)


def requirements(text):
    text=re.sub(r"(?:严禁|禁止|不得|不能|无需|不允许|不要|零|不)(?:对[^，。；\n]{1,22}?)?"
                r"(?:写入(?:文件)?|落盘|修改文件|覆盖文件|写回|编辑文件|改代码)","",text)
    found=[]
    for key,pattern in (("vision",r"读图|视觉|看图|截图|识别图|图片分析"),
                        ("web",r"联网检索|在线检索|查网页|网络搜索|网搜|上网查|web search"),
                        ("network",r"下载|联网运行|访问接口|调用接口|download"),
                        ("write",r"落盘|写入|修改文件|改代码|保存至|保存到|覆盖文件|写回|编辑文件"),
                        ("environment",r"运行实验|执行测试|运行测试|配置环境|复现实验")):
        if re.search(pattern,text,re.I):
            found.append(key)
    return found


def template(goal, kind, lead):
    def node(key,text,deliver,needs=(),preferred=None,skills=()):
        return {"key":key,"text":text,"output":deliver,"after":list(needs),
                "preferred":preferred,"skills":list(skills),"requires":requirements(text),
                "input":"原始要求、已授权资料及前置成果","verification":"对照原始要求，列出可复查证据及未解决事项"}
    peer=opposite(lead)
    if kind=="review":
        return [node("review","独立复核用户指定的内容，说明依据和修正建议","问题清单与复核证据",preferred=peer)]
    # A direct assignment takes precedence over a generic subject template.
    if not re.search(r"例如|举例|假如|不让|如果|不要|模板|示例|[「“\"‘？?>]",goal):
        explicit=[]
        for m in re.finditer(r"(?:^|[，,。；;：:\n])\s*(?:请|由|让)?\s*(Codex|Antigravity|反重力)\s*"
                             r"(?:负责|主做|执行)\s*([^；;。\n]+?)(?=[；;。\n]|[，,]\s*(?:由|请|让)?\s*"
                             r"(?:Codex|Antigravity|反重力)\s*(?:负责|主做|执行)|$)",goal,re.I):
            owner="codex" if m[1].lower()=="codex" else "agy"
            deps=[explicit[-1]["key"]] if explicit and re.match(r"然后|接着|随后|最后",m[2]) else []
            explicit.append({**node("role"+str(len(explicit)+1),m[2].strip(),"指定成果及依据",deps,owner),
                             "owner":owner})
        if explicit and len(explicit)<=10 and not re.search(r"然后|接着|随后|最后再",goal):
            return explicit
    if re.search(r"复现|reproduc",goal,re.I):
        return [node("method","核对论文方法、公式与复现协议","方法清单、版本与验收指标",preferred=peer,
                     skills=["nature-paper-xray"]),
                node("env","检查代码、数据与项目环境，列明缺口","依赖、数据清单与运行条件",preferred=lead),
                node("run","按已验收协议运行复现实验，保留配置、日志和结果","可复查实验结果",["method","env"],lead),
                node("audit","独立核查实验协议、结果与偏差","结果核验和偏差解释",["run"],peer,
                     ["nature-statistics"])]
    if re.search(r"论文大修|大修|撰写论文|修改论文|论文写作|manuscript",goal,re.I):
        return [node("evidence","核对论证、引文和证据范围","证据清单与缺口",preferred=peer,skills=["nature-ref-verifier"]),
                node("methods","按授权资料起草方法与结果修订，标注数据依据","独立章节草稿",preferred=lead,skills=["paper-writer"]),
                node("discussion","根据证据与结果修订引言和讨论","独立修订稿与修改理由",["evidence","methods"],peer,
                     ["intro-drafter","paper-writer"])]
    if re.search(r"共同研究|一起研究|独立调[查研]|共同调[查研]|共同分析|双方.*调查|综述|共同探讨|独立研究",goal):
        return [node("first","从原始材料独立调查并标明证据强弱","第一份证据与判断",preferred=lead),
                node("second","从独立来源验证问题并寻找反例","第二份证据与判断",preferred=peer)]
    if re.search(r"开发|重构|实现|编程|修复|代码|插件|应用|refactor|implement",goal,re.I):
        return [node("spec","核对现有行为、约束和修改边界","接口与影响范围",preferred=lead),
                node("tests","独立设计包含失败场景的验收用例","验收用例及预期",preferred=peer),
                node("implement","依照确认的要求实现改动并记录版本","变更清单与修订成果",["spec"],lead),
                node("validate","对照验收用例执行测试，复核兼容性","验证证据与遗留问题",["tests","implement"],peer)]
    chunks=re.split(r"[；;]|(?:然后|接着|随后|最后再|同时还要|并且还要)",goal)
    work=[x.strip("，, 。") for x in chunks if len(x.strip())>4 and not re.fullmatch(
          r"(?:你们|双方|请|一起|协作|共同|完成|两个|自主|分工|，|,|\s)+",x.strip())]
    if 2<=len(work)<=6:
        return [node("step"+str(i+1),x,"第 "+str(i+1)+" 项成果和依据",
                     ["step"+str(i)] if i and re.search(r"然后|接着|随后|最后再",goal) else [],
                     peer if i%2 else lead) for i,x in enumerate(work)]
    return [node("work",goal[:2000],"用户要求的成果与可复查依据",preferred=lead)]


def normalize(plan):
    need(isinstance(plan,list) and 1<=len(plan)<=10, "请拆分为 1 至 10 个步骤。")
    clean={}
    for part in plan:
        need(isinstance(part,dict),"每步应包含 key、text、output、verification 和 after。")
        key=part.get("key")
        need(isinstance(key,str) and re.fullmatch(r"[\w-]{1,28}",key) and key not in clean,
             "步骤编号无效或重复。")
        deps, req, prefer=part.get("after",[]),part.get("requires",[]),part.get("preferred")
        need(isinstance(deps,list) and len(deps)<=10 and all(isinstance(x,str) for x in deps),"依赖项须为步骤编号。")
        need(isinstance(req,list) and len(req)<=16 and all(isinstance(x,str) and
             (x in CAPS or TOOLS.fullmatch(x)) for x in req),"未知能力要求。")
        need(prefer in (*SIDES,None,""),"推荐执行方无效。")
        need(part.get("owner") in (*SIDES,None,""),"指定执行方无效。")
        need(isinstance(part.get("skills",[]),list),"技能清单格式不正确。")
        text=body(part.get("text"),2400)
        clean[key]={"key":key,"text":text,"after":list(dict.fromkeys(deps)),
                    "input":body(part.get("input") or "当前授权资料和前置成果",800),
                    "output":body(part.get("output"),800), "verification":body(part.get("verification"),800),
                    "requires":list(dict.fromkeys(req+requirements(text))), "preferred":prefer,
                    **({"fixed":part["owner"],"fixedBy":"assignment"} if part.get("owner") else {}),
                    "skills":[body(x,100) for x in part.get("skills",[])[:8]]}
    order=[]
    while len(order)<len(clean):
        nxt=[k for k,n in clean.items() if k not in order and set(n["after"]).issubset(order)]
        need(nxt,"存在循环依赖或缺少前置步骤。")
        order.extend(nxt)
    return [clean[k] for k in order]


def match(db, side, node, *, observed=None):
    peer=one(db,"SELECT root,profile,model FROM peers WHERE side=?",side)
    p=json.loads(peer["profile"])
    missing=[]
    denied=[]
    explanations=[]
    from .access import access
    grant=access(db,side)
    fit=[]
    score=0
    text=node.get("text","")
    if grant=="chat" and re.search(r"读取文件|核验文件|检查文件|查阅文件|读取项目|项目目录|read files?",text,re.I):
        denied.append("项目读取")
    if "write" not in node["requires"] and grant!="edit" and re.search(r"提交文件|实现改动|编辑文档|编写代码|修改代码|落盘|写入文件|生成文件",text):
        denied.append("项目写入")
    for req in node["requires"]:
        val=p.get(req)
        if req=="write":
            from .capabilities import write_access
            val,note=write_access(db,side,peer["root"],grant,p,observed=observed)
            if note:
                explanations.append(note)
        elif req=="environment" and grant=="chat":
            val=False
        elif ":" in req:
            group,name=req.split(":",1)
            manifest=p.get({"skill":"skills","tool":"tools","env":"environments"}[group])
            val=(name in manifest if manifest is not None else None)
        label=CAP_LABELS.get(req,req)
        if val is True:
            score+=4
            fit.append(label)
        elif val is False:
            denied.append(label)
        else:
            missing.append(label)
    for skill in node.get("skills",[]):
        if skill in p.get("skills",[]):
            score+=5
            fit.append(skill)
    if node.get("preferred")==side:
        score+=2
    load=scalar(db,"SELECT count(*) FROM tasks WHERE owner=? AND stage IN ('assigned','running') AND id!=?",
                side,node.get("main",""))
    load+=max(0,int(p.get("load",0)))
    score-=min(load,8)*3
    if p.get("effort") in ("high","xhigh","max","persistent") and len(node["requires"])>1:
        score+=1
        fit.append("推理档位 "+p["effort"])
    if peer["model"]:
        fit.append(peer["model"][:70])
    fit.append("在办 "+str(load))
    return {"side":side,"score":score,"missing":missing,"denied":denied,"fit":fit,"notes":explanations,
            "ready":not (missing or denied)}


def explain(candidate):
    parts=list(candidate.get("notes",[]))
    for key,prefix in (("denied","当前不可用"),("missing","待确认")):
        unmet=[x for x in candidate[key] if not (x=="写入" and candidate.get("notes"))]
        if unmet:
            parts.append(prefix+" · "+"、".join(unmet))
    name="Codex" if candidate["side"]=="codex" else "Antigravity"
    return name+" "+"。".join(parts) if parts else ""


def choose(db, node, only=None):
    candidates=[match(db,s,node) for s in SIDES if not only or s==only]
    return max(candidates,key=lambda x:(x["ready"],not x["denied"],-len(x["missing"]),x["score"]))


def insert(db,tid,lead,owner,text,stage,specification,parent="",consult=False):
    db.execute("INSERT INTO tasks(id,text,lead,owner,stage,parent,consult,created,updated,spec)"
               " VALUES(?,?,?,?,?,?,?,?,?,?)",(tid,text,lead,owner,stage,parent,int(consult),now(),now(),dumps(specification)))
    return detail(db,tid)


def build(db, root, plan):
    mapping={n["key"]:"S-"+token(5) for n in plan}
    for node in plan:
        item={**node,"auto":True,"main":root["id"],"dependencies":[mapping[v] for v in node["after"]]}
        if not item.get("fixed") and node["key"] in ("first","second") and node.get("preferred"):
            item["fixed"]=node["preferred"]
        candidate=choose(db,item,item.get("fixed"))
        item["match"]=candidate
        insert(db,mapping[node["key"]],root["lead"],candidate["side"],node["text"],"waiting",item,root["id"])


def wake(db, t, actor, kind, reason, targets):
    notify(db,t,actor,targets,kind,reason)
    return t


def dispatch_ready(db, root, actor):
    root=detail(db,root["id"])
    if (root["stage"]!="running" or get(db,"pendingEdit") or
            root["id"] in get(db,"room").get("pausedTasks",[])):
        return root
    children=parts(db,root["id"])
    for t in children:
        if t["stage"]!="waiting":
            continue
        s=spec(t)
        if any(detail(db,k)["stage"]!="accepted" for k in s["dependencies"]):
            continue
        fixed=s.get("fixed")
        if spec(root)["kind"]=="review" and not fixed:
            fixed=opposite(root["lead"])
        c=choose(db,s,fixed)
        if c["denied"] and s.get("adaptive"):
            from .assignment import can_adapt
            other=opposite(c["side"])
            if can_adapt(db,root,t,s) and choose(db,s,other)["ready"]:
                handover(db,t,actor,explain(c),other,automatic=True,planned=True)
                continue
        s["match"]=c
        s["reason"]=explain(c)
        s["capabilityWait"]=not c["ready"]
        stage="assigned" if c["ready"] else "blocked" if c["denied"] else "checking"
        t=update(db,t["id"],owner=c["side"],stage=stage,spec=dumps(s),rev=t["rev"]+1)
        wake(db,t,actor,"assignment" if c["ready"] else "check",t["text"]+"\n"+s["reason"],
             [t["owner"]] if stage!="blocked" else [])
    if children and all(t["stage"]=="accepted" for t in children) and not spec(root).get("integrating"):
        s=spec(root)
        s["integrating"]=True
        root=update(db,root["id"],stage="assigned",owner=root["lead"],spec=dumps(s),rev=root["rev"]+1)
        wake(db,root,actor,"integrate","所有前置成果均已复核，请牵头方核对证据并交付汇总。",[root["lead"]])
    return root


def begin(db, actor, args, intent=None):
    need(not get(db,"pendingEdit"),"配置待应用，当前步骤结束后再发起新任务。")
    goal=body(args.get("text"))
    meta=get(db,"room")
    intent=intent or parse(goal)
    need(intent.get("intent")!="solo","本次要求单独处理，不启动协作。")
    if intent.get("intent")=="resume":
        return resume(db,actor,args) or {"state":"select","detail":"请指定一个未完成主任务。"}
    lead=(args.get("lead") or meta["lead"]) if actor==PANEL else actor
    need(lead in SIDES,"请选择本次牵头方。")
    if actor!=PANEL:
        cmd=get(db,"command:"+actor,{})
        if cmd.get("task"):
            previous=detail(db,cmd["task"])
            if previous["text"]==goal and previous["stage"] not in DONE:
                return previous
    kind=intent.get("intent","team")
    mode=intent.get("mode") or meta["mode"]
    consult=mode=="always" or (mode=="auto" and kind!="review" and
              bool(args.get("complex") or len(goal)>1800 or COMPLEX.search(goal) or BIG.search(goal)))
    consult=bool(consult or args.get("scopeChange"))
    plan=normalize(args["steps"] if "steps" in args else template(goal,kind,lead))
    if kind=="team" and len(plan)==1 and not plan[0].get("fixed"):
        from .assignment import intended_owner
        suggested,_=intended_owner(goal)
        if suggested:
            plan[0].update(fixed=suggested,fixedBy="assignment")
    tid="A-"+token(5)
    s={"auto":True,"main":tid,"kind":kind,"mode":mode,"override":bool(intent.get("mode")),
       "verification":body(args.get("verification") or "核对原始目标、全部验收记录、文件版本和遗留问题",1200),
       "constraints":body(args.get("constraints") or "沿用本次授权范围，重大变化单独确认",1200)}
    s["stageNumber"]=phase_number(goal)
    t=insert(db,tid,lead,lead,goal,"consult" if consult else "running",s,consult=consult)
    build(db,t,plan)
    wake(db,t,actor,"consult" if consult else "autonomy",goal,SIDES if consult else [])
    return dispatch_ready(db,t,actor)


def active_owner(db,t):
    from .coordination import routes
    return [side for side in routes(db,[t])[t["id"]]["actors"] if side in SIDES]


def next_steps(db,actor,focus=""):
    from .coordination import routes
    works=[]
    tasks=rows(db,f"SELECT id,rev,parent,stage,owner,lead,spec FROM tasks WHERE {ACTIVE} ORDER BY updated DESC")
    routing=routes(db,tasks)
    for t in tasks:
        route=routing[t["id"]]
        if actor not in route["actors"] or actor not in SIDES:
            continue
        s=spec(t)
        works.append({"task":t["id"],"rev":t["rev"],"main":route["root"],"action":route["action"],
                      "step":s.get("key","整合" if s.get("integrating") else
                                   "协商" if t["stage"] in ("consult","compose") else "执行"),
                      "after":s.get("dependencies",[])})
    return sorted(works,key=lambda w:(w["task"]!=focus,w["main"]!=focus))


def phase_number(text):
    m=re.search(r"(?:第\s*(\d+)\s*阶段|(?:阶段|stage|phase)\s*([0-9]+))",text or "",re.I)
    return int(m[1] or m[2]) if m else None


def resume(db,actor,a):
    tid=a.get("task")
    if not tid:
        parked=get(db,"room").get("pausedTasks",[])
        active=[t for t in rows(db,f"SELECT * FROM tasks WHERE {ACTIVE} AND parent=''")
                if auto(t) and t["id"] not in parked]
        wanted=phase_number(a.get("text"))
        if wanted is not None:
            active=[t for t in active if phase_number(t["text"])==wanted]
        if len(active)!=1:
            return
        root=active[0]
    else:
        t=detail(db,tid)
        root=detail(db,t["parent"]) if t["parent"] else t
        need(auto(root) and root["stage"] not in DONE,"请选择一个未完成的自主任务。")
    need(root["id"] not in get(db,"room").get("pausedTasks",[]),"此任务单独暂停中。请由用户在面板恢复。")
    put(db,"recover:"+actor,True)
    root=dispatch_ready(db,root,actor)
    for t in [root]+parts(db,root["id"]):
        for side in active_owner(db,t):
            if side!=actor and not scalar(db,"SELECT 1 FROM outbox WHERE task=? AND rev=? AND target=? AND "
                    "state!='expired'",t["id"],t["rev"],side):
                if t["stage"]=="review" and spec(t).get("evidence"):
                    wake(db,t,actor,"evidence","继续原任务复核，请先独立核对原始要求及证据。\n"+spec(t)["evidence"],[side])
                else:
                    wake(db,t,actor,"restore","恢复现有任务，请先获取检查点。",[side])
    return root


def recheck(db,actor):
    """A profile update can release checks. It can never approve a plan."""
    roots=set()
    for t in rows(db,"SELECT * FROM tasks WHERE parent!='' AND (stage='checking' OR "
                  "(stage='assigned' AND owner=?) OR (stage='blocked' AND "
                  "json_extract(spec,'$.capabilityWait') AND json_extract(spec,'$.adaptive') IS NOT NULL))",actor):
        s=spec(t)
        if not auto(t):
            continue
        root=detail(db,t["parent"])
        if root["stage"]!="running" or root["id"] in get(db,"room").get("pausedTasks",[]):
            continue
        if t["stage"]=="assigned" and match(db,t["owner"],s)["ready"]:
            continue
        c=choose(db,s,s.get("fixed") or (opposite(root["lead"]) if spec(root)["kind"]=="review" else None))
        if t["stage"]=="blocked":
            from .assignment import can_adapt
            if not can_adapt(db,root,t,s) or not (c["ready"] or
                    c["denied"] and choose(db,s,opposite(t["owner"]))["ready"]):
                continue
        if t["stage"]=="assigned" or c["ready"] or c["side"]!=t["owner"] or c["denied"]:
            invalidate(db,t["id"])
            update(db,t["id"],stage="waiting")
            roots.add(t["parent"])
    for key in roots:
        dispatch_ready(db,detail(db,key),actor)


def redacted(t,actor):
    from .review import blind, HIDDEN
    if blind(t,actor):
        return dict(t,result=HIDDEN)
    return t


def handover(db,t,actor,reason,target,*,automatic=False,planned=False):
    s=spec(t)
    need(target in SIDES and target!=t["owner"],"请选择另一端。")
    if planned:
        from .assignment import can_adapt
        need(automatic and can_adapt(db,detail(db,t["parent"]),t,s),"不能自动调整这一步。")
    need(t["parent"] and (planned and t["stage"]=="waiting" or
         t["stage"] in ("running","assigned","checking","blocked")),
         "仅可交接已授权的执行任务。")
    need(actor==PANEL or planned or not s.get("fixed"),"已指定执行方。请申请支援或由用户调整分工。")
    need(not get(db,"pendingEdit"),"请先完成正在等待的配置调整。")
    from .coordination import file_problem
    problem=file_problem(db,t,target)
    need(not problem,problem)
    need(not s.get("handoffHold"),"原执行方仍需核对文件或进程，请先恢复原步骤。")
    match_info=choose(db,s,target)
    need(match_info["ready"],explain(match_info))
    versions=rows(db,"SELECT path,version,hash,base,state FROM files WHERE task=? ORDER BY updated DESC LIMIT 20",t["id"])
    prior=rows(db,"SELECT seq,kind,substr(text,1,600) text FROM events WHERE task=? AND "
               "kind IN ('progress','file','blocked','rework','assess','support') ORDER BY seq DESC LIMIT 6",t["id"])
    from .background import progress
    visible=progress(db,t["id"])
    if visible:
        prior.insert(0,{**visible,"kind":"自动记录（待核实）"})
    item={"from":t["owner"],"to":target,"automatic":automatic,"reason":reason,"at":now(),
          "progress":prior,"files":versions,"rev":t["rev"]}
    s.setdefault("transfers",[]).append(item)
    s.update(match=match_info,reason="",fixed=target,fixedBy="recovery" if automatic else "assignment",
             capabilityWait=False)
    invalidate(db,t["id"])
    t=update(db,t["id"],stage="assigned",owner=target,rev=t["rev"]+1,spec=dumps(s))
    return wake(db,t,actor,"handover",reason+"。已撤销旧版文件租约，请核对进度、待解决问题和版本。",[target])


def evaluate(db,t,actor,a):
    s=spec(t)
    action=a["action"]
    tid,owner=t["id"],t["owner"]
    rev=t["rev"]+1
    text=body(a.get("text"),60000)
    if action=="submit":
        need(actor==owner and t["stage"]=="running","先领取当前步骤并完成工作。")
        from .batches import clear_before_submit
        clear_before_submit(db,tid)
        need(t["parent"] or s.get("integrating"),"等待全部依赖项通过复核。")
        s["evidence"]=body(a.get("verification"),6000)
        s.pop("assessment",None)
        if s.get("integrating") and not t["parent"]:
            children=parts(db,tid)
            if len(children)==1:
                child=children[0]
                cs=spec(child)
                review=cs.get("reviews",[])
                from .batches import review_stamp
                if (child["stage"]=="accepted" and child["result"]==text and
                        cs.get("evidence")==s["evidence"] and review and review[-1]["decision"]=="accept"
                        and review[-1]["side"]!=child["owner"] and cs.get("reviewStamp")
                        and cs["reviewStamp"]==review_stamp(db,child)
                        and not scalar(db,"SELECT 1 FROM versions WHERE task=?",tid)):
                    s["reused"]={"task":child["id"],"rev":child["rev"],"by":review[-1]["side"]}
                    invalidate(db,tid)
                    t=update(db,tid,stage="accepted",rev=rev,result=text,accepted=child["accepted"],spec=dumps(s))
                    emit(db,actor,"reused","交付内容、版本和验收范围未变，复用独立复核 "+child["id"],task=tid)
                    emit(db,t["lead"],"final",text,task=tid)
                    return t
        invalidate(db,tid)
        t=update(db,tid,stage="review",rev=rev,result=text,spec=dumps(s))
        return wake(db,t,actor,"evidence","请先独立核对原始要求及证据。\n"+s["evidence"],[opposite(owner)])
    need(actor==opposite(owner),"仅另一端可提交独立验收。")
    if action=="assess":
        need(t["stage"]=="review","请在独立复核阶段提交判断。")
        s["assessment"]={"side":actor,"text":text,"verification":body(a.get("verification"),6000)}
        invalidate(db,tid)
        t=update(db,tid,stage="compare",rev=rev,spec=dumps(s))
        emit(db,actor,"assess",text+"\n"+s["assessment"]["verification"],task=tid)
        emit(db,owner,"result",t["result"],task=tid)
        return t
    need(t["stage"]=="compare" and s.get("assessment"),"须先提交独立判断和核验依据。")
    item={"side":actor,"decision":action,"assessment":s["assessment"],"issues":text,
          "verification":body(a.get("verification"),6000),"round":t["round"]}
    s.setdefault("reviews",[]).append(item)
    invalidate(db,tid)
    if action=="accept":
        if t["parent"] and len(parts(db,t["parent"]))==1:
            from .batches import review_stamp
            s["reviewStamp"]=review_stamp(db,t)
        t=update(db,tid,stage="accepted",accepted=text,rev=rev,spec=dumps(s))
        wake(db,t,actor,"accepted",text,[] if t["parent"] else [t["lead"]])
        if t["parent"]:
            dispatch_ready(db,detail(db,t["parent"]),actor)
        else:
            emit(db,t["lead"],"final",t["result"],task=tid)
        return t
    if t["round"]>=2:
        s["reason"]="两轮返工后仍有重大分歧，请用户决定。"
        t=update(db,tid,stage="decision",rev=rev,spec=dumps(s))
        return wake(db,t,actor,"decision_needed","\n".join(
            "第 "+str(r["round"]+1)+" 次复核 "+r["issues"] for r in s["reviews"]),[])
    s["reason"]=text
    t=update(db,tid,stage="assigned",round=t["round"]+1,rev=rev,spec=dumps(s))
    return wake(db,t,actor,"rework",text+"\n"+item["verification"],[owner])


def act(db,t,actor,a):
    from .workflow import manual, freeze_children, decide
    action=a["action"]
    require_rev(t,a)
    s=spec(t)
    tid=t["id"]
    lead=t["lead"]
    root=detail(db,t["parent"]) if t["parent"] else t
    need(t["stage"] not in DONE,"已结束的任务不能更改。")
    if t["parent"]:
        need(root["stage"]=="running" and not spec(root).get("integrating"),"上级任务尚未授权执行。")
    if action in ("submit","assess","accept","rework"):
        return evaluate(db,t,actor,a)
    if action=="approve":
        need(actor==PANEL and not t["parent"] and t["stage"]=="approval" and t["proposal"],
             "仅用户可批准当前版本。")
        invalidate(db,tid)
        decide(db,PANEL,tid,"用户已批准方案第 "+str(t["rev"])+" 版")
        # Preserve the structured assignment actually shown to the user, even when later
        # dependencies unlock after load or model changes. Permissions still need a fresh check.
        for child in parts(db,tid):
            if child["stage"]=="waiting":
                approved=spec(child)
                locked=bool(approved.get("fixed") or approved.get("fromProposal"))
                approved.update(fixed=child["owner"],roleLocked=locked,
                                fixedBy="assignment" if approved.get("fixedBy")=="assignment" else "approval")
                if not locked and a.get("adaptive") is True and s["kind"]!="review":
                    from .recovery import scope
                    approved["adaptive"]=scope(db)
                update(db,child["id"],spec=dumps(approved))
        t=update(db,tid,stage="running",rev=t["rev"]+1)
        return dispatch_ready(db,t,actor)
    if action=="propose":
        from .assignment import proposal_owners
        result=manual(db,actor,a)
        proposal_owners(db,result)
        return result
    if action=="decompose":
        need(actor in (lead,PANEL) and not t["parent"] and t["stage"] in ("consult","compose","running"),
             "请由牵头方在方案形成或开工前细化。")
        need(not s.get("integrating") and not s.get("refined") and
             all(x["stage"] in ("waiting","checking","assigned") for x in parts(db,tid)) and
             not scalar(db,"SELECT 1 FROM files f JOIN tasks t ON t.id=f.task WHERE t.parent=?",tid),
             "步骤已细化或已有成果，请用 replan 报告范围变化。")
        need(not t["consult"] or t["stage"]=="compose","已送审的分工变更请重新协商。")
        plan=normalize(a.get("steps"))
        if actor!=PANEL:
            pinned={spec(x)["key"]:spec(x)["fixed"] for x in parts(db,tid) if spec(x).get("fixed")}
            need(all(any(n["key"]==key and n.get("fixed")==side for n in plan)
                     for key,side in pinned.items()),"细化步骤需保留已指定的执行人和步骤编号。")
        freeze_children(db,tid,cancel=True)
        s["refined"]=True
        t=update(db,tid,rev=t["rev"]+1,spec=dumps(s))
        build(db,t,plan)
        emit(db,actor,"plan","牵头方已细化步骤和依赖。",task=tid)
        return dispatch_ready(db,t,actor)
    if action=="replan":
        need(actor in (lead,t["owner"],PANEL),"只有任务参与方能调整范围。")
        reason=body(a.get("text"),3000)
        previous=parts(db,root["id"])
        invalidate(db,root["id"])
        freeze_children(db,root["id"],cancel=True)
        db.execute("UPDATE tasks SET rev=rev+1,stage='cancelled' WHERE parent=? AND stage='accepted'",(root["id"],))
        db.execute("DELETE FROM opinions WHERE task=?",(root["id"],))
        db.execute("UPDATE decisions SET valid=0 WHERE task=?",(root["id"],))
        old=spec(root)
        for k in ("integrating","refined","assessment","reviews","evidence"):
            old.pop(k,None)
        root=update(db,root["id"],stage="consult",rev=root["rev"]+1,consult=1,proposal="",result="",round=0,
                    text=root["text"]+"\n变更请求 "+reason,spec=dumps(old))
        from .assignment import preserve
        plan=normalize(a["steps"] if "steps" in a else template(root["text"],old["kind"],lead))
        if len(plan)==1 and not plan[0].get("fixed") and old["kind"]=="team":
            from .assignment import intended_owner
            suggested,_=intended_owner(reason)
            if suggested:
                plan[0].update(fixed=suggested,fixedBy="assignment")
        build(db,root,preserve(plan,previous))
        return wake(db,root,actor,"consult","范围变更，重新独立评估 "+reason,SIDES)
    if action=="transfer":
        need(not t["parent"],"transfer 仅移交主任务牵头。步骤换执行方请用 assign 和 owner，求助用 support。")
        need(not t["parent"] and actor in (lead,PANEL) and a.get("lead") in SIDES and
             t["stage"] in ("running","assigned","blocked"),"只能转交已获准的主任务。")
        need(not s.get("integrating") and not get(db,"pendingEdit"),"整合或配置变更期间不能转交牵头。")
        target=a["lead"]
        invalidate(db,tid)
        db.execute("UPDATE tasks SET lead=? WHERE parent=?",(target,tid))
        t=update(db,tid,lead=target,owner=target,rev=t["rev"]+1)
        return wake(db,t,actor,"transfer","牵头方已转交，请核对当前进度与文件版本。",[target])
    if action=="support":
        need(actor in SIDES and t["stage"] in ("assigned","running","checking","blocked"),
             "请在执行阶段请求支援。")
        key="help:"+tid+":"+str(t["rev"])+":"+actor
        need(not get(db,key,False),"本版已请求过支援，请等待回复。")
        put(db,key,True)
        return wake(db,t,actor,"support",body(a.get("text"),3000),[opposite(actor)])
    if action=="block":
        need(actor==t["owner"] and t["stage"] in ("assigned","running","checking")
             and (t["parent"] or s.get("integrating")),"仅当前执行方可报告阻塞。")
        reason=body(a.get("text"),4000)
        kind=a.get("cause","blocked")
        need(kind in REASONS,"等待消息或单纯耗时不能触发接管。")
        s["reason"]=REASONS[kind]+" · "+reason
        s["capabilityWait"]=False
        dest=opposite(actor)
        from .coordination import risk
        hold=risk(db,t,reason)
        if (kind in ("failure","capability") and not hold and not s.get("fixed")
            and t["parent"] and spec(root)["kind"]!="review" and not s.get("transfers")
            and not get(db,"solo:"+dest) and choose(db,s,dest)["ready"]):
            return handover(db,t,actor,s["reason"],dest,automatic=True)
        if hold:
            s["handoffHold"]=hold
            s["reason"]+="。"+hold
        invalidate(db,tid)
        t=update(db,tid,stage="blocked",rev=t["rev"]+1,spec=dumps(s))
        return wake(db,t,actor,"blocked",s["reason"],[dest])
    if action in ("assign","takeover"):
        need(actor in (PANEL,lead,t["owner"]),"仅当前负责人或用户可以重新分工。")
        if actor==PANEL and action=="takeover" and not a.get("owner"):
            need(t["stage"] not in ("waiting","consult","compose","approval"),"请先处理前置条件。")
            if not t["parent"]:
                for child in parts(db,tid):
                    if child["stage"] not in DONE:
                        invalidate(db,child["id"])
                        update(db,child["id"],rev=child["rev"]+1)
            invalidate(db,tid)
            s["reason"]="已由用户接管，暂停自动执行。"
            s["previous"]=t["stage"]
            t=update(db,tid,stage="manual",rev=t["rev"]+1,spec=dumps(s))
            return wake(db,t,actor,"manual",s["reason"],[])
        if t["stage"]=="waiting":
            need(actor==PANEL or not s.get("fixed"),"步骤已指定执行方。")
            need(root["stage"]=="running","前置步骤尚未获准。")
            need(a.get("owner") in SIDES,"请选择负责人。")
            s["fixed"]=a["owner"]
            s["fixedBy"]="assignment"
            s["match"]=choose(db,s,a["owner"])
            return update(db,tid,owner=a["owner"],rev=t["rev"]+1,spec=dumps(s))
        return handover(db,t,actor,body(a.get("text") or "重新分工",3000),a.get("owner"))
    if action=="retry":
        need(actor==PANEL and t["stage"] in ("blocked","manual","decision"),"请由用户选择恢复的任务。")
        from .assignment import capability_wait
        if capability_wait(t):
            candidate=choose(db,s,t["owner"])
            need(candidate["ready"],explain(candidate)+"。请在任务卡选择「一键修复」，无需重复恢复。")
        invalidate(db,tid)
        stage=s.pop("previous","waiting" if t["parent"] else "assigned")
        if s.pop("handoffHold",None):
            s["fixed"]=t["owner"]
        s["reason"]=""
        t=update(db,tid,stage=stage,spec=dumps(s),rev=t["rev"]+1,round=0 if t["stage"]=="decision" else t["round"])
        if not t["parent"]:
            return resume(db,actor,{"task":tid})
        if stage=="waiting":
            dispatch_ready(db,root,actor)
        else:
            wake(db,t,actor,"restore","用户已交回该任务。",active_owner(db,t))
        return detail(db,tid)
    if action=="start":
        need(t["parent"] or s.get("integrating"),"主任务尚未进入整合阶段。")
        need(not t["parent"] or choose(db,s,t["owner"])["ready"],"能力或模型已变化，请核对并重新上报。")
    if action=="cancel":
        need(not t["parent"],"取消单步会破坏依赖，请调整主任务范围。")
    need(action in ("start","cancel","progress","opinion","propose"),"该自主任务不支持此操作。")
    return manual(db,actor,a)

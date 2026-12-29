"""Local-only regression cases for assignments, native roots and explicit execution."""
from .support import *
from .test_history import add
from concurrent.futures import ThreadPoolExecutor
from core import agenda, assignment, capabilities, history
from core.workflow import detail
from core.store import emit


def step(key="work",owner=None):
    return dict(key=key,owner=owner,text="写入测试报告",after=[],requires=["write"],output="结果",verification="复核")


class Execution(RoomTest):
    def setUp(self):
        super().setUp()
        self.project=str(self.roots["codex"])
        self.extra=str(self.base/"other")
        self.path=codex_home()/"sessions"/("rollout-"+self.ids["codex"]+".jsonl")
        self.call("agy","room_control",action="profile",write="read-only")
        self.call("codex","room_control",action="profile",write="workspace-write")
        self.stamp=now()-20

    def turn(self,*,cwd=None,mode="workspace-write",allowed=True,at=None,detail=True,extra=None):
        project=self.project
        p={"model":"local","cwd":cwd if cwd is not None else project,
           "sandbox_policy":{"type":mode,"writable_roots":extra if extra is not None else [self.extra]}}
        if detail:
            p["permission_profile"]={"type":"managed","file_system":{"type":"restricted","entries":[
                {"path":{"type":"special","value":{"kind":"root"}},"access":"read"},
                {"path":{"type":"path","path":project},"access":"write" if allowed else "read"},
                {"path":{"type":"path","path":project+"/protected"},"access":"read"}]}}
        return {"type":"turn_context","payload":p,"timestamp":iso(self.stamp if at is None else at)}

    def native(self,**opts):
        if not self.path.exists():
            add(self.path,{"type":"session_meta","payload":{"id":self.ids["codex"]}})
        add(self.path,self.turn(**opts))

    def get(self,tid):
        with self.lib.connect(self.rid,False) as db:
            return detail(db,tid)

    def child(self,root):
        with self.lib.connect(self.rid,False) as db:
            return agenda.parts(db,root["id"])[0]

    def propose(self,root,text="按原协议执行"):
        self.act("codex",root,"opinion",text="甲")
        root=self.act("agy",root,"opinion",text="乙")
        return self.act(root["lead"],root,"propose",text=text,cost="不变",verification="验收",risks="核对",differences="无")

    def approved(self,owner=None,proposal="按方案执行",adaptive=False):
        root=self.call("agy","room_task",action="collaborate",text="共同完成",complex=True,steps=[step(owner=owner)])
        return self.act(PANEL,self.propose(root,proposal),"approve",adaptive=adaptive)

    def legacy(self,pause=False):
        # Earlier clients froze the initial suggestion and lost the previous manual assignment.
        with patch("core.assignment.proposal_owners"):
            root=self.approved("agy","单独目录内 owner=codex 唯一写入，另一端独立复核。")
        task=self.child(root)
        with self.lib.connect(self.rid) as db:
            s=agenda.spec(task)
            s.update(fixed="agy",fixedBy="approval",reason="当前缺少能力 写入")
            for k in ("capabilityWait","roleLocked"):
                s.pop(k,None)
            db.execute("UPDATE tasks SET spec=? WHERE id=?",(dumps(s),task["id"]))
            profile={"model":"local","write":"workspace-write","roots":[self.extra]}
            db.execute("UPDATE peers SET profile=?,model='local' WHERE side='codex'",(dumps(profile),))
        self.native()
        if pause:
            self.call(PANEL,"room_control",action="pause")
            self.refresh()
        return self.get(root["id"]),self.get(task["id"])

    def card(self,t):
        data=self.call(PANEL,"roomView",task=t["id"],view="tasks")
        return next(x for x in data["tasks"] if t["id"]==x["id"])["repair"]

    def args(self,t):
        plan=self.card(t)
        return dict(task=t["id"],rev=t["rev"],rootRev=plan["rootRev"],confirm=True,
                    stamp=plan["stamp"],owner=plan["owner"],requestId=str(uuid.uuid4()))

    def test_scope_uses_turn_cwd_in_addition_to_extras(self):
        for opts,ok in [({},True),({"detail":False},True),({"detail":False,"extra":[]},True),
                        ({"allowed":False},False),({"mode":"read-only"},False),
                        ({"cwd":self.extra,"detail":False},False),
                        ({"cwd":self.extra,"extra":[self.project]},True),
                        ({"cwd":self.project+"-other","detail":False},False)]:
            scope=capabilities.scope(self.turn(**opts),self.ids["codex"],self.project)
            self.assertIs(scope["allowed"],ok,opts)
        self.assertIsNone(capabilities.scope(self.turn(cwd="relative",extra=[],detail=False),
                                            self.ids["codex"],self.project)["allowed"])

    def test_ignore_wrong_chat_and_arbitrary_history_text(self):
        add(self.path,{"type":"session_meta","payload":{"id":self.ids["agy"]}},self.turn())
        self.assertIsNone(capabilities.recent(self.ids["codex"],self.project,[self.path]))
        self.path.unlink()
        add(self.path,{"type":"session_meta","payload":{"id":self.ids["codex"]}},
            {"type":"response_item","payload":{"content":dumps(self.turn())}})
        self.assertIsNone(capabilities.recent(self.ids["codex"],self.project,[self.path]))

    def test_scope_updates_from_turn_and_protects_subdirectories(self):
        self.native()
        history.sync(self.lib,self.rid,"codex",native=False)
        root=self.approved("codex")
        task=self.child(root)
        self.assertEqual(task["stage"],"assigned")
        self.act("codex",task,"start")
        a={"action":"claim","task":task["id"],"rev":task["rev"]}
        with self.assertRaisesRegex(Problem,"只读"):
            self.call("codex","room_claim",**a,path="protected/a.txt")
        self.call("codex","room_claim",**a,path="result.txt")

    def test_legacy_eof_migrates_without_reimport_or_wakeup(self):
        self.native()
        history.sync(self.lib,self.rid,"codex",native=False)
        with self.lib.connect(self.rid) as db:
            db.execute("DELETE FROM meta WHERE key=?",(capabilities.SCOPE,))
            seen=rows(db,"select * from events")
        history.sync(self.lib,self.rid,"codex",native=False)
        with self.lib.connect(self.rid,False) as db:
            self.assertTrue(capabilities.current(db)["allowed"])
            self.assertEqual(seen,rows(db,"select * from events"))
            self.assertEqual(scalar(db,"select count(*) from outbox"),0)

    def test_explicit_restrictions_win_over_reports_and_old_rollouts(self):
        self.native(allowed=False,at=self.stamp+1)
        history.sync(self.lib,self.rid,"codex",native=False)
        self.native(at=self.stamp)
        history.sync(self.lib,self.rid,"codex",native=False)
        self.call("codex","room_control",action="profile",write="danger-full-access")
        root=self.approved("codex")
        self.assertEqual(self.child(root)["stage"],"blocked")

    def test_replan_preserves_assignment_and_new_approval(self):
        root=self.approved("codex")
        changed=self.act("agy",root,"replan",text="变更材料",steps=[step()])
        self.assertEqual(self.child(changed)["owner"],"codex")
        self.assertEqual(self.child(changed)["stage"],"waiting")
        self.assertIsNone(self.call(PANEL,"roomView",task=changed["id"])["tasks"][-1].get("repair"))
        again=self.act(PANEL,self.propose(changed),"approve")
        self.assertEqual(self.child(again)["owner"],"codex")
        self.assertEqual(self.child(again)["stage"],"assigned")

    def test_proposal_prefers_sole_writer_before_approval(self):
        self.call("agy","room_control",action="profile",write="workspace-write")
        self.call("codex","room_control",action="profile",load=12)
        root=self.approved(proposal="实施步骤 owner=codex 唯一写入，另一端独立复核。")
        self.assertEqual(self.child(root)["owner"],"codex")
        for sample in ("如果 owner=codex 会怎样？","例如 owner=codex","owner=agy；owner=codex",
                       "“owner=codex”","~~~\nowner=agy\n~~~","> owner=codex"):
            self.assertFalse(assignment.intended_owner(sample)[0],sample)

    def test_confirmed_adaptive_step_may_handover_once_only(self):
        self.call("agy","room_control",action="profile",write="workspace-write")
        root=self.approved(adaptive=True)
        t=self.child(root)
        before=t["owner"]
        self.call(before,"room_control",action="profile",write="read-only")
        t=self.child(root)
        self.assertEqual((t["stage"],t["owner"]),("assigned",opposite(before)))
        self.assertTrue(agenda.spec(t)["transfers"][-1]["automatic"])
        self.call(before,"room_control",action="profile",write="workspace-write")
        self.call(t["owner"],"room_control",action="profile",write="read-only")
        self.assertEqual(self.child(root)["stage"],"blocked")

    def test_explicit_owner_and_unapproved_role_never_auto_switch(self):
        root=self.approved("agy",adaptive=True)
        t=self.child(root)
        self.assertEqual(t["stage"],"blocked")
        self.assertFalse(self.card(t)["canExecute"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**self.args(t))
        self.assertRaises(Problem,self.act,PANEL,t,"retry")
        self.assertEqual(self.child(root)["rev"],t["rev"])
        root=self.call("agy","room_task",action="collaborate",text="小任务",steps=[step(owner="agy")])
        self.assertFalse(self.card(self.child(root))["canExecute"])

    def test_paused_repair_does_not_wake_advance_or_grant(self):
        root,t=self.legacy(pause=True)
        self.assertTrue(self.card(t)["canExecute"])
        self.assertEqual(self.card(t)["owner"],"codex")
        before=self.snap()
        data=self.call(PANEL,"taskRepair",**self.args(t))
        self.assertEqual(data["state"],"ready")
        after=self.snap()
        for k in ("events","tasks","decisions","outbox","state","epoch","peers"):
            self.assertEqual(after[k],before[k],k)

    def test_only_the_selected_approved_task_resumes_from_pause(self):
        other=self.approved("codex")
        old=self.child(other)
        self.act("codex",old,"start")
        root,t=self.legacy(pause=True)
        old=self.child(other)
        args=self.args(t)
        result=self.call(PANEL,"taskExecute",**args)
        self.assertEqual(self.call(PANEL,"taskExecute",**args),result)
        self.assertEqual((result["owner"],result["state"]),("codex","assigned"))
        self.assertEqual(self.get(root["id"]),root)
        self.assertEqual(self.child(other),old)
        self.assertEqual([m["target"] for m in self.snap()["outbox"] if m["state"]!="expired"],["codex"])
        self.assertEqual([w["task"] for w in self.call("codex","room_context")["next"]],[t["id"]])
        self.assertRaises(Problem,self.act,"agy",t,"start")
        self.assertRaises(Problem,self.act,"codex",old,"progress",text="不可继续")
        self.assertRaises(Problem,self.call,"codex","room_claim",task=old["id"],rev=old["rev"],path="no.md",action="claim")
        self.assertRaises(Problem,self.call,"agy","room_task",task=other["id"],action="recover")
        self.act("codex",self.child(root),"start")
        current=self.get(other["id"])
        self.call(PANEL,"taskReturn",task=other["id"],rev=current["rev"],confirm=True,requestId="test-recovery")
        self.assertEqual(self.child(other)["stage"],"running")

    def test_execute_through_independent_review_without_duplicate_plan(self):
        root,t=self.legacy()
        self.call(PANEL,"taskExecute",**self.args(t))
        current=self.child(root)
        self.act("codex",current,"start")
        result=self.act("codex",current,"submit",text="交付",verification="证据")
        self.assertEqual(result["stage"],"review")
        self.assertEqual(self.call("agy","room_context",task=t["id"])["next"][0]["action"],"assess")
        compared=self.act("agy",result,"assess",text="独立意见",verification="核验")
        self.act("agy",compared,"accept",text="同意",verification="核验")
        self.assertEqual(self.get(root["id"])["stage"],"assigned")
        self.assertEqual(sum(1 for x in self.snap()["tasks"] if not x["parent"]),1)
        self.assertEqual(len(self.snap()["decisions"]),1)

    def test_simultaneous_clicks_deliver_once(self):
        root,t=self.legacy()
        args=self.args(t)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.call(PANEL,"taskExecute",**args),range(2)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(len([m for m in self.snap()["outbox"] if m["reason"]=="handover"]),1)
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**{**args,"requestId":"different"})
        self.assertEqual(len(agenda.spec(self.child(root))["transfers"]),1)

    def test_old_window_task_switch_and_agent_commands_rejected(self):
        root,t=self.legacy()
        args=self.args(t)
        for which in ("codex","agy"):
            self.assertRaises(Problem,self.call,which,"taskExecute",**args)
            self.assertRaises(Problem,self.call,which,"room_task",**{**args,"action":"taskExecute"})
        for change in ({"owner":"agy"},{"rootRev":root["rev"]-1},{"stamp":"old"},{"confirm":False}):
            self.assertRaises(Problem,self.call,PANEL,"taskExecute",**{**args,**change})
        self.assertEqual(self.child(root),t)
        self.act(PANEL,root,"transfer",lead="codex")
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)

    def test_stale_grants_and_withdrawn_approval_do_not_resume(self):
        root,t=self.legacy(pause=True)
        args=self.args(t)
        with self.lib.connect(self.rid) as db:
            m=get(db,"room")
            m["access"]["codex"]="read"
            put(db,"room",m)
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)
        self.assertEqual(self.snap()["state"],"paused")
        self.assertIn("只读",self.card(t)["problem"])
        with self.lib.connect(self.rid) as db:
            m=get(db,"room")
            m["access"]["codex"]="edit"
            put(db,"room",m)
            db.execute("UPDATE decisions SET valid=0")
        self.assertFalse(self.card(t)["canExecute"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)

    def test_intervening_native_restriction_and_ambiguous_delivery(self):
        root,t=self.legacy(pause=True)
        args=self.args(t)
        self.native(mode="read-only",at=self.stamp+2)
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)
        self.assertEqual(self.call(PANEL,"taskRepair",**args)["state"],"held")
        self.assertEqual(self.snap()["state"],"paused")
        self.assertFalse(self.card(t)["canExecute"])
        self.native(at=self.stamp+4)
        self.assertEqual(self.call(PANEL,"taskRepair",**{**args,"requestId":"repair2"})["state"],"ready")
        with self.lib.connect(self.rid) as db:
            emit(db,"codex","running","现场进度",task=t["id"])
        self.assertIn("进程",self.card(t)["problem"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)

    def test_unstarted_paused_step_resume_follows_original_approval(self):
        root=self.approved("codex")
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        step=self.child(root)
        self.assertTrue(self.card(step)["canExecute"])
        self.call(PANEL,"taskExecute",**self.args(step))
        self.assertEqual(self.child(root)["owner"],"codex")
        self.assertEqual([o["target"] for o in self.snap()["outbox"] if o["state"]!="expired"],["codex"])
        self.act("codex",self.child(root),"start")
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.assertFalse(any("repair" in r for r in self.call(PANEL,"roomView",task=root["id"])["tasks"]))

    def test_receipt_already_in_flight_stops_correction(self):
        root,t=self.legacy()
        args=self.args(t)
        with self.lib.connect(self.rid) as db:
            from core.delivery import enqueue
            seq=emit(db,PANEL,"check","核查",task=t["id"])
            notice=enqueue(db,"agy",seq,"check",task=t["id"],rev=t["rev"])
            db.execute("UPDATE outbox SET state='uncertain' WHERE id=?",(notice,))
        self.assertIn("回执",self.card(t)["problem"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)
        self.assertEqual(self.child(root),t)

    def test_a_revised_scope_comes_before_old_context(self):
        root=self.call("agy","room_task",action="collaborate",text="共同完成",complex=True,
                       steps=[step(owner="codex")],constraints="旧版只允许写入 legacy-area")
        root=self.act(PANEL,self.propose(root,"旧方案已批准"),"approve")
        changed=self.act("agy",root,"replan",text="执行步骤 owner=codex，仅使用 current-area")
        root=self.act(PANEL,self.propose(changed,"只允许写入 current-area"),"approve")
        t=self.child(root)
        self.assertEqual(t["owner"],"codex")
        brief=self.call("codex","room_context",task=t["id"],recover=True)["brief"]
        self.assertIn("current-area",brief.splitlines()[1])
        self.assertNotIn("legacy-area",brief)

    def test_no_duplicate_recovery_on_manual_pause_or_held_process(self):
        root,t=self.legacy()
        args=self.args(t)
        with self.lib.connect(self.rid) as db:
            s=agenda.spec(t)
            s["handoffHold"]="进程可能仍未退出"
            db.execute("UPDATE tasks SET spec=? WHERE id=?",(dumps(s),t["id"]))
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)
        self.assertNotIn("repair",self.call(PANEL,"roomView",task=t["id"])["tasks"][-1])

    def test_new_authorization_receives_a_fresh_review(self):
        root,t=self.legacy(pause=True)
        args=self.args(t)
        for key,value in [("pendingEdit",{"key":"draft"}),("solo:codex",True),
                          ("probeResult:codex",{"result":"mismatch","epoch":self.epoch})]:
            with self.lib.connect(self.rid) as db:
                put(db,key,value)
            self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)
            self.assertEqual(self.snap()["state"],"paused")
            with self.lib.connect(self.rid) as db:
                put(db,key,None if key=="pendingEdit" else {})
        self.assertEqual(self.child(root),t)

    def test_read_only_checks_are_not_a_write_requirement(self):
        for text in ("仅核对，不写入文件","禁止修改文件，仅对照存档","只读复核，零写入"):
            self.assertNotIn("write",agenda.requirements(text))
        self.assertIn("write",agenda.requirements("原目录禁止写入，报告写入新目录"))
        for text in ("不允许 Codex 唯一写入","之前执行人是 Codex","不要指定 owner=codex"):
            self.assertFalse(assignment.intended_owner(text)[0])

    def test_repair_does_not_approve_another_version(self):
        root,t=self.legacy()
        self.assertFalse(self.card(t)["checked"])
        self.call(PANEL,"taskRepair",**self.args(t))
        self.assertTrue(self.card(t)["checked"])
        args=self.args(t)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE tasks SET proposal='范围已变化' WHERE id=?",(root["id"],))
        self.assertFalse(self.card(t)["canExecute"])
        self.assertFalse(self.card(t)["checked"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**args)

    def test_explicit_override_during_replan(self):
        root=self.approved("agy")
        changed=self.act("agy",root,"replan",text="执行人是 Codex，写入验收清单",steps=[step()])
        self.assertEqual(self.child(changed)["owner"],"codex")
        self.assertEqual(changed["stage"],"consult")

    def test_room_read_only_or_removed_folder_stays_blocked(self):
        root,t=self.legacy(pause=True)
        old=self.args(t)
        with self.lib.connect(self.rid) as db:
            m=get(db,"room")
            m["readonly"]=[self.project]
            put(db,"room",m)
        self.assertIn("只读区域",self.card(t)["problem"])
        self.assertRaises(Problem,self.call,PANEL,"taskExecute",**old)
        self.roots["codex"].rmdir()
        self.assertIn("项目目录",self.card(t)["problem"])
        self.assertEqual(self.snap()["state"],"paused")

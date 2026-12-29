"""Synthetic handoffs, without native clients, live pairings or production data."""
from .support import *
from core import agenda, presence
from core.store import emit


def step(**overrides):
    return dict({"key":"draft","text":"整理材料","output":"清单","verification":"独立比对"},**overrides)


class HandoffTest(RoomTest):
    def assign(self, **options):
        parent=self.task("agy","整理独立材料",action="collaborate",steps=[step(preferred="agy",**options)])
        with self.lib.connect(self.rid,False) as db:
            return agenda.parts(db,parent["id"])[0]

    def submit(self,t,value="独立结论",**options):
        t=self.act(t["owner"],t,"start")
        return self.act(t["owner"],t,"submit",text=value,verification="可核对的第一手事实",**options)

    def test_eight_reviews_and_fifty_two_empty_continuations(self):
        # Prior conclusions exist after a real assess → rework. They stay deferred on resubmission.
        probes=leaks=empty=0
        rows_to_review=[]
        for n in range(8):
            value="未公开的判断"+str(n)
            t=self.submit(self.assign(key="first"),value)
            peer=opposite(t["owner"])
            t=self.act(peer,t,"assess",text="先核对了原文",verification="原始材料")
            t=self.act(peer,t,"rework",text="请补齐材料",verification="补证")
            t=self.submit(t,value)
            rows_to_review.append((peer,t,value))
            public=self.call(PANEL,"room_search",kind="result",task=t["id"])["events"]
            self.assertEqual(public[0]["text"],value)
            for query in ({"seq":public[0]["seq"]},{"query":value},{"task":t["id"],"versions":True,"offset":1}):
                leaks+=sum(e["kind"]=="result" for e in self.call(peer,"room_search",**query)["events"])
            self.assertNotIn(value,dumps(self.act(peer,t,"status")))
        peer=rows_to_review[0][0]
        self.assertTrue(all(p==peer for p,_,_ in rows_to_review))
        ctx=self.call(peer,"room_context")
        for n in range(52):
            page=ctx["nextPage"]
            ctx=self.call(peer,"room_context",**({"page":page} if page else {}))
            empty+=bool(page and ctx["nextPage"]==page and not ctx["included"])
            probes+=1
        self.assertEqual((probes,leaks,empty,ctx["nextPage"]==""),(52,0,0,True))
        self.assertEqual(ctx["deferred"],8)
        self.assertFalse(ctx["partial"])
        self.assertLess(ctx["through"],ctx["archivedThrough"])
        self.assertTrue(all(x["action"]=="assess" for x in ctx["next"]))
        for p,t,value in rows_to_review:
            read=self.act(p,t,"assess",text="独立意见",verification="我核对了原文")
            self.assertEqual(read["result"],value)
            self.assertIn(value,dumps(self.call(p,"room_search",task=t["id"],kind="result")))
        ctx=self.call(peer,"room_context")
        self.assertEqual(ctx["deferred"],0)
        self.assertIn("未公开的判断",ctx["brief"])

    def test_manual_review_remains_readable(self):
        t=self.task(owner="agy")
        t=self.act("agy",t,"start")
        self.act("agy",t,"submit",text="可见成果",verification="对照材料")
        ctx=self.call("codex","room_context",task=t["id"])
        self.assertIn("可见成果",ctx["brief"])
        self.assertNotIn("assess",ctx["brief"])

    def test_no_waiting_for_user_as_idle(self):
        uid=self.ids["agy"]
        self.assertEqual(presence.explicit_activity({"conversationId":uid,"state":"waiting_for_user",
                         "isRunning":False},"agy",uid),"user")
        self.assertEqual(presence.explicit_activity({"id":uid,"status":{"type":"waiting_for_user"}},"codex",uid),"user")


    def test_hidden_echo_old_cached_assessment_and_long_result(self):
        value="尚未核实的结论 "+("long text "*950)+"结束"
        first=self.submit(self.assign(),value)
        peer=opposite(first["owner"])
        t=self.act(peer,first,"assess",text="独立验算",verification="材料",requestId="old-judgement")
        self.assertIn(value,t["result"])
        t=self.act(peer,t,"rework",text="请补证",verification="依据")
        t=self.submit(t,"另一个结论")
        with self.lib.connect(self.rid) as db:
            seq=emit(db,t["owner"],"assistant","最终判断 "+value,origin="echo/1")
        self.assertFalse(self.call(peer,"room_search",seq=seq,offset=150,versions=True)["events"])
        replay=self.act(peer,first,"assess",text="独立验算",verification="材料",requestId="old-judgement")
        self.assertNotIn("尚未核实的结论",dumps(replay))
        self.assertNotIn("另一个结论",dumps(self.call(peer,"room_control",action="status")))
        ctx=self.call(peer,"room_context",task=t["id"])
        self.assertIn("第一手事实",ctx["brief"])
        self.assertNotIn("尚未核实的结论",ctx["brief"])
        self.assertNotIn("另一个结论",ctx["brief"])

    def test_readonly_identity_cue_scoped_and_once(self):
        from core.hooks import handle
        def before(tool,**args):
            return handle("codex","PreToolUse",{"session_id":self.ids["codex"],
                          "tool_name":"mcp__dual_room__"+tool,"tool_input":args},self.lib)
        self.assertFalse(before("room_pair",action="status",session=self.ids["agy"]))
        self.assertFalse(before("room_pair",action="code"))
        self.assertFalse(before("room_context",page="old"))
        self.assertFalse(before("room_context",room="different"))
        self.assertFalse(before("room_send",text="不应发送"))
        self.assertIn(self.refs["codex"],dumps(before("room_pair",action="status")))
        self.assertFalse(before("room_pair",action="status"))
        self.assertIn(self.refs["codex"],dumps(before("room_context")))
        self.assertFalse(before("room_context"))
        self.assertFalse(self.snap()["outbox"])

    def test_missing_rev_is_not_conflict(self):
        t=self.assign()
        with self.assertRaisesRegex(Problem,"缺少.*rev"):
            self.call(t["owner"],"room_task",action="start",task=t["id"])
        with self.assertRaisesRegex(Problem,"缺少.*rev"):
            self.call(t["owner"],"room_send",task=t["id"],text="询问")
        with self.assertRaisesRegex(Problem,"版本已变化"):
            self.call(t["owner"],"room_task",action="start",task=t["id"],rev=444)
        with self.assertRaisesRegex(Problem,"assign"):
            self.act("agy",t,"transfer",lead="codex")

    def test_no_switch_on_fixed_owner_unconfirmed_process_or_changed_file(self):
        t=self.assign(key="first")
        self.assertEqual(self.act(t["owner"],t,"block",cause="capability",text="工具不可用")["stage"],"blocked")
        t=self.assign()
        t=self.act(t["owner"],t,"start")
        self.assertEqual(self.act(t["owner"],t,"block",cause="failure",text="外部进程可能还在运行")["stage"],"blocked")
        t=self.assign()
        side=t["owner"]
        t=self.act(side,t,"start")
        self.call(side,"room_claim",action="claim",path="notes.md",task=t["id"],rev=t["rev"])
        (self.roots[side]/"notes.md").write_text("手改",encoding="utf-8")
        t=self.act(side,t,"block",cause="failure",text="本地组件损坏")
        self.assertEqual(t["stage"],"blocked")
        self.assertEqual(t["owner"],side)
        self.assertIn("notes.md",agenda.spec(t)["reason"])
        self.assertEqual((self.roots[side]/"notes.md").read_text(encoding="utf-8"),"手改")

    def test_explicit_role_and_dynamic_preference(self):
        self.call("codex","room_control",action="profile",load=8)
        pinned=self.assign(owner="codex")
        self.assertEqual(pinned["owner"],"codex")
        self.assertEqual(self.assign()["owner"],"agy")
        with self.assertRaises(Problem):
            self.act("agy",pinned,"assign",owner="agy")
        root=self.task("agy","你们共同完成，Codex 负责整理清单；反重力负责核对原文。",action="collaborate")
        with self.lib.connect(self.rid,False) as db:
            parts=agenda.parts(db,root["id"])
            self.assertEqual([t["owner"] for t in parts],["codex","agy"])
            self.assertEqual([agenda.spec(t)["fixed"] for t in parts],["codex","agy"])

    def missing(self):
        task=self.submit(self.assign(key="first"))
        with self.lib.connect(self.rid) as db:
            record=one(db,"SELECT * FROM outbox WHERE task=? AND reason='evidence'",task["id"])
            db.execute("DELETE FROM outbox WHERE id=?",(record["id"],))
        self.idle_for_delivery("codex")
        return task,record

    def test_only_absent_handoff_repaired_once_across_workers(self):
        from concurrent.futures import ThreadPoolExecutor
        from core.recovery import supplement
        task,r=self.missing()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=list(pool.map(lambda _:supplement(self.lib,self.rid),range(2)))
        self.assertEqual(sum(len(x) for x in jobs),1)
        restored=[n for n in self.snap()["outbox"] if n["seq"]==r["seq"]]
        self.assertEqual(len(restored),1)
        self.assertEqual(restored[0]["target"],"codex")
        for state in ("waiting","sending","queued","received","uncertain","expired","fetched"):
            with self.lib.connect(self.rid) as db:
                db.execute("UPDATE outbox SET state=? WHERE seq=?",(state,r["seq"]))
                self.assertEqual(1,scalar(db,"SELECT count(*) FROM outbox WHERE seq=?",r["seq"]))
            self.assertFalse(supplement(self.lib,self.rid))
        with self.lib.connect(self.rid) as db:
            db.execute("DELETE FROM outbox WHERE seq=?",(r["seq"],))
        self.assertFalse(supplement(Library(),self.rid))
        self.assertEqual(self.act("codex",task,"status")["rev"],task["rev"])

    def test_no_repair_when_unsafe(self):
        from core.recovery import supplement
        from core.presence import observe
        task,r=self.missing()
        for key,value in (("solo:codex",True),("pendingEdit",{"key":"draft"}),
                          ("nativeWake:codex",{"epoch":self.epoch,"id":"pending"}),
                          ("probeResult:codex",{"epoch":self.epoch,"result":"mismatch"})):
            with self.lib.connect(self.rid) as db:
                put(db,key,value)
            self.assertFalse(supplement(self.lib,self.rid),key)
            with self.lib.connect(self.rid) as db:
                put(db,key,{})
        with self.lib.connect(self.rid) as db:
            observe(db,"codex","user","test")
        self.assertFalse(supplement(self.lib,self.rid))
        self.idle_for_delivery("codex")
        ctx=self.call("codex","room_context")
        self.assertIn(r["seq"],ctx["included"])
        self.assertFalse(supplement(self.lib,self.rid))
        self.call(PANEL,"room_control",action="pause")
        self.assertFalse(supplement(self.lib,self.rid))

    def test_approval_keeps_the_seen_owners_through_load_and_model_changes(self):
        main=self.task("agy","先核对方案",complex=True,action="collaborate",
                       steps=[step(key="one",preferred="agy",requires=["web"]),
                              step(key="two",preferred="codex",after=["one"])])
        a=self.act("agy",main,"opinion",text="第一份意见")
        a=self.act("codex",a,"opinion",text="第二份意见")
        a=self.act("agy",a,"propose",text="沿用两步分工",verification="核验",
                   cost="原预算",risks="无",differences="无")
        def children():
            with self.lib.connect(self.rid,False) as db:
                return {agenda.spec(t)["key"]:t for t in agenda.parts(db,main["id"])}
        planned=children()
        self.assertEqual(planned["one"]["owner"],"agy")
        self.call("codex","room_control",action="profile",web=True)
        self.call("agy","room_control",action="profile",model="m1",web=True,load=9)
        self.act(PANEL,a,"approve")
        first=children()["one"]
        self.assertEqual(first["owner"],"agy")
        self.call("agy","room_control",action="profile",model="m2")
        self.assertRaises(Problem,self.act,"agy",first,"start")
        self.assertEqual(children()["one"]["stage"],"checking")
        self.call("agy","room_control",action="profile",model="m2",web=True)
        t=self.submit(children()["one"])
        self.call("codex","room_control",action="profile",load=9)
        t=self.act("codex",t,"assess",text="核对原文",verification="原文")
        self.act("codex",t,"accept",text="确认",verification="依据")
        self.assertEqual(children()["two"]["owner"],planned["two"]["owner"])

    def test_late_native_ack_after_pause(self):
        from core.delivery import deliver
        from core.history import accept
        msg=self.call(PANEL,"room_send",text="只核对一条原消息",to="codex")
        self.idle_for_delivery("codex")
        def delayed(*args,**kwargs):
            self.call(PANEL,"room_control",action="pause")
            return "queued","过期后到达"
        result=deliver(self.lib,self.rid,"codex",send=delayed)
        self.assertEqual(result["state"],"expired")
        with self.lib.connect(self.rid) as db:
            self.assertFalse(accept(db,"codex",msg["notices"][0],receipt=True))
            self.assertFalse(scalar(db,"SELECT 1 FROM events WHERE text='过期后到达'"))
        self.assertRaises(Problem,self.call,"codex","room_context")

    def test_same_root_is_not_an_identity(self):
        other_ids={s:str(uuid.uuid4()) for s in SIDES}
        other=self.lib.pair({**self.opts,**other_ids,"name":"同目录的另一项工作"})
        with self.lib.connect(other["id"],False) as db:
            ref=scalar(db,"SELECT ref FROM peers WHERE side='codex'")
            epoch=get(db,"room")["epoch"]
        wrong={"room":other["id"],"ref":ref,"epoch":epoch,"text":"禁止串发"}
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_send",wrong,host_session=self.ids["codex"])
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",wrong,host_session=self.ids["codex"])
        with self.lib.connect(other["id"],False) as db:
            self.assertFalse(scalar(db,"SELECT 1 FROM outbox"))
        self.assertFalse(self.snap()["outbox"])

    def test_retired_identity_and_no_authority_no_supplement(self):
        from core.recovery import supplement
        _,r=self.missing()
        with self.lib.connect(self.rid) as db:
            meta=get(db,"room")
            put(db,"room",{**meta,"access":{"codex":"chat","agy":"edit"}})
        self.assertFalse(supplement(self.lib,self.rid))
        with self.lib.connect(self.rid) as db:
            put(db,"room",meta)
            db.execute("UPDATE peers SET session=? WHERE side='agy'",(str(uuid.uuid4()),))
        self.assertFalse(supplement(self.lib,self.rid))
        self.assertRaises(Problem,self.call,"codex","room_send",text="不得派单")
        self.assertFalse(self.snap()["outbox"])

    def test_busy_repair_merges_and_uncertain_never_replays(self):
        from core.recovery import supplement
        from core.delivery import deliver
        _,r=self.missing()
        with self.lib.connect(self.rid) as db:
            presence.observe(db,"codex","busy","test")
        with patch("core.adapters.send_native") as sender:
            self.assertEqual(len(supplement(self.lib,self.rid)),1)
            self.assertIsNone(deliver(self.lib,self.rid,"codex",send=sender))
            self.assertIn(r["seq"],self.call("codex","room_context")["included"])
            self.idle_for_delivery("codex")
            self.assertIsNone(deliver(self.lib,self.rid,"codex",send=sender))
            sender.assert_not_called()
        self.assertFalse(supplement(self.lib,self.rid))

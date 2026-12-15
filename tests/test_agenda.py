from .support import *
from core import agenda, hooks, intent
from core.files import digest
from core.history import ingest
from core.context import checkpoint
from core.delivery import deliver


def node(key="a",after=None,**kwargs):
    return {"key":key,"text":"整理"+key,"output":"可验证材料","verification":"核对原始资料",
            "after":after or [],**kwargs}


class IntentTest(RoomTest):
    def test_commands(self):
        for text,kind,mode in [
            ("你们两个协作完成","team",""),("你们共同研究一下","team",""),
            ("先商量好方案给我看","team","always"),("不用先给方案，直接做","team","off"),
            ("你们共同完成，先调查可行性，给我方案。","team","always"),
            ("你们共同完成，不用先给方案，直接执行。","team","off"),
            ("让另一边检查一下","review",""),("你们继续之前的工作","resume",""),
            ("这次你自己完成","solo",""),("你们俩一起把论文核对好","team",""),
            ("Codex 和 Antigravity 自主分工","team",""),("please work together on the report","team","")]:
            with self.subTest(text=text):
                self.assertEqual(intent.parse(text),{"intent":kind,"mode":mode})

    def test_false_positives(self):
        for text in ["“你们两个协作完成”","举个例子你们两个协作完成","如何让他们协作完成",
                     "别叫另一边检查","取消共同研究","请不要让他们协作完成","不用你们一起做，你自己搞定",
                     "你们不能协作完成","我上次说你们俩一起做","你们共同完成可以吗",
                     "请改这份文档","说明文字 ‘双方自主分工’","用户：你们共同完成",
                     "标题\n> 你们共同完成","请翻译你们一起做","历史记录中写着让另一边检查",
                     "如果我直接说让他们协作完成，他们知道如何分工吗",
                     "\x60\x60\x60text\n你们共同完成\n\x60\x60\x60","[CDA4:abc]双方合作",
                     "Don't work together","把「你们两个协作完成」写得更清楚"]:
            with self.subTest(text=text):
                self.assertIn(intent.parse(text).get("intent"),(None,"solo"))

    def test_only_live_hooks_and_idempotence(self):
        raw="你们一起做论文大修"
        with self.lib.connect(self.rid) as db:
            ingest(db,"codex",("user",raw,"msg/1",now()))
        self.assertFalse(self.snap()["tasks"])
        payload={"prompt":raw,"session_id":self.ids["codex"],"turn_id":"turn1"}
        self.assertEqual(hooks.handle("codex","UserPromptSubmit",{**payload,"session_id":str(uuid.uuid4())},self.lib),{})
        value=hooks.handle("codex","UserPromptSubmit",payload,self.lib)
        self.assertIn("已登记自主协作",dumps(value))
        self.assertNotIn(raw,dumps(value))
        hooks.handle("codex","UserPromptSubmit",payload,self.lib)
        self.call("codex","room_task",action="collaborate",text=raw)
        self.assertEqual(len(self.snap()["outbox"]),1)
        self.assertEqual(len([x for x in self.snap()["tasks"] if not x["parent"]]),1)
        self.assertEqual(self.snap()["outbox"][0]["target"],"agy")
        self.call(PANEL,"room_control",action="pause")
        self.assertEqual(hooks.handle("codex","UserPromptSubmit",payload,self.lib),{})

    def test_agy_live_and_reverse_lead(self):
        for i in range(4):
            hooks.handle("agy","PreInvocation",{"conversationId":self.ids["agy"],"invocationNum":i,
                         "lastUserInput":"<USER_REQUEST>让另一边检查一下</USER_REQUEST>"},self.lib)
        t=[t for t in self.snap()["tasks"] if t["parent"]]
        self.assertEqual([(x["lead"],x["owner"]) for x in t],[("agy","codex")])
        self.assertEqual([x["target"] for x in self.snap()["outbox"]],["codex"])
        hooks.handle("agy","PreInvocation",{"conversationId":self.ids["agy"],"lastUserInput":"你们继续之前的工作"},self.lib)
        self.assertEqual(len(self.snap()["outbox"]),1)

    def test_solo(self):
        self.call(PANEL,"room_control",action="mode",mode="always")
        self.call(PANEL,"room_send",text="这次你自己完成论文大修",to="both")
        self.assertEqual([x["target"] for x in self.snap()["outbox"]],["codex"])
        self.assertFalse(self.snap()["tasks"])


class GraphTest(RoomTest):
    def begin(self,text="你们两个协作完成，自主分工",actor="codex",**a):
        return self.call(actor,"room_task",action="collaborate",text=text,**a)

    def item(self,key):
        return next(x for x in self.snap()["tasks"] if x["stage"]!="cancelled" and
                    (x["id"]==key or agenda.spec(x).get("key")==key))

    def result(self,t,value="已完成的结论"):
        t=self.act(t["owner"],t,"start")
        return self.call(t["owner"],"room_report",action="submit",text=value,verification="表一第 3 行原始值",
                         task=t["id"],rev=t["rev"])

    def compare(self,t,decision="accept"):
        reviewer=opposite(t["owner"])
        t=self.act(reviewer,t,"assess",text="独立验算",verification="重算")
        return self.act(reviewer,t,decision,text="通过" if decision=="accept" else "修正单位",verification="对照原始数据")

    def test_graph_validation(self):
        for plan in [[node("a",["a"])],[node("a",["b"]),node("b",["a"])],[node("a",["unknown"])],
                     [node(),node()],[],[node(requires=["unknown"])]]:
            self.assertRaises(Problem,self.begin,steps=plan)
        self.assertFalse(self.snap()["tasks"])

    def test_auto_consult_override_and_first_approval(self):
        self.call(PANEL,"room_control",action="mode",mode="off")
        main=self.call(PANEL,"room_send",to="agy",text="你们共同完成，先调查可行性，给我方案。")
        self.assertEqual((main["stage"],main["lead"]),("consult","agy"))
        self.assertEqual(self.item("work")["stage"],"waiting")
        self.assertRaises(Problem,self.act,"agy",self.item("work"),"start")
        self.act("codex",main,"opinion",text="独立意见甲")
        self.assertFalse(self.call("agy","room_control",action="status")["opinions"])
        main=self.act("agy",main,"opinion",text="独立意见乙")
        main=self.act("agy",main,"decompose",steps=[node(),node("b",["a"])])
        main=self.act("agy",main,"propose",text="统一计划",verification="验收证据",cost="已有预算",risks="无",differences="分工")
        self.assertRaises(Problem,self.act,"codex",main,"approve")
        self.assertEqual(self.item("a")["stage"],"waiting")
        main=self.act(PANEL,main,"approve")
        self.assertEqual(self.item("a")["stage"],"assigned")
        self.assertEqual(self.item("b")["stage"],"waiting")
        self.assertEqual(self.snap()["mode"],"off")
        self.assertEqual(self.snap()["lead"],"codex")
        self.call(PANEL,"room_control",action="mode",mode="always")
        self.assertEqual(self.begin("你们共同完成，不用先给方案，直接执行论文大修。")["stage"],"running")
        self.assertEqual(self.begin("你们共同完成论文大修")["stage"],"consult")
        self.assertEqual(self.begin("你们协作完成，直接做",scopeChange=True)["stage"],"consult")

    def test_parallel_gate_and_final(self):
        main=self.begin(steps=[node("a"),node("b"),node("c",["a","b"])])
        a,b,c=(self.item(k) for k in ("a","b","c"))
        self.assertNotEqual(a["owner"],b["owner"])
        self.assertEqual(c["stage"],"waiting")
        self.assertRaises(Problem,self.act,c["owner"],c,"start")
        self.assertRaises(Problem,self.act,PANEL,c,"retry")
        self.assertRaises(Problem,self.act,main["lead"],main,"start")
        self.compare(self.result(a))
        self.assertEqual(self.item("c")["stage"],"waiting")
        t=self.result(b)
        self.assertRaises(Problem,self.act,opposite(b["owner"]),t,"accept",text="同意",verification="检查通过")
        self.assertRaises(Problem,self.act,b["owner"],t,"assess",text="同意",verification="检查通过")
        self.compare(t)
        self.assertEqual(self.item("c")["stage"],"assigned")
        self.compare(self.result(self.item("c")))
        main=self.item(main["id"])
        self.assertEqual((main["stage"],main["owner"]),("assigned","codex"))
        result=self.compare(self.result(main,"汇总报告"))
        self.assertEqual(result["stage"],"accepted")
        self.assertEqual(next(e["text"] for e in self.snap()["events"] if e["kind"]=="final"),"汇总报告")

    def test_independent_review(self):
        self.begin()
        t=self.result(self.item("work"),"待揭晓的结论")
        peer=opposite(t["owner"])
        for value in [self.act(peer,t,"status"),self.call(peer,"room_control",action="status"),
                      self.call(peer,"room_context",task=t["id"]),self.call(peer,"room_search",task=t["id"])]:
            self.assertNotIn("待揭晓的结论",dumps(value))
        t=self.act(peer,t,"assess",text="独立意见",verification="核对了记录")
        self.assertIn("待揭晓的结论",t["result"])
        self.assertRaises(Problem,self.act,peer,t,"accept",text="通过")

    def test_rework_limit(self):
        self.begin()
        for i in range(3):
            t=self.compare(self.result(self.item("work")),"rework")
        self.assertEqual(t["stage"],"decision")
        self.assertEqual(len(agenda.spec(t)["reviews"]),3)
        self.assertRaises(Problem,self.act,t["lead"],t,"assign",owner="agy")
        self.assertRaises(Problem,self.act,t["lead"],t,"retry")
        self.assertEqual(self.act(PANEL,t,"retry")["stage"],"assigned")

    def test_capability_gate_and_switch(self):
        self.begin(steps=[node(requires=["web","vision","tool:reader","env:python","write"])])
        t=self.item("a")
        self.assertEqual(t["stage"],"checking")
        self.assertRaises(Problem,self.act,t["owner"],t,"start")
        self.call("agy","room_control",action="profile",model="x",effort="persistent",
                  tools=["reader"],environments=["python"],web=True,vision=True,write="workspace-write")
        t=self.item("a")
        self.assertEqual((t["stage"],t["owner"]),("assigned","agy"))
        self.call("agy","room_control",action="profile",model="other")
        self.assertRaises(Problem,self.act,"agy",t,"start")
        self.assertRaises(Problem,self.call,"agy","room_claim",action="claim",task=t["id"],rev=t["rev"],path="main")

    def test_load_and_skills_over_default(self):
        self.call("codex","room_control",action="profile",load=3)
        self.call("agy","room_control",action="profile",skills=["paper-writer"])
        self.begin(steps=[node(preferred="codex",skills=["paper-writer"])])
        self.assertEqual(self.item("a")["owner"],"agy")

    def test_handover_revokes_lease(self):
        self.begin()
        t=self.item("work")
        self.act("codex",t,"start")
        self.act("codex",t,"progress",text="已完成初步对照")
        args={"task":t["id"],"rev":t["rev"],"path":"abc.txt"}
        self.call("codex","room_claim",action="claim",**args)
        other=self.act("codex",t,"block",cause="failure",text="本地组件不可用")
        self.assertEqual((other["stage"],other["owner"]),("assigned","agy"))
        record=agenda.spec(other)["transfers"][0]
        self.assertTrue(record["automatic"])
        self.assertIn("已完成初步对照",dumps(record))
        self.assertEqual(record["files"][0]["path"],"abc.txt")
        self.assertRaises(Problem,self.call,"codex","room_claim",action="renew",**args)
        self.assertRaises(Problem,self.act,"codex",t,"submit",text="旧版",verification="无")
        self.assertEqual(self.act("agy",other,"block",text="依赖仍不可用")["stage"],"blocked")

    def test_delay_is_not_failure(self):
        self.begin()
        t=self.item("work")
        first=self.act("codex",t,"support",text="请查阅资料")
        self.assertRaises(Problem,self.act,"codex",t,"support",text="重复请求")
        self.idle_for_delivery("agy")
        delivered=deliver(self.lib,self.rid,"agy",sidecar=True,send=lambda *a,**kw:("queued","等待"))
        self.assertEqual(delivered["state"],"queued")
        self.assertEqual(self.item("work")["owner"],"codex")
        self.assertRaises(Problem,self.act,"codex",t,"block",cause="slow",text="慢")
        stopped=self.act("codex",t,"block",text="等待消息")
        self.assertEqual((stopped["stage"],stopped["owner"]),("blocked","codex"))

    def test_change_control_and_manual_takeover(self):
        t=self.begin()
        child=self.item("work")
        self.act("codex",child,"start")
        t=self.act(PANEL,t,"takeover")
        self.assertEqual(self.call("agy","room_control",action="status")["next"],[])
        self.assertRaises(Problem,self.act,"codex",child,"progress",text="旧版")
        self.assertRaises(Problem,self.act,"codex",t,"retry")
        t=self.act(PANEL,t,"retry")
        self.assertTrue(self.call("codex","room_context",recover=True)["next"])
        replanned=self.act(PANEL,t,"replan",text="预算变化")
        self.assertEqual(replanned["stage"],"consult")
        self.assertRaises(Problem,self.act,"codex",child,"start")
        self.assertTrue(all(c["stage"] in ("cancelled","waiting") for c in self.snap()["tasks"] if c["parent"]))

    def test_recover_after_pause_and_compaction(self):
        main=self.begin("你们两个协作完成，自主分工",steps=[node("a",preferred="agy")])
        t=self.item("a")
        self.act("agy",t,"start")
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.lib=Library()
        self.call(PANEL,"room_control",action="resume")
        self.assertRaises(Problem,self.act,"agy",t,"submit",text="旧版提交",verification="无")
        self.assertEqual(len([o for o in self.snap()["outbox"] if o["state"]=="waiting"]),1)
        hooks.handle("codex","PostCompact",{"session_id":self.ids["codex"]},self.lib)
        self.assertTrue(self.call("codex","room_context")["recover"])
        self.assertTrue((self.lib.path(self.rid)/"checkpoints/latest.json").is_file())
        self.assertEqual(self.call("agy","room_context",recover=True)["next"][0]["action"],"submit")

    def test_replication_protocol(self):
        self.begin("你们两个协作完成这篇论文的复现，自主分工，不用先给方案，直接执行")
        method=self.item("method")
        env=self.item("env")
        self.assertNotEqual(method["owner"],env["owner"])
        self.assertEqual(self.item("run")["stage"],"waiting")
        self.compare(self.result(method))
        self.compare(self.result(env))
        self.assertEqual(self.item("run")["stage"],"checking")
        self.call("agy","room_control",action="profile",environment=True)
        self.assertEqual(self.item("run")["owner"],"agy")
        self.compare(self.result(self.item("run")))
        self.assertEqual(self.item("audit")["stage"],"assigned")

    def test_declared_files_only(self):
        self.call(PANEL,"configureRoots",confirm=True,agyRoot=str(self.roots["agy"]),
                  codexRoot=str(self.roots["codex"]),handoff="draft",deliverables=["result.txt"])
        self.refresh()
        t=self.task()
        for name in ("result.txt","secret.txt"):
            a=dict(task=t["id"],rev=t["rev"],path=name)
            lease=self.call("agy","room_claim",action="claim",**a)
            self.assertTrue(lease["requireDraft"])
            draft=Path(lease["draft"])
            draft.parent.mkdir(parents=True,exist_ok=True)
            draft.write_text("ok")
            params={**a,"action":"commit","draft":True,"hash":digest(draft),"sync":True,"base":"-"}
            if name=="result.txt":
                self.call("agy","room_claim",**params)
                self.assertEqual((self.roots["codex"]/name).read_text(),"ok")
            else:
                self.assertRaises(Problem,self.call,"agy","room_claim",**params)
                self.assertFalse((self.roots["codex"]/name).exists())


class WakeTest(RoomTest):
    def queue(self):
        from core.delivery import recover_queue
        self.task("agy")
        self.idle_for_delivery("codex")
        t=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:("queued","已排队，宿主未确认唤醒"))
        with self.lib.connect(self.rid) as db:
            put(db,"resume:"+t["id"],{"due":now()-1,"tried":False})
        return t

    def test_only_resume_once(self):
        from core.delivery import recover_queue
        from contextlib import contextmanager
        log=[]
        peer=self.ids["codex"]
        root=str(self.roots["codex"])
        class RPC:
            def call(self,method,**kwargs):
                log.append((method,kwargs))
                return {"thread":{"id":peer,"cwd":root,"ephemeral":False,"status":{"type":"active" if len(log)==3 else "idle"}}}
        @contextmanager
        def api(timeout):
            yield RPC()
        self.queue()
        self.assertEqual(recover_queue(self.lib,self.rid,rpc_server=api,sleep=lambda _:None),1)
        self.assertIsNone(recover_queue(self.lib,self.rid,rpc_server=api,sleep=lambda _:None))
        self.assertEqual([m for m,_ in log],["thread/read","thread/resume","thread/read","thread/read"])
        self.assertEqual(log[1][1],{"threadId":peer,"excludeTurns":True})
        self.assertEqual(self.snap()["outbox"][0]["tries"],1)

    def test_ignore_acknowledged_paused_unbound(self):
        from core.delivery import recover_queue
        notice=self.queue()
        self.call("codex","room_context",notice=notice["id"])
        self.assertIsNone(recover_queue(self.lib,self.rid,rpc_server=self.fail))
        self.queue()
        self.call("panel","room_control",action="pause")
        self.assertIsNone(recover_queue(self.lib,self.rid,rpc_server=self.fail))
        self.refresh()
        self.call("panel","room_control",action="unbind")
        self.assertIsNone(recover_queue(self.lib,self.rid,rpc_server=self.fail))

    def test_no_resume_on_wrong_cwd(self):
        from core.delivery import recover_queue
        from unittest.mock import MagicMock
        self.queue()
        api=MagicMock()
        call=api.return_value.__enter__.return_value.call
        call.return_value={"thread":{"id":self.ids["codex"],"cwd":str(self.roots["agy"])}}
        recover_queue(self.lib,self.rid,rpc_server=api,sleep=lambda _:None)
        self.assertEqual(call.call_count,1)
        self.assertEqual(call.call_args.args[0],"thread/read")
        self.assertIn("工作区",self.snap()["outbox"][0]["detail"])


class BindingTest(RoomTest):
    def test_can_restore_verified_current_only(self):
        ctx=dispatch(self.lib,"codex","room_context",{},host_session=self.ids["codex"])
        self.assertEqual(ctx["room"],self.rid)
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",{},host_session=self.ids["agy"])
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",{})
        self.call(PANEL,"room_control",action="pause")
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",{},host_session=self.ids["codex"])

    def test_first_action_and_subject(self):
        for text in ("你们一起完成翻译","你们协作核对这篇论文的引用","你们协作编写测试用例"):
            self.assertEqual(intent.parse(text)["intent"],"team")
        value=self.call("codex","room_task",action="collaborate",text="双方一起整理材料")
        self.assertEqual(value["next"][0]["action"],"start")
        self.assertEqual(value["next"][0]["main"],value["id"])

    def test_distinct_investigators(self):
        self.call("codex","room_control",action="profile",load=9)
        self.call("codex","room_task",action="collaborate",text="你们共同研究一下，直接做")
        self.assertEqual({t["owner"] for t in self.snap()["tasks"] if t["parent"]},set(SIDES))

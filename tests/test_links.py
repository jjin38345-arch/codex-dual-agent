"""Synthetic plugin endpoints. Tests do not attach to a user's conversations."""
from .support import *
from .test_history import add,msg
from core import links, presence, pairing
from core.host import LocalServer, host_file, runtime_call
from core.hooks import handle
from core.delivery import deliver, take, enqueue, outstanding
from core.store import emit
from core import __version__
from unittest.mock import Mock
import http.client
import threading
import time


class Handshake(RoomTest):
    def setUp(self):
        super().setUp()
        self.hub=links.Broker()
        self.key=links.bindings(self.lib,"codex")[0]

    def request(self,args):
        return self.hub.handle({"version":__version__,**args})

    def beat(self,side,session=None):
        return links.beat(self.lib,side,session,request=self.request)

    def view(self,key=None,op="view"):
        return self.request({"op":op,"keys":[key or self.key]})

    def dump(self):
        with self.lib.connect(self.rid,False) as db,database(self.lib.index,write=False) as ix:
            return (list(db.iterdump()),list(ix.iterdump()))

    def test_only_two_genuine_participants_no_chat_writes(self):
        before=self.dump()
        with patch("core.adapters.send_native") as send,patch("core.native.server") as rpc:
            self.assertFalse(self.view()["both"])
            self.assertEqual(self.beat("codex"),1)
            self.assertTrue(self.view()["codex"])
            self.assertFalse(self.view()["agy"])
            self.assertFalse(self.view()["both"])
            self.assertEqual(self.beat("codex"),0)
            self.assertEqual(self.beat("agy"),1)
            result=self.view()
            self.assertTrue(result["both"])
            self.assertGreater(result["confirmedAt"],0)
            send.assert_not_called()
            rpc.assert_not_called()
        self.assertEqual(before,self.dump())
        for key in [*self.ids.values(),*self.refs.values(),self.rid,self.key]:
            self.assertNotIn(key,dumps(result))
        for c in self.snap()["connection"]["channels"].values():
            self.assertFalse(c["contextCurrent"])

    def test_mismatch_in_chat_root_epoch_or_version_never_joins(self):
        self.beat("codex")
        self.assertEqual(self.beat("agy",str(uuid.uuid4())),0)
        self.assertFalse(self.view()["both"])
        self.assertRaises(Problem,self.request,{"op":"poll","keys":[self.key],"side":"agy","version":"other"})
        self.assertRaises(Problem,self.request,{"op":"poll","keys":[self.key],"side":"panel"})
        self.assertRaises(Problem,self.request,{"op":"view","keys":[self.rid]})
        index=pairing.registry(self.lib,self.rid)
        with self.lib.connect(self.rid,False) as db:
            meta=get(db,"room")
        for changed in ("codex","agy"):
            different=links.scope(self.lib,{**index,changed:str(uuid.uuid4())},meta)
            self.assertNotEqual(self.key,different)
        other=Library(self.base/"other")
        self.assertNotEqual(links.scope(other,index,meta),self.key)
        self.assertNotEqual(links.scope(self.lib,index,{**meta,"epoch":10}),self.key)
        self.assertFalse(self.view()["both"])

    def test_restart_and_stale_proof(self):
        with patch("core.links.time.monotonic",return_value=100):
            nonce=self.request({"op":"poll","keys":[self.key],"side":"codex"})[self.key]
            offer={"op":"ack","side":"codex","keys":[self.key],
                   "replies":{self.key:links.answer(self.key,"codex",nonce)}}
            self.assertEqual(self.request({**offer,"side":"agy"}),{})
            self.assertEqual(self.request(offer),{self.key:True})
            self.assertEqual(self.request(offer),{})
            self.beat("agy")
            self.assertTrue(self.view()["both"])
        with patch("core.links.time.monotonic",return_value=111):
            self.assertTrue(self.view(op="renew")["both"])
            self.assertFalse(self.request(offer))
            self.beat("agy")
        with patch("core.links.time.monotonic",return_value=129):
            self.assertFalse(self.view()["codex"])
            self.assertTrue(self.view()["agy"])
            self.assertFalse(self.view()["both"])
            self.beat("codex")
            self.assertFalse(self.view()["both"])
            self.beat("agy")
            self.assertTrue(self.view()["both"])
        self.hub=links.Broker()
        self.assertFalse(self.request(offer))
        self.assertFalse(self.view()["both"])

    def test_pause_retire_and_rebind(self):
        self.beat("codex")
        self.beat("agy")
        self.call("panel","room_control",action="pause")
        self.refresh()
        self.assertEqual(links.bindings(self.lib,"codex"),[])
        self.assertFalse(self.call("panel","pairLink")["link"]["both"])
        self.call("panel","room_control",action="resume")
        newkey=links.bindings(self.lib,"codex")[0]
        self.assertNotEqual(self.key,newkey)
        self.assertFalse(self.view(newkey)["both"])
        self.beat("agy")
        self.assertFalse(self.view(newkey)["both"])
        self.beat("codex")
        self.assertTrue(self.view(newkey)["both"])
        self.call("panel","room_control",action="unbind")
        self.assertFalse(links.bindings(self.lib,"agy"))

    def test_untrusted_pair_or_switching_store_stays_silent(self):
        atomic(self.lib.root/".switching","{}")
        self.assertEqual(self.beat("codex"),0)
        (self.lib.root/".switching").unlink()
        with database(self.lib.index) as db:
            db.execute("UPDATE rooms SET agy=? WHERE id=?",(str(uuid.uuid4()),self.rid))
        self.assertFalse(links.bindings(self.lib,"codex"))
        self.assertFalse(self.call("panel","pairLink")["bound"])

    def test_isolation_for_two_rooms_and_named_mcp(self):
        ids={s:str(uuid.uuid4()) for s in SIDES}
        self.lib.pair({**ids,"name":"另一个项目","confirm":True})
        self.assertEqual(len(links.bindings(self.lib,"agy")),2)
        second=links.bindings(self.lib,"codex",ids["codex"])[0]
        self.beat("codex",ids["codex"])
        self.beat("agy")
        self.assertTrue(self.view(second)["both"])
        self.assertFalse(self.view()["both"])
        self.assertFalse(self.view()["codex"])

    def test_authenticated_service_transport_and_no_new_mcp_tool(self):
        from core.mcp import tools
        before=self.dump()
        with LocalServer(self.lib) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                info={"port":srv.server_port,"secret":srv.secret,"version":__version__}
                atomic(host_file(self.lib),dumps(info))
                self.assertRaises(Problem,runtime_call,{**info,"secret":"wrong"},"/runtime/link",
                                  {"op":"view","keys":[self.key],"version":__version__})
                for side in SIDES:
                    self.assertEqual(links.beat(self.lib,side),1)
                with patch.dict(os.environ,{"CDA_OFFLINE":"0"}):
                    view=self.call("panel","pairLink")
                    self.assertTrue(view["link"]["both"])
                    self.assertTrue(self.snap()["connection"]["link"]["both"])
                    status=self.call("codex","room_pair",action="status")
                    self.assertTrue(status["pluginsOnline"])
                    self.assertEqual(status["contextCurrent"],{"codex":False,"agy":False})
                    self.assertNotIn(srv.secret,dumps(view))
                self.assertEqual(len(tools()),8)
                self.assertRaises(Problem,self.call,"codex","pairLink")
                self.assertEqual(before,self.dump())
            finally:
                srv.shutdown()
                thread.join(3)

    def test_missing_service_never_starts_a_client(self):
        with patch.dict(os.environ,{"CDA_OFFLINE":"0"}),patch("core.host.ensure_host") as start:
            self.assertFalse(self.call("panel","pairLink")["link"]["available"])
            self.assertEqual(links.beat(self.lib,"codex"),0)
            start.assert_not_called()

    def test_legacy_repair_pending_does_not_pollute_a_normal_turn(self):
        self.call("codex","room_context")
        with self.lib.connect(self.rid) as db:
            put(db,"repair:codex",{"state":"pending","epoch":self.epoch,"seq":0})
            put(db,"recover:codex",True)
        self.assertFalse(handle("codex","UserPromptSubmit",
                       {"session_id":self.ids["codex"],"prompt":"你好"},self.lib))
        self.assertFalse(self.call("panel","pairLink")["channels"]["codex"]["repair"])

    def test_no_reset_on_successive_healthy_repairs(self):
        add(agy_home()/"brain"/self.ids["agy"]/".system_generated/logs/transcript.jsonl",msg(1,"测试"))
        for s in SIDES:
            self.call(s,"room_context")
        def evidence():
            with self.lib.connect(self.rid,False) as db:
                return [get(db,k+":"+s) for s in SIDES for k in ("context","recover","hinted","repair")]
        before=evidence()
        state=self.snap()
        for _ in range(3):
            result=self.call("panel","pairRepair",proof=self.call("panel","pairCheck")["proof"],confirm=True)
            for ch in result["channels"].values():
                self.assertTrue(ch["contextCurrent"])
                self.assertNotIn(ch["repair"],("hinted","pending"))
        self.assertEqual(evidence(),before)
        after=self.snap()
        for key in ("outbox","tasks","decisions","files","epoch","seq"):
            self.assertEqual(state[key],after[key])
        self.assertFalse(handle("agy","PreInvocation",
                        {"conversationId":self.ids["agy"],"lastUserInput":"普通对话"},self.lib))
        self.assertFalse(handle("codex","UserPromptSubmit",
                        {"session_id":self.ids["codex"],"prompt":"普通对话"},self.lib))


class IdleChecks(RoomTest):
    def request(self,text="待交叉复核"):
        r=self.call("codex","room_send",reason="question",text=text)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET created=created-60")
        return r

    def run_probe(self,out):
        with patch("core.native.agy_api",return_value={"conversationId":self.ids["agy"],**out}) as rpc:
            presence.probe(self.lib,self.rid,"agy")
            return rpc.call_count

    def advance(self):
        with self.lib.connect(self.rid) as db:
            key="probeResult:agy"
            p=get(db,key,{})
            put(db,key,{**p,"next":now()-1})

    def test_unknown_ends_in_actionable_state_not_a_hidden_send(self):
        self.request()
        fake=Mock(return_value=("queued","ok"))
        for i in range(3):
            self.assertTrue(presence.due(self.lib,self.rid,"agy"))
            self.assertEqual(self.run_probe({}),1)
            self.assertEqual(self.run_probe({}),0)
            self.assertIsNone(deliver(self.lib,self.rid,"agy",sidecar=True,send=fake))
            c=self.call("panel","pairLink")["channels"]["agy"]
            self.assertEqual(c["checks"],i+1)
            self.assertEqual(c["needsIdle"],i==2)
            self.advance()
        self.assertEqual(self.run_probe({}),0)
        self.assertIn("核对待办",self.snap()["outbox"][0]["detail"])
        fake.assert_not_called()
        self.assertEqual(self.snap()["outbox"][0]["tries"],0)

    def test_automatic_idle_then_only_one_real_notification(self):
        self.request("第一次")
        self.request("第二次")
        self.assertEqual(self.run_probe({}),1)
        self.advance()
        self.assertEqual(self.run_probe({"isRunning":False}),1)
        self.assertFalse(presence.due(self.lib,self.rid,"agy"))
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.idle_for_delivery("agy")
        fake=Mock(return_value=("queued","ok"))
        for _ in range(4):
            deliver(self.lib,self.rid,"agy",sidecar=True,send=fake)
        fake.assert_called_once()
        notice=fake.call_args.args[2]
        self.assertNotIn("room_context",notice)
        self.assertNotIn("第一次",notice)
        self.assertIn("共享会话",notice)
        result=self.call("agy","room_context")
        self.assertEqual(len(result["notices"]),2)
        self.assertFalse(presence.due(self.lib,self.rid,"agy"))

    def test_fresh_hook_overrides_in_flight_probe(self):
        self.request()
        def fake(*args,**kwargs):
            with self.lib.connect(self.rid) as db:
                presence.observe(db,"agy","busy","hook")
            return {"conversationId":self.ids["agy"],"isRunning":False}
        with patch("core.native.agy_api",side_effect=fake):
            presence.probe(self.lib,self.rid,"agy")
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(presence.activity(db,"agy")[0],"busy")
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_cancel_or_receive_while_checking(self):
        self.request()
        def receive(*a,**kw):
            self.call("agy","room_context")
            return {"conversationId":self.ids["agy"],"state":"idle"}
        with patch("core.native.agy_api",side_effect=receive):
            presence.probe(self.lib,self.rid,"agy")
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertFalse(presence.due(self.lib,self.rid,"agy"))
        self.request("新工作")
        def pause(*a,**kw):
            self.call("panel","room_control",action="pause")
            return {"conversationId":self.ids["agy"],"state":"idle"}
        self.idle_for_delivery("agy")
        with self.lib.connect(self.rid) as db:
            put(db,"presence:agy",{})
        with patch("core.native.agy_api",side_effect=pause):
            presence.probe(self.lib,self.rid,"agy")
        self.assertEqual(self.snap()["state"],"paused")
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_no_background_probe_for_an_empty_or_busy_room(self):
        self.assertEqual(self.run_probe({}),0)
        self.request()
        with self.lib.connect(self.rid) as db:
            presence.observe(db,"agy","busy","hook")
        self.assertEqual(self.run_probe({}),0)
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_stale_probe_and_next_batch_are_independent(self):
        self.request()
        self.run_probe({})
        self.call("agy","room_context")
        self.request("请再核实")
        with self.lib.connect(self.rid) as db:
            put(db,"presence:agy",{})
        self.assertTrue(presence.due(self.lib,self.rid,"agy"))
        self.run_probe({})
        self.assertEqual(self.call("panel","pairLink")["channels"]["agy"]["checks"],1)

    def test_unknown_not_overridden_by_plugin_heartbeat(self):
        self.request()
        hub=links.Broker()
        for side in SIDES:
            links.beat(self.lib,side,request=lambda a:hub.handle({**a,"version":__version__}))
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertEqual(self.snap()["outbox"][0]["tries"],0)


class LocalQuestions(RoomTest):
    def test_panel_status_query_only(self):
        from core.intent import link_query
        s=self.snap()
        for text in ("是否成功配对","请检测配对","是否已配对？","已经配对了吗？","顺便简单测试下协作是否恢复",
                     "确认一下双端通信是否正常", "你们协作状态","检查一下连接"):
            with self.subTest(text=text):
                self.assertTrue(link_query(text))
                report=self.call("panel","room_send",text=text,to="both")
                self.assertTrue(report["pairReport"]["bound"])
        after=self.snap()
        for k in ("seq","outbox","tasks","events"):
            self.assertEqual(s[k],after[k])

    def test_task_and_quotation_not_intercepted(self):
        from core.intent import link_query
        for q in ("你们协作","双方协作","请测试数据恢复功能","一起完成模型对比","协作继续",
                  "不要检测配对","请复核连接结果","举例：是否成功配对","检测配对，再分析结果",
                  "协作是否恢复？顺便复核我的论文","请检查网络连接","hi","你们两个协作完成"):
            with self.subTest(q=q):
                self.assertFalse(link_query(q))
        actual=self.call("panel","room_send",text="请核对实验结果",to="both")
        self.assertEqual(len(actual["notices"]),2)

    def test_mcp_status_question_never_posts_or_acknowledges(self):
        self.call("agy","room_send",text="需要处理的复核",reason="question")
        start=self.snap()
        result=self.call("codex","room_send",text="顺便简单测试下协作是否恢复",reason="question")
        self.assertTrue(result["paired"] and result["local"])
        self.assertFalse(result["notices"])
        self.assertRaises(Problem,self.call,"codex","room_send",text="检测配对",reason="question",ref="invalid")
        self.assertRaises(Problem,self.call,"codex","room_send",text="检测配对",reason="question",epoch=self.epoch+1)
        after=self.snap()
        self.assertEqual(start["outbox"],after["outbox"])
        self.assertEqual(start["seq"],after["seq"])
        self.assertEqual(start["peers"],after["peers"])

    def test_check_during_task_does_not_take_receipts(self):
        self.call("agy","room_send",text="一条尚未阅读的请求",reason="question")
        before=self.snap()["outbox"]
        for side,event,fields in (("agy","PreInvocation",{"conversationId":self.ids["agy"],
                  "lastUserInput":"<USER_REQUEST>检测配对</USER_REQUEST>"}),
                ("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"顺便简单测试下协作是否恢复"})):
            cue=dumps(handle(side,event,fields,self.lib))
            self.assertIn("room_pair action=status",cue)
            self.assertNotIn("room_context",cue)
            self.assertEqual(self.snap()["outbox"],before)

    def test_repair_targets_only_the_real_waiting_side(self):
        self.call("agy","room_context")
        self.call("agy","room_send",text="需要确认一下",reason="question")
        report=self.call("panel","pairRepair",proof=self.call("panel","pairCheck")["proof"],confirm=True)
        self.assertTrue(report["channels"]["agy"]["contextCurrent"])
        self.assertFalse(report["channels"]["agy"]["repair"])
        self.assertEqual(report["channels"]["codex"]["repair"],"pending")
        self.assertFalse(handle("agy","PreInvocation",{"conversationId":self.ids["agy"],"lastUserInput":"你好"},self.lib))
        first=dumps(handle("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"继续"},self.lib))
        self.assertIn("room_context",first)
        self.call("panel","pairRepair",proof=self.call("panel","pairCheck")["proof"],confirm=True)
        self.assertFalse(handle("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"继续"},self.lib))

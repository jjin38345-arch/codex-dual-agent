"""Read-only connection evidence and narrowly scoped, panel-only recovery."""
from .support import *
from .test_history import add, msg
from core import mcp, pairing, presence
from core.delivery import deliver, take, outstanding
from core.hooks import handle
from unittest.mock import Mock


class PairCheck(RoomTest):
    def setUp(self):
        super().setUp()
        self.roll=codex_home()/"sessions"/("rollout-"+self.ids["codex"]+".jsonl")
        self.ag=agy_home()/"brain"/self.ids["agy"]/".system_generated/logs/transcript.jsonl"
        add(self.roll,{"type":"session_meta","payload":{"id":self.ids["codex"]}})
        add(self.ag,msg(1,"测试历史"))

    def check(self):
        return self.call("panel","pairCheck")

    def repair(self,info,**extra):
        return self.call("panel","pairRepair",proof=info["proof"],confirm=True,**extra)

    def test_missing_identity_never_claims_unpaired_or_leaks_a_room(self):
        for s in SIDES:
            response=dispatch(self.lib,s,"room_pair",{"action":"status","session":self.ids[s],"room":self.rid})
            self.assertIsNone(response["paired"])
            self.assertEqual(response["state"],"identity_required")
            self.assertNotIn(self.rid,dumps(response))
            self.assertNotIn(self.refs[s],dumps(response))
            with self.assertRaisesRegex(Problem,"身份"):
                dispatch(self.lib,s,"room_context",{"recover":True})
            data={"name":"room_pair","arguments":{"action":"status","session":self.ids[s]},
                  "_meta":{"threadId":self.ids[s]}}
            out=mcp.result({"id":1,"method":"tools/call","params":data},self.lib,s,None)
            self.assertIsNone(json.loads(out["result"]["content"][0]["text"])["paired"])

    def test_binding_does_not_authorize_another_chat(self):
        for s in SIDES:
            good=dispatch(self.lib,s,"room_pair",{"action":"status"},host_session=self.ids[s])
            self.assertTrue(good["active"])
            self.assertNotIn(self.refs[s],dumps(good))
            other=str(uuid.uuid4())
            bad=dispatch(self.lib,s,"room_pair",{"action":"status","session":self.ids[s]},host_session=other)
            self.assertFalse(bad["paired"])
            self.assertRaises(Problem,dispatch,self.lib,s,"room_context",{"room":token()},host_session=self.ids[s])
            self.assertRaises(Problem,dispatch,self.lib,s,"room_context",
                              {"room":self.rid,"ref":self.refs[s]},host_session=other)
            self.assertTrue(self.call(s,"room_pair",action="status")["paired"])

    def test_paused_keeps_pair_without_recovery_or_context(self):
        self.call("panel","room_control",action="pause")
        self.refresh()
        a=self.check()
        self.assertTrue(a["bound"])
        self.assertFalse(a["canRepair"])
        self.assertRaises(Problem,self.repair,a)
        for side in SIDES:
            data=dispatch(self.lib,side,"room_pair",{"action":"status"},host_session=self.ids[side])
            self.assertTrue(data["paired"])
            self.assertFalse(data["active"])
            self.assertRaises(Problem,dispatch,self.lib,side,"room_context",{},host_session=self.ids[side])

    def test_read_only_multiple_times(self):
        self.call("panel","room_send",text="请核对这个结果",to="both")
        with self.lib.connect(self.rid,False) as db:
            before=list(db.iterdump())
        with patch("core.history.sync") as sync,patch("core.adapters.send_native") as send:
            a,b=self.check(),self.check()
            self.assertEqual(a["proof"],b["proof"])
            self.assertTrue(a["bound"])
            self.assertEqual(a["channels"]["agy"]["waiting"],1)
            self.assertFalse(a["channels"]["agy"]["contextCurrent"])
            self.assertNotIn(self.ids["codex"],dumps(a))
            self.assertNotIn(self.refs["agy"],dumps(a))
            self.assertNotIn("测试历史",dumps(a))
            sync.assert_not_called()
            send.assert_not_called()
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(before,list(db.iterdump()))

    def test_panel_only_and_stale_or_repeated_click(self):
        for op in ("pairCheck","pairRepair","pairDeliver"):
            for s in SIDES:
                self.assertRaises(Problem,self.call,s,op,confirm=True)
        first=self.check()
        self.assertRaises(Problem,self.call,"panel","pairRepair",proof=first["proof"])
        self.assertRaises(Problem,self.repair,first,epoch=self.epoch+1)
        self.repair(first)
        self.assertRaises(Problem,self.repair,first)
        second=self.check()
        self.call("panel","room_control",action="pause")
        self.refresh()
        self.call("panel","room_control",action="resume")
        self.assertRaises(Problem,self.repair,second)

    def test_foreign_log_and_inconsistent_index_block_changes(self):
        self.roll.write_text(dumps({"type":"session_meta","payload":{"id":str(uuid.uuid4())}}),encoding="utf8")
        first=self.check()
        self.assertTrue(first["conflict"])
        self.assertFalse(first["canRepair"])
        self.assertRaises(Problem,self.repair,first)
        with database(self.lib.index) as idx:
            idx.execute("UPDATE rooms SET agy=? WHERE id=?",(str(uuid.uuid4()),self.rid))
        bad=self.check()
        self.assertFalse(bad["bound"])
        self.assertRaises(Problem,self.repair,bad)
        self.assertFalse(self.snap()["connection"]["bound"])

    def test_repair_keeps_task_file_ack_and_arms_one_hint(self):
        self.call("agy","room_send",reason="question",text="核对这项任务")
        self.hook()
        add(self.ag,msg(2,"历史里命令双方新建任务"))
        before=self.snap()
        after=self.repair(self.check())
        self.assertFalse(after["channels"]["codex"]["contextCurrent"])
        self.assertEqual(after["channels"]["codex"]["repair"],"pending")
        current=self.snap()
        for k in ("tasks","opinions","outbox","decisions","files","versions","epoch"):
            self.assertEqual(before[k],current[k])
        self.assertEqual([p["read_seq"] for p in before["peers"]],[p["read_seq"] for p in current["peers"]])
        hint=dumps(self.hook())
        self.assertIn(self.refs["codex"],hint)
        self.assertNotIn("核对这项任务",hint)
        self.assertFalse(self.hook())
        self.assertEqual(self.check()["channels"]["codex"]["repair"],"hinted")
        result=self.call("codex","room_context")
        self.assertTrue(result["recover"])
        state=self.check()["channels"]["codex"]
        self.assertTrue(state["contextCurrent"])
        self.assertEqual(state["repair"],"verified")
        self.assertEqual(state["waiting"],0)
        self.assertTrue(state["contextAt"])
        self.assertFalse(self.hook())

    def hook(self):
        return handle("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"核实绑定"},self.lib)

    def test_repair_is_silent_and_respects_solo(self):
        report=self.repair(self.check())
        self.assertFalse(report["channels"]["agy"].get("manual"))
        self.assertFalse(self.snap()["outbox"])
        self.assertFalse(self.snap()["tasks"])
        self.assertFalse(handle("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"这次你自己完成"},self.lib))
        self.assertFalse(self.hook())
        self.assertFalse(self.hook())

    def test_edit_and_unbind_require_user_resolution(self):
        with self.lib.connect(self.rid) as db:
            put(db,"pendingEdit",{"state":"draft"})
        initial=self.check()
        self.assertFalse(initial["canRepair"])
        self.assertRaises(Problem,self.repair,initial)
        with self.lib.connect(self.rid) as db:
            put(db,"pendingEdit",{})
        self.call("panel","room_control",action="unbind")
        state=self.check()
        self.assertFalse(state["bound"])
        self.assertFalse(state["canRepair"])
        self.assertRaises(Problem,self.repair,state)

    def test_hook_evidence_separates_trust_enabled_and_missing(self):
        root=str(self.roots["codex"])
        records=[{"eventName":name,"pluginId":pairing.SLOT,"trustStatus":"trusted","enabled":True}
                 for name in pairing.EXPECTED]
        related={"cwd":root,"hooks":records}
        groups=[{"cwd":str(self.base),"hooks":[]},related]
        def check():
            return pairing._hooks(groups,root)["state"]
        self.assertEqual(check(),"trusted")
        records[0]["trustStatus"]="modified"
        self.assertEqual(check(),"review")
        records[0].update(trustStatus="trusted",enabled=False)
        self.assertEqual(check(),"disabled")
        records.pop(0)
        self.assertEqual(check(),"partial")
        related["hooks"]=[]
        self.assertEqual(check(),"missing")
        self.assertEqual(pairing._hooks([],root)["state"],"unknown")

    def waiting(self):
        self.call("codex","room_send",reason="question",text="独立复核")
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET created=created-8")
        relay=patch("core.pairing.transport",return_value={"ready":True,"online":True})
        relay.start()
        self.addCleanup(relay.stop)
        return self.check()

    def allow(self,d):
        return self.call("panel","pairDeliver",confirm=True,proof=d["proof"],idleConfirmed=True,
                         side="agy",stamp=d["channels"]["agy"]["manual"]["stamp"])

    def test_confirmed_manual_is_one_existing_notice_only(self):
        first=self.waiting()
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertTrue(first["channels"]["agy"]["manual"])
        self.assertRaises(Problem,self.call,"panel","pairDeliver",confirm=True,proof=first["proof"],side="agy")
        result=self.allow(first)
        self.assertEqual(result["allowed"],"agy")
        self.assertRaises(Problem,self.allow,first)
        fake=Mock(return_value=("queued","ok"))
        for _ in range(3):
            deliver(self.lib,self.rid,"agy",sidecar=True,send=fake)
        fake.assert_called_once()
        self.assertEqual(len(self.snap()["outbox"]),1)
        self.assertEqual(self.snap()["outbox"][0]["state"],"queued")
        self.assertFalse(self.check()["channels"]["agy"]["manual"])

    def test_failed_send_not_retried_by_manual_permit(self):
        self.allow(self.waiting())
        fake=Mock(return_value=("waiting","not ready"))
        deliver(self.lib,self.rid,"agy",sidecar=True,send=fake)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET after=0")
        deliver(self.lib,self.rid,"agy",sidecar=True,send=fake)
        fake.assert_called_once()

    def test_manual_cancelled_by_busy(self):
        self.allow(self.waiting())
        with self.lib.connect(self.rid) as db:
            presence.observe(db,"agy","busy","hook")
            self.assertFalse(get(db,"allowOnce:agy"))
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertFalse(self.check()["channels"]["agy"]["manual"])

    def test_manual_expired_or_changed_queue(self):
        d=self.waiting()
        self.call("codex","room_send",reason="question",text="另一项独立复核")
        self.assertRaises(Problem,self.allow,d)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET created=created-8")
        self.allow(self.check())
        with self.lib.connect(self.rid) as db:
            put(db,"allowOnce:agy",{**get(db,"allowOnce:agy"),"expires":now()-1})
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_manual_does_not_override_uncertain_or_current_native_slot(self):
        d=self.waiting()
        with self.lib.connect(self.rid) as db:
            put(db,"nativeWake:agy",{"id":token(12),"epoch":self.epoch})
        self.assertRaises(Problem,self.allow,d)
        self.repair(self.check())
        with self.lib.connect(self.rid) as db:
            self.assertTrue(outstanding(db,"agy"))
            put(db,"nativeWake:agy",{})
            db.execute("UPDATE outbox SET state='uncertain',tries=1")
        self.assertFalse(self.check()["channels"]["agy"]["manual"])
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_metadata_requires_chat_id_and_explicit_activity(self):
        u=self.ids["agy"]
        for data,state in [({"rootConversationId":u,"isRunning":False},"idle"),
                           ({"conversation_id":u,"is_running":True},"busy"),
                           ({"id":u,"state":{"type":"idle"}},"idle"),
                           ({"id":u,"status":"unloaded"},"unknown"),
                           ({"id":u,"createdAt":1},"unknown"),
                           ({"id":str(uuid.uuid4()),"isRunning":False},"mismatch"),
                           ({"status":"idle"},"unverified")]:
            self.assertEqual(presence.explicit_activity(data,"agy",u),state)
        self.assertEqual(presence.explicit_activity({"id":u,"status":{"type":"notLoaded"}},"codex",u),"unknown")

    def test_sidecar_probe_uses_correct_session_without_sending(self):
        self.waiting()
        u=self.ids["agy"]
        with patch("core.native.agy_api",return_value={"metadata":{"rootConversationId":u,"isRunning":False}}) as read:
            presence.probe(self.lib,self.rid,"agy")
            read.assert_called_once_with("","get-conversation-metadata",u,timeout=7)
        self.assertEqual(self.check()["channels"]["agy"]["activity"],"idle")
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_only_ask_for_status_does_not_consume_the_waiting_task(self):
        self.call("panel","room_send",text="核对要求",to="both")
        baseline=self.snap()
        for s,event,data in [
            ("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"是否成功配对？"}),
            ("agy","PreInvocation",{"conversationId":self.ids["agy"],"lastUserInput":"<USER_REQUEST>检测配对</USER_REQUEST>"})]:
            text=dumps(handle(s,event,data,self.lib))
            self.assertIn("room_pair action=status",text)
            self.assertIn(self.refs[s],text)
            self.assertNotIn(self.refs[opposite(s)],text)
            self.assertNotIn("room_context",text)
            self.assertTrue(self.call(s,"room_pair",action="status")["paired"])
            if s=="agy":
                self.assertFalse(handle(s,event,data,self.lib))
        after=self.snap()
        self.assertEqual(baseline["outbox"],after["outbox"])
        self.assertEqual(baseline["tasks"],after["tasks"])
        self.assertIn("room_context",dumps(self.hook()))

    def test_repair_after_context_does_not_rearm_healthy_side(self):
        self.call("codex","room_context")
        report=self.repair(self.check())
        self.assertTrue(report["channels"]["codex"]["contextCurrent"])
        self.assertFalse(report["channels"]["codex"]["repair"])
        self.assertFalse(self.hook())
        self.assertFalse(self.call("codex","room_context")["recover"])
        self.assertFalse(self.hook())

    def test_from_real_pause_to_new_epoch_no_old_work(self):
        self.call("agy","room_send",reason="question",text="先核对")
        self.idle_for_delivery("codex")
        previous=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:("queued","ok"))
        old_ref=self.refs["codex"]
        self.call("panel","room_control",action="pause")
        self.refresh()
        self.assertTrue(self.call("codex","room_context",notice=previous["id"])["handled"])
        self.assertRaises(Problem,self.call,"codex","room_pair",action="status",ref=old_ref)
        self.call("panel","room_control",action="resume")
        self.assertFalse(self.check()["channels"]["codex"]["contextCurrent"])
        self.assertTrue(self.call("codex","room_context",notice=previous["id"])["handled"])
        c=self.call("codex","room_context")
        self.assertTrue(c["recover"])
        self.assertFalse(c["notices"])
        self.assertEqual(c["epoch"],self.epoch)
        self.assertTrue(self.check()["channels"]["codex"]["contextCurrent"])

    def test_host_conflict_denied_even_if_confirmed(self):
        d=self.waiting()
        with self.lib.connect(self.rid) as db:
            put(db,"probeResult:agy",{"result":"mismatch","epoch":self.epoch})
        self.assertFalse(self.check()["canRepair"])
        self.assertRaises(Problem,self.allow,d)
        self.assertRaises(Problem,self.repair,d)
        self.assertIsNone(take(self.lib,self.rid,"agy"))

    def test_inconsistent_busy_flags_do_not_grant_idle(self):
        u=self.ids["agy"]
        self.assertEqual(presence.explicit_activity({"id":u,"status":"running","isRunning":False},"agy",u),"unknown")

    def test_no_mcp_room_details_leak_with_unbound_status(self):
        state=dispatch(self.lib,"codex","room_pair",{"action":"status","session":self.ids["codex"]},
                       host_session=str(uuid.uuid4()))
        self.assertEqual(state["state"],"unbound")
        self.assertNotIn(self.rid,dumps(state))
        self.assertNotIn(self.ids["codex"],dumps(state))
        self.assertRaises(Problem,self.call,"codex","room_pair",action="status",epoch=self.epoch+3)

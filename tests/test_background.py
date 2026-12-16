"""Offline long turns, passive progress and lease safety. No client is started."""
from .support import *
from .test_history import add
from core import background, batches
from core.history import sync
from core.hooks import handle
from core.presence import observe


class Background(RoomTest):
    def setUp(self):
        super().setUp()
        self.clock=now()
        timer=patch("time.time",side_effect=lambda:self.clock)
        timer.start()
        self.addCleanup(timer.stop)
        self.roll=codex_home()/"sessions"/("rollout-2026-01-01T12-00-00-"+self.ids["codex"]+".jsonl")
        self.log=agy_home()/"brain"/self.ids["agy"]/".system_generated/logs/transcript_full.jsonl"
        add(self.roll,{"type":"session_meta","payload":{"id":self.ids["codex"]}})
        add(self.log,{"source":"SYSTEM","step_index":1,"type":"SYSTEM_MESSAGE"})
        for side in SIDES:
            sync(self.lib,self.rid,side,force=True,native=False)

    def start(self,side="codex",paths=("target",)):
        self.side=side
        self.taskrow=self.act(side,self.task(actor=side,owner=side),"start")
        self.args={"task":self.taskrow["id"],"rev":self.taskrow["rev"]}
        self.paths=list(paths)
        if paths:
            response=self.call(side,"room_claim",action="batch",operation="claim",
                               items=[{"path":p} for p in paths],**self.args)
            self.assertEqual(response["succeeded"],len(paths))

    def event(self,kind="CommandExecution",turn="a",**item):
        payload={"turn_id":turn}
        if kind in ("task_started","task_complete","turn_aborted"):
            payload["type"]=kind
        else:
            payload.update(type="item_completed",item={"type":kind,"status":"completed",**item})
        return {"type":"event_msg","timestamp":now(),"payload":payload}

    def tail(self,*events,archive=False):
        add(self.roll,*events)
        return sync(self.lib,self.rid,"codex",native=False,archive=archive)

    def renew(self):
        return batches.maintain(self.lib,self.rid)

    def meta(self,key):
        with self.lib.connect(self.rid,False) as db:
            return get(db,key,{})

    def files(self):
        with self.lib.connect(self.rid,False) as db:
            return {f["path"]:f for f in rows(db,"SELECT * FROM files")}

    def test_long_turn_without_model_maintenance(self):
        self.tail(self.event("task_started"))
        self.start()
        before=self.snap()
        versions=self.files()["target"]
        renewed=0
        # Twelve hours of ordinary work. Models never call renew, context or progress.
        for i in range(72):
            self.clock+=600
            self.tail(self.event(command="private shell",aggregated_output="hidden bytes"))
            renewed+=self.renew()
            self.assertGreater(self.files()["target"]["expires"],now())
        self.assertEqual(renewed,36)
        after=self.snap()
        for k in ("seq","tasks","versions","outbox","decisions"):
            self.assertEqual(before[k],after[k])
        self.assertEqual([s["read_seq"] for s in before["peers"]],[s["read_seq"] for s in after["peers"]])
        self.assertEqual(versions,{**self.files()["target"],"expires":versions["expires"]})
        self.assertFalse((self.roots["codex"]/"target").exists())
        self.assertNotIn("private shell",dumps(self.meta("work:codex")))
        self.clock+=1250
        self.tail(self.event("task_complete"))
        self.assertEqual(self.renew(),0)
        self.assertFalse(self.meta("work:codex"))

    def test_progress_is_one_visible_item_not_a_receipt_or_formal_report(self):
        self.start()
        before=self.snap()
        self.clock+=1201
        msg=self.event("AgentMessage",id="msg_step",phase="commentary",content=[{"type":"Text","text":"完成一半，待核对"}])
        self.tail(msg,msg)
        self.assertEqual(self.renew(),1)
        after=self.snap()
        self.assertEqual(after["seq"],before["seq"]+1)
        self.assertEqual((after["tasks"],after["outbox"]),(before["tasks"],before["outbox"]))
        cp=read_json(self.lib.path(self.rid)/"checkpoints"/"latest.json")["stages"][0]
        self.assertEqual(cp["visibleUpdate"]["text"],"完成一半，待核对")
        self.assertIsNone(cp["progress"])
        self.assertFalse(cp["completed"])
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(scalar(db,"SELECT count(*) FROM events WHERE kind='progress'"))
        view=self.call("codex","room_context",task=self.taskrow["id"],recover=True)
        self.assertIn("自动记录（待核实）",view["brief"])
        self.assertEqual(view["brief"].count("完成一半"),1)
        self.assertNotIn("完成一半",self.call("codex","room_context")["brief"])
        self.act("codex",self.taskrow,"progress",text="已核验并保存")
        restored=self.call("codex","room_context",task=self.taskrow["id"],recover=True)["brief"]
        self.assertIn("已核验并保存",restored)
        self.assertNotIn("完成一半",restored)

    def test_no_revival_from_plugin_activity_or_polling(self):
        self.start()
        self.clock+=1240
        self.tail(self.event("McpToolCall",server="dual_room",tool="room_claim"),
                  self.event("McpToolCall",server="codex-dual-agent",tool="room_context"),
                  self.event("McpToolCall",server="other",tool="room_control"),
                  self.event("AgentMessage",phase="final_answer",text="完成"),
                  self.event("Reasoning",content="hidden"),self.event(status="failed"))
        self.call("codex","room_context",recover=True,task=self.taskrow["id"])
        self.call("codex","room_control",action="status")
        with self.lib.connect(self.rid) as db:
            observe(db,"codex","busy","host")
        self.assertEqual(self.renew(),0)
        self.clock+=650
        self.tail(self.event())
        self.assertEqual(self.renew(),0)
        self.assertLess(self.files()["target"]["expires"],now())

    def test_initial_import_archive_and_invalid_times_do_not_renew(self):
        self.start()
        self.clock+=1240
        self.tail(self.event(),archive=True)
        self.tail(*[{**self.event(),"timestamp":v} for v in ("bad",None,now()+30,now()-3000)])
        self.assertEqual(self.renew(),0)
        self.roll.write_text("",encoding="utf8")
        self.tail({"type":"session_meta","payload":{"id":self.ids["codex"]}},self.event())
        self.assertEqual(self.renew(),0)
        self.clock+=1
        self.tail(self.event("McpToolCall",server="external",tool="non_plugin"))
        self.assertEqual(self.renew(),1)

    def test_stale_command_after_interrupt_and_new_turn(self):
        self.tail(self.event("task_started"))
        self.start()
        self.clock+=1201
        self.tail(self.event(turn="b"))
        self.assertEqual(self.renew(),0)
        self.tail(self.event("turn_aborted"),self.event("task_started",turn="b"),self.event(turn="b"))
        self.assertEqual(self.renew(),0)
        self.assertFalse(self.meta("work:codex"))

    def test_no_lease_after_user_solo_stop_or_new_prompt(self):
        for event in ["Stop","Interrupt","UserPromptSubmit"]:
            with self.subTest(event=event):
                if hasattr(self,"taskrow"):
                    self.act("codex",self.taskrow,"cancel")
                self.start(paths=(event,))
                self.clock+=1202
                handle("codex",event,{"session_id":self.ids["codex"],"prompt":"这次你自己完成"},self.lib)
                self.tail(self.event())
                self.assertEqual(self.renew(),0)
                self.assertFalse(self.meta("work:codex"))

    def test_select_single_execution_step_excluding_auto_parent(self):
        root=self.task(action="collaborate",steps=[
            {"text":"检查列名","key":"one","preferred":"codex","after":[],"verification":"核对表头","output":"列名"}])
        step=next(t for t in self.snap()["tasks"] if t["parent"]==root["id"])
        current=self.act(step["owner"],step,"start")
        self.assertEqual(current["owner"],"codex")
        self.call("codex","room_claim",action="claim",path="output",task=current["id"],rev=current["rev"])
        self.clock+=1201
        self.tail(self.event("FileChange"))
        self.assertEqual(self.renew(),1)
        self.assertEqual(self.meta("work:codex")["task"],current["id"])
        self.start(paths=("other",))
        self.clock+=1201
        self.tail(self.event("AgentMessage",phase="commentary",text="不清楚属于哪项"))
        self.assertEqual(self.renew(),0)
        self.assertFalse(self.meta("visible:"+current["id"]))
        self.assertFalse(self.meta("visible:"+self.taskrow["id"]))

    def test_antigravity_only_uses_confirmed_execution_and_visible_text(self):
        self.start("agy")
        self.clock+=1202
        def push(n,tool,**fields):
            add(self.log,{"type":"PLANNER_RESPONSE","source":"MODEL","step_index":n,"status":"DONE",
                          "created_at":now(),"tool_calls":[{"name":tool,"args":{"input":"private"}}],**fields})
            sync(self.lib,self.rid,"agy",native=False)
        push(2,"room_claim",content="自我续期")
        self.assertEqual(self.renew(),0)
        self.clock+=2
        push(3,"run_command",content="完成第一批",thinking="hidden")
        self.assertEqual(self.renew(),1)
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(background.progress(db,self.taskrow["id"])["text"],"完成第一批")
        self.clock+=1202
        push(4,"read_file")
        self.assertEqual(self.renew(),1)
        self.clock+=1202
        handle("agy","Stop",{"conversationId":self.ids["agy"],"fullyIdle":True},self.lib)
        push(5,"run_command")
        self.assertEqual(self.renew(),0)

    def test_antigravity_new_prompt_cannot_extend_previous_work(self):
        self.start("agy")
        self.clock+=1201
        add(self.log,{"type":"USER_INPUT","source":"USER_EXPLICIT","step_index":2,
                      "created_at":now()-2,"content":"普通问题"},
            {"type":"PLANNER_RESPONSE","source":"MODEL","step_index":3,"created_at":now()-1,
             "status":"DONE","tool_calls":[{"name":[]}],"content":"仍可归档"},
            {"type":"PLANNER_RESPONSE","source":"MODEL","step_index":4,"status":"DONE",
             "created_at":now(),"content":"无关回答"})
        self.assertEqual(sync(self.lib,self.rid,"agy",native=False)["added"],3)
        self.assertEqual(self.renew(),0)
        self.assertFalse(self.meta("work:agy"))

    def test_file_conflict_office_lock_mirror_and_unchanged(self):
        self.start(paths=("user","report.docx","mirror","ok"))
        (self.roots["codex"]/"user").write_text("hand edit")
        (self.roots["codex"]/"~$report.docx").write_text("lock")
        (self.roots["agy"]/"mirror").write_text("remote edit")
        self.clock+=1240
        self.tail(self.event())
        self.assertEqual(self.renew(),1)
        for path,f in self.files().items():
            self.assertEqual(f["expires"]>now()+1000,path=="ok")
        for path in ("user","report.docx","mirror"):
            for action in ("renew","claim"):
                self.assertRaises(Problem,self.call,"codex","room_claim",action=action,path=path,**self.args)
        self.assertEqual((self.roots["codex"]/"user").read_text(),"hand edit")
        self.assertEqual((self.roots["agy"]/"mirror").read_text(),"remote edit")


    def test_first_api_insert_and_live_tail_share_one_pointer(self):
        self.start()
        before=self.snap()["seq"]
        self.clock+=1210
        msg=self.event("AgentMessage",id="msg_batch",phase="commentary",text="完成了一组")
        page={"data":[{"id":"a","startedAt":now()-80,"items":[msg["payload"]["item"]]}]}
        add(self.roll,msg)
        with patch("core.history.adapters.native_turns",return_value=(p for p in [page])):
            sync(self.lib,self.rid,"codex",native=True,force=True)
        with self.lib.connect(self.rid,False) as db:
            visible=background.progress(db,self.taskrow["id"])
            self.assertEqual(visible["text"],"完成了一组")
            self.assertEqual(visible["seq"],before+1)
            self.assertEqual(scalar(db,"SELECT max(seq) FROM events"),before+1)
            self.assertTrue(scalar(db,"SELECT json_extract(detail,'$.archive') FROM events WHERE seq=?",before+1))
            self.assertFalse(scalar(db,"SELECT count(*) FROM outbox"))

    def test_pause_carries_visible_update_but_drops_work_rights(self):
        self.start()
        self.clock+=100
        self.tail(self.event("AgentMessage",phase="commentary",text="尚待确认的进展"))
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.assertFalse(self.meta("work:codex"))
        self.assertEqual(self.files()["target"]["state"],"released")
        cp=read_json(self.lib.path(self.rid)/"checkpoints"/"latest.json")["stages"][0]
        self.assertTrue(cp["visibleUpdate"]["beforePause"])
        self.call(PANEL,"room_control",action="resume")
        view=self.call("codex","room_context",recover=True,task=self.taskrow["id"])
        self.assertIn("暂停前记录（待核实）",view["brief"])
        self.assertIn("尚待确认的进展",view["brief"])
        self.assertEqual(self.meta("work:codex")["at"],0)
        self.assertRaises(Problem,self.call,"codex","room_claim",action="renew",path="target",**self.args)
        self.clock+=1201
        self.tail(self.event())
        self.assertEqual(self.renew(),0)

    def test_idle_probe_followed_by_generic_status_is_not_work(self):
        self.start()
        self.clock+=1210
        self.tail(self.event())
        with self.lib.connect(self.rid) as db:
            observe(db,"codex","idle","host")
        self.call("codex","room_control",action="status")
        self.assertFalse(self.meta("work:codex"))
        self.assertEqual(self.renew(),0)

    def test_real_host_pump_schedules_only_local_worker(self):
        import threading
        from types import SimpleNamespace
        from core import host
        self.start()
        self.clock+=1201
        add(self.roll,self.event())
        server=SimpleNamespace(lib=self.lib,sidecar=False,done=threading.Event(),seen=now(),issues={})
        worker=batches.maintain
        calls=[]
        def capture(*args):
            try:
                calls.append((threading.current_thread(),worker(*args)))
            finally:
                server.done.set()
        timer=threading.Timer(8,server.done.set)
        timer.start()
        try:
            with patch.object(host,"OFFLINE",True),patch.object(batches,"maintain",side_effect=capture), \
                    patch.object(host,"deliver") as send:
                host.pump(server)
                send.assert_not_called()
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0][1],1)
            self.assertIsNot(calls[0][0],threading.current_thread())
            self.assertFalse(server.issues[self.rid])
        finally:
            timer.cancel()

    def test_authorization_is_checked_at_write_time(self):
        self.start()
        self.clock+=1250
        self.tail(self.event())
        verify=batches.verify_lease
        def concurrent(*args):
            result=verify(*args)
            self.call(PANEL,"room_control",action="pause")
            return result
        with patch("core.batches.verify_lease",side_effect=concurrent):
            self.assertEqual(self.renew(),0)
        self.assertEqual(self.files()["target"]["state"],"released")

    def test_file_changed_after_hash_is_not_extended(self):
        self.start()
        self.clock+=1300
        self.tail(self.event())
        verify=batches.verify_lease
        def concurrent(*args):
            result=verify(*args)
            (self.roots["codex"]/"target").write_text("changed elsewhere")
            return result
        with patch("core.batches.verify_lease",side_effect=concurrent):
            self.assertEqual(self.renew(),0)

    def test_late_post_editor_must_not_bless_manual_edit(self):
        self.start()
        payload={"session_id":self.ids["codex"],"cwd":str(self.roots["codex"]),
                 "tool_name":"write_file","tool_input":{"path":"target"},"tool_use_id":"first"}
        self.assertFalse(handle("codex","PreToolUse",payload,self.lib))
        self.call("codex","room_claim",action="release",path="target",**self.args)
        self.call("codex","room_claim",action="claim",path="target",**self.args)
        p=self.roots["codex"]/"target"
        p.write_text("unrelated")
        handle("codex","PostToolUse",payload,self.lib)
        self.assertEqual(self.files()["target"]["hash"],"-")
        self.clock+=1210
        self.tail(self.event())
        self.assertEqual(self.renew(),0)

    def test_reconfigure_epoch_revision_access_owner_and_readonly(self):
        self.start()
        self.clock+=1204
        self.tail(self.event())
        for change in ("epoch","rev","owner","access","readonly","version","solo","state"):
            with self.lib.connect(self.rid) as db:
                db.execute("SAVEPOINT altered")
                meta=get(db,"room")
                if change=="epoch":
                    meta["epoch"]+=1
                elif change=="access":
                    meta["access"]={"codex":"read","agy":"edit"}
                elif change=="readonly":
                    meta["readonly"]=["target"]
                elif change=="rev":
                    db.execute("UPDATE tasks SET rev=rev+1")
                elif change=="version":
                    db.execute("UPDATE files SET base='unknown'")
                elif change=="owner":
                    db.execute("UPDATE tasks SET owner='agy'")
                elif change=="solo":
                    put(db,"solo:codex",True)
                else:
                    meta["state"]="paused"
                put(db,"room",meta)
                if change=="readonly":
                    self.assertRaises(Problem,batches.lease_paths,db,"codex","target")
                else:
                    self.assertFalse(batches.eligible(db),change)
                db.execute("ROLLBACK TO altered")
                db.execute("RELEASE altered")
        self.assertEqual(self.renew(),1)

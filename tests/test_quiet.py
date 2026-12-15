from .support import *
from core.hooks import handle
from core.history import sync
from core.delivery import deliver,take,enqueue
from core.store import emit
from core.context import cost
from core.presence import observe
from .test_history import add
from core import adapters
from unittest.mock import Mock


class Quiet(RoomTest):
    def ask(self,n):
        return self.call("agy","room_send",reason="question",text="核对 "+str(n))

    def test_busy_ten_wakes_zero_queue(self):
        fake=Mock(return_value=("queued","ok"))
        handle("codex","UserPromptSubmit",{"session_id":self.ids["codex"],"prompt":"单独查阅"},self.lib)
        for i,reason in enumerate(("evidence","assignment","evidence","accepted","reply",
                                   "integrate","accepted","reply","integrate","accepted")):
            with self.lib.connect(self.rid) as db:
                seq=emit(db,"agy",reason,"核对"+str(i))
                enqueue(db,"codex",seq,reason)
                db.execute("UPDATE outbox SET created=created-9")
            self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
            if i:
                self.call("codex","room_context")
        handle("codex","Stop",{"session_id":self.ids["codex"]},self.lib)
        self.idle_for_delivery("codex")
        self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
        self.assertEqual(fake.call_count,0)
        notes=self.snap()["outbox"]
        self.assertEqual(len(notes),10)
        self.assertTrue(all(x["state"]=="fetched" and x["tries"]==0 for x in notes))

    def test_idle_coalesce_and_stale(self):
        fake=Mock(return_value=("queued","ok"))
        self.ask(1)
        self.assertIsNone(take(self.lib,self.rid,"codex"))
        self.assertIn("核实",self.snap()["outbox"][0]["detail"])
        self.idle_for_delivery("codex")
        self.ask(2)
        self.assertIsNone(take(self.lib,self.rid,"codex"))
        self.idle_for_delivery("codex")
        n=deliver(self.lib,self.rid,"codex",send=fake)
        self.ask(3)
        self.idle_for_delivery("codex")
        self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
        self.assertEqual(fake.call_count,1)
        self.assertLess(len(fake.call_args.args[2]),128)
        ctx=self.call("codex","room_context",notice=n["id"])
        self.assertEqual(len(ctx["notices"]),3)
        self.assertTrue(all("核对 "+str(i) in ctx["brief"] for i in range(1,4)))
        self.assertTrue(self.call("codex","room_context",notice=n["id"])["handled"])
        self.assertRaises(Problem,self.call,"agy","room_context",notice=n["id"])
        self.assertRaises(Problem,self.call,"codex","room_context",notice=token(12))

    def test_new_question_after_two_hops(self):
        req=self.ask(1)
        self.call("codex","room_context")
        rep=self.call("codex","room_send",reason="reply",text="答复")
        self.assertEqual(len(rep["notices"]),1)
        self.call("agy","room_context")
        self.assertFalse(self.call("agy","room_send",reason="reply",text="不可回声",replyTo=rep["notices"][0])["notices"])
        self.assertTrue(self.ask(2)["notices"])
        self.assertTrue(self.ask(2)["duplicate"])
        self.assertTrue(self.call("agy","room_send",reason="review",text="第二个独立验证")["notices"])

    def test_unknown_and_ambiguous_never_replay(self):
        fake=Mock(return_value=("uncertain","unknown"))
        self.ask(1)
        self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
        self.idle_for_delivery("codex")
        self.assertEqual(deliver(self.lib,self.rid,"codex",send=fake)["state"],"uncertain")
        self.ask(2)
        self.idle_for_delivery("codex")
        self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
        self.assertEqual(fake.call_count,1)

    def test_partial_pages_never_mark_unseen(self):
        self.call("codex","room_context")
        todo=[]
        for i in range(14):
            todo.append(self.call("agy","room_send",reason="question",text=str(i)+"核对"*340)["seq"])
        ctx=self.call("codex","room_context")
        self.assertTrue(ctx["partial"])
        self.assertLess(ctx["through"],ctx["archivedThrough"])
        self.assertLessEqual(cost(ctx["brief"]),1500)
        self.assertLess(len(ctx["notices"]),14)
        self.assertTrue(any(e["state"]=="waiting" for e in self.snap()["outbox"]))
        got=set(ctx["included"])
        for _ in range(42):
            if not ctx["nextPage"]:
                break
            ctx=self.call("codex","room_context",page=ctx["nextPage"])
            self.assertLessEqual(cost(ctx["brief"]),1500)
            got.update(ctx["included"])
        self.assertFalse(ctx["partial"])
        self.assertEqual(ctx["through"],ctx["archivedThrough"])
        self.assertTrue(set(todo)<=got)
        self.assertTrue(all(e["state"]=="fetched" for e in self.snap()["outbox"]))

    def test_priority_not_buried(self):
        self.call("codex","room_context")
        with self.lib.connect(self.rid) as db:
            emit(db,"codex","user","阶段最新要求")
            for i in range(1206):
                emit(db,"codex","claim","领取文件 "+str(i))
            emit(db,"agy","assistant","有一个关键差异")
        self.ask(1)
        ctx=self.call("codex","room_context")
        self.assertIn("阶段最新要求",ctx["brief"])
        self.assertIn("关键差异",ctx["brief"])
        self.assertIn("文件操作 1206",ctx["brief"])
        self.assertNotIn("领取文件",ctx["brief"])
        self.assertIn("核对 1",ctx["brief"])
        self.assertEqual(self.call("codex","room_context")["brief"],"")


class Volumes(RoomTest):
    def setUp(self):
        super().setUp()
        self.path=codex_home()/"sessions"
        self.uid=self.ids["codex"]
        self.header={"type":"session_meta","payload":{"id":self.uid}}

    def part(self,n,uid=None):
        suffix="" if n==0 else "_"+str(uuid.uuid4())
        return self.path/("rollout-2026-01-01T00-00-0"+str(n)+"-"+(uid or self.uid)+suffix+".jsonl")

    def record(self,key,who="AgentMessage",text="相同原文",at=None):
        return {"type":"event_msg","timestamp":at or now(),"payload":{"type":"item_completed","turn_id":key,
               "item":{"type":who,"id":key,"text":text}}}

    def test_4_parts_incremental_and_backfill(self):
        p=self.part(0)
        add(p,self.header,self.record("A","UserMessage"))
        sync(self.lib,self.rid,"codex",native=False)
        with self.lib.connect(self.rid) as db:
            put(db,"codex:volumes",None)
            seq=emit(db,"agy","question","需要核对")
            key=enqueue(db,"codex",seq,"question")
            db.execute("UPDATE outbox SET state='queued'")
        parts=[self.part(i) for i in range(1,4)]
        add(parts[0],self.header,self.record("A","UserMessage"),self.record("B","UserMessage"))
        add(parts[1],self.header,self.record("note","UserMessage","[CDA4:"+key+"] sample"))
        add(parts[2],self.header,*[self.record("v"+str(i),text="可见文本 "+str(i)) for i in range(118)])
        other=self.part(4,str(uuid.uuid4()))
        add(other,{"type":"session_meta","payload":{"id":str(uuid.uuid4())}},self.record("x",text="other room"))
        before=[p.read_bytes() for p in parts]
        data=sync(self.lib,self.rid,"codex",native=False,archive=True)
        self.assertEqual(data["count"],120)
        self.assertEqual(sync(self.lib,self.rid,"codex",native=False,force=True)["added"],0)
        self.assertEqual(before,[p.read_bytes() for p in parts])
        self.assertEqual(self.snap()["outbox"][0]["state"],"queued")
        self.assertEqual(len(adapters.history_paths("codex",self.uid)),4)
        add(parts[0],self.record("v9",text="修改后的正文"))
        add(parts[1],self.record("new",text="追加正文"))
        self.assertEqual(sync(self.lib,self.rid,"codex",native=False)["added"],2)
        self.assertFalse(self.snap()["tasks"])
        self.assertEqual(len(self.call("codex","room_search",query="相同原文")["events"]),2)
        self.assertEqual(self.call("codex","room_search",query="修改后的正文")["events"][0]["revision"],2)

    def test_wrong_identity_skipped_and_paused_unmodified(self):
        add(self.part(0),self.header,self.record("good"))
        add(self.part(1),{"type":"session_meta","payload":{"id":str(uuid.uuid4())}},self.record("bad"))
        result=sync(self.lib,self.rid,"codex",native=False)
        self.assertEqual(result["count"],1)
        self.assertTrue(result["gaps"])
        self.call("panel","room_control",action="pause")
        add(self.part(2),self.header,self.record("stop"))
        self.assertEqual(sync(self.lib,self.rid,"codex",archive=True)["state"],"paused")
        self.assertEqual(len(self.call(PANEL,"room_search",query="相同原文")["events"]),1)

class InteractionEdges(RoomTest):
    def test_scope_recheck_and_stage_selection(self):
        one_task=self.task(text="共同完成第 2 阶段",action="collaborate")
        self.task(text="共同完成第 3 阶段",action="collaborate")
        self.assertEqual(self.call("codex","room_task",action="recover",text="继续第 2 阶段")["id"],one_task["id"])
        self.assertEqual(self.call("codex","room_task",action="recover",text="继续第 5 阶段")["state"],"select")
        self.assertEqual(self.call("codex","room_task",action="recover")["state"],"select")
        args={"session_id":self.ids["codex"],"prompt":"继续第 2 阶段","turn_id":"demo"}
        h=handle("codex","UserPromptSubmit",args,self.lib)
        self.assertIn(one_task["id"],dumps(h))
        self.assertEqual(len([t for t in self.snap()["tasks"] if not t["parent"]]),2)
        checkpoint=read_json(self.lib.path(self.rid)/"checkpoints/latest.json")
        self.assertEqual(len(checkpoint["stages"]),2)
        self.assertTrue(checkpoint["stages"][0]["next"])

    def test_active_tool_hook_only_hints_once(self):
        self.call("agy","room_send",text="隐藏在钩子以外的用户正文",reason="question")
        event={"session_id":self.ids["codex"],"tool_name":"read_file","tool_input":{"path":"index.txt"}}
        h=handle("codex","PostToolUse",event,self.lib)
        self.assertIn("room_context",dumps(h))
        self.assertNotIn("隐藏在钩子以外",dumps(h))
        self.assertFalse(handle("codex","PostToolUse",event,self.lib))
        self.assertEqual(self.snap()["outbox"][0]["state"],"waiting")
        ctx=self.call("codex","room_context")
        self.assertIn("隐藏在钩子以外",ctx["brief"])
        self.assertEqual(self.snap()["outbox"][0]["tries"],0)
        self.assertFalse(handle("codex","PostToolUse",event,self.lib))

    def test_unknown_replay_never_executes(self):
        r=dispatch(self.lib,"codex","room_context",{"notice":token(12)},host_session=self.ids["codex"])
        self.assertEqual(r["state"],"noop")
        self.assertNotIn("ref",r)
        self.assertNotIn("room",r)
        self.assertFalse(self.snap()["outbox"])

    def test_merge_review_question_and_separate_requests(self):
        a=self.call("agy","room_send",text="请独立验证",reason="review",requestId=token())
        b=self.call("agy","room_send",text="请独立验证",reason="review",requestId=token())
        self.assertEqual(a["seq"],b["seq"])
        self.call("codex","room_context")
        a=self.call("agy","room_send",text="进度如何",reason="question",requestId=token())
        b=self.call("agy","room_send",text="进度如何",reason="question",requestId=token())
        self.assertNotEqual(a["seq"],b["seq"])
        self.idle_for_delivery("codex")
        self.assertIsNotNone(take(self.lib,self.rid,"codex"))
        self.assertIsNone(take(self.lib,self.rid,"codex"))

    def test_no_delivery_or_reuse_after_reconfigure(self):
        a=self.call("agy","room_send",reason="question",text="before")
        view=self.call(PANEL,"editGet")
        cfg=view["config"]
        cfg["access"]["codex"]="read"
        f=dict(stamp=view["stamp"],config=cfg,requestId=token(),confirm=True)
        preview=self.call(PANEL,"editPreview",**f)
        self.call(PANEL,"editSave",**f,plan=preview["plan"])
        self.refresh()
        self.assertEqual(self.snap()["outbox"][0]["state"],"expired")
        self.assertTrue(self.call("codex","room_context",notice=a["notices"][0])["handled"])
        self.assertNotIn("before",self.call("codex","room_context")["brief"])
        self.assertFalse(take(self.lib,self.rid,"codex"))

    def test_context_accepts_valid_epoch_rejects_old(self):
        from core.mcp import result
        def context(epoch):
            return result({"id":1,"method":"tools/call","params":{
                "name":"room_context","arguments":{"room":self.rid,"ref":self.refs["codex"],"epoch":epoch}}},
                self.lib,"codex",self.ids["codex"])["result"]
        self.assertFalse(context(self.epoch)["isError"])
        self.assertTrue(context(self.epoch-1)["isError"])

    def test_quoted_notice_is_not_a_receipt(self):
        from core.history import ingest
        a=self.call("agy","room_send",reason="question",text="核对")
        note=a["notices"][0]
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET state='queued'")
            ingest(db,"codex",("user","引用 [CDA4:"+note+"] 的含义","question-1",now()))
        self.assertEqual(self.snap()["outbox"][0]["state"],"queued")
        self.assertTrue(self.call("codex","room_search",query="引用")[ "events"])

    def test_passive_fetch_does_not_clear_native_inflight_slot(self):
        self.call("agy","room_send",reason="question",text="问题一")
        fake=Mock(return_value=("queued","已提交"))
        self.idle_for_delivery("codex")
        first=deliver(self.lib,self.rid,"codex",send=fake)
        self.assertEqual(len(self.call("codex","room_context")["notices"]),1)
        self.call("agy","room_send",reason="question",text="问题二")
        self.idle_for_delivery("codex")
        self.assertIsNone(deliver(self.lib,self.rid,"codex",send=fake))
        self.assertEqual(fake.call_count,1)
        self.assertIn("等待前一条",self.snap()["outbox"][0]["detail"])
        self.assertTrue(self.call("codex","room_context",notice=first["id"])["handled"])
        self.idle_for_delivery("codex")
        other=deliver(self.lib,self.rid,"codex",send=fake)
        self.assertNotEqual(other["id"],first["id"])
        self.assertIn("问题二",self.call("codex","room_context",notice=other["id"])["brief"])

    def test_unsubmitted_notice_releases_slot(self):
        self.call("agy","room_send",reason="question",text="离线后回来")
        self.idle_for_delivery("codex")
        failed=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:("waiting","离线"))
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET after=0")
        retried=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:("queued","已提交"))
        self.assertEqual(failed["id"],retried["id"])

    def test_waiting_review_coalesces_across_long_tasks(self):
        first=self.call("agy","room_send",text="复核同一版本",reason="review",requestId=token())
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET created=created-240")
        second=self.call("agy","room_send",text="复核同一版本",reason="review",requestId=token())
        self.assertEqual(first["seq"],second["seq"])
        self.assertEqual(len(self.snap()["outbox"]),1)

    def test_old_volume_and_api_do_not_revert_newer_content(self):
        from core.history import ingest
        with self.lib.connect(self.rid) as db:
            for via,at,text in (("rollout",200,"已修订"),("rollout",100,"旧稿"),("App Server",120,"旧稿")):
                ingest(db,"codex",("assistant",text,"item/origin",at),via=via,archive=True)
            row=one(db,"SELECT text,revision FROM events WHERE origin='item/origin' AND current=1")
            self.assertEqual(row,{"text":"已修订","revision":1})

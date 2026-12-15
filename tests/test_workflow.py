from .support import *
from core.delivery import deliver
from core.files import digest
from core.adapters import send_native
import subprocess
from concurrent.futures import ThreadPoolExecutor


class WorkflowTest(RoomTest):
    def test_direct_complex_message_triggers_consultation(self):
        task=self.call(PANEL,"room_send",to="agy",text="需要对这篇论文做大修")
        self.assertEqual((task["stage"],task["lead"]),("consult","agy"))
        self.assertEqual({item["target"] for item in self.snap()["outbox"]},set(SIDES))

    def test_opt_in_old_binding(self):
        atomic(agy_home()/"plugin_data/codex-dual-agent/state.json",
               dumps({"sessions":{self.ids["agy"]:{"thread_id":self.ids["codex"],"active":True,
                     "primary_dir":str(self.roots["agy"]),"mirror_dir":str(self.roots["codex"])}}}))
        before=self.snap()
        result=panel(self.lib,"legacyPairs",{})
        self.assertEqual(result["pairs"][0]["bound"],self.rid)
        self.assertEqual(self.snap()["seq"],before["seq"])
        old=self.refs.copy()
        self.call(PANEL,"configureRoots",confirm=True,agyRoot=str(self.roots["agy"]))
        self.refresh()
        self.assertNotEqual(self.refs,old)
        self.assertRaises(Problem,self.call,"agy","room_context",ref=old["agy"])

    def consult(self):
        t=self.task(text="新开发一个插件")
        self.assertEqual("consult",t["stage"])
        with self.assertRaises(Problem):
            self.act("agy",t,"start")
        self.act("codex",t,"opinion",text="独立见解甲")
        self.assertFalse(self.call("agy","room_control",action="status")["opinions"])
        t=self.act("agy",t,"opinion",text="独立见解乙")
        self.assertEqual("compose",t["stage"])
        t=self.act("codex",t,"propose",text="统一方案",cost="本地",risks="需验证",
                   differences="接口选型",verification="端到端测试")
        with self.assertRaises(Problem):
            self.act("agy",t,"approve")
        self.assertEqual("approval",t["stage"])
        return t

    def test_consult_replan(self):
        t=self.consult()
        v=self.act("panel",t,"approve")
        self.assertEqual("assigned",v["stage"])
        self.assertEqual("running",self.act("agy",v,"start")["stage"])
        self.act("agy",v,"replan",text="预算变化")
        with self.assertRaises(Problem):
            self.act("panel",t,"approve")

    def test_reverse_and_rework(self):
        t=self.task("agy")
        self.assertEqual(t["owner"],"codex")
        for _ in range(3):
            t=self.act("codex",t,"submit",text="修订")
            with self.assertRaises(Problem):
                self.act("codex",t,"accept")
            t=self.act("agy",t,"rework",text="待补证")
        self.assertEqual(t["stage"],"decision")
        with self.assertRaises(Problem):
            self.act("agy",t,"retry")
        t=self.act("panel",t,"retry")
        self.assertEqual(t["round"],0)

    def test_modes_and_transfer(self):
        self.call(PANEL,"room_control",action="mode",mode="always")
        self.assertEqual("consult",self.task()["stage"])
        self.call(PANEL,"room_control",action="mode",mode="off")
        t=self.task(text="论文大修")
        self.assertEqual("assigned",t["stage"])
        v=self.act("panel",t,"assign",owner="codex")
        self.assertRaises(Problem,self.act,"agy",t,"submit",text="过期版本")
        v=self.act("codex",v,"submit",text="已完成")
        self.assertEqual("accepted", self.act("agy",v,"accept")["stage"])

    def test_parallel_task_id(self):
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda n:self.task(task="T-same",requestId="req-1"),range(4)))
        self.assertEqual(1,len(self.snap()["outbox"]))
        self.assertTrue(all(x==results[0] for x in results))
        self.assertRaises(Problem,self.task,text="不同请求",requestId="req-1")

    def test_status_queue_not_ack(self):
        t=self.task("agy")
        def mock(cmd,**kw):
            return subprocess.CompletedProcess(cmd,0,"","Warning: message was queued, but could not resume thread")
        self.idle_for_delivery("codex")
        with patch("core.adapters.codex_exe",return_value="codex"):
            v=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:send_native(*a,execute=mock,**kw))
        self.assertEqual("queued",v["state"])
        self.assertIsNone(deliver(self.lib,self.rid,"codex"))
        ctx=dispatch(self.lib,"codex","room_context",{"notice":v["id"]})
        self.assertIn(t["id"],ctx["brief"])
        self.assertEqual("fetched",self.snap()["outbox"][0]["state"])
        self.assertEqual(dispatch(self.lib,"codex","room_context",{"notice":v["id"]})["state"],"noop")

    def test_pause_revokes(self):
        self.task()
        self.call("panel","room_control",action="pause")
        self.assertRaises(Problem,self.call,"agy","room_context")
        self.assertIsNone(deliver(self.lib,self.rid,"agy",sidecar=True))
        old=self.refs
        self.refresh()
        self.call("panel","room_control",action="resume")
        self.assertRaises(Problem,self.call,"agy","room_context",ref=old["agy"])
        self.assertEqual("expired",self.snap()["outbox"][0]["state"])

    def test_pair_once(self):
        self.assertRaises(Problem,self.lib.pair,self.opts)
        self.call(PANEL,"room_control",action="unbind")
        self.assertFalse(self.lib.list())
        self.assertTrue((self.lib.path(self.rid)/"conversation.db").exists())
        code=self.lib.offer("codex",self.ids["codex"])["code"]
        self.lib.pair({**self.opts,"codex":code})
        self.assertRaises(Problem,self.lib.preview,{**self.opts,"codex":code})

    def test_no_background_loop(self):
        self.call("codex","room_send",text="进度")
        self.assertFalse(self.snap()["outbox"])
        for actor in ["panel","agy","codex","agy"]:
            target="codex" if actor=="agy" else "agy"
            result=self.call(actor,"room_send",to=target,text="请求",reason="question")
            if actor=="agy" and not result["notices"]:
                break
            self.idle_for_delivery(target)
            v=deliver(self.lib,self.rid,target,sidecar=True,send=lambda *a,**k:("queued","已排队"))
            self.call(target,"room_context",notice=v["id"])
        self.assertEqual("synced",result["state"])


class FilesTest(RoomTest):
    def test_overlap_across_rooms(self):
        t=self.task()
        self.file(t)
        previous=self.rid
        self.rid=self.lib.pair({**self.opts,"codex":str(uuid.uuid4()),"agy":str(uuid.uuid4())})["id"]
        self.refresh()
        other=self.task()
        self.assertRaises(Problem,self.file,other)
        self.assertEqual(self.file(other,name="different.md")["state"],"claimed")
        self.assertNotEqual(previous,self.rid)
    def file(self,t,act="claim",name="main.md",**a):
        return self.call(t["owner"],"room_claim",action=act,path=name,task=t["id"],rev=t["rev"],**a)

    def test_single_owner_and_archive(self):
        first=self.task()
        second=self.task("agy")
        lease=self.file(first)
        self.assertRaises(Problem,self.file,second)
        p=self.roots["agy"]/"main.md"
        p.write_text("修订一",encoding="utf8")
        result=self.file(first,"commit",base=lease["base"],hash=digest(p),sync=True)
        self.assertEqual(result["hash"],digest(self.roots["codex"]/"main.md"))
        self.assertEqual(result["hash"],self.file(second)["base"])

    def test_conflict(self):
        t=self.task()
        lease=self.file(t)
        p=self.roots["agy"]/"main.md"
        p.write_text("first")
        (self.roots["codex"]/"main.md").write_text("local edit")
        self.assertRaises(Problem,self.file,t,"commit",base=lease["base"],hash=digest(p),sync=True)
        self.assertEqual("local edit",(self.roots["codex"]/"main.md").read_text())

    def test_paths_office_lock(self):
        t=self.task()
        for name in ("../cross","C:/abs","original/data.txt",".git/config","/abs","x:secret"):
            self.assertRaises(Problem,self.file,t,name=name)
        (self.roots["agy"]/"~$paper.docx").touch()
        self.assertRaises(Problem,self.file,t,name="paper.docx")

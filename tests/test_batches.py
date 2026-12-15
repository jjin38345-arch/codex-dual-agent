from .support import *
from core import mcp,batches
from core.files import digest,LEASE
from core.presence import observe
from core.agenda import spec
from core.base import fingerprint
import collections


class BatchTest(RoomTest):
    def setUp(self):
        super().setUp()
        self.t=self.act("codex",self.task(owner="codex"),"start")
        self.calls=0

    def op(self,op,items,**args):
        self.calls+=1
        return self.call("codex","room_claim",action="batch",operation=op,items=items,
                         task=self.t["id"],rev=self.t["rev"],**args)

    def test_scale_and_conflicts(self):
        # Same number of distinct relative paths as the recorded migration, all synthetic.
        expected={}
        for start in range(0,423,100):
            group=[{"path":f"docs/{n}.txt","category":"generated"} for n in range(start,min(start+100,423))]
            base=self.op("inspect",group)
            self.assertFalse(base["failed"])
            claimed=self.op("claim",group)
            self.assertEqual(len(group),claimed["succeeded"])
            self.assertFalse(self.op("renew",group)["failed"])
            commit=[]
            for row in claimed["items"]:
                p=self.roots["codex"]/row["path"]
                p.parent.mkdir(exist_ok=True)
                p.write_text(row["path"],encoding="utf8")
                expected[row["path"]]=digest(p)
                commit.append({"path":row["path"],"hash":digest(p),"base":row["base"],"category":"generated"})
            self.assertEqual(self.op("commit",commit)["succeeded"],len(commit))
        self.assertEqual(len(expected),423)
        self.assertEqual(self.calls,20)
        self.assertLess(self.calls/1292,0.10)
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(scalar(db,"SELECT count(*) FROM versions"),846)
            self.assertEqual(dict(db.execute("SELECT path,hash FROM files WHERE state='committed'")),expected)
        self.assertFalse(self.snap()["outbox"])

    def test_batch_bounded_and_idempotent(self):
        self.assertRaises(Problem,self.op,"claim",[])
        self.assertRaises(Problem,self.op,"claim",[{"path":str(i)} for i in range(101)])
        self.assertRaises(Problem,self.op,"claim",[{"path":"X"},{"path":"x"}])
        self.assertRaises(Problem,self.op,"claim",[{"path":"../escape"}])
        self.assertRaises(Problem,self.op,"claim",[{"path":"file","task":"other"}])
        files=[{"path":"valid"},{"path":"original/readonly"}]
        first=self.op("claim",files,requestId="batch-1")
        self.assertEqual(self.op("claim",files,requestId="batch-1"),first)
        self.assertEqual((first["failed"],first["succeeded"]),(1,1))
        self.assertEqual(len(self.snap()["versions"]),1)
        self.assertTrue(self.op("commit",[{"path":"valid","base":"-","hash":"x"}])["failed"])
        self.assertTrue(self.op("release",[{"path":"valid"}])["succeeded"])

    def test_mcp_public_api(self):
        schema=next(x for x in mcp.tools() if x["name"]=="room_claim")["inputSchema"]
        self.assertEqual(schema["properties"]["items"]["maxItems"],100)
        self.assertIn("batch",schema["properties"]["action"]["enum"])
        entry=mcp.result({"id":1,"method":"tools/call","params":{"name":"room_claim","arguments":{
            "room":self.rid,"ref":self.refs["codex"],"epoch":1,"action":"batch","items":[
            {"action":"inspect","path":"readme"}]}}},self.lib,"codex",self.ids["codex"])
        self.assertFalse(entry["result"]["isError"])

    def test_reconcile_never_touches_user_files(self):
        p=self.roots["codex"]/"old.txt"
        p.write_text("initial")
        base=digest(p)
        self.op("claim",[{"path":p.name}])
        moved=p.with_name("moved.txt")
        moved.write_text("different")
        item={"base":base,"movedTo":moved.name,"path":p.name}
        self.assertTrue(self.op("reconcile",[item])["failed"])
        self.assertEqual(p.read_text(),"initial")
        p.unlink()
        self.assertTrue(self.op("reconcile",[item])["failed"])
        with self.assertRaisesRegex(Problem,"old.txt.*reconcile"):
            self.act("codex",self.t,"submit",text="done")
        moved.write_text("initial")
        self.assertEqual(self.op("reconcile",[item])["items"][0]["state"],"moved")
        self.assertFalse(p.exists())
        self.assertEqual(moved.read_text(),"initial")
        self.act("codex",self.t,"submit",text="done")

    def test_deleted_needs_explicit_evidence(self):
        p=self.roots["codex"]/"old.txt"
        p.write_text("source")
        row={"path":p.name,"base":digest(p)}
        self.op("claim",[row])
        p.unlink()
        self.assertTrue(self.op("reconcile",[row])["failed"])
        self.assertTrue(self.op("reconcile",[{**row,"missing":True}])["failed"])
        item={**row,"missing":True,"note":"已核对授权清单及原路径"}
        self.assertFalse(self.op("reconcile",[item])["failed"])
        self.assertFalse(p.exists())

    def test_maintenance_is_not_implicit_takeover(self):
        self.op("claim",[{"path":"stable"},{"path":"changed"},{"path":"expired"}])
        (self.roots["codex"]/"changed").write_text("manual")
        with self.lib.connect(self.rid) as db:
            observe(db,"codex","busy","hook")
            db.execute("UPDATE files SET expires=?",(now()+10,))
            db.execute("UPDATE files SET expires=? WHERE path='expired'",(now()-10,))
        batches.maintain(self.lib,self.rid)
        with self.lib.connect(self.rid) as db:
            exp=dict(db.execute("SELECT path,expires FROM files"))
        self.assertGreater(exp["stable"],now()+1000)
        self.assertLess(exp["changed"],now()+15)
        self.assertLess(exp["expired"],now())
        self.call(PANEL,"room_control",action="pause")
        batches.maintain(self.lib,self.rid)
        self.assertTrue(all(v["state"]=="released" for v in self.snap()["files"]))

    def test_batch_keeps_unexpected_user_edits(self):
        f=self.call(PANEL,"editGet")
        self.assertEqual(f["config"]["access"]["codex"],"edit")
        a=self.op("claim",[{"path":"q.txt"}])
        p=self.roots["codex"]/"q.txt"
        p.write_text("user edit")
        self.assertTrue(self.op("commit",[{"path":p.name,"base":"-","hash":fingerprint("ours")}])["failed"])
        self.assertEqual(p.read_text(),"user edit")


class ReuseTest(RoomTest):
    def run_case(self,changed=False,other=False):
        root=self.task(action="collaborate",owner="codex",steps=[
            {"text":"核对清单","key":"only","verification":"原始结果","output":"提交","after":[],"preferred":"codex"}])
        step=next(t for t in self.snap()["tasks"] if t["parent"])
        actor=step["owner"]
        s=self.act(actor,step,"start")
        s=self.act(actor,s,"submit",text="同一交付",verification="记录完整")
        reviewer=opposite(actor)
        s=self.act(reviewer,s,"assess",text="独立",verification="全部核对")
        self.act(reviewer,s,"accept",text="同意",verification="通过")
        root=next(t for t in self.snap()["tasks"] if not t["parent"])
        if changed:
            self.call("codex","room_control",action="decision",task=root["id"],text="范围变化")
        root=self.act("codex",root,"start")
        return self.act("codex",root,"submit",text="不同" if other else "同一交付",verification="记录完整")

    def test_single_step_exact_reuse(self):
        r=self.run_case()
        self.assertEqual(r["stage"],"accepted")
        self.assertIn("reused",spec(r))

    def test_scope_change_requires_new_review(self):
        self.assertEqual(self.run_case(changed=True)["stage"],"review")

    def test_delivery_change_requires_new_review(self):
        self.assertEqual(self.run_case(other=True)["stage"],"review")

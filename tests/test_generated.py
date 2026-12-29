"""Generated file handoff, including the checks that are mandatory after expiry."""
from .support import *
from core.files import digest, guard_write, LEASE
from core import mcp
import hashlib


class GeneratedTest(RoomTest):
    def setUp(self):
        super().setUp()
        self.t=self.act("codex",self.task(owner="codex"),"start")
        self.project=self.roots["codex"]

    def op(self,action,**kw):
        return self.call("codex","room_claim",action=action,task=self.t["id"],rev=self.t["rev"],**kw)

    def manifest(self,b,contents):
        files=[]
        for path,data in contents.items():
            p=Path(b["folder"])/path
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
            files.append({"path":path,"hash":digest(p)})
        manifest=Path(b["manifest"])
        manifest.write_text(dumps(files),encoding="utf8")
        return dict(bundle=b["bundle"],hash=digest(manifest))

    def expire(self):
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE files SET expires=?",(now()-LEASE,))

    def stage(self,*paths,**kwargs):
        return self.op("stage",items=[{"path":p} if isinstance(p,str) else p for p in paths],**kwargs)

    def test_expiry_is_rechecked_and_success_is_compact(self):
        files={f'results/data_{i}.txt':str(i).encode() for i in range(100)}
        b=self.stage(*files,requestId="reserve1")
        self.assertEqual(self.stage(*files,requestId="reserve1"),b)
        self.assertEqual(b["succeeded"],100)
        info=self.manifest(b,files)
        self.expire()
        result=self.op("publish",**info,requestId="publish1")
        self.assertEqual(result["succeeded"],100)
        self.assertEqual(result["revalidated"],100)
        self.assertLess(len(dumps(result)),450)
        self.assertEqual(self.op("publish",**info,requestId="publish1"),result)
        self.assertRaises(Problem,self.op,"publish",**info,requestId="other")
        self.assertRaises(Problem,self.op,"publish",**{**info,"hash":"0"*64},requestId="publish1")
        self.assertEqual(self.op("preflight")["total"],0)
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(scalar(db,"SELECT count(*) FROM versions"),200)
            for name,want in files.items():
                self.assertEqual((self.project/name).read_bytes(),want)
                self.assertEqual(scalar(db,"SELECT hash FROM files WHERE path=?",name),hashlib.sha256(want).hexdigest())
            self.assertFalse(scalar(db,"SELECT count(*) FROM outbox"))
        self.act("codex",self.t,"submit",text="完成")

    def test_conflict_isolated_retry_only_failed_and_mirror_checked(self):
        b=self.stage("a","b","c","d")
        info=self.manifest(b,{n:b"new" for n in ("a","b","c","d")})
        (self.project/"a").write_text("user")
        (self.roots["agy"]/"b").write_text("mirror")
        (Path(b["folder"])/"c").write_text("not listed")
        self.expire()
        first=self.op("publish",**info)
        self.assertEqual([first["succeeded"],first["failed"]],[1,3])
        self.assertEqual({e["path"] for e in first["issues"]},{"a","b","c"})
        self.assertEqual((self.project/"a").read_text(),"user")
        self.assertFalse((self.project/"b").exists())
        self.assertEqual((self.roots["agy"]/"b").read_text(),"mirror")
        self.assertEqual((self.project/"d").read_bytes(),b"new")
        (Path(b["folder"])/"c").write_bytes(b"new")
        retry=self.op("publish",**info)
        self.assertEqual((retry["succeeded"],retry["failed"],retry["skipped"]),(1,2,1))
        state=self.op("preflight")
        self.assertEqual(state["total"],2)
        self.assertEqual({i["path"] for i in state["items"]},{"a","b"})
        self.assertRaisesRegex(Problem,"preflight",self.act,"codex",self.t,"submit",text="完成")

    def test_no_expired_unstaged_auto_commit(self):
        self.op("claim",path="result")
        self.expire()
        p=self.project/"result"
        p.write_text("changed")
        self.assertRaises(Problem,self.op,"commit",path=p.name,base="-",hash=digest(p),category="generated")
        self.assertRaises(Problem,self.op,"publish",bundle="not-authorized",hash=digest(p))
        self.assertEqual(self.op("preflight")["items"][0]["action"],"inspect")
        self.assertEqual(p.read_text(),"changed")

    def test_no_wildcards_scope_escalation_or_partial_manifest(self):
        self.assertRaises(Problem,self.stage,"./a")
        self.assertRaises(Problem,self.stage,"a","A")
        self.assertRaises(Problem,self.stage,"*.txt")
        self.assertRaises(Problem,self.stage,*map(str,range(101)))
        self.assertRaises(Problem,self.stage,{"path":"a","sync":True})
        b=self.stage("a","b","original/document.txt")
        self.assertEqual(b["failed"],1)
        self.assertEqual(b["issues"][0]["path"],"original/document.txt")
        arg=self.manifest(b,{"a":b"x"})
        self.assertRaises(Problem,self.op,"publish",**arg)
        arg=self.manifest(b,{"a":b"x","b":b"y","c":b"!"})
        self.assertRaises(Problem,self.op,"publish",**arg)
        self.assertFalse((self.project/"a").exists())
        arg=self.manifest(b,{"a":b"x","b":b"y"})
        Path(b["manifest"]).write_bytes(b"[]")
        self.assertRaises(Problem,self.op,"publish",**arg)
        self.assertFalse((self.project/"a").exists())

    def test_draft_scope_and_editor(self):
        b=self.stage("f.docx")
        target=Path(b["folder"])/"f.docx"
        with self.lib.connect(self.rid) as db:
            guard_write(db,"codex",[str(target),b["manifest"]],str(self.project))
            for f in [self.project/"f.docx",target.parent/'unknown',target.parent.parent/"elsewhere"]:
                self.assertRaises(Problem,guard_write,db,"codex",[str(f)],str(self.project))
        info=self.manifest(b,{"f.docx":b"doc"})
        lock=self.project/"~$f.docx"
        lock.write_bytes(b"")
        self.assertEqual(self.op("publish",**info)["failed"],1)
        self.assertFalse((self.project/"f.docx").exists())
        lock.unlink()
        self.assertEqual(self.op("publish",**info)["succeeded"],1)

    def test_prior_files_require_baseline_and_no_unverified_lease(self):
        p=self.project/"known"
        p.write_bytes(b"original")
        self.assertEqual(self.stage(p.name)["failed"],1)
        b=self.stage({"path":p.name,"base":digest(p)})
        self.assertEqual(b['succeeded'],1)
        arg=self.manifest(b,{p.name:b"replacement"})
        self.expire()
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE versions SET hash='changed' WHERE path=?",(p.name,))
        self.assertEqual(self.op("publish",**arg)["failed"],1)
        self.assertEqual(p.read_bytes(),b"original")

    def test_new_file_created_during_publication_is_kept(self):
        from core.files import publish
        dst=self.project/"collision"
        src=self.project/"source"
        src.write_bytes(b"agent")
        def create_before_publish(*args):
            dst.write_bytes(b"user")
            raise FileExistsError()
        with patch("core.files.os.rename" if os.name=="nt" else "core.files.os.link",side_effect=create_before_publish):
            self.assertRaises(FileExistsError,publish,src,dst,"-",digest(src))
        self.assertEqual(dst.read_bytes(),b"user")
        self.assertEqual(src.read_bytes(),b"agent")

    def test_all_blockers_page_and_safe_reconciliation(self):
        for start in (0,100):
            self.op("batch",operation="claim",items=[{"path":f"{i:03}.txt"} for i in range(start,start+100)])
        first=self.op("preflight")
        second=self.op("preflight",offset=first["nextOffset"])
        self.assertEqual(first["total"],200)
        self.assertIsNone(second["nextOffset"])
        self.assertEqual(len({i["path"] for i in first["items"]+second["items"]}),200)
        self.assertEqual({i["action"] for i in first["items"]},{"release"})

    def test_no_cross_room_write_after_expiry(self):
        b=self.stage("demo.csv")
        info=self.manifest(b,{"demo.csv":b"generated"})
        self.expire()
        other=self.lib.pair({**self.opts,"name":"同目录",**{s:str(uuid.uuid4()) for s in SIDES}})["id"]
        with self.lib.connect(other,False) as db:
            ref=scalar(db,"SELECT ref FROM peers WHERE side='codex'")
        cfg={"ref":ref,"room":other,"epoch":1}
        task=dispatch(self.lib,"codex","room_task",dict(cfg,owner="codex",text="其他任务"))
        dispatch(self.lib,"codex","room_claim",dict(cfg,task=task["id"],rev=task["rev"],path="demo.csv",action="claim"))
        self.assertEqual(self.op("publish",**info)["failed"],1)
        self.assertFalse((self.project/"demo.csv").exists())

    def test_permissions_revoked_pause_prevents_replay(self):
        b=self.stage("note.txt")
        info=self.manifest(b,{"note.txt":b"copy"})
        with self.lib.connect(self.rid) as db:
            meta=get(db,"room")
            meta["access"]["codex"]="read"
            put(db,"room",meta)
        self.assertRaises(Problem,self.op,"publish",**info)
        self.call(PANEL,"room_control",action="pause")
        self.assertRaises(Problem,self.op,"publish",**info)
        self.assertFalse((self.project/"note.txt").exists())

    def test_manifest_and_drafts_are_not_links(self):
        b=self.stage("abc")
        info=self.manifest(b,{"abc":b"version"})
        try:
            os.link(Path(b["folder"])/"abc",self.project/"alias")
        except OSError:
            self.skipTest("所在文件系统不支持硬链接")
        self.assertEqual(self.op("publish",**info)["failed"],1)
        self.assertFalse((self.project/"abc").exists())
        os.link(b["manifest"],self.project/"another")
        self.assertRaises(Problem,self.op,"publish",**info)

    def test_release_cancels_only_one_draft_in_a_bundle(self):
        b=self.stage("old","new")
        self.assertRaises(Problem,self.op,"claim",path="old")
        self.op("release",path="old")
        info=self.manifest(b,{"new":b"ok"})
        self.assertEqual(self.op("publish",**info)["succeeded"],1)
        self.assertFalse((self.project/"old").exists())
        self.assertEqual((self.project/"new").read_bytes(),b"ok")
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(scalar(db,"SELECT 1 FROM meta WHERE key GLOB 'bundle:*'"))

    def test_schema_exposes_one_bounded_interface(self):
        spec=next(x for x in mcp.tools() if x["name"]=="room_claim")["inputSchema"]["properties"]
        self.assertTrue({"stage","publish","preflight"}<=set(spec["action"]["enum"]))
        self.assertEqual(spec["items"]["maxItems"],100)
        self.assertEqual(len(mcp.tools()),8)
        self.assertLess(len(dumps(mcp.tools()).encode()),6400)

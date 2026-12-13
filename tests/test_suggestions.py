"""Suggestions only reference registered, live local folders."""
from unittest.mock import MagicMock
from .support import *
from core import creation, native


class SuggestionTest(RoomTest):
    def setUp(self):
        super().setUp()
        self.pid={s:str(uuid.uuid4()) for s in SIDES}
        self.catalog={s:{"id":self.pid[s],"name":"demo","path":str(self.roots[s]),"folders":1} for s in SIDES}
        project={"id":self.pid["agy"],"name":"demo","projectResources":{
            "resources":[{"folderUri":self.roots["agy"].as_uri()}]}}
        self.config=agy_home().parent/"config/projects/1.json"
        atomic(self.config,dumps(project))
        with database(self.lib.index) as db:
            creation.setup(db)
            for side,root in self.roots.items():
                db.execute("INSERT INTO recent_dirs VALUES(?,?)",(side,str(root)))

    def listing(self,items=None):
        rpc=MagicMock()
        rpc.call.return_value={"data":items if items is not None else [
            {"id":self.pid["codex"],"name":"demo","roots":[{"path":str(self.roots["codex"])}]}]}
        return native.codex_projects(rpc)

    def snapshot(self,items=None,available=True):
        with patch("core.native.project_catalog",return_value={"available":available,"projects":self.listing(items)}):
            return panel(self.lib,"creationOptions",{})

    def test_existence_check_filters_every_source(self):
        before=self.snapshot()
        self.assertEqual(before["recent"],{s:str(f) for s,f in self.roots.items()})
        self.assertEqual(len(before["paths"]),2)
        for root in self.roots.values():
            root.rmdir()
        after=self.snapshot()
        for k in ("recent","paths","projects","codexProjects"):
            self.assertFalse(after[k])
        self.assertFalse(any(p.exists() for p in self.roots.values()))
        self.assertTrue(self.lib.find("codex",self.ids["codex"]))
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(dict(db.execute("SELECT side,root FROM peers"))["codex"],str(self.roots["codex"]))

    def test_real_directory_removed_from_host_no_longer_recent(self):
        info=self.snapshot([])
        self.assertTrue(self.roots["codex"].is_dir())
        self.assertNotIn("codex",info["recent"])
        self.assertNotIn(str(self.roots["codex"]),info["paths"])
        self.assertEqual(info["recent"]["agy"],str(self.roots["agy"]))
        self.assertEqual(info["projects"][0]["path"],str(self.roots["agy"]))
        self.config.unlink()
        self.assertEqual(self.snapshot([])["paths"],[])

    def test_missing_directory_does_not_invalidate_healthy_siblings(self):
        root=self.roots["codex"]
        file=self.base/"file.txt"
        file.write_text("demo","utf8")
        items=[{"name":"A","id":"first","roots":[{"path":v} for v in [
            str(root),str(root),str(file),str(self.base/"removed"),str(Path(root.anchor)),
            "relative",None,"not-a-directory",False,"//invalid.invalid/share/skip"]]},
            {"name":"B","id":"second","roots":[{"path":str(root)}]}]
        self.assertEqual([item["id"] for item in self.listing(items)],["first","second"])

    def test_failed_or_disconnected_registry_does_not_restore_stale_paths(self):
        info=self.snapshot(available=False)
        self.assertFalse(info["supportsProjects"])
        self.assertFalse(info["codexProjects"])
        self.assertNotIn("codex",info["recent"])
        self.assertEqual(self.snapshot()["recent"]["codex"],str(self.roots["codex"]))

    def test_unpaired_history_never_prefills(self):
        self.call(PANEL,"room_control",action="unbind")
        info=self.snapshot()
        self.assertEqual(info["paths"],[])
        self.assertFalse(info["recent"])
        self.assertEqual(len(info["codexProjects"]),1)

    def test_submit_after_deletion_does_not_recreate(self):
        self.roots["agy"].rmdir()
        dest=self.base/"not-created-either"
        opts={"name":"模拟","requestId":token(),"confirm":True,"mkdir":True,
              "codex":{"new":True,"title":"A","root":str(dest)},
              "agy":{"new":True,"title":"B","root":str(self.roots["agy"]),"project":self.pid["agy"]}}
        for selected in ({"project":self.pid["agy"]},{"project":"","suggested":True}):
            opts["agy"].update(selected)
            self.assertRaisesRegex(Problem,"目录已删除",panel,self.lib,"creationStart",opts)
        self.assertFalse(dest.exists())
        self.assertFalse(self.roots["agy"].exists())
        self.assertFalse(self.snapshot()["pending"])

    def test_codex_removed_while_selected(self):
        root=self.roots["codex"]
        root.rmdir()
        args={"name":"模拟","requestId":token(),"confirm":True,"mkdir":True,
              "codex":{"new":True,"title":"A","root":str(root),"project":self.pid["codex"]},
              "agy":{"new":True,"title":"B","root":str(root)}}
        self.assertRaises(Problem,panel,self.lib,"creationStart",args)
        self.assertFalse(root.exists())
        args["codex"].pop("project")
        panel(self.lib,"creationStart",args)
        self.assertTrue(root.is_dir())

    def test_directory_reappears_without_writing_registry(self):
        root=self.roots["codex"]
        root.rmdir()
        self.assertEqual(self.listing(),[])
        root.mkdir()
        self.assertEqual(self.listing()[0]["path"],str(root))

    def test_inaccessible_directory_is_not_a_suggestion(self):
        with patch("core.native.os.scandir",side_effect=PermissionError):
            self.assertIsNone(native.live_directory(self.roots["codex"]))

"""All destructive scenarios use ephemeral fixture roots and synthetic session IDs."""
from .support import *
from core.delivery import take, deliver
from core.history import sync
from core.store import emit
from core.context import checkpoint
from core.hooks import handle
from core.service import operate,panel,dispatch
from core.spaces import finish
import sqlite3
import errno


class SpaceTest(RoomTest):
    def test_chat_only_paused_archived_and_unrelated_native_editors_remain_free(self):
        args={"session_id":self.ids["codex"],"cwd":str(self.roots["codex"]),
              "tool_name":"apply_patch","tool_input":{"input":"*** Begin Patch\n*** Add File: x.md\n+x\n*** End Patch"}}
        self.assertEqual(handle("codex","PreToolUse",dict(args,session_id=str(uuid.uuid4())),self.lib),{})
        self.call(PANEL,"room_control",action="pause")
        self.assertEqual(handle("codex","PreToolUse",args,self.lib),{})
        self.change("archive")
        self.assertEqual(handle("codex","PreToolUse",args,self.lib),{})
        self.change("restore")
        self.refresh()
        self.call(PANEL,"room_control",action="resume")
        self.call(PANEL,"configureRoots",confirm=True)
        self.assertEqual(handle("codex","PreToolUse",args,self.lib),{})
        self.assertEqual(handle("agy","PreToolUse",{"conversationId":self.ids["agy"],
            "toolCall":{"name":"write_file","args":{"Path":"personal.md"}}},self.lib),{})

    def test_archiving_or_removing_does_not_start_model_or_modify_other_room(self):
        other=self.lib.pair(dict(self.opts,codex=str(uuid.uuid4()),agy=str(uuid.uuid4())))["id"]
        before=panel(self.lib,"snapshot",{"room":other})
        with patch("core.adapters.send_native") as native:
            self.change("rename",name="命名")
            self.change("archive")
            panel(self.lib,"deleteSpace",self.preview())
            native.assert_not_called()
        self.assertEqual(before,panel(self.lib,"snapshot",{"room":other}))

    def test_archive_preserves_old_tasks_and_evidence(self):
        t=self.task()
        f=self.lib.path(self.rid)/"artifacts"/"blobs"/"ab"/("ab"*32)
        atomic(f,"generated file copy")
        self.change("archive")
        self.assertEqual(self.snap()["tasks"][0]["id"],t["id"])
        self.assertTrue(f.is_file())
        panel(self.lib,"deleteSpace",self.preview())
        self.assertFalse(f.exists())

    def test_file_link_cannot_target_original_document(self):
        external=self.roots["codex"]/"report"
        atomic(external,"original")
        path=self.lib.path(self.rid)/"checkpoints/latest.json"
        try:
            os.link(external,path)
        except OSError:
            self.skipTest("Hard link not available")
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",self.preview())
        self.assertEqual(external.read_text(),"original")

    def entries(self):
        return panel(self.lib,"list",{})["rooms"]

    def room(self,rid=None):
        return next(r for r in self.entries() if r["id"]==(rid or self.rid))

    def args(self,rid=None):
        r=self.room(rid)
        return {"room":r["id"],"epoch":r["epoch"],"revision":r["revision"]}

    def change(self,action,**a):
        return panel(self.lib,"spaceChange",dict(self.args(),action=action,**a))

    def preview(self):
        a=self.args()
        report=panel(self.lib,"deletePreview",a)
        return dict(a,stamp=report["stamp"],confirm=True)

    def test_rename_and_sidebar_flags_survive_restart(self):
        old=self.args()
        before=self.snap()
        self.change("rename",name="  文献复核 · 第三版  ")
        self.change("pin",value=True)
        self.change("unread",value=True)
        self.lib=Library()
        r=self.room()
        self.assertTrue(r["unread"] and r["pinned"])
        self.assertEqual(r["name"],"文献复核 · 第三版")
        self.assertEqual(self.lib.list()[0]["name"],r["name"])
        self.assertEqual(self.snap()["seq"],before["seq"])
        self.assertEqual(r["epoch"],before["epoch"])
        self.assertRaises(Problem,panel,self.lib,"spaceChange",dict(old,action="rename",name="过期"))
        for s in ("", "  ", "a"*65, "x\ny", "\u200b"):
            self.assertRaises(Problem,self.change,"rename",name=s)
        self.change("unread",value=False)
        self.change("pin",value=False)
        self.assertFalse(self.room()["unread"] or self.room()["pinned"])

    def test_archive_revokes_and_restore_paused(self):
        t=self.task(text="向另一端请求复核")
        prev=self.refs.copy()
        self.change("archive")
        self.assertEqual(self.room()["state"],"archived")
        self.assertIsNone(self.lib.find("codex",self.ids["codex"]))
        self.assertEqual(self.snap()["tasks"][0]["text"],t["text"])
        self.assertFalse(handle("codex","SessionStart",dict(session_id=self.ids["codex"]),self.lib))
        self.assertEqual(sync(self.lib,self.rid,"agy",native=False)["state"],"archived")
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertRaises(Problem,self.call,PANEL,"room_control",action="resume")
        self.assertEqual(self.snap()["outbox"][0]["state"],"expired")
        self.change("rename",name="旧项目")
        self.change("restore")
        self.refresh()
        self.assertEqual(self.room()["state"],"paused")
        self.assertEqual(self.lib.find("agy",self.ids["agy"]),self.rid)
        self.assertNotEqual(self.refs,prev)
        self.call(PANEL,"room_control",action="resume")
        self.assertIsNone(take(self.lib,self.rid,"agy"))
        self.assertRaises(Problem,self.call,"codex","room_context",ref=prev["codex"])

    def test_same_ids_repaired_never_taken_over(self):
        self.change("archive")
        new_id=self.lib.pair(self.opts)["id"]
        self.assertRaises(Problem,self.change,"restore")
        self.assertEqual(self.room()["state"],"archived")
        self.change("restore",historyOnly=True)
        self.assertEqual(self.room()["state"],"unbound")
        self.assertEqual(self.lib.find("codex",self.ids["codex"]),new_id)
        panel(self.lib,"deleteSpace",self.preview())
        self.assertEqual(self.lib.find("agy",self.ids["agy"]),new_id)
        self.assertTrue((self.lib.path(new_id)/"conversation.db").is_file())

    def test_unbound_can_archive_without_repair(self):
        self.call(PANEL,"room_control",action="unbind")
        self.change("archive")
        self.assertEqual(self.change("restore")["state"],"unbound")
        self.assertIsNone(self.lib.find("codex",self.ids["codex"]))

    def test_active_work_blocked_until_pause(self):
        t=self.task()
        self.act("agy",t,"start")
        self.assertRaises(Problem,self.change,"archive")
        self.assertRaises(Problem,self.preview)
        self.call(PANEL,"room_control",action="pause")
        self.assertEqual(self.change("archive")["state"],"archived")

    def test_no_native_or_project_deletion(self):
        root=self.lib.path(self.rid)
        cid=self.ids["agy"]
        files=[agy_home()/"brain"/cid/".system_generated/logs/transcript.jsonl",
               codex_home()/"sessions"/("rollout-"+self.ids["codex"]+".jsonl"),
               *(p/"manuscript.docx" for p in self.roots.values())]
        for p in files:
            atomic(p,"fixture")
        with self.lib.connect(self.rid) as db:
            emit(db,"agy","assistant","内容")
            db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
                       ("sample","agy","step/1",str(files[0]),7,"-","tool-reference"))
        checkpoint(self.lib,self.rid)
        exp=Path(panel(self.lib,"export",self.args())["path"])
        before=exp.read_bytes()
        p=self.preview()
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",dict(p,confirm=False))
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",dict(p,stamp=""))
        self.assertTrue(root.is_dir())
        r=panel(self.lib,"deleteSpace",p)
        self.assertEqual(Path(r["exports"]).joinpath(exp.name).read_bytes(),before)
        self.assertFalse(root.exists())
        self.assertEqual(self.entries(),[])
        for f in files:
            self.assertEqual(f.read_text(),"fixture")
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",p)
        self.assertRaises(Problem,self.snap)
        self.assertFalse(root.exists())

    def test_old_confirmation_after_new_event_is_invalid(self):
        p=self.preview()
        self.call(PANEL,"room_send",text="需保留这一条")
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",p)
        self.assertEqual(len(self.snap()["outbox"]),2)
        panel(self.lib,"deleteSpace",self.preview())
        self.assertIsNone(self.lib.find("agy",self.ids["agy"]))

    def test_management_inaccessible_to_agents(self):
        args=dict(self.preview(),ref=self.refs["agy"])
        for name in ("deleteSpace","spaceChange","deletePreview"):
            self.assertRaises(Problem,dispatch,self.lib,"agy",name,dict(args,action="archive"))
        self.assertEqual(self.room()["state"],"active")

    def test_unknown_file_and_wrong_id_fail_closed(self):
        folder=self.lib.path(self.rid)
        p=self.preview()
        atomic(folder/"notes.md","not plugin data")
        self.assertRaises(Problem,panel,self.lib,"deleteSpace",p)
        self.assertEqual((folder/"notes.md").read_text(),"not plugin data")
        self.assertEqual(self.room()["state"],"active")
        for bad in ("../abc","../"+self.rid,"","0"*20):
            self.assertRaises(Problem,panel,self.lib,"deleteSpace",dict(p,room=bad))

    def test_retry_after_file_busy(self):
        args=self.preview()
        with patch("core.spaces.finish",side_effect=PermissionError("fixture busy")):
            self.assertRaises(Problem,panel,self.lib,"deleteSpace",args)
        self.assertEqual(self.room()["state"],"deleting")
        self.assertFalse(self.lib.list())
        panel(self.lib,"deleteSpace",self.preview())
        self.assertEqual(self.entries(),[])

    def test_pinned_priority_and_sort(self):
        new=self.lib.pair(dict(self.opts,codex=str(uuid.uuid4()),agy=str(uuid.uuid4())))["id"]
        with self.lib.connect(new) as db:
            emit(db,PANEL,"request","较新",at=now()+10)
        self.assertEqual(self.entries()[0]["id"],new)
        self.change("pin",value=True)
        self.assertEqual(self.entries()[0]["id"],self.rid)
        self.change("archive")
        self.assertFalse(self.room()["pinned"])
        self.assertEqual(self.entries()[0]["id"],new)

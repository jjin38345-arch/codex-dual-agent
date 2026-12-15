from .support import *
from core import editing, creation
from core.store import emit
from core.agenda import match
from core.hooks import handle


class EditTest(RoomTest):
    def form(self):
        view=self.call(PANEL,"editGet")
        return {"config":view["config"],"stamp":view["stamp"],"requestId":token(),"confirm":True}

    def save(self,form,preview=None):
        plan=preview or self.call(PANEL,"editPreview",**form)
        return self.call(PANEL,"editSave",plan=plan["plan"],**form)

    def run_job(self,form,fail=False):
        def native_read(entry):
            if fail:
                raise Problem("模拟单端失败")
            return {"persistent":True,"project":entry.get("project"),"title":entry.get("title")}
        with patch("core.creation.available",return_value=dict(codex=True,agy=True,offline=True)),\
             patch("core.native.project_at",return_value="registered"),\
             patch("core.native.read_agy",side_effect=native_read),\
             patch("core.native.read_codex",side_effect=native_read):
            for _ in range(8):
                for side in SIDES:
                    creation.step(self.lib,side)
        return self.call(PANEL,"creationStatus",key=form["requestId"])

    def test_in_place(self):
        f=self.form()
        f["config"].update(name="第二轮",mode="off",lead="agy")
        before=self.task(owner="codex")
        r=self.save(f)
        self.assertEqual(r["state"],"saved")
        self.assertEqual(self.snap()["epoch"],self.epoch)
        self.assertEqual(self.snap()["name"],"第二轮")
        self.assertEqual(self.snap()["tasks"][0]["id"],before["id"])
        self.assertEqual(self.lib.list()[0]["name"],"第二轮")

    def test_independent_permissions_and_epoch(self):
        f=self.form()
        a=f["config"]
        a["access"]={"codex":"read","agy":"chat"}
        a["readonly"]=["frozen"]
        self.save(f)
        self.assertRaises(Problem,self.call,"codex","room_control",action="status")
        self.refresh()
        self.assertEqual(self.epoch,2)
        t=self.task(owner="codex")
        self.assertEqual(self.call("codex","room_claim",action="inspect",path="frozen/a")["hash"],"-")
        self.assertRaises(Problem,self.call,"agy","room_claim",action="inspect",path="a")
        self.assertRaises(Problem,self.call,"codex","room_claim",action="claim",task=t["id"],rev=t["rev"],path="x")
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(match(db,"codex",{"requires":["write"]})["ready"])
        h=handle("codex","PreToolUse",{"session_id":self.ids["codex"],"tool_name":"write",
            "tool_input":{"path":"draft.txt"}},self.lib)
        self.assertIn("deny",dumps(h))

    def test_draft_and_revocation(self):
        t=self.act("codex",self.task(owner="codex"),"start")
        f=self.form()
        f["config"]["access"]["agy"]="read"
        self.assertEqual(self.save(f)["state"],"draft")
        updated=self.form()
        updated["config"]["access"]["agy"]="chat"
        self.save(updated)
        self.assertEqual(self.call(PANEL,"editGet")["pending"]["config"]["access"]["agy"],"chat")
        self.call(PANEL,"editCancel",**self.form())
        self.assertFalse(self.call(PANEL,"editGet")["pending"])
        form=self.form()
        form["config"]["access"]["agy"]="read"
        self.save(form)
        self.assertEqual(self.snap()["access"]["agy"],"edit")
        s=self.act("codex",t,"submit",text="完成")
        editing.process(self.lib)
        self.assertEqual(self.snap()["access"]["agy"],"edit")
        self.act("agy",s,"accept",text="通过")
        editing.process(self.lib)
        self.assertEqual(self.snap()["access"]["agy"],"read")
        self.assertEqual(self.snap()["tasks"][0]["stage"],"accepted")
        self.assertFalse(self.call(PANEL,"editGet")["pending"])

    def test_old_config_rejected(self):
        first,stale=self.form(),self.form()
        first["config"]["name"]="changed"
        self.save(first)
        self.assertRaises(Problem,self.save,stale)

    def test_regenerate_archives_and_fresh_ledger(self):
        self.call("agy","room_send",text="旧库内部消息")
        f=self.form()
        f.update(regenerate=True,disposition="archive")
        view=self.call(PANEL,"editPreview",**f)
        self.assertTrue(view["replace"])
        self.save(f,view)
        res=self.run_job(f)
        self.assertEqual(res["state"],"complete",res.get("detail"))
        self.assertNotEqual(res["room"],self.rid)
        self.assertEqual(self.snap()["state"],"archived")
        self.assertEqual(self.save(f,view)["room"],res["room"])
        self.assertEqual(len(self.lib.list()),1)
        self.assertEqual(len(self.lib.list(True)),2)
        snap=panel(self.lib,"snapshot",dict(room=res["room"]))
        self.assertNotIn("旧库内部消息",dumps(snap))
        self.assertFalse(snap["tasks"])
        self.assertFalse(snap["outbox"])
        self.assertEqual([self.lib.find(s,self.ids[s]) for s in SIDES],[res["room"]]*2)

    def test_replace_delete_only_old(self):
        p=self.roots["codex"]/"untouched"
        p.write_text("saved")
        f=self.form()
        f["config"]["codex"]["id"]=str(uuid.uuid4())
        f["disposition"]="delete"
        self.assertRaises(Problem,self.save,f)
        f["deleteConfirmed"]=True
        self.save(f)
        r=self.run_job(f)
        self.assertEqual(r["state"],"complete",r.get("detail"))
        self.assertFalse(self.lib.path(self.rid).exists())
        self.assertIsNone(self.lib.find("codex",self.ids["codex"]))
        self.assertEqual(self.lib.find("agy",self.ids["agy"]),r["room"])
        self.assertEqual(p.read_text(),"saved")

    def test_unexpected_content_kept(self):
        original=self.lib.path(self.rid)/"manual.txt"
        original.write_text("mine")
        f=self.form()
        f.update(regenerate=True,disposition="delete",deleteConfirmed=True)
        self.save(f)
        res=self.run_job(f)
        self.assertEqual(res["state"],"complete",res.get("detail"))
        self.assertIn("暂未清理",res["detail"])
        self.assertEqual(original.read_text(),"mine")
        self.assertEqual(self.snap()["state"],"archived")

    def test_other_pair_is_not_stolen(self):
        uid=str(uuid.uuid4())
        self.lib.pair({**self.opts,"agy":uid,"codex":str(uuid.uuid4())})
        f=self.form()
        f["config"]["agy"]["id"]=uid
        self.assertRaises(Problem,self.save,f)
        self.assertEqual(self.snap()["state"],"active")

    def test_failure_keeps_binding(self):
        f=self.form()
        f.update(regenerate=True,disposition="delete",deleteConfirmed=True)
        self.save(f)
        self.assertEqual(self.run_job(f,fail=True)["state"],"failed")
        self.assertEqual(self.lib.find("codex",self.ids["codex"]),self.rid)
        self.call(PANEL,"editCancel",**self.form())
        self.assertEqual(self.snap()["state"],"active")

    def test_switch_recovery(self):
        f=self.form()
        f.update(regenerate=True,disposition="archive")
        self.save(f)
        with patch("core.editing.publish",side_effect=OSError()):
            self.assertEqual(self.run_job(f)["state"],"failed")
        self.assertEqual(self.lib.find("codex",self.ids["codex"]),self.rid)
        editing.process(self.lib)
        editing.process(self.lib)
        res=self.call(PANEL,"creationStatus",key=f["requestId"])
        self.assertEqual(res["state"],"complete")
        self.assertEqual(self.lib.find("codex",self.ids["codex"]),res["room"])
        self.assertNotEqual(self.rid,res["room"])
        self.assertEqual(len(self.lib.list()),1)

    def test_replacing_one_or_two_with_new_chats(self):
        calls=[]
        def create(side,entry,save):
            calls.append(side)
            save(str(uuid.uuid4()))
            return {"turns":1}
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"].update(new=True,title="新对话",id="",model="demo")
        f["config"]["access"]["agy"]="read"
        original=self.ids["codex"]
        with patch("core.native.create_agy",side_effect=lambda *a:create("agy",*a)), \
             patch("core.native.create_codex",side_effect=lambda *a:create("codex",*a)), \
             patch("core.native.register_codex",return_value=str(uuid.uuid4())), \
             patch("core.native.assign_created_thread",return_value=True):
            self.save(f)
            res=self.run_job(f)
            self.assertEqual(res["state"],"complete",res["detail"])
            self.assertEqual(calls,["agy"])
            self.assertEqual(self.lib.find("codex",original),res["room"])
            self.rid=res["room"]
            self.refresh()
            self.assertEqual(self.snap()["access"]["agy"],"read")
            f=self.form()
            f.update(disposition="archive")
            for s in SIDES:
                f["config"][s].update(new=True,title="另建"+s,id="")
            self.save(f)
            res=self.run_job(f)
            self.assertEqual(res["state"],"complete",res["detail"])
            self.assertEqual(len(calls),3)
            self.assertEqual(len(self.lib.list()),1)
            self.assertIsNone(self.lib.find("codex",original))

    def test_change_after_file_handoff_rechecks_next_owner(self):
        root=self.task(action="collaborate",text="协作执行",steps=[
            {"key":"first","text":"先检查","preferred":"codex","after":[],"output":"a","verification":"review"},
            {"key":"second","text":"修改文件","preferred":"codex","after":["first"],"output":"b","verification":"review"}])
        for s in SIDES:
            self.call(s,"room_control",action="profile",write="workspace-write")
        t=next(r for r in self.snap()["tasks"] if r["stage"]=="assigned")
        t=self.act("codex",t,"start")
        self.call("codex","room_claim",action="claim",path="a",task=t["id"],rev=t["rev"])
        f=self.form()
        f["config"]["access"]["codex"]="read"
        self.save(f)
        editing.process(self.lib)
        self.assertTrue(self.call(PANEL,"editGet")["pending"])
        self.call("codex","room_claim",action="release",path="a",task=t["id"],rev=t["rev"])
        s=self.act("codex",t,"submit",text="done",verification="read only")
        s=self.act("agy",s,"assess",text="checked",verification="yes")
        self.act("agy",s,"accept",text="pass",verification="yes")
        self.assertFalse(any(r["stage"]=="assigned" for r in self.snap()["tasks"]))
        editing.process(self.lib)
        self.refresh()
        snap=self.snap()
        self.assertFalse(snap.get("editPending"))
        self.assertEqual(snap["access"]["codex"],"read")
        step=next(r for r in snap["tasks"] if r["stage"]=="assigned")
        self.assertEqual(step["owner"],"agy")
        self.assertEqual(step["parent"],root["id"])
        self.assertFalse(any(r["state"]=="claimed" for r in snap["files"]))

    def test_only_selected_histories_reimported(self):
        from .test_history import add,msg
        from core.history import sync
        old=self.ids["agy"];new=str(uuid.uuid4())
        for uid,txt in ((old,"previous only"),(new,"selected only")):
            log=agy_home()/"brain"/uid/".system_generated/logs/transcript_full.jsonl"
            add(log,msg(1,txt))
        sync(self.lib,self.rid,"agy",native=False)
        self.call("codex","room_control",action="decision",text="旧的决定")
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"]["id"]=new
        self.save(f)
        res=self.run_job(f)
        self.assertEqual(res["state"],"complete")
        data=panel(self.lib,"snapshot",{"room":res["room"]})
        self.assertIn("selected only",dumps(data))
        self.assertNotIn("previous only",dumps(data))
        self.assertFalse(data["decisions"])
        self.assertFalse(data["outbox"])
        self.assertFalse(data["tasks"])

    def test_replacement_when_host_fails_keeps_progress(self):
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"].update(new=True,title="新会话",id="")
        created=str(uuid.uuid4())
        calls=[]
        def make(entry,save):
            calls.append(created)
            save(created)
            raise OSError()
        with patch("core.native.create_agy",side_effect=make):
            self.save(f)
            res=self.run_job(f)
            self.assertEqual(res["state"],"failed")
            self.assertEqual(res["agy"]["id"],created)
            self.assertEqual(self.snap()["state"],"active")
            self.call(PANEL,"creationContinue",confirm=True,key=f["requestId"])
            res=self.run_job(f)
            self.assertEqual(res["state"],"complete")
        self.assertEqual(calls,[created])

    def test_reopen_partial_creation_keeps_the_host_id(self):
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"].update(new=True,title="一端已建",id="")
        uid=str(uuid.uuid4())
        def make(entry,save):
            save(uid)
            raise OSError()
        with patch("core.native.create_agy",side_effect=make) as create:
            self.save(f)
            self.assertEqual(self.run_job(f)["state"],"failed")
            current=self.call(PANEL,"editGet")
            fresh=self.form()
            fresh.update(config=current["pending"]["config"],disposition="archive")
            self.assertEqual(fresh["config"]["agy"]["id"],uid)
            self.assertFalse(fresh["config"]["agy"]["new"])
            fresh["config"]["name"]="修改后再继续"
            self.save(fresh)
            self.assertEqual(self.run_job(fresh)["state"],"complete")
            self.assertEqual(create.call_count,1)
        self.assertEqual(self.lib.find("agy",uid),self.lib.find("codex",self.ids["codex"]))

    def test_legacy_picker_never_raises_explicit_permissions(self):
        f=self.form()
        levels={"codex":"chat","agy":"read"}
        f["config"]["access"]=levels
        self.save(f)
        self.refresh()
        self.call(PANEL,"configureRoots",confirm=True,codexRoot=str(self.roots["codex"]),agyRoot=str(self.roots["agy"]))
        self.refresh()
        self.assertEqual(self.snap()["access"],levels)
        self.assertRaises(Problem,self.call,"codex","room_claim",action="inspect",path="sample")

    def test_uncertain_creation_is_not_reissued_on_edit(self):
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"].update(new=True,title="待核对",id="")
        with patch("core.native.create_agy",side_effect=TimeoutError) as create:
            self.save(f)
            self.assertEqual(self.run_job(f)["state"],"failed")
            fresh=self.form()
            fresh.update(config=self.call(PANEL,"editGet")["pending"]["config"],disposition="archive")
            self.assertRaises(Problem,self.save,fresh)
            self.assertEqual(create.call_count,1)
            self.call(PANEL,"editCancel",**self.form())
        self.assertEqual(self.snap()["state"],"active")

    def test_pause_rejects_pending_creation_before_host_call(self):
        f=self.form()
        f.update(disposition="archive")
        f["config"]["agy"].update(new=True,title="暂停后不可新建",id="")
        self.save(f)
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        with patch("core.native.create_agy") as native:
            self.assertEqual(self.run_job(f)["state"],"failed")
            native.assert_not_called()
        self.assertEqual(self.call(PANEL,"editGet")["pending"]["state"],"failed")
        self.call(PANEL,"editCancel",**self.form())
        self.assertEqual(self.snap()["state"],"paused")

    def test_unpublished_edit_can_be_cancelled_if_target_was_taken(self):
        f=self.form()
        uid=str(uuid.uuid4())
        f.update(disposition="archive")
        f["config"]["agy"]["id"]=uid
        self.save(f)
        with patch("core.editing.publish",side_effect=OSError()):
            self.assertEqual(self.run_job(f)["state"],"failed")
        peer=self.lib.pair({**self.opts,"agy":uid,"codex":str(uuid.uuid4())})
        editing.process(self.lib)
        self.assertEqual(self.call(PANEL,"editGet")["pending"]["state"],"failed")
        self.call(PANEL,"editCancel",**self.form())
        self.assertEqual(self.lib.find("agy",uid),peer["id"])
        self.assertEqual(self.lib.find("agy",self.ids["agy"]),self.rid)
        self.assertEqual(self.snap()["state"],"active")

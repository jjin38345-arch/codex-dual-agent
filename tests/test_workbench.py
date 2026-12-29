from .support import *


class Workbench(RoomTest):
    def test_sidecar_palette_does_not_share_host_variable_names(self):
        import re
        from core.assets import STYLES,UI
        css="\n".join((UI/file).read_text("utf8") for file in STYLES)
        names=set(re.findall(r"(--[\w-]+)\s*:",css))
        values=set(re.findall(r"var\((--[\w-]+)",css))
        self.assertTrue(values<=names,values-names)
        # Only these two SVG-local properties are set directly on the hero card.
        for name in (names|values)-{"--stamp-top","--stamp-bottom"}:
            self.assertTrue(name.startswith("--cda-"),name)
        for declaration in re.findall(r":root[^{]*\{([^}]*)\}",css):
            self.assertNotIn("--stamp-",declaration)
        self.assertIn("--cda-muted",values)

    def test_text_and_controls_contrast_in_both_palettes(self):
        import re
        from core.assets import UI
        source=(UI/"style.css").read_text("utf8")
        def lum(hex_value):
            digits=hex_value.lstrip("#")
            if len(digits)==3:
                digits="".join(c*2 for c in digits)
            def linear(c):
                c/=255
                return c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4
            return sum(weight*linear(value) for weight,value in
                       zip((.2126,.7152,.0722),bytes.fromhex(digits)))
        palettes=re.findall(r":root[^{]*\{([^}]*)\}",source)[:2]
        self.assertEqual(len(palettes),2)
        for declaration in palettes:
            palette=dict(re.findall(r"--cda-([\w-]+):\s*(#[a-f0-9]+)",declaration))
            palette["white"]="#fff"
            for fg,backgrounds in (("muted","page bg tint chip wash rail"),("faint","field tint"),
                                   ("text","page bg tint"),("ink","page bg"),("blue","page bg wash"),
                                   ("white","button button-hover"),("green","mint bg"),("amber","warn bg"),
                                   ("purple","lilac bg"),("del","delwash bg")):
                for bg in backgrounds.split():
                    low,high=sorted([lum(palette[fg]),lum(palette[bg])])
                    self.assertGreaterEqual((high+.05)/(low+.05),4.5,(fg,bg,palette[fg],palette[bg]))

    def test_same_home_summary_is_not_resent_and_no_identity_in_offline_room(self):
        first=panel(self.lib,"workbench",{})
        self.assertEqual(panel(self.lib,"workbench",{"ifMatch":first["signature"]}),{"unchanged":True})
        self.task(owner="agy")
        later=panel(self.lib,"workbench",{"ifMatch":first["signature"]})
        self.assertNotEqual(first["signature"],later["signature"])
        with patch.object(self.lib,"connect",side_effect=Problem("不可用")):
            offline=panel(self.lib,"workbench",{})
        self.assertEqual(offline["rooms"][0]["state"],"offline")
        for session in self.ids.values():
            self.assertNotIn(session,dumps(first)+dumps(offline))

    def test_no_archive_activity_for_rejected_credentials(self):
        with patch("core.service.sync") as sync:
            self.assertRaises(Problem,self.call,"codex","room_context",ref="not-a-ref")
            self.assertRaises(Problem,self.call,"agy","room_task",text="过期请求",epoch=self.epoch+1)
            sync.assert_not_called()
        self.assertFalse(self.snap()["tasks"])

    def test_waiting_is_not_an_issue_without_work_and_open_cannot_ack(self):
        from core import alerts,presence
        with self.lib.connect(self.rid) as db:
            presence.observe(db,"agy","user","host")
        self.assertFalse(self.row()["issues"])
        self.read("room_send",text="确认资料",to="agy")
        pending=self.snap()["outbox"]
        self.assertEqual(self.row()["issues"][0]["reason"],"user")
        key=alerts.collect(self.lib,self.rid)[0]["key"]
        self.assertEqual(self.read("notificationOpen",key=key)["reason"],"user")
        self.assertEqual(self.snap()["outbox"],pending)
        with self.lib.connect(self.rid) as db:
            presence.observe(db,"agy","busy","host")
        self.assertFalse(self.row()["issues"])
        self.assertEqual(self.read("notificationOpen",key=key)["state"],"stale")

    def test_quiet_time_and_denied_channel_never_schedule_a_retry(self):
        import ctypes
        import threading
        from unittest.mock import Mock
        from core import win_notice
        if os.name!="nt":
            self.skipTest("Windows-only API boundary")
        # Use synthetic Win32 calls, never a real notification, icon or window.
        host=Mock()
        def quiet(pointer):
            pointer._obj.value=6
            return 0
        host.shell32.SHQueryUserNotificationState.side_effect=quiet
        with patch.dict(os.environ,{"CDA_OFFLINE":"0"}),patch.object(ctypes,"windll",host):
            self.assertFalse(win_notice.notify("仅测试","说明",threading.Event()))
            host.user32.CreateWindowExW.assert_not_called()
            host.shell32.SHQueryUserNotificationState.side_effect=lambda p:setattr(p._obj,"value",5) or 0
            host.user32.CreateWindowExW.return_value=13
            host.user32.LoadIconW.return_value=1
            host.shell32.Shell_NotifyIconW.return_value=0
            self.assertFalse(win_notice.notify("仅测试","说明",threading.Event()))
            self.assertEqual([x.args[0] for x in host.shell32.Shell_NotifyIconW.call_args_list],[0,2])
            host.user32.DestroyWindow.assert_called_once_with(13)

    def test_app_exited_and_suppressed_old_alerts(self):
        from core import alerts
        from unittest.mock import Mock
        self.approve()
        stopped=Mock(sidecar=False)
        stopped.done.is_set.return_value=True
        with patch.dict(os.environ,{"CDA_OFFLINE":"0"}),patch("core.win_notice.notify") as native:
            alerts.run(stopped)
            stopped.lib.list.assert_not_called()
            native.assert_not_called()
        self.assertEqual(alerts.collect(self.lib,self.rid,baseline=True),[])
        self.assertEqual(alerts.collect(self.lib,self.rid),[])
        self.assertEqual(self.row()["issues"][0]["kind"],"decision")

    def read(self, name="workbench", **args):
        return self.call(PANEL,name,**args)

    def row(self):
        return next(x for x in self.read()["rooms"] if x["id"]==self.rid)

    def approve(self):
        a=self.task("agy","核对计划",complex=True)
        a=self.act("agy",a,"opinion",text="分工")
        a=self.act("codex",a,"opinion",text="复查")
        return self.act("agy",a,"propose",text="请先确认",differences="无",cost="无",risks="无",verification="检查")

    def test_approval_and_verification_separate_no_duplicate(self):
        a=self.approve()
        b=self.task("agy","核对表格")
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET state='uncertain' WHERE task=?",(b["id"],))
        row=self.row()
        self.assertEqual((row["roots"],row["ongoing"]),(2,2))
        self.assertEqual({(x["kind"],x["task"]) for x in row["issues"]},
                         {("decision",a["id"]),("check",b["id"])})
        self.assertNotIn(self.ids["agy"],dumps(row))
        self.assertNotIn(self.refs["codex"],dumps(row))
        self.assertNotIn("请先确认",dumps(row))
        self.act(PANEL,a,"approve")
        self.assertEqual(len(self.row()["issues"]),1)
        self.call(PANEL,"room_control",action="pause")
        self.assertFalse(self.row()["issues"])

    def test_one_root_and_truthful_reviewer(self):
        a=self.task("agy","整理材料",action="collaborate")
        step=next(t for t in self.snap()["tasks"] if t["parent"]==a["id"])
        step=self.act(step["owner"],step,"start")
        step=self.act(step["owner"],step,"submit",text="我的结论",verification="数据依据")
        row=self.row()
        self.assertEqual((row["roots"],row["ongoing"],row["issues"]),(1,1,[]))
        current=row["focus"]
        self.assertEqual(current["actors"],[opposite(step["owner"])])
        self.assertEqual(current["action"],"assess")
        self.assertNotIn("我的结论",dumps(row))
        data=self.read("roomView",view="tasks",task=step["id"])
        self.assertEqual(data["current"],a["id"])
        self.assertEqual(len(data["tasks"]),2)
        self.assertEqual(next(t for t in data["tasks"] if t["parent"])["handoff"]["kind"],"evidence")
        self.assertNotIn("events",data)
        self.assertNotIn("files",data)
        self.assertIn("events",self.read("roomView",view="chat"))

    def test_old_approval_beyond_snapshot_limit_is_reachable(self):
        a=self.approve()
        with self.lib.connect(self.rid) as db:
            for i in range(155):
                db.execute("INSERT INTO tasks(id,text,owner,lead,parent,stage,created,updated) VALUES(?,?,?,?,'','accepted',?,?)",
                           ("T-large-"+str(i),"完成","agy","codex",now()+i,now()+i))
        row=self.row()
        self.assertEqual((row["roots"],row["ongoing"]),(156,1))
        self.assertEqual(row["issues"][0]["task"],a["id"])
        seen=[]
        for start in range(0,156,24):
            view=self.read("roomView",view="tasks",offset=start)
            seen.extend(t["id"] for t in view["roots"])
        self.assertEqual(len(set(seen)),156)
        self.assertIn(a["id"],seen)
        self.assertEqual(self.read("roomView",view="tasks",task="T-large-3")["current"],"T-large-3")

    def test_route_never_guesses_and_epoch_is_checked(self):
        other_ids={s:str(uuid.uuid4()) for s in SIDES}
        other=self.lib.pair({**self.opts,**other_ids,"name":"第二个项目"})
        for key,state in [(None,"choose"),("wrong","choose"),(str(uuid.uuid4()),"unbound")]:
            self.assertEqual(self.read("roomRoute",side="agy",session=key)["state"],state)
        for s in SIDES:
            result=self.read("roomRoute",side=s,session=other_ids[s])
            self.assertEqual((result["room"],result["view"]),(other["id"],"chat"))
        self.assertRaises(Problem,self.read,"roomView",view="tasks",epoch=0)
        self.assertRaises(Problem,self.call,"agy","roomRoute",session=self.ids["agy"])
        self.call(PANEL,"room_control",action="pause")
        self.assertEqual(self.read("roomRoute",side="agy",session=self.ids["agy"])["state"],"paused")

    def test_files_and_withdrawn_decisions(self):
        a=self.task()
        with self.lib.connect(self.rid) as db:
            for n in range(80):
                path="清单/"+str(n)+".md"
                db.execute("INSERT INTO files(path,task,updated,state,version) VALUES(?,?,?,?,?)",
                           (path,a["id"],now()+n,"committed",n+1))
                db.execute("INSERT INTO versions(path,task,at,note) VALUES(?,?,?,?)",(path,a["id"],now()+n,"验证"))
        item=self.read("room_control",action="decision",text="旧要求")
        self.read("room_control",action="invalidate",decision=item["decision"])
        self.read("room_control",action="decision",text="现行要求")
        self.assertEqual(self.read("libraryPage",section="files",offset=40)["total"],80)
        self.assertEqual(self.read("libraryPage",section="versions",path="清单/1.md")["total"],1)
        self.assertEqual(self.read("libraryPage",section="decisions")["total"],1)
        self.assertEqual(self.read("libraryPage",section="decisions",withdrawn=True)["total"],2)
        self.assertRaises(Problem,self.read,"libraryPage",section="bogus")

    def test_pending_file_filter_follows_renewals_and_last_page_shrink(self):
        t=self.task(owner="codex")
        def batch(op,n):
            return self.call("codex","room_claim",action="batch",operation=op,task=t["id"],rev=t["rev"],
                             items=[{"path":"outputs/"+str(i)} for i in range(n)])
        batch("claim",41)
        self.assertEqual(self.read("roomView",view="tasks")["pendingFiles"],41)
        last=self.read("libraryPage",task=t["id"],section="files",offset=40,pendingOnly=True)
        self.assertEqual(len(last["items"]),1)
        batch("release",2)
        last=self.read("libraryPage",task=t["id"],section="files",offset=40,pendingOnly=True)
        self.assertEqual((last["total"],last["offset"]),(39,0))
        self.assertEqual(self.read("libraryPage",section="files")["total"],41)
        self.assertEqual(self.read("roomView",view="tasks")["pendingFiles"],39)

    def test_only_panel_may_open_safe_alerts(self):
        from core import alerts
        seen=[]
        alerts.collect(self.lib,self.rid,baseline=True)
        a=self.approve()
        before=self.snap()
        self.assertEqual(alerts.publish(self.lib,self.rid,seen.append),1)
        self.assertEqual(alerts.publish(self.lib,self.rid,seen.append),0)
        self.assertEqual(len(seen),1)
        item=seen[0]
        self.assertNotIn(self.rid,dumps(item))
        self.assertNotIn(a["id"],dumps(item))
        self.assertNotIn("核对计划",dumps(item))
        self.assertEqual(self.read("notificationOpen",key=item["key"])["task"],a["id"])
        self.assertEqual(before["tasks"],self.snap()["tasks"])
        self.assertEqual(before["outbox"],self.snap()["outbox"])
        self.act(PANEL,a,"approve")
        self.assertEqual(self.read("notificationOpen",key=item["key"])["state"],"stale")
        self.assertRaises(Problem,self.call,"codex","notificationOpen",key=item["key"])

    def test_outage_and_restart_no_flood(self):
        from core import alerts
        self.approve()
        self.assertFalse(alerts.collect(self.lib,self.rid,baseline=True))
        self.assertFalse(alerts.collect(self.lib,self.rid))
        self.read("notificationPrefs",enabled=False)
        self.approve()
        seen=[]
        self.assertEqual(alerts.publish(self.lib,self.rid,seen.append),0)
        self.read("notificationPrefs",enabled=True)
        self.assertEqual(alerts.publish(self.lib,self.rid,seen.append),0)
        self.assertFalse(seen)
        self.approve()
        def unavailable(item):
            raise OSError("OS unavailable")
        self.assertEqual(alerts.publish(self.lib,self.rid,unavailable),0)
        self.assertEqual(len(self.row()["issues"]),3)
        self.assertFalse(alerts.collect(self.lib,self.rid))

    def test_root_completion_once_not_per_step(self):
        from core import alerts
        alerts.collect(self.lib,self.rid,baseline=True)
        t=self.task()
        child=self.task(parent=t["id"])
        child=self.act(child["owner"],child,"submit",text="步骤")
        self.act(PANEL,child,"accept")
        self.assertFalse(alerts.collect(self.lib,self.rid))
        t=self.act(t["owner"],t,"submit",text="交付")
        self.act(PANEL,t,"accept")
        records=alerts.collect(self.lib,self.rid)
        self.assertEqual([x["kind"] for x in records],["complete"])
        self.assertFalse(alerts.collect(self.lib,self.rid))
        self.assertTrue(self.read("notificationHistory")["items"])
        self.call(PANEL,"room_control",action="pause")
        self.assertEqual(self.read("notificationOpen",key=records[0]["key"])["state"],"stale")

    def test_host_entries_require_the_exact_chat_not_a_caller_supplied_id(self):
        from core.host import LocalServer
        from core.appview import AppView
        with LocalServer(self.lib) as s:
            ticket=s.issue({"side":"codex","session":self.ids["codex"]})
            self.assertNotIn(self.rid,dumps(ticket))
            response=s.exchange(ticket["ticket"])
            self.assertEqual(response["entry"]["room"],self.rid)
            self.assertNotIn(self.ids["codex"],dumps(response))
            self.assertRaises(Problem,s.exchange,ticket["ticket"])
            self.assertNotIn("entry",s.exchange(s.issue()["ticket"]))
        for side in SIDES:
            view=AppView(side)
            view.negotiate({"capabilities":{"extensions":{"io.modelcontextprotocol/ui":{},
                              **({"com.google.antigravity/ui":{}} if side=="agy" else {})}}})
            key=view.handle(self.lib,"room_center",{})["_meta"]["viewKey"]
            args={"key":key,"action":"roomRoute","args":{"side":side,"session":self.ids[side]}}
            def invoke(session):
                return view.handle(self.lib,"room_ui",args,host_session=session)["_meta"]["panel"]
            if side=="codex":
                self.assertEqual(invoke(None)["state"],"choose")
                self.assertEqual(invoke(str(uuid.uuid4()))["state"],"unbound")
                self.assertEqual(invoke(self.ids[side])["room"],self.rid)
            else:
                self.assertEqual(invoke(self.ids[side])["state"],"home")

    def test_no_automatic_pending_action_from_project_open(self):
        from core import alerts
        a=self.approve()
        before=self.snap()
        self.assertEqual(len(alerts.collect(self.lib,self.rid)),1)
        for _ in range(2):
            self.read("roomRoute",side="agy",session=self.ids["agy"])
            self.read("workbench")
            self.read("notificationHistory")
            for v in ("chat","tasks","library"):
                self.read("roomView",view=v,task=a["id"])
        after=self.snap()
        self.assertEqual(before["outbox"],after["outbox"])
        self.assertEqual(before["peers"],after["peers"])
        self.assertEqual(before["tasks"],after["tasks"])

    def test_cross_window_expired_approval_is_not_replayed(self):
        a=self.approve()
        record=self.read("roomView",view="tasks")["tasks"][0]
        self.act(PANEL,a,"approve")
        before=self.snap()
        self.assertRaises(Problem,self.act,PANEL,record,"approve")
        after=self.snap()
        self.assertEqual(before["tasks"],after["tasks"])
        self.assertEqual(before["outbox"],after["outbox"])

    def test_offline_notification_is_not_a_model_message(self):
        from core import alerts,win_notice
        import threading
        with patch("core.delivery.enqueue") as out:
            self.assertFalse(win_notice.notify("提醒","说明",threading.Event()))
            self.read("notificationPrefs",enabled=False)
            self.assertFalse(alerts.preferences()["enabled"])
            self.assertRaises(Problem,self.read,"notificationPrefs",enabled="true")
            out.assert_not_called()

    def test_two_collectors_claim_one_and_only_one_incident(self):
        from concurrent.futures import ThreadPoolExecutor
        from core import alerts
        self.approve()
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(lambda _:alerts.collect(self.lib,self.rid),range(3)))
        self.assertEqual(sum(map(len,results)),1)
        self.assertEqual(len(alerts.history(self.lib)["items"]),1)

    def test_global_view_and_installed_assets_include_all_modules(self):
        import shutil
        import subprocess
        from core.appview import html
        from core.assets import ASSETS,SCRIPTS,STYLES,validate
        data=validate()
        self.assertTrue(all(data.count('"/'+x+'"')==1 for x in [*STYLES,*SCRIPTS]))
        self.assertTrue(all("/"+x in ASSETS for x in [*SCRIPTS,*STYLES]))
        doc=html()
        self.assertNotIn('<script src=',doc)
        self.assertNotIn('<link rel="stylesheet"',doc)
        self.assertIn("function renderHome(",doc)
        self.assertIn("function renderTasks(",doc)
        if node:=shutil.which("node"):
            script=doc.split("<script>",1)[1].split("</script>",1)[0]
            subprocess.run([node,"--check","-"],input=script,encoding="utf8",check=True,timeout=15,**app_args())

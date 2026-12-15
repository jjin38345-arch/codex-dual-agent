"""Current tool surface, budget and hook regressions with synthetic rooms only."""
import subprocess
import sys

from .support import *
from core import mcp
from core.appview import AppView
from core.context import cost
from core.hooks import handle
from core.store import emit


class ToolVisibility(RoomTest):
    def listed(self,side="codex",ui=False):
        view=AppView(side)
        if ui:
            view.negotiate({"capabilities":{"extensions":{"io.modelcontextprotocol/ui":{}}}})
        return {t["name"] for t in mcp.result({"id":1,"method":"tools/list"},
                self.lib,side,None,view)["result"]["tools"]}

    def test_only_current_tools_even_with_old_preferences(self):
        expected={"room_"+n for n in ("pair","context","search","send","task","claim","report","control")}
        self.assertEqual(set(mcp.NAMES),expected)
        stale=home()/"tool-visibility.json"
        atomic(stale,dumps({"legacy":True}))
        for side in SIDES:
            self.assertEqual(self.listed(side),expected)
            self.assertEqual(self.listed(side,True),expected|{"room_center","room_ui"})
        self.assertLess(len(dumps(mcp.tools()).encode()),6400)
        self.assertEqual(read_json(stale),{"legacy":True})

    def test_retired_calls_never_reach_dispatch_or_room(self):
        before=self.snap()
        for command in ("doctor","probe","session","guard","sync","dispatch","watch","peek"):
            name="codex_"+command
            with self.subTest(name=name):
                request={"id":1,"method":"tools/call","params":{"name":name,"arguments":{}}}
                with patch("core.mcp.dispatch") as send:
                    for side in SIDES:
                        self.assertTrue(mcp.result(request,self.lib,side,None)["result"]["isError"])
                    send.assert_not_called()
                with patch("core.service.operate") as operate:
                    self.assertRaises(Problem,self.call,"agy",name)
                    operate.assert_not_called()
        after=self.snap()
        for k in ("tasks","outbox","files","seq","state","epoch"):
            self.assertEqual(after[k],before[k])

    def test_no_preferences_endpoint_or_switch(self):
        self.assertNotIn("toolPreferences",panel(self.lib,"list",{}))
        for op in ("toolPreferences","setToolPreferences"):
            self.assertRaises(Problem,panel,self.lib,op,{"legacy":True,"confirm":True})
        self.assertFalse((home()/"tool-visibility.json").exists())
        js=(Path(__file__).resolve().parents[1]/"ui/panel.js").read_text(encoding="utf8")
        for value in ("toolPreferences","setToolPreferences","legacyTools","旧版 MCP 工具"):
            self.assertNotIn(value,js)

    def test_retired_cli_commands_refused_and_current_diagnostics_available(self):
        import contextlib
        import io
        from core.__main__ import main
        for name in ("probe","session","guard","sync","dispatch","watch","peek"):
            with self.subTest(name=name),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as err:
                main([name])
            self.assertEqual(err.exception.code,2)
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            main(["doctor","--allowlist","unused"])
        res=subprocess.run([sys.executable,"-B","-X","utf8","-m","core","doctor"],
                capture_output=True,check=True,timeout=8,encoding="utf8",**app_args())
        self.assertEqual(json.loads(res.stdout)["version"],mcp.__version__)
        self.assertEqual(main(["list"])["rooms"][0]["id"],self.rid)

    def test_retired_modules_absent_from_both_bundles(self):
        from scripts.assemble import assemble
        from scripts.release import whitelist
        root=Path(__file__).resolve().parents[1]
        for name in ("core/legacy.py","plugins/shared/codex_bridge.py"):
            self.assertNotIn(name,whitelist())
            self.assertFalse((root/name).exists())
        agy,market=assemble(self.base/"plugins",sys.executable)
        for target in (agy,market/"plugins"/"codex-dual-agent"):
            self.assertFalse(any(target.rglob("codex_bridge.py")))
            self.assertFalse((target/"core/legacy.py").exists())
            self.assertTrue((target/"core/doctor.py").is_file())
            self.assertTrue((target/"core/mcp.py").is_file())
            self.assertTrue((target/"entry.py").is_file())


class LeanContext(RoomTest):
    def context(self,**args):
        response=self.call("codex","room_context",**args)
        with self.lib.connect(self.rid,False) as db:
            budget=get(db,"context:codex")["budget"]
        self.assertLessEqual(cost(response["brief"]),budget)
        return response,budget

    def hook(self,event="UserPromptSubmit",**extra):
        return handle("codex",event,{"session_id":self.ids["codex"],**extra},self.lib)

    def test_unpaired_and_idle_paired_chats_remain_silent(self):
        for side,event,session,field in (("codex","UserPromptSubmit","session_id","prompt"),
                                         ("agy","PreInvocation","conversationId","lastUserInput")):
            for uid in (str(uuid.uuid4()),self.ids[side]):
                for event_name in ("SessionStart",event,"PostToolUse","PostCompact",event):
                    self.assertEqual(handle(side,event_name,{session:uid,field:"普通问答","model":"demo"},self.lib),{})
        self.assertFalse(self.snap()["tasks"])
        self.assertFalse(self.snap()["outbox"])

    def test_passive_sync_does_not_nudge_the_model(self):
        self.hook("SessionStart")
        for kind in ("user","assistant","claim","file","progress","delivery","receipt"):
            with self.lib.connect(self.rid) as db:
                emit(db,"agy",kind,"不能放进提示")
            self.assertFalse(self.hook(prompt="继续聊别的"))
            self.assertFalse(self.hook("PostToolUse"))
        self.assertFalse(self.call("agy","room_send",text="只同步",reason="update")["notices"])
        self.assertFalse(self.hook(prompt="本地问题"))
        self.assertFalse(self.hook("PostToolUse"))

    def test_one_hint_per_new_item_across_hooks(self):
        self.call("agy","room_send",reason="question",text="不能注入的原文")
        h=self.hook("PostToolUse")
        self.assertIn("room_context",dumps(h))
        self.assertNotIn("不能注入的原文",dumps(h))
        for _ in range(5):
            self.assertFalse(self.hook(prompt="普通问答"))
            self.assertFalse(self.hook("PostToolUse"))
        self.assertEqual(len(self.context()[0]["notices"]),1)
        self.call("agy","room_send",reason="question",text="第二条")
        self.assertIn("room_context",dumps(self.hook(prompt="继续")))
        self.assertFalse(self.hook("PostToolUse"))
        self.assertEqual(len(self.context()[0]["notices"]),1)

    def test_solo_turn_keeps_pending_for_next_turn(self):
        self.call("agy","room_send",reason="question",text="留到下一轮")
        self.assertFalse(self.hook(prompt="这次你自己完成",turn_id="one"))
        self.assertFalse(self.hook("PostToolUse"))
        self.assertEqual(self.snap()["outbox"][0]["state"],"waiting")
        self.assertTrue(self.hook(prompt="现在查看待办",turn_id="two"))
        self.assertEqual(len(self.context()[0]["notices"]),1)

    def test_budget_depends_on_actual_work(self):
        self.context()
        self.call("agy","room_send",reason="question",text="简短问题")
        light,n=self.context()
        self.assertEqual(n,600)
        self.assertIn("简短问题",light["brief"])
        basic=self.task(text="短任务",owner="codex")
        _,n=self.context(task=basic["id"])
        self.assertEqual(n,1000)
        complex_task=self.task(text="先协商",complex=True)
        _,n=self.context(task=complex_task["id"])
        self.assertEqual(n,1500)
        _,n=self.context(recover=True)
        self.assertEqual(n,2000)

    def test_no_repeated_active_task_body_but_keep_routing(self):
        self.context()
        self.task(action="collaborate",text="共同完成文字核对",
                  steps=[dict(key="one",text="核对摘要",after=[],output="结果",verification="检查",preferred="codex")])
        first,_=self.context()
        self.assertTrue(first["next"])
        self.assertIn("核对摘要",first["brief"])
        repeat,_=self.context()
        self.assertEqual(repeat["next"],first["next"])
        self.assertEqual(repeat["brief"],"")
        self.hook("PostCompact")
        self.assertTrue(self.hook("SessionStart"))
        restored,limit=self.context()
        self.assertTrue(restored["recover"])
        self.assertIn("核对摘要",restored["brief"])
        self.assertEqual(limit,2000)
        self.assertFalse(self.context()[0]["brief"])
        self.assertIn("核对摘要",self.context(task=first["next"][0]["task"])[0]["brief"])

    def test_long_question_survives_reduced_budget_and_paging(self):
        self.context()
        text="甲乙丙"*900+"重要尾句"
        req=self.call("agy","room_send",text=text,reason="question")
        ctx,n=self.context()
        self.assertEqual(n,600)
        self.assertTrue(ctx["partial"])
        self.assertLess(ctx["through"],req["seq"])
        pages=0
        while ctx["nextPage"] and pages<12:
            pages+=1
            ctx,n=self.context(page=ctx["nextPage"])
            self.assertEqual(n,1500)
        self.assertFalse(ctx["nextPage"])
        self.assertIn("重要尾句",ctx["brief"])
        self.assertGreaterEqual(ctx["through"],req["seq"])

class PatchOnly(RoomTest):
    def test_preserves_stopped_task_and_rejects_running_task(self):
        from core.upgrade import snapshot_guard,patch_in_use
        from core.maintenance import busy
        backup=home()/"backups"/"20260101-000000-abcdef"
        backup.mkdir(parents=True)
        t=self.act("codex",self.task(owner="codex"),"start")
        with self.lib.connect(self.rid) as db:
            put(db,"presence:codex",{"state":"idle","at":now()-90,"since":now()-90})
        self.assertTrue(patch_in_use(self.lib))
        with self.assertRaises(Problem):
            with snapshot_guard(self.lib.root,backup,plugin_only=True):
                self.fail()
        self.assertFalse((self.lib.root/".switching").exists())
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        before=self.snap()
        self.assertTrue(busy(self.lib))
        self.assertFalse(patch_in_use(self.lib))
        with snapshot_guard(self.lib.root,backup,plugin_only=True):
            self.assertTrue((self.lib.root/".switching").exists())
            with self.assertRaises(Problem):
                self.call(PANEL,"room_control",action="resume")
        self.assertFalse((self.lib.root/".switching").exists())
        self.assertEqual(self.snap()["tasks"],before["tasks"])
        self.assertEqual(self.snap()["state"],"paused")
        self.assertEqual(self.snap()["epoch"],before["epoch"])
        from core.upgrade import restore_copy
        self.assertTrue((restore_copy(backup,self.lib.root)/"rooms"/self.rid/"conversation.db").exists())
        self.assertEqual(self.snap()["tasks"][0]["id"],t["id"])

    def test_patch_requires_clear_queue_and_no_drafts(self):
        from core.upgrade import patch_in_use
        self.assertFalse(patch_in_use(self.lib))
        self.call("agy","room_send",text="待处理问题",reason="question")
        self.assertTrue(patch_in_use(self.lib))
        self.call("codex","room_context")
        self.assertFalse(patch_in_use(self.lib))
        with self.lib.connect(self.rid) as db:
            put(db,"pendingEdit",{"state":"draft"})
        self.assertTrue(patch_in_use(self.lib))

    def test_failed_snapshot_unfreezes_without_resuming(self):
        from core.upgrade import snapshot_guard
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        with patch("core.backups.create",side_effect=OSError("test")):
            with self.assertRaises(OSError):
                with snapshot_guard(self.lib.root,self.base/"mock",plugin_only=True):
                    self.fail()
        self.assertEqual(self.snap()["state"],"paused")
        self.assertFalse((self.lib.root/".switching").exists())

    def test_host_stop_alone_cannot_override_running_work(self):
        from core.upgrade import patch_in_use
        self.act("codex",self.task(owner="codex"),"start")
        handle("codex","Stop",{"session_id":self.ids["codex"]},self.lib)
        self.assertTrue(patch_in_use(self.lib))


class HintEdges(RoomTest):
    def test_current_turn_already_fetched_and_passive_output_do_not_reinject(self):
        self.task(action="collaborate",text="共同校对",
                  steps=[dict(key="one",text="核对摘要",after=[],output="结果",verification="检查",preferred="agy")])
        self.assertTrue(self.call("agy","room_context")["next"])
        user={"conversationId":self.ids["agy"],"lastUserInput":"查看材料","initialNumSteps":20}
        self.assertFalse(handle("agy","PreInvocation",user,self.lib))
        self.assertFalse(handle("agy","PreInvocation",user,self.lib))
        with self.lib.connect(self.rid) as db:
            emit(db,"codex","assistant","普通补充消息")
        self.assertFalse(handle("agy","PreInvocation",user,self.lib))
        self.assertTrue(handle("agy","PreInvocation",dict(user,modelName="changed"),self.lib))
        self.assertTrue(self.call("agy","room_context")["recover"])

    def test_chat_only_cannot_use_project_tools(self):
        cfg=self.call(PANEL,"editGet")
        cfg["config"]["access"]["agy"]="chat"
        edit=dict(config=cfg["config"],stamp=cfg["stamp"],requestId=token(),confirm=True)
        plan=self.call(PANEL,"editPreview",**edit)
        self.call(PANEL,"editSave",plan=plan["plan"],**edit)
        self.refresh()
        with self.assertRaisesRegex(Problem,"未授权"):
            self.call("agy","room_claim",action="inspect",path="message.md")
        self.assertFalse(self.snap()["tasks"])
        self.assertFalse(self.snap()["outbox"])

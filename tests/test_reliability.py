"""Transport recovery and expiring panels. Only synthetic rooms and fake host calls."""
from .support import *
from core import pairing, relay, presence, delivery, mcp, hooks
from core.adapters import send_native
from core.delivery import outstanding, deliver
from core.appview import AppView
from core.host import LocalServer
from core.history import accept
from unittest.mock import Mock
import subprocess
import sys
import http.client
import threading


class DeliveryRecovery(RoomTest):
    def setUp(self):
        super().setUp()
        self.project=str(uuid.uuid4())
        env=patch.dict(os.environ,ANTIGRAVITY_AGENTAPI_EXE=sys.executable,
                       ANTIGRAVITY_LS_ADDRESS="synthetic",ANTIGRAVITY_PROJECT_ID=str(uuid.uuid4()))
        env.start()
        self.addCleanup(env.stop)

    def request(self,text="单次请求"):
        return self.call(PANEL,"room_send",text=text,to="agy")["notices"][0]

    def state(self,n):
        with self.lib.connect(self.rid,False) as db:
            return one(db,"SELECT * FROM outbox WHERE id=?",n)

    def ready(self):
        self.idle_for_delivery("agy")

    def run_traffic(self):
        return deliver(self.lib,self.rid,"agy",sidecar=True)

    def test_same_case_after_resume_host_exit_manual_pull_then_new_request(self):
        old=self.request()
        self.ready()
        fail=Mock(return_value=("uncertain","宿主返回 1"))
        deliver(self.lib,self.rid,"agy",sidecar=True,send=fail)
        waiting=self.request("另一个问题")
        self.ready()
        self.assertIsNone(deliver(self.lib,self.rid,"agy",sidecar=True,send=fail))
        self.assertEqual(fail.call_count,1)
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.call(PANEL,"room_control",action="resume")
        for item in (old,waiting):
            self.assertEqual(self.state(item)["state"],"expired")
        fresh=self.request("当前请求")
        self.ready()
        deliver(self.lib,self.rid,"agy",sidecar=True,send=fail)
        status=self.call("agy","room_pair",action="status")
        self.assertTrue(status["paired"])
        self.assertTrue(status["deliveryUnconfirmed"])
        self.assertEqual(status["pending"]["agy"],1)
        ctx=self.call("agy","room_context")
        self.assertEqual([n["notice"] for n in ctx["notices"]],[fresh])
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(outstanding(db,"agy"))
        other=self.request("独立的新复核")
        self.ready()
        sent=deliver(self.lib,self.rid,"agy",sidecar=True,send=lambda *a,**k:("queued","ok"))
        self.assertEqual(sent["id"],other)
        self.assertTrue(self.call("agy","room_context",notice=fresh)["handled"])
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(outstanding(db,"agy"),other)
        self.assertEqual(self.state(other)["state"],"queued")

    def test_ambiguous_send_is_never_replayed_until_user_confirms(self):
        n=self.request()
        self.ready()
        send=Mock(return_value=("uncertain","发送结果不明"))
        deliver(self.lib,self.rid,"agy",sidecar=True,send=send)
        self.request("新问题")
        for _ in range(3):
            self.ready()
            self.assertFalse(deliver(self.lib,self.rid,"agy",sidecar=True,send=send))
        self.assertEqual(send.call_count,1)
        self.assertRaises(Problem,self.call,PANEL,"redeliver",notice=n)
        self.call(PANEL,"redeliver",notice=n,confirm=True)
        self.ready()
        self.assertEqual(deliver(self.lib,self.rid,"agy",sidecar=True,send=send)["id"],n)

    def test_receive_during_host_error_releases_failed_slot_only(self):
        n=self.request()
        self.ready()
        def delayed(*a,**kw):
            self.call("agy","room_context")
            return "uncertain","延迟的失败"
        deliver(self.lib,self.rid,"agy",sidecar=True,send=delayed)
        self.assertEqual(self.state(n)["state"],"fetched")
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(outstanding(db,"agy"))

    def test_preflight_only_retries_reads_and_blocks_later_items(self):
        n=self.request()
        later=self.request("另一项")
        self.ready()
        with patch("core.relay.preflight",return_value=("connection","")) as probe:
            for _ in range(3):
                self.assertEqual(self.run_traffic()["id"],n)
                self.assertEqual(self.state(n)["tries"],0)
                self.assertFalse(self.run_traffic())
                with self.lib.connect(self.rid) as db:
                    db.execute("UPDATE outbox SET after=0")
            self.assertFalse(self.run_traffic())
            self.assertEqual(probe.call_count,3)
        self.assertEqual(self.state(later)["tries"],0)
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(outstanding(db,"agy"))
            ch=pairing.channel(db,"agy",self.epoch)
            self.assertTrue(ch["hold"])
            self.assertIn("未发送",ch["issue"])
        self.assertRaises(Problem,self.call,PANEL,"redeliver",notice=later,confirm=True)
        self.call(PANEL,"redeliver",notice=n,confirm=True)
        with patch("core.relay.preflight",return_value=("permission","")):
            self.assertIn("拒绝",self.run_traffic()["detail"])
        self.assertEqual(len(self.call("agy","room_context")["notices"]),2)
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(relay.held(db,"agy"))

    def test_host_metadata_provides_exact_project_and_session(self):
        def query(*args,**kwargs):
            self.assertNotIn("ANTIGRAVITY_PROJECT_ID",kwargs["env"])
            self.assertEqual(args[0][-2:],["get-conversation-metadata",self.ids["agy"]])
            return subprocess.CompletedProcess([],0,dumps({"response":{"conversationMetadata":{"metadata":{
              "projectId":self.project,"rootConversationId":self.ids["agy"],"parentConversationId":""}}}}),"")
        with self.lib.connect(self.rid,False) as db:
            rec=relay.target(db)
        self.assertEqual(relay.preflight(rec,execute=query),("verified",self.project))
        before=os.environ["ANTIGRAVITY_PROJECT_ID"]
        def send(args,**kw):
            self.assertEqual(kw["env"]["ANTIGRAVITY_PROJECT_ID"],self.project)
            self.assertNotIn("--as-user",args)
            self.assertEqual(args[-2],self.ids["agy"])
            return subprocess.CompletedProcess([],0,"","")
        self.assertEqual(send_native("agy",self.ids["agy"],"test",sidecar=True,execute=send,
                                     project=self.project)[0],"queued")
        self.assertEqual(os.environ["ANTIGRAVITY_PROJECT_ID"],before)

    def test_no_delivery_to_other_chat_or_project(self):
        rec={"session":self.ids["agy"],"project":self.project}
        for data in ({"rootConversationId":str(uuid.uuid4()),"projectId":self.project},
                     {"conversationId":self.ids["agy"],"projectId":str(uuid.uuid4())},
                     {"rootConversationId":self.ids["agy"],"projectId":self.project,"parentConversationId":"agent"},
                     {"projectId":self.project}):
            send=Mock(return_value=subprocess.CompletedProcess([],0,dumps(data),""))
            self.assertNotEqual(relay.preflight(rec,execute=send)[0],"verified")
            self.assertEqual(send.call_count,1)
        n=self.request()
        self.ready()
        with patch("core.relay.preflight",return_value=("mismatch","")):
            self.assertEqual(self.run_traffic()["state"],"waiting")
            self.assertFalse(self.run_traffic())
        self.assertFalse(self.state(n)["tries"])

    def test_host_busy_and_legacy_project_are_rechecked(self):
        n=self.request()
        self.ready()
        response={"rootConversationId":self.ids["agy"],"projectId":self.project,"isRunning":True}
        def query(args,**kw):
            if kw["env"].get("ANTIGRAVITY_PROJECT_ID")!=self.project:
                return subprocess.CompletedProcess([],1,"","project id required")
            return subprocess.CompletedProcess([],0,dumps(response),"")
        with patch("core.native.project_at",return_value=self.project) as lookup, \
             patch("core.relay.subprocess.run",side_effect=query) as rpc:
            self.assertEqual(self.run_traffic()["state"],"waiting")
            self.assertFalse(self.state(n)["tries"])
            lookup.assert_called_once_with(str(self.roots["agy"]))
            self.assertEqual(rpc.call_count,2)
            response["isRunning"]=False
            with self.lib.connect(self.rid,False) as db:
                rec=relay.target(db)
            self.assertEqual(relay.preflight(rec),("verified",self.project))
            response["projectId"]=str(uuid.uuid4())
            self.assertEqual(relay.preflight(rec),("mismatch",""))
            lookup.side_effect=Problem("ambiguous")
            self.assertEqual(relay.preflight(rec),("project",""))
            self.assertTrue(all(a.args[0][-2]=="get-conversation-metadata" for a in rpc.call_args_list))

    def test_no_dispatch_worker_when_inactive_or_already_sent(self):
        def due():
            with self.lib.connect(self.rid,False) as db:
                return delivery.due_for_worker(db,"agy")
        self.assertFalse(due())
        self.request()
        self.ready()
        self.assertTrue(due())
        deliver(self.lib,self.rid,"agy",sidecar=True,send=lambda *a,**kw:("queued","ok"))
        self.assertFalse(due())
        self.call(PANEL,"room_control",action="pause")
        self.assertFalse(due())

    def test_new_epoch_during_preflight_cannot_send(self):
        n=self.request()
        self.ready()
        def stop(*args):
            self.call(PANEL,"room_control",action="pause")
            return "verified",self.project
        with patch("core.relay.preflight",side_effect=stop):
            self.assertFalse(self.run_traffic())
        self.assertEqual(self.state(n)["state"],"expired")

    def test_host_retires_during_preflight(self):
        n=self.request()
        self.ready()
        live=Mock(side_effect=[True,False])
        with patch("core.relay.preflight",return_value=("verified",self.project)), \
             patch("core.adapters.agentapi",side_effect=AssertionError("retired host sent")):
            self.assertIsNone(deliver(self.lib,self.rid,"agy",sidecar=True,alive=live))
        state=self.state(n)
        self.assertEqual((state["state"],state["tries"]),("waiting",0))
        with self.lib.connect(self.rid,False) as db:
            self.assertIsNone(outstanding(db,"agy"))
        sent=deliver(self.lib,self.rid,"agy",sidecar=True,send=lambda *a,**kw:("queued","ok"))
        self.assertEqual((sent["id"],self.state(n)["tries"]),(n,1))

    def test_diagnostics_are_redacted_and_do_not_confirm_delivery(self):
        for err,code in [("permission denied","permission"),("connection refused","connection"),
                         ("deadline exceeded","timeout"),("unknown command","unsupported"),
                         ("quota exceeded","limit"),("project id required","project"),
                         ("conversation not found","missing"),("other error","failed")]:
            for rc in (0,1):
                def fake(*a,**kw):
                    txt="private-source /local/file "+err
                    return subprocess.CompletedProcess([],rc,dumps({"error":txt}),txt)
                state,note=send_native("agy",self.ids["agy"],"test",sidecar=True,execute=fake)
                self.assertEqual(state,"uncertain")
                self.assertNotIn("private-source",note)
                self.assertNotIn("/local/file",note)
                self.assertIn(relay.DIAG[code],note)

    def test_repair_probes_never_notify_or_read(self):
        self.request()
        before=self.snap()
        relay.request(self.lib,self.rid,self.epoch)
        with patch("core.relay.preflight",return_value=("verified",self.project)) as probe:
            relay.diagnose(self.lib,self.rid)
            relay.request(self.lib,self.rid,self.epoch)
            relay.diagnose(self.lib,self.rid)
            probe.assert_called_once()
        after=self.snap()
        for key in ("tasks","outbox","peers","seq","versions","decisions"):
            self.assertEqual(before[key],after[key])
        self.assertEqual(after["connection"]["channels"]["agy"]["route"]["status"],"verified")


class SidecarLifetime(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Windows venv launcher")
    def test_venv_worker_observes_the_original_host_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            env=dict(os.environ,PROOF_MARK=str(Path(folder)/"ready"))
            env.pop("CDA_BUILD",None)
            subprocess.run([sys.executable,"-B","-m","venv","--without-pip",folder],
                           check=True,timeout=60,**app_args())
            worker=Path(folder)/"Scripts/python.exe"
            owner="""
from core.base import app_args
import os,sys,subprocess,time
from pathlib import Path
child=subprocess.Popen([sys.argv[1],"-B","-c",sys.argv[2]],stdin=subprocess.DEVNULL,**app_args())
for _ in range(200):
    if Path(os.environ["PROOF_MARK"]).exists(): break
    if child.poll() is not None: raise SystemExit("worker exited early")
    time.sleep(.05)
"""
            code="""
from core.lifecycle import lifetime
import os,sys,time
from pathlib import Path
with lifetime(True,Path.cwd()) as active:
    assert active() and sys.prefix!=sys.base_prefix
    Path(os.environ["PROOF_MARK"]).touch()
    for _ in range(200):
        if not active(): break
        time.sleep(.05)
    assert not active()
    print("retired",flush=True)
"""
            out=subprocess.run([sys.executable,"-B","-c",owner,str(worker),code],
                               env=env,capture_output=True,text=True,timeout=30,**app_args())
            self.assertEqual(out.returncode,0,out.stderr)
            self.assertIn("retired",out.stdout,out.stderr)

    def test_parent_behind_windows_venv(self):
        from core.lifecycle import _parent
        rows={42:("python.exe",25),25:("language_server.exe",12)}
        self.assertEqual(_parent(rows,42,True),25)
        self.assertEqual(_parent(rows,42,False),42)
        self.assertEqual(_parent(rows,25,True),25)
        self.assertIsNone(_parent(rows,12,True))

    def test_retired_build_leaves_only_the_sidecar(self):
        from core.lifecycle import lifetime
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,CDA_BUILD="first"):
            root=Path(folder)
            path=root/"sidecars/room/sidecar.json"
            atomic(path,dumps({"env":{"CDA_BUILD":"first"}}))
            with lifetime(True,root) as sidecar,lifetime(False,root) as local:
                self.assertTrue(sidecar())
                atomic(path,dumps({"env":{"CDA_BUILD":"second"}}))
                self.assertFalse(sidecar())
                self.assertTrue(local())


class AccessRefresh(RoomTest):
    def setUp(self):
        super().setUp()
        self.original=self.refs.copy()
        self.t=self.act("codex",self.task(owner="codex"),"start")
        self.call("codex","room_context")
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.call(PANEL,"room_control",action="resume")
        self.stale={"room":self.rid,"epoch":self.epoch-1,"ref":self.original["codex"]}

    def test_current_verified_thread_recovers_read_only(self):
        session=self.ids["codex"]
        ctx=dispatch(self.lib,"codex","room_context",{**self.stale,"recover":True},host_session=session)
        self.assertEqual(ctx["epoch"],self.epoch)
        self.assertEqual(ctx["ref"],self.refs["codex"])
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_claim",
                          {**self.stale,"task":self.t["id"],"rev":1,"path":"sample"},host_session=session)
        self.assertFalse(self.snap()["files"])
        for other in (None,self.ids["agy"],str(uuid.uuid4())):
            self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",{**self.stale,"recover":True},host_session=other)
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",
                          {**self.stale,"room":token(),"recover":True},host_session=session)

    def test_long_turn_refresh_on_own_mcp_only(self):
        for s,payload in (
            ("codex",{"session_id":self.ids["codex"],"tool_name":"mcp__dual_room__room_claim","tool_input":self.stale}),
            ("agy",{"conversationId":self.ids["agy"],"toolCall":{"name":"mcp_bridge_room_task",
                "args":{"room":self.rid,"epoch":self.epoch-1,"ref":self.original["agy"]}}})):
            before=self.snap()
            first=dumps(hooks.handle(s,"PreToolUse",payload,self.lib))
            if s=="agy":
                self.assertEqual(first,"{}")
                pre={"conversationId":self.ids["agy"]}
                first=dumps(hooks.handle(s,"PreInvocation",pre,self.lib))
                self.assertIn("injectSteps",first)
            self.assertIn(self.refs[s],first)
            self.assertIn("recover=true",first)
            self.assertNotIn(self.refs[opposite(s)],first)
            self.assertNotIn("permissionDecision",first)
            self.assertFalse(hooks.handle(s,"PreToolUse",payload,self.lib))
            self.assertEqual(before["tasks"],self.snap()["tasks"])
            self.assertFalse(self.snap()["files"])
        for item in ({"name":"call_mcp_tool","args":{"server":"unrelated","tool":"room_task","arguments":self.stale}},
                     {"name":"mcp_other_room_task","args":self.stale}):
            self.assertFalse(hooks.room_call("agy",{"toolCall":item}))

    def test_review_survives_pause_with_original_requirements(self):
        self.act("panel",self.snap()["tasks"][0],"cancel")
        self.task(action="collaborate",steps=[{"text":"核对","key":"one","verification":"独立检查",
                    "output":"交付","after":[],"preferred":"codex"}])
        child=next(t for t in self.snap()["tasks"] if t["parent"])
        work=self.act(child["owner"],child,"start")
        review=self.act(work["owner"],work,"submit",text="原结论",verification="只读核对原证据，不重跑")
        self.call(PANEL,"room_control",action="pause")
        self.refresh()
        self.call(PANEL,"room_control",action="resume")
        peer=opposite(work["owner"])
        info=self.call(peer,"room_context")
        self.assertIn("只读核对原证据，不重跑",info["brief"])
        self.assertIn("assess",dumps(info["next"]))
        self.assertNotIn("原结论",info["brief"])
        self.assertEqual(len(info["notices"]),1)
        self.assertEqual(info["notices"][0]["task"],review["id"])

    def test_bogus_chat_paused_and_foreign_room_cannot_refresh(self):
        a={"session_id":self.ids["codex"],"tool_name":"mcp__dual_room__room_claim","tool_input":self.stale}
        for change in ({"agent_id":"other"},{"tool_input":{**self.stale,"room":token()}},
                       {"session_id":str(uuid.uuid4())},{"tool_name":"mcp__other__room_claim"}):
            self.assertFalse(hooks.handle("codex","PreToolUse",{**a,**change},self.lib))
        self.call(PANEL,"room_control",action="pause")
        self.assertFalse(hooks.handle("codex","PreToolUse",a,self.lib))
        self.assertRaises(Problem,dispatch,self.lib,"codex","room_context",
                          {**self.stale,"recover":True},host_session=self.ids["codex"])

class PanelSession(RoomTest):
    def setUp(self):
        super().setUp()
        self.time=now()
        clock=patch("time.time",side_effect=lambda:self.time)
        clock.start()
        self.addCleanup(clock.stop)

    def test_local_visible_session_slides_but_expired_keys_stay_expired(self):
        with LocalServer(self.lib) as server:
            ticket=server.issue()["ticket"]
            key=server.exchange(ticket)["session"]
            for _ in range(5):
                self.time+=11*3600
                self.assertTrue(server.validate_panel(key,visible=True))
            previous=server.sessions[key]
            self.time+=11*3600
            self.assertTrue(server.validate_panel(key,visible=False))
            self.assertEqual(server.sessions[key],previous)
            self.time+=3601
            self.assertFalse(server.validate_panel(key,visible=True))
            self.assertFalse(server.validate_panel(key,visible=True))
            self.assertFalse(server.validate_panel("invalid",visible=True))
            self.assertFalse(server.sessions)
            self.assertRaises(Problem,server.exchange,ticket)

    def test_mcp_app_can_renew_only_via_negotiated_host(self):
        a=AppView("agy")
        caps={"capabilities":{"extensions":{"com.google.antigravity/ui":{}}}}
        self.assertRaises(Problem,a.handle,self.lib,"room_center",{})
        a.negotiate(caps)
        issued=a.handle(self.lib,"room_center",{})
        self.assertNotIn("viewKey",dumps(issued["content"]))
        key=issued["_meta"]["viewKey"]
        def result(action="list",**changes):
            return a.handle(self.lib,"room_ui",{"action":action,"key":key,"args":{},**changes})
        for _ in range(5):
            self.time+=10*3600
            self.assertIn("panel",result()["_meta"])
        self.time+=11*3600
        self.assertIn("panel",result(visible=False)["_meta"])
        self.time+=3601
        before=self.snap()
        denied=result("room_control",args={"room":self.rid,"epoch":self.epoch,"action":"pause"})
        self.assertTrue(denied["isError"])
        self.assertEqual(denied["_meta"]["panelError"],"expired")
        self.assertNotIn(key,dumps(denied))
        self.assertEqual(self.snap()["seq"],before["seq"])
        new=a.handle(self.lib,"room_center",{})["_meta"]["viewKey"]
        self.assertNotEqual(new,key)
        self.assertIn("panel",result(key=new)["_meta"])
        self.assertTrue(result()["isError"])
        a.negotiate(caps)
        self.assertTrue(result(key=new)["isError"])
        self.assertTrue(result(key=[])["isError"])

    def test_sidecar_rotating_host_authentication_stays_required(self):
        with patch.dict(os.environ,{"ANTIGRAVITY_SIDECAR_UI_TOKEN":"synthetic-only"}),LocalServer(self.lib,sidecar=True) as s:
            thr=threading.Thread(target=s.serve_forever,daemon=True)
            thr.start()
            try:
                def read(header):
                    conn=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=3)
                    conn.request("POST","/api/list","{}",{"Content-Type":"application/json",
                                 "X-Sidecar-Token":header})
                    resp=conn.getresponse()
                    result=resp.status,json.loads(resp.read())
                    conn.close()
                    return result
                self.time+=72*3600
                self.assertEqual(read("synthetic-only")[0],200)
                s.sdk="host-refreshed"
                status,data=read("synthetic-only")
                self.assertEqual((status,data["code"]),(401,"panel_expired"))
                self.assertEqual(read("host-refreshed")[0],200)
            finally:
                s.shutdown()
                thr.join(2)

    def test_dropped_reply_same_send_key_delivers_once(self):
        req={"text":"一条真实待办","to":"agy","requestId":token()}
        first=self.call(PANEL,"room_send",**req)
        self.assertEqual(first,self.call(PANEL,"room_send",**req))
        self.assertEqual(len(self.snap()["outbox"]),1)
        self.assertRaises(Problem,self.call,PANEL,"room_send",**{**req,"text":"改变内容"})

class BridgeIdentity(RoomTest):
    def invoke(self,name,args,server="codex-dual-agent_bridge",**extra):
        payload=dict(conversationId=self.ids["agy"],toolCall=dict(name="call_mcp_tool",
            args=dict(ServerName=server,ToolName=name,Arguments=args)),**extra)
        return hooks.handle("agy","PreToolUse",payload,self.lib)

    def test_wrapped_reads_without_host_session(self):
        import json
        for name,args in [("room_context",{}),("room_pair",{"action":"status"}),
                          ("room_pair","{}"),("room_context",'{"recover":true}')]:
            updated=self.invoke(name,args)["overwrite"]["Arguments"]
            self.assertIsInstance(updated,type(args))
            if isinstance(updated,str):
                updated=json.loads(updated)
            self.assertEqual(updated["ref"],self.refs["agy"])
            req=dict(id=1,method="tools/call",params=dict(name=name,arguments=updated))
            reply=mcp.result(req,self.lib,"agy",None)["result"]
            self.assertFalse(reply["isError"],reply)
            self.assertNotIn("identity_required",reply["content"][0]["text"])

    def test_binding_boundaries(self):
        for args in ({"epoch":0},{"ref":"obsolete"},{"room":"other"},{"notice":"abc"},{"page":1}):
            self.assertNotIn("overwrite",self.invoke("room_context",args))
        self.assertFalse(self.invoke("room_context",{},"other"))
        self.assertFalse(self.invoke("room_context",{},rootConversationId=str(uuid.uuid4())))
        self.assertFalse(self.invoke("room_pair",{"session":str(uuid.uuid4())}))
        self.assertFalse(self.invoke("room_send",{}))
        with self.lib.connect(self.rid) as db:
            put(db,"solo:agy",True)
        self.assertNotIn("overwrite",self.invoke("room_context",{}))
        self.call("panel","room_control",action="pause")
        self.assertFalse(self.invoke("room_pair",{}))

    def test_request_envelope(self):
        self.assertEqual(hooks.agy_prompt("<USER_REQUEST>你好</USER_REQUEST>\n<ADDITIONAL_METADATA>你们一起做</ADDITIONAL_METADATA><USER_SETTINGS_CHANGE>x</USER_SETTINGS_CHANGE>"),"你好")

    @unittest.skipUnless(os.name=="nt","Windows desktop layout")
    def test_cli_update(self):
        from core.adapters import codex_exe
        root=self.base/"OpenAI/Codex/bin"
        old=root/("a"*16)/"codex.exe"
        new=root/("b"*16)/"codex.exe"
        flat=root/"codex.exe"
        custom=self.base/"codex.exe"
        for f in (old,new,flat,custom):
            f.parent.mkdir(parents=True,exist_ok=True)
            f.touch()
        os.utime(old,(1_700_000_000,1_700_000_000))
        with patch.dict(os.environ,{"LOCALAPPDATA":str(self.base),"CDA_CODEX_CLI":str(old)}),patch("core.adapters.shutil.which",return_value=None) as which:
            self.assertEqual(codex_exe(),str(new))
            self.assertEqual(codex_exe(str(custom)),str(custom))
            old.unlink()
            self.assertEqual(codex_exe(),str(new))
            new.unlink()
            self.assertEqual(codex_exe(),str(flat))
            flat.unlink()
            self.assertIsNone(codex_exe())
            which.return_value=str(custom)
            self.assertEqual(codex_exe(),str(custom))

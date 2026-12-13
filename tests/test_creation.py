from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock
import urllib.parse

from .support import *
from core import creation, native
from core.host import OFFLINE


class CreateTest(RoomTest):
    def setUp(self):
        super().setUp()
        self.project = str(uuid.uuid4())
        self.path = self.base/"新 专题"
        self.path.mkdir()
        self.registry = agy_home().parent/"config/projects"/(self.project+".json")
        self.register()
        self.payload={"requestId":token(),"name":"共享专题","confirm":True,"lead":"agy",
                      "codex":{"new":True,"title":"写作","root":str(self.roots["codex"])},
                      "agy":{"new":True,"title":"核查","root":str(self.path)}}
        self.newids = {s:str(uuid.uuid4()) for s in SIDES}
        self.calls = []
        self.online={s:True for s in SIDES}
        self.mock("core.creation.available",return_value=self.online)
        self.mock("core.native.create_codex",side_effect=lambda e,f:self.make("codex",e,f))
        self.mock("core.native.create_agy",side_effect=lambda e,f:self.make("agy",e,f))
        for s in SIDES:
            self.mock("core.native.read_"+s,side_effect=lambda e:{"title":e["title"],"persistent":True,"path":e["root"],"project":e["project"]})

    def mock(self,name,**kw):
        ctx = patch(name,**kw)
        self.addCleanup(ctx.stop)
        return ctx.start()

    def register(self):
        uri = self.path.as_uri().replace(":/",":/",1)
        if os.name=="nt":
            uri=uri.replace(":/","%3A/") if not uri.startswith("file:") else "file:"+uri[5:].replace(":/","%3A/")
        atomic(self.registry,dumps({"id":self.project,"name":"临时",
              "projectResources":{"resources":[{"gitFolder":{"folderUri":uri}}]}}))

    def make(self,side,entry,save):
        self.calls.append(side)
        save(self.newids[side])
        return {"turns":1}

    def begin(self,**kw):
        return panel(self.lib,"creationStart",{**self.payload,**kw})

    def status(self):
        return panel(self.lib,"creationStatus",{"key":self.payload["requestId"]})

    def cycle(self, n=5):
        for i in range(n):
            for s in SIDES:
                creation.step(Library(),s)
        return self.status()

    def test_preflight_and_pair(self):
        self.assertEqual(native.project_at(self.path),self.project)
        self.assertEqual(panel(self.lib,"creationOptions",{})["pending"],[])
        self.assertEqual(self.begin(),self.begin())
        self.assertEqual(self.calls,[])
        self.assertRaises(Problem,self.begin,name="另一题")
        result=self.cycle()
        self.assertEqual(result["state"],"complete",result)
        self.assertEqual(self.calls,["agy","codex"])
        self.assertEqual(self.begin()["room"],result["room"])
        self.assertEqual(self.begin(requestId=token()),result)
        self.assertEqual(self.lib.find("codex",self.newids["codex"]),result["room"])
        snap=panel(self.lib,"snapshot",{"room":result["room"]})
        self.assertEqual(snap["lead"],"agy")
        self.assertEqual(snap["outbox"],[])
        self.assertEqual(snap["tasks"],[])
        self.assertEqual(creation.options(self.lib)["recent"]["agy"],str(self.path))

    def test_same_path_and_workers(self):
        self.payload["codex"]["root"]=str(self.path)
        self.begin()
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(lambda s:creation.step(self.lib,s),SIDES*6))
        self.assertEqual(self.cycle()["state"],"complete")
        self.assertCountEqual(self.calls,SIDES)

    def test_existing_then_new(self):
        uid=str(uuid.uuid4())
        offer=self.lib.offer("codex",uid)["code"]
        self.begin(codex={"new":False,"id":offer})
        self.assertEqual(self.cycle()["state"],"complete")
        self.assertEqual(self.calls,["agy"])
        self.assertTrue(self.lib.find("codex",uid))
        self.assertRaises(Problem,self.lib.preview,{**self.ids,"codex":offer})

    def test_recover_after_missing_project_and_offline(self):
        self.registry.unlink()
        self.begin()
        self.assertEqual(self.cycle()["state"],"project")
        self.register()
        self.online["agy"]=False
        self.assertEqual(self.cycle()["state"],"offline")
        self.assertEqual(self.calls,[])
        self.online["agy"]=True
        self.assertEqual(self.cycle()["state"],"complete")

    def test_manual_title_and_workspace(self):
        dest=self.base/"new_cwd"
        self.payload["codex"]["root"]=str(dest)
        self.begin(mkdir=True,openWorkspace=True)
        with patch("core.native.open_codex_workspace",return_value=True) as desktop:
            result=self.cycle()
            desktop.assert_called_once_with(str(dest))
        args={"room":result["room"],"epoch":1,"confirm":True,"title":"核查"}
        self.assertRaises(Problem,panel,self.lib,"confirmTitle",{**args,"title":"其他"})
        self.assertTrue(panel(self.lib,"confirmTitle",args)["confirmed"])
        snap=panel(self.lib,"snapshot",{"room":result["room"]})
        self.assertTrue(snap["native"]["agy"]["confirmedByUser"])
        self.assertTrue(snap["native"]["codex"]["workspaceRequested"])

    def test_single_agent_first_message(self):
        self.begin(first="这次你自己完成核对")
        result=self.cycle()
        snap=panel(self.lib,"snapshot",{"room":result["room"]})
        self.assertEqual([x["target"] for x in snap["outbox"]],["agy"])
        self.assertFalse(snap["tasks"])

    def test_wait_for_desktop_then_continue_without_duplicates(self):
        self.payload["codex"]["register"]=True
        pid=str(uuid.uuid4())
        self.begin()
        with patch("core.native.register_codex",side_effect=["",pid]) as reg:
            result=self.cycle(4)
            self.assertEqual(result["state"],"desktopProject")
            self.assertEqual(self.calls,[])
            self.assertEqual(reg.call_count,1)
            self.assertFalse(reg.call_args.kwargs["register"])
            with database(self.lib.index) as db:
                q=creation.lookup(db,result["key"])
                q["lastCheck"]=0
                creation.record(db,q)
            v=self.cycle(8)
            self.assertEqual(v["state"],"complete")
            self.assertEqual(reg.call_count,2)
            self.assertCountEqual(self.calls,SIDES)
            self.assertTrue(self.lib.find("codex",self.newids["codex"]))

    def test_codex_project_reuse_and_confirmation(self):
        pid=str(uuid.uuid4())
        self.payload["codex"]["project"]=pid
        self.begin()
        with patch("core.native.register_codex",return_value=pid) as reg:
            result=self.cycle(7)
            self.assertEqual(result["state"],"complete")
            self.assertEqual(reg.call_count,1)
        args={"room":result["room"],"epoch":1,"confirm":True,"session":self.newids["codex"],"root":str(self.roots["codex"])}
        self.assertRaises(Problem,panel,self.lib,"desktopConfirmed",{**args,"session":self.ids["codex"]})
        self.assertTrue(panel(self.lib,"desktopConfirmed",args)["confirmed"])
        self.assertTrue(panel(self.lib,"snapshot",args)["native"]["codex"]["desktopConfirmed"])

    def test_skip_desktop_once(self):
        self.payload["codex"]["register"]=True
        self.begin()
        with patch("core.native.register_codex",return_value="") as reg:
            result=self.cycle(4)
            self.assertEqual(result["state"],"desktopProject")
            panel(self.lib,"creationContinue",{"key":result["key"],"confirm":True,"side":"codex","placement":"cwd"})
            self.assertEqual(self.cycle()["state"],"complete")
            self.assertEqual(reg.call_count,1)

    def test_project_registration_once(self):
        self.registry.unlink()
        with patch("core.native.register_agy",return_value="") as reg:
            self.begin(register=True)
            self.assertEqual(self.cycle()["state"],"project")
            reg.assert_called_once_with(str(self.path))
            self.assertEqual(self.calls,[])
            self.register()
            self.assertEqual(self.cycle()["state"],"complete")
            self.assertEqual(reg.call_count,1)

    def test_saved_id_survives_failure(self):
        self.begin()
        with patch("core.native.read_codex",side_effect=Problem("标题不符")):
            failed=self.cycle()
            self.assertEqual("failed",failed["state"])
            self.assertEqual(failed["codex"]["id"],self.newids["codex"])
        panel(self.lib,"creationContinue",{"key":failed["key"],"confirm":True})
        self.assertEqual(self.cycle()["state"],"complete")
        self.assertCountEqual(self.calls,SIDES)

    def test_uncertain_cannot_retry(self):
        self.begin()
        with patch("core.native.create_codex",side_effect=TimeoutError) as action:
            job=self.cycle()
            self.assertEqual("codex",job["uncertain"])
            self.assertEqual(1,action.call_count)
        args={"key":job["key"],"confirm":True}
        self.assertRaises(Problem,panel,self.lib,"creationContinue",args)
        panel(self.lib,"creationContinue",{**args,"existing":self.newids["codex"]})
        self.assertEqual(self.cycle()["state"],"complete")
        self.assertEqual(self.calls,["agy"])

    def test_reselect_and_cancel(self):
        self.registry.unlink()
        self.begin()
        self.cycle()
        self.path=self.base/"other"
        self.path.mkdir()
        self.register()
        panel(self.lib,"creationContinue",{"key":self.payload["requestId"],"root":str(self.path),"confirm":True})
        self.cycle(1)
        self.assertEqual(self.calls,["agy"])
        panel(self.lib,"creationDismiss",{"key":self.payload["requestId"],"confirm":True})
        self.assertEqual(self.cycle()["state"],"dismissed")
        self.assertEqual(self.calls,["agy"])
        self.assertEqual(len(self.lib.list()),1)

    def test_input_safety_and_mkdir(self):
        self.assertRaises(Problem,self.begin,confirm=False)
        self.assertRaises(Problem,self.begin,readonly=["../other"])
        self.assertRaises(Problem,self.begin,deliverables=[".git/config"])
        for p in (self.lib.root,home(),codex_home(),self.base,Path(self.path.anchor)):
            self.assertRaises(Problem,self.begin,agy={"root":str(p),"new":True,"title":"test"})
        self.assertRaises(Problem,self.begin,agy={**self.payload["agy"],"model":"foo & other"})
        dest=self.path/"subfolder"
        self.payload["agy"]["root"]=str(dest)
        self.assertRaises(Problem,self.begin)
        self.assertFalse(dest.exists())
        self.begin(mkdir=True)
        self.assertTrue(dest.is_dir())
        self.assertEqual(self.cycle()["state"],"project")

    def test_initial_task_once(self):
        self.begin(first="你们一起做论文大修")
        result=self.cycle()
        snap=panel(self.lib,"snapshot",{"room":result["room"]})
        self.assertEqual(sum(1 for x in snap["tasks"] if not x["parent"]),1)
        self.assertEqual({x["target"] for x in snap["outbox"]},set(SIDES))


class NativeTest(RoomTest):
    def test_codex_handshake_no_overrides(self):
        uid=self.ids["codex"]
        root=str(self.roots["codex"])
        thread={"id":uid,"cwd":root,"ephemeral":False,"name":"新建"}
        entry={"id":uid,"root":root,"new":True,"title":"新建","model":"chosen-model"}
        with patch("core.native.server") as api:
            rpc=api.return_value.__enter__.return_value
            rpc.call.side_effect=[{"thread":thread},{"turn":{"id":"t"}},{},{"thread":thread},{"data":[thread]}]
            save=MagicMock()
            native.create_codex(entry,save)
            self.assertTrue(native.read_codex(entry)["listed"])
            save.assert_called_once_with(uid)
            self.assertEqual(api.call_count,2)
            self.assertEqual(rpc.call.call_args_list[0].kwargs,{"cwd":root,"model":"chosen-model","ephemeral":False})
            self.assertEqual(rpc.call.call_args_list[2].kwargs,{"threadId":uid,"name":"新建"})

    def test_agy_metadata(self):
        uid=self.ids["agy"]
        project=str(uuid.uuid4())
        entry={"id":uid,"root":str(self.roots["agy"]),"title":"核对","project":project,"new":True}
        with patch("core.native.project_at",return_value=project),patch("core.native.agy_api") as api:
            api.side_effect=[{"conversationId":uid},{"metadata":{"title":"核对","projectId":project}},
                             {"metadata":{"title":"核对","projectId":str(uuid.uuid4())}}]
            save=MagicMock()
            native.create_agy(entry,save)
            save.assert_called_once_with(uid)
            self.assertTrue(native.read_agy(entry)["persistent"])
            self.assertRaises(Problem,native.read_agy,entry)
            self.assertIn("--title=核对",api.call_args_list[0].args)

    def test_sidecar_event_fallback_exact_prompt(self):
        uid=self.ids["agy"]
        project=str(uuid.uuid4())
        entry={"id":"","root":str(self.roots["agy"]),"title":"项目核验","project":project,"new":True}
        folder=agy_home()/"sidecar_data/codex-dual-agent/room/events"
        def fake(pid,*args):
            self.assertEqual(pid,project)
            self.assertTrue(args[-1].endswith(native.STANDBY))
            for name,prompt,session in (("test",args[-1],uid),("old","another",str(uuid.uuid4()))):
                atomic(folder/(name+".json"),dumps({"timestampMs":str(int(now()*1000)),"error":"",
                       "payload":{"newConversation":{"prompt":prompt,"conversationId":session}}}))
            return {"accepted":True}
        with patch("core.native.project_at",return_value=project),patch("core.native.agy_api",side_effect=fake):
            save=MagicMock()
            native.create_agy(entry,save)
            save.assert_called_once_with(uid)
        self.assertEqual(native.creation_event("different",now()-10),"")

    def test_actual_derived_metadata_shape(self):
        root=self.roots["agy"]
        pid=str(uuid.uuid4())
        uid=self.ids["agy"]
        data={"rootConversationId":uid,"workspaceUris":[root.as_uri()],"projectId":pid,
              "createdAt":"2025-01-01","sourceMetadata":{"hideFromConversationList":False}}
        entry={"root":str(root),"project":pid,"id":uid,"new":True,"title":"工作"}
        with patch("core.native.agy_api",return_value={"response":{"conversationMetadata":{"metadata":data}}}), \
             patch("core.native.project_at",return_value=pid):
            info=native.read_agy(entry)
            self.assertTrue(info["persistent"])
            self.assertFalse(info["titleVerified"])
            self.assertTrue(info["listed"])
            data["workspaceUris"]=[self.roots["codex"].as_uri()]
            self.assertRaises(Problem,native.read_agy,entry)
            data["workspaceUris"]=[root.as_uri()]
            data["title"]="另一个标题"
            self.assertRaises(Problem,native.read_agy,entry)
            data["title"]="工作"
            self.assertTrue(native.read_agy(entry)["titleVerified"])

    def test_codex_registry_and_thread_start(self):
        uid,pid=self.ids["codex"],str(uuid.uuid4())
        root=str(self.roots["codex"])
        project={"id":pid,"name":"项目","roots":[{"path":root}]}
        thread={"id":uid,"ephemeral":False,"name":"新对话","cwd":root,"projectId":pid}
        entry={"root":root,"title":"新对话","new":True,"project":pid,"id":uid}
        with patch("core.native.server") as api:
            rpc=api.return_value.__enter__.return_value
            rpc.call.side_effect=[{"data":[]},{"project":project},{"project":project},
                {"data":[project]},{"project":project},{"thread":thread},{"turn":{"id":"turn"}},{},
                {"thread":thread},{"data":[thread]}]
            self.assertEqual(native.register_codex(root,"","test-key"),pid)
            native.create_codex(entry,MagicMock())
            self.assertEqual(native.read_codex(entry)["project"],pid)
            self.assertEqual(rpc.call.call_args_list[5].kwargs["projectId"],pid)
            self.assertEqual(sum(c.args[0]=="project/create" for c in rpc.call.call_args_list),1)

    def test_repair_refuses_mismatched_existing_chat(self):
        uid=self.ids["codex"]
        entry={"id":uid,"new":True,"title":"指定聊天","root":str(self.roots["codex"])}
        with patch("core.native.server") as api:
            rpc=api.return_value.__enter__.return_value
            rpc.call.return_value={"thread":{"name":"其他聊天","id":uid}}
            self.assertRaises(Problem,native.assign_created_thread,entry,"key")
            self.assertRaises(Problem,native.assign_created_thread,{**entry,"new":False},"key")
            self.assertEqual(rpc.call.call_count,1)

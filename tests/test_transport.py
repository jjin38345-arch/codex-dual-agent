from .support import *
from core import mcp
from core.appview import AppView, URI, MIME
from core.host import LocalServer
from core.adapters import send_native
from core.delivery import deliver
from core.hooks import handle
from core.legacy import call
import http.client
import threading
import subprocess
import sys


class TransportTest(RoomTest):
    def test_stdio(self):
        data=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}},
              {"jsonrpc":"2.0","method":"notifications/initialized"},
              {"jsonrpc":"2.0","id":2,"method":"tools/list"},
              {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"room_pair","arguments":{"action":"status"}}}]
        for s in SIDES:
            result=subprocess.run([sys.executable,"-B","-X","utf8","-m","core","mcp",s],timeout=8,
                                  input="".join(dumps(d)+"\n" for d in data),encoding="utf8",
                                  capture_output=True,check=True,**app_args())
            out={r["id"]:r["result"] for r in map(json.loads,result.stdout.splitlines())}
            self.assertEqual({t["name"] for t in out[2]["tools"]},mcp.CORE)
            self.assertEqual(len(out[2]["tools"]),8)
            self.assertFalse(out[3]["isError"])
            self.assertEqual(out[1]["serverInfo"]["version"],mcp.__version__)

    def test_native_and_cli_separation(self):
        app=AppView("agy")
        def invoke(m,**params):
            response=mcp.result({"jsonrpc":"2.0","id":1,"method":m,"params":params},self.lib,"agy",None,app)
            return response["result"]
        invoke("initialize",capabilities={})
        self.assertEqual(invoke("resources/list")["resources"],[])
        self.assertTrue(invoke("tools/call",name="room_ui",arguments={})["isError"])
        invoke("initialize",capabilities={"extensions":{"io.modelcontextprotocol/ui":{},"com.google.antigravity/ui":{}}})
        tools={v["name"]:v for v in invoke("tools/list")["tools"]}
        entries=tools["room_center"]["_meta"]["com.google.antigravity/ui"]["entrypoints"]
        self.assertEqual({e["type"] for e in entries},{"global","aux_pane"})
        self.assertEqual(tools["room_ui"]["_meta"]["ui"]["visibility"],["app"])
        page=invoke("resources/read",uri=URI)["contents"][0]
        self.assertEqual(page["mimeType"],MIME)
        self.assertNotIn("<script src=",page["text"])
        self.assertLess(len(page["text"].encode()),10*1024*1024)
        res=invoke("tools/call",name="room_center",arguments={})
        key=res["_meta"]["viewKey"]
        self.assertNotIn(key,dumps(res["content"]))
        result=invoke("tools/call",name="room_ui",arguments={"key":key,"action":"list","args":{}})
        self.assertEqual(result["_meta"]["panel"]["rooms"][0]["id"],self.rid)
        self.assertNotIn(self.rid,dumps(result["content"]))
        self.assertTrue(invoke("tools/call",name="room_ui",arguments={"key":"bad","action":"list","args":{}})["isError"])

    def test_stale_notice_cannot_execute(self):
        t=self.task("agy")
        self.idle_for_delivery("codex")
        state=deliver(self.lib,self.rid,"codex",send=lambda *a,**kw:("queued","已排队"))
        v=self.act(PANEL,t,"assign",owner="agy")
        self.assertTrue(self.call("codex","room_context",notice=state["id"])["handled"])
        self.assertRaises(Problem,self.act,"codex",t,"submit",text="stale")
        self.assertEqual(v["rev"],t["rev"]+1)

    def test_unclear_receipt_never_auto_retried(self):
        self.task()
        def fake(*args,**kwargs):
            raise subprocess.TimeoutExpired("example",10)
        self.idle_for_delivery("agy")
        with patch("core.adapters.agentapi",return_value="agentapi"):
            out=deliver(self.lib,self.rid,"agy",sidecar=True,send=lambda *a,**kw:send_native(*a,execute=fake,**kw))
        self.assertEqual("uncertain",out["state"])
        self.assertIsNone(deliver(self.lib,self.rid,"agy",sidecar=True))

    def test_simultaneous_ack_wins(self):
        self.task("agy")
        def fake(s,session,notice,**kw):
            handle("codex","UserPromptSubmit",{"session_id":session,"prompt":notice},self.lib)
            return "queued","host returned late"
        self.idle_for_delivery("codex")
        deliver(self.lib,self.rid,"codex",send=fake)
        self.assertEqual(self.snap()["outbox"][0]["state"],"received")

    def test_legacy_compatibility(self):
        a={"room":self.rid,"epoch":1,"ref":self.refs["agy"],"threadId":self.ids["codex"],
           "allowlist":self.ids["codex"],"taskId":"OLD-01","promptText":"起草","noWait":True}
        q=call(self.lib,"agy","codex_dispatch",a)
        w=call(self.lib,"agy","codex_watch",a)
        self.assertEqual(q["task_id"],w["task_id"])
        self.assertEqual(q["status"],"running")
        self.assertEqual(len(self.snap()["outbox"]),1)
        self.assertRaises(Problem,call,self.lib,"agy","codex_dispatch",dict(a,allowlist=""))
        p=self.roots["agy"]/"original.txt"
        p.write_text("first")
        g=dict(a,action="snapshot",paths=[str(p)],manifest="guard.json")
        self.assertEqual(call(self.lib,"agy","codex_guard",g)["file_count"],1)
        p.write_text("second")
        self.assertFalse(call(self.lib,"agy","codex_guard",dict(g,action="verify"))["ok"])

    def test_local_auth_and_sidecar(self):
        for sidecar in (False,True):
            with patch.dict(os.environ,{"ANTIGRAVITY_SIDECAR_UI_TOKEN":"synthetic-only"}),LocalServer(self.lib,sidecar=sidecar) as s:
                thread=threading.Thread(target=s.serve_forever,daemon=True)
                thread.start()
                try:
                    def request(path,data,headers={}):
                        conn=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=3)
                        conn.request("POST",path,dumps(data).encode(),{"Content-Type":"application/json",**headers})
                        res=conn.getresponse()
                        out=res.status,json.loads(res.read())
                        conn.close()
                        return out
                    self.assertEqual(request("/api/list",{})[0],401)
                    if not sidecar:
                        self.assertEqual(request("/api/list",{},{"Origin":"https://unrelated.invalid"})[0],403)
                        ticket=s.issue()
                        status,auth=request("/exchange",ticket)
                        self.assertEqual(status,200)
                        self.assertEqual(request("/exchange",ticket)[0],409)
                        headers={"Authorization":"Bearer "+auth["session"]}
                    else:
                        headers={"X-Sidecar-Token":"synthetic-only"}
                    code,data=request("/api/snapshot",{"room":self.rid},headers)
                    self.assertEqual(code,200)
                    self.assertNotIn(self.refs["codex"],dumps(data))
                    self.assertIn("activity",data)
                finally:
                    s.shutdown()
                    thread.join(1)

from .support import *
from core.history import sync, import_pages, evidence_info
from core.hooks import handle
from core.context import cost
from core.adapters import model_profile
import hashlib


def add(file,*records):
    file.parent.mkdir(exist_ok=True,parents=True)
    with file.open("ab") as f:
        for row in records:
            f.write((dumps(row)+"\n").encode())


def msg(step,text,**kw):
    return dict(step_index=step,source="USER_EXPLICIT",type="USER_INPUT",content=text,**kw)


class HistoryTest(RoomTest):
    def setUp(self):
        super().setUp()
        folder=agy_home()/"brain"/self.ids["agy"]/".system_generated/logs"
        self.short=folder/"transcript.jsonl"
        self.full=folder/"transcript_full.jsonl"
        self.roll=codex_home()/"sessions"/("rollout-2026-01-01T12-00-00-"+self.ids["codex"]+".jsonl")
        add(self.roll,{"type":"session_meta","payload":{"id":self.ids["codex"]}})

    def sync(self,side="agy",**kw):
        return sync(self.lib,self.rid,side,native=False,**kw)

    def search(self,q="",**kw):
        return self.call("codex","room_search",query=q,**kw)["events"]

    def test_partial_gap_and_backfill(self):
        add(self.short,msg(1,"<USER_REQUEST>第一段</USER_REQUEST><ADDITIONAL_METADATA>omit</ADDITIONAL_METADATA>",
                           truncated_fields=["content"]),msg(4,"下一步"))
        original=self.short.read_bytes()
        self.assertEqual(self.sync()["gaps"][0],[2,3])
        add(self.full,msg(1,"第一段补全"),msg(4,"下一步"),msg(3,"补到第三段"))
        r=self.sync(force=True)
        self.assertEqual(r["gaps"],[[2,2]])
        self.assertEqual(self.search("第一段")[0]["revision"],2)
        self.assertEqual(len(self.search("第一段",versions=True)),2)
        self.assertEqual(self.search("下一步")[0]["revision"],1)
        self.assertEqual(self.short.read_bytes(),original)
        add(self.full,msg(2,"补到第二段"))
        self.assertFalse(self.sync()["gaps"])
        self.assertEqual(self.sync(),{"unchanged":True})

    def test_chunked_json_and_rewrite(self):
        add(self.short,msg(0,"原始问题"))
        v=(dumps(msg(1,"第二条"))+"\n").encode()
        with self.short.open("ab") as stream:
            stream.write(v[:-6])
        self.assertEqual(self.sync()["count"],1)
        with self.short.open("ab") as stream:
            stream.write(v[-6:])
        self.assertEqual(self.sync()["count"],2)
        self.short.write_text(dumps(msg(0,"较短修订"))+"\n",encoding="utf8")
        self.assertEqual(self.sync()["count"],2)
        self.assertEqual(self.search("较短修订")[0]["revision"],2)
        self.assertTrue(self.search("第二条"))

    def test_no_secrets_or_internal_content(self):
        add(self.full,{"type":"PLANNER_RESPONSE","source":"MODEL","step_index":0,
              "thinking":"隐含推理","content":"公开答复 <think>内部句子</think> api_key=examplePrivate123"},
            {"type":"SYSTEM_MESSAGE","step_index":1,"source":"SYSTEM","content":"内部系统"},
            {"type":"GENERIC","step_index":2,"source":"MODEL","content":"特殊工具输出"},
            msg(3,"<USER_REQUEST>我的任务</USER_REQUEST><ADDITIONAL_METADATA>不要保存</ADDITIONAL_METADATA>"))
        add(self.roll,{"type":"response_item","payload":{"type":"reasoning","content":"内部分析"}},
            {"type":"response_item","payload":{"type":"message","role":"user","content":[{"type":"input_text",
               "text":"# AGENTS.md instructions\n不共享"}]}})
        self.sync()
        self.sync("codex")
        public=dumps(self.search())
        for s in ("隐含推理","内部句子","内部系统","特殊工具输出","不要保存","examplePrivate123","内部分析","不共享"):
            self.assertNotIn(s,public)
        self.assertIn("公开答复",public)
        self.assertIn("我的任务",public)

    def test_two_codex_encodings_and_rpc(self):
        text="同一聊天的回复"
        add(self.roll,{"type":"response_item","payload":{"type":"message","id":"msg_x","role":"user",
            "internal_chat_message_metadata_passthrough":{"turn_id":"turn-a"},"content":[{"type":"input_text","text":text}]}},
            {"type":"event_msg","payload":{"type":"item_completed","turn_id":"turn-a",
            "item":{"type":"UserMessage","id":"y","content":[{"type":"text","text":text}]}}})
        self.assertEqual(self.sync("codex")["count"],1)
        with self.lib.connect(self.rid) as db:
            import_pages(db,[{"data":[{"id":"turn-a","items":[{"id":"z","type":"userMessage",
                "content":[{"type":"text","text":text}]},{"type":"agentMessage","id":"a","text":"这是答复"}]}]},
                {"data":[{"id":"turn-b","items":[{"id":"u","type":"userMessage",
                "content":[{"type":"text","text":text}]}]}]}])
        self.assertEqual(len(self.search(text)),2)
        self.assertEqual(len(self.search("这是答复")),1)

    def test_mismatched_log_rejected(self):
        add(self.roll,{"type":"session_meta","payload":{"id":str(uuid.uuid4())}})
        self.assertRaises(Problem,self.sync,"codex")

    def test_pagination_and_budget(self):
        raw="一些很长的中文段落。" * 6000
        add(self.full,msg(1,raw))
        self.sync()
        record=self.search("中文段落")[0]
        self.assertEqual(self.search(seq=record["seq"],offset=record["next"])[0]["text"],raw[500:8500])
        ctx=self.call("codex","room_context",recover=True)
        self.assertLessEqual(cost(ctx["brief"]),2000)
        self.assertEqual(self.call("codex","room_context")["brief"],"")
        self.assertTrue(ctx["partial"])
        self.assertNotIn(raw,(self.lib.path(self.rid)/"checkpoints/latest.json").read_text(encoding="utf8"))

    def test_evidence_is_not_tool_output(self):
        p=self.full.parent.parent/"steps/21/output.txt"
        p.parent.mkdir(parents=True)
        p.write_text("private source",encoding="utf8")
        add(self.full,{"type":"GENERIC","source":"MODEL","step_index":21,
                      "content":"The output was large and was saved to: file:///ignored/output.txt"})
        self.sync()
        ref=self.call("agy","room_search",evidence="agy-step-21")
        self.assertTrue(ref["verified"])
        self.assertNotIn("private source",dumps(self.search()))
        p.write_text("changed",encoding="utf8")
        self.assertFalse(self.call("agy","room_search",evidence="agy-step-21")["verified"])

    def test_hooks_only_in_paired_chats(self):
        payload={"conversationId":self.ids["agy"],"modelName":"model-a","initialNumSteps":60}
        self.assertFalse(handle("agy","PreInvocation",payload,self.lib))
        self.call("codex","room_send",reason="question",text="有明确待办")
        first=handle("agy","PreInvocation",payload,self.lib)
        self.assertIn(self.refs["agy"],dumps(first))
        self.assertFalse(handle("agy","PreInvocation",payload,self.lib))
        self.assertFalse(handle("agy","PreInvocation",dict(payload,conversationId=str(uuid.uuid4())),self.lib))
        self.assertFalse(handle("agy","PreInvocation",dict(payload,rootConversationId=str(uuid.uuid4())),self.lib))
        after=handle("agy","PreInvocation",dict(payload,initialNumSteps=3),self.lib)
        self.assertIn("injectSteps",after)
        newmodel=handle("agy","PreInvocation",dict(payload,modelName="new-model"),self.lib)
        self.assertIn("injectSteps",newmodel)
        self.call("agy","room_send",reason="question",text="请协助复核")
        p={"session_id":self.ids["codex"],"model":"provider/gpt-6.3-astra"}
        handle("codex","PostCompact",p,self.lib)
        self.assertTrue(handle("codex","SessionStart",p,self.lib)["hookSpecificOutput"]["additionalContext"])
        self.assertTrue(self.call("codex","room_context")["recover"])

    def test_model_alias_not_assumed(self):
        model="demo/gpt-6.3-astra"
        atomic(codex_home()/"cc-switch-model-catalog.json",dumps({"models":[{"slug":model,
            "context_window":272000,"input_modalities":["text","image"]}]}))
        info=model_profile("codex",model,"persistent",{"type":"read-only","network_access":False})
        self.assertEqual((info["window"],info["vision"],info["effort"],info["network"],info["web"]),
                         (272000,True,"persistent",False,None))
        self.assertIsNone(model_profile("codex","other/model",base=info)["window"])

    def test_editor_hooks(self):
        t=self.task("agy")
        p={"session_id":self.ids["codex"],"cwd":str(self.roots["codex"]),
           "tool_name":"apply_patch","tool_input":{"input":"*** Begin Patch\n*** Add File: x.md\n+x\n*** End Patch"}}
        self.assertIn("deny",dumps(handle("codex","PreToolUse",p,self.lib)))
        self.call("codex","room_claim",task=t["id"],rev=1,path="x.md")
        self.assertEqual(handle("codex","PreToolUse",p,self.lib),{})
        (self.roots["codex"]/"x.md").write_text("hello")
        handle("codex","PostToolUse",p,self.lib)
        (self.roots["codex"]/"x.md").write_text("manual edit")
        self.assertIn("deny",dumps(handle("codex","PreToolUse",p,self.lib)))

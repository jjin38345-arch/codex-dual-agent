from .support import *
from .test_history import add, msg
from core.history import sync
from core import adapters, intent, pairing
import gzip


def packet(text, num, at=300):
    return {"type":"response_item","timestamp":at,"payload":{"type":"message","id":"msg_"+str(num),
        "role":"assistant","content":[{"type":"output_text","text":text}]}}


def zst(raw):
    # Single-segment Zstandard frame with an uncompressed last block. No encoder dependency.
    assert len(raw)<256
    return b"\x28\xb5\x2f\xfd\x20"+bytes([len(raw)])+((len(raw)<<3)|1).to_bytes(3,"little")+raw


class VolumeTest(RoomTest):
    def setUp(self):
        super().setUp()
        self.log=codex_home()/"sessions"/("rollout-2026-01-01T00-00-00-"+self.ids["codex"]+".jsonl")
        self.meta={"type":"session_meta","payload":{"id":self.ids["codex"]}}
        add(self.log,self.meta)

    def sync(self,**kw):
        return sync(self.lib,self.rid,"codex",native=False,**kw)

    def read(self):
        with self.lib.connect(self.rid,False) as db:
            return rows(db,"SELECT * FROM events WHERE source='codex' ORDER BY seq")

    def volume(self,items,suffix=".gz"):
        p=Path(str(self.log)+suffix)
        raw=b"".join((dumps(row)+"\n").encode() for row in items)
        p.write_bytes(gzip.compress(raw))
        return p

    def test_real_zstandard_frame(self):
        head=(dumps(self.meta)+"\n").encode()
        data=(dumps(packet("旧卷",1))+"\n").encode()
        Path(str(self.log)+".zst").write_bytes(zst(head)+zst(data))
        r=self.sync()
        if r.get("problem") and "解压" in r["problem"]:
            self.skipTest("无 Zstandard 解压支持")
        self.assertEqual(r["count"],1)
        self.assertEqual(pairing.log_check('codex',self.ids['codex'])['verified'],2)
        self.assertEqual(self.read()[0]["text"],"旧卷")

    def test_renamed_segment_with_live_append_no_replay(self):
        add(self.log,packet("已同步",1))
        self.sync()
        old=self.log.read_bytes()
        self.log.unlink()
        compressed=Path(str(self.log)+".gz")
        compressed.write_bytes(gzip.compress(old+(dumps(packet("旧分卷新增",2))+"\n").encode()))
        self.assertEqual(self.sync(force=True)["count"],2)
        self.assertTrue(json.loads(self.read()[1]['detail'])['archive'])
        add(self.log,self.meta,packet("已同步",1))
        self.assertEqual(self.sync(force=True)['added'],0)
        with patch("gzip.GzipFile",side_effect=AssertionError("immutable volume was read again")):
            add(self.log,packet("新消息",3))
            self.assertEqual(self.sync()["added"],1)
        self.assertEqual([e['text'] for e in self.read()],["已同步","旧分卷新增","新消息"])
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(get(db,"codex:volumes")["verified"],2)

    def test_stale_segment_never_replaces_new_version(self):
        add(self.log,packet("已编辑",1,800))
        self.sync()
        self.volume([self.meta,packet("旧版",1,500),packet("补齐",2)])
        self.sync(force=True)
        self.assertEqual([e["text"] for e in self.read()],["已编辑","补齐"])

    def test_bad_segment_keeps_the_previous_cursor_and_retries(self):
        p=self.volume([self.meta,packet("保留原文",1)])
        self.sync()
        self.assertEqual(len(self.read()),1)
        self.volume([self.meta,packet("损坏文件",2)])
        p.write_bytes(p.read_bytes()[:-7])
        self.assertTrue(self.sync(force=True)["problem"])
        self.assertEqual([e["text"] for e in self.read()],["保留原文"])
        self.volume([self.meta,packet("新副本",3)])
        self.assertEqual(self.sync()["added"],1)
        self.assertFalse(self.sync(force=True)["problem"])

    def test_idle_hint_expires_and_does_not_suppress_appends_and_removal(self):
        from core.history import unchanged
        hint={}
        self.sync(hint=hint)
        self.assertTrue(unchanged(hint,self.lib.root))
        self.assertFalse(unchanged(hint,self.base/"different"))
        add(self.log,packet("重开后",11))
        self.assertFalse(unchanged(hint,self.lib.root))
        self.sync(hint=hint)
        self.assertTrue(unchanged(hint,self.lib.root))
        with patch("core.history.now",return_value=hint["until"]+1):
            self.assertFalse(unchanged(hint,self.lib.root))
        self.log.unlink()
        self.assertFalse(unchanged(hint,self.lib.root))

    def test_foreign_header_and_unsupported_are_never_read(self):
        other={"type":"session_meta","payload":{"id":str(uuid.uuid4())}}
        self.volume([self.meta,packet("跨会话",1),other])
        self.volume([other,packet("错误",2)],".zip")
        r=self.sync()
        self.assertTrue(r["problem"])
        self.assertFalse(self.read())
        with self.lib.connect(self.rid,False) as db:
            self.assertEqual(get(db,"codex:volumes")["verified"],1)
        self.assertTrue(any("格式" in str(g) for g in r["gaps"]))
        self.volume([other,packet("错误",2)])
        self.assertTrue(pairing.log_check('codex',self.ids['codex'])["mismatch"])

    def test_archive_never_observes_activity_or_acknowledges(self):
        self.sync()
        self.volume([self.meta,packet("请双方协同",1),{"type":"event_msg","payload":{"type":"task_started"},"timestamp":100},
                     {"type":"turn_context","payload":{"model":"Old"}},
                     {"type":"response_item","payload":{"type":"message","role":"user","id":"msg_old",
                          "content":[{"type":"input_text","text":"[CDA4:"+"1"*24+"] 共享会话有新待办"}]}}])
        with patch("core.history.accept",side_effect=AssertionError()),patch("core.presence.observe",side_effect=AssertionError()):
            self.assertEqual(self.sync(force=True)["count"],1)
        with self.lib.connect(self.rid,False) as db:
            self.assertFalse(get(db,"observed:codex"))
            self.assertFalse(scalar(db,"select model from peers where side='codex'"))
            for table in ("tasks","outbox","decisions"):
                self.assertFalse(scalar(db,"select count(*) from "+table))

    def test_independent_user_turns_and_authoritative_fallback(self):
        def prompt(turn):
            return {"type":"event_msg","payload":{"type":"item_completed","turn_id":turn,
                "item":{"type":"userMessage","id":"us_"+turn,"text":"好的"}}}
        self.volume([self.meta,prompt("a"),prompt("b"),packet("原文",4)])
        pages=[{"data":[{"id":"a","items":[{"type":"userMessage","text":"好的"}]},
                        {"id":"b","items":[{"type":"userMessage","text":"好的"}]},
                        {"id":"c","items":[{"type":"agentMessage","id":"4","text":"原文"}]}]}]
        with patch.object(adapters,"native_turns",side_effect=lambda *a:(v for v in pages)):
            self.assertEqual(sync(self.lib,self.rid,"codex",native=True,force=True)["count"],3)
        self.assertEqual(len(self.read()),3)
        self.assertEqual(self.sync(force=True)["added"],0)

    def test_no_decoder_no_ack_and_hook_never_blocks_on_archive(self):
        from core import volumes
        p=Path(str(self.log)+".zst")
        p.write_bytes(zst((dumps(self.meta)+"\n").encode()))
        with patch.object(volumes,"decoded",side_effect=AssertionError("hook decoded an archive")):
            result=self.sync(from_hook=True)
            self.assertTrue(result["problem"])
        with patch.object(volumes,"decoded",side_effect=Problem(volumes.NO_ZSTD)):
            result=self.sync()
            self.assertIn("解压",result["problem"])
            self.assertEqual(result["added"],0)

    def test_inconsistent_host_page_is_atomic_and_local_records_are_available(self):
        add(self.log,packet("本地内容",1))
        pages=[{"data":[{"id":"a","items":[{"type":"agentMessage","id":"fileA","text":"回读片段"}]}]},
               {"data":[{"id":"b","threadId":str(uuid.uuid4()),"items":[]}]}]
        with patch.object(adapters,"native_turns",side_effect=lambda *a:(v for v in pages)):
            result=sync(self.lib,self.rid,"codex",force=True)
        self.assertTrue(result["problem"])
        self.assertEqual([e["text"] for e in self.read()],["本地内容"])

    def test_answer_wrapper_is_readable_not_an_instruction_and_original_is_available(self):
        from core.store import emit
        wrapped="<send_user_message_question_reply>"+dumps([
            {"question":"你们一起做","answer":"保留手稿","questionItemId":"internal-marker"},
            {"question":"是否批准","answer":"待确认"}])+"</send_user_message_question_reply>"
        self.assertFalse(intent.parse(wrapped))
        with self.lib.connect(self.rid) as db:
            seq=emit(db,"codex","user",wrapped)
        ctx=self.call("agy","room_context")
        self.assertIn("保留手稿",ctx["brief"])
        self.assertIn("待确认",ctx["brief"])
        self.assertNotIn("internal-marker",ctx["brief"])
        self.assertFalse(ctx["next"])
        self.assertNotIn("<send_user_message",self.call("agy","room_search",seq=seq)["events"][0]["text"])
        preview=self.call("panel","room_search",timeline=True,limit=1)["events"][0]
        self.assertIn("保留手稿",preview["text"])
        self.assertNotIn("internal-marker",preview["text"])
        self.assertEqual(self.call("panel","room_search",seq=seq)["events"][0]["text"],wrapped)

    def test_compact_file_history_preserves_versions_and_query_hits(self):
        from core.store import emit
        with self.lib.connect(self.rid) as db:
            ref=emit(db,"codex","user","留意原稿")
            for n in range(130):
                emit(db,"codex","claim","文件 "+str(n))
        result=self.call(PANEL,"room_search",timeline=True,collapseFiles=True)
        self.assertEqual(result["folded"],130)
        self.assertIn(ref,[r["seq"] for r in result["events"]])
        self.assertEqual(len(self.call(PANEL,"room_search",timeline=True,query="文件 129",
                                        collapseFiles=True)["events"]),1)
        self.assertEqual(len(self.call(PANEL,"room_search",kind="claim",limit=150)["events"]),130)

"""Synthetic files and libraries only. Never read a host project or send a notice."""
import os
import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

from .support import RoomTest
from core import backups, retention, storage
from core.base import Problem, atomic, database, dumps, get, home, now, put, read_json
from core.files import artifacts, digest
from core.upgrade import restore_copy, snapshot


class Fixture(RoomTest):
    def setUp(self):
        super().setUp()
        self.room = self.lib.path(self.rid)
        with self.lib.connect(self.rid) as db:
            db.execute("INSERT INTO tasks(id,stage,owner,parent,text,created,updated,lead) VALUES ('t','accepted','codex','','ok',1,1,'codex')")

    def add(self, name="result.npz", data=b"result", *, gone=False, legacy=False, category="generated"):
        path = self.roots["codex"]/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        h = digest(path)
        artifacts(self.room, path, h)
        with self.lib.connect(self.rid) as db:
            vid = db.execute("INSERT INTO versions(path,task,owner,hash,at,note) VALUES (?,'t','codex',?,?,'已提交')",
                             (name, h, now())).lastrowid
            if not legacy:
                storage.record_origin(db, vid, self.roots["codex"], path, category)
            cur = vid
            if gone:
                cur = db.execute("INSERT INTO versions(path,task,owner,hash,at,note) "
                    "VALUES (?,'t','codex','-',?,'已核对原路径缺失 已授权')", (name, now())).lastrowid
                path.unlink()
            db.execute("INSERT INTO files VALUES (?,'t','codex',?,1,?,'-',0,?,?,?,?)",
                       (name, self.epoch, h, cur, "missing" if gone else "committed", "-" if gone else h, now()))
        return {"path": name, "hash": h, "versions": [vid], "bytes": len(data)}

    def obj(self, entry):
        return storage.blob(self.room, entry["hash"])

    def preview(self):
        return self.call("panel", "storageAnalyze")

    def clean(self, preview):
        return self.call("panel", "storageClean", proof=preview["proof"], confirm=True)

    def store(self, i):
        dest = home()/"backups"/("20250101-010000-%06x" % i)
        dest.mkdir(parents=True)
        snapshot(self.lib.root, dest)
        atomic(home()/"installed.json", dumps({"backup": dest.name}))
        return dest


class Storage(Fixture):
    def test_project_index_reclaim_preserves_events_and_metadata(self):
        item = self.add("data/model.pth")
        self.add("data/model2.pth")
        a = self.preview()
        self.assertEqual((a["count"], a["eligible"], a["reclaim"]), (1, 1, 6))
        self.assertEqual(self.clean(a), {"removed": 1, "freed": 6, "skipped": 0})
        self.assertFalse(self.obj(item).exists())
        project = self.roots["codex"]/item["path"]
        self.assertEqual(digest(project), item["hash"])
        project.write_bytes(b"edited")
        data = self.call("panel", "libraryPage", section="versions", path=item["path"])
        self.assertEqual(data["items"][0]["storage"], "project")
        self.assertEqual(data["items"][0]["bytes"], 6)
        self.assertEqual(data["items"][0]["hash"], item["hash"])
        self.assertEqual(self.preview()["indexed"], 1)
        self.assertRaises(Problem, self.clean, a)

    def test_real_claim_keeps_baseline_through_active_edit(self):
        t = self.act("codex", self.task(owner="codex"), "start")
        args = dict(task=t["id"], rev=t["rev"], path="out.npz", category="generated")
        claim = self.call("codex", "room_claim", **args)
        path = self.roots["codex"]/args["path"]
        path.write_bytes(b"owned")
        self.call("codex", "room_claim", **args, action="commit", base=claim["base"], hash=digest(path))
        obj = storage.blob(self.room, digest(path))
        self.assertEqual(self.preview()["eligible"], 0)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE tasks SET stage='accepted'")
            db.execute("DELETE FROM outbox")
        self.assertEqual(self.clean(self.preview())["removed"], 1)
        next_step = self.act("codex", self.task(owner="codex"), "start")
        self.call("codex", "room_claim", **{**args, "task": next_step["id"], "rev": next_step["rev"]})
        self.assertEqual(digest(obj), digest(path))
        self.assertEqual(self.preview()["eligible"], 0)

    def test_types_and_unconfirmed_sources(self):
        for i, name in enumerate(["readme.md", "doc.docx", "code.py", "test.yaml", "raw.bin", "tiny.zip", "fig.pdf"]):
            self.add(name, bytes([i]))
        self.add("m.pth", b"legacy", legacy=True)
        self.add("data.npz", b"source", category="source")
        self.add("log.csv", b"out")
        self.add("out.npz", b"missing", gone=True)
        plan = self.preview()
        self.assertEqual((plan["count"], plan["eligible"]), (11, 1))
        self.assertEqual(self.clean(plan)["freed"], 3)
        self.assertEqual(self.preview()["count"], 10)

    def test_all_references_must_agree(self):
        self.add()
        self.add("other.txt")
        self.assertEqual(self.preview()["eligible"], 0)
        self.assertEqual(self.preview()["count"], 1)

    def test_changed_since_preview_skips_only_changed_object(self):
        item = self.add()
        safe = self.add("ok.npz", b"ok")
        preview = self.preview()
        (self.roots["codex"]/item["path"]).write_bytes(b"edited")
        stats = self.clean(preview)
        self.assertEqual(stats, {"removed": 1, "freed": 2, "skipped": 1})
        self.assertTrue(self.obj(item).exists())
        self.assertFalse(self.obj(safe).exists())

    def test_both_files_checked_even_for_same_size_and_mtime(self):
        item = self.add()
        p = self.roots["codex"]/item["path"]
        a = self.preview()
        t = p.stat()
        p.write_bytes(b"change")
        os.utime(p, ns=(t.st_atime_ns, t.st_mtime_ns))
        self.assertEqual(self.clean(a)["removed"], 0)
        p.write_bytes(b"result")
        self.obj(item).write_bytes(b"change")
        self.assertEqual(self.preview()["eligible"], 0)

    def test_lost_grant_and_rebinding_keep_objects(self):
        item = self.add()
        a = self.preview()
        with self.lib.connect(self.rid) as db:
            put(db, "room", {**get(db, "room"), "access": {"codex":"chat","agy":"edit"}})
        self.assertEqual(self.clean(a)["removed"], 0)
        with self.lib.connect(self.rid) as db:
            put(db, "room", {**get(db, "room"), "access": {"codex":"edit","agy":"edit"}})
            db.execute("UPDATE peers SET root=? WHERE side='codex'", (str(self.roots["agy"]),))
        (self.roots["agy"]/item["path"]).write_bytes(b"result")
        self.assertEqual(self.preview()["eligible"], 0)

    def test_external_evidence_and_incomplete_maintenance_preserve_content(self):
        item = self.add()
        a = self.preview()
        with self.lib.connect(self.rid) as db:
            db.execute("INSERT INTO evidence(id,hash) VALUES ('e',?)",(item["hash"],))
        self.assertEqual(self.clean(a)["skipped"], 1)
        self.assertTrue(self.obj(item).exists())
        self.store(1)
        incomplete = backups._root(backups.settings(self.lib))/"retirement.json"
        atomic(incomplete, "{}")
        self.assertRaises(Problem, self.preview)
        with patch("core.storage._scan", side_effect=AssertionError()):
            storage._maintain(self.lib)

    def test_expired_claim_and_pending_manifest_still_block(self):
        item = self.add()
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE files SET state='claimed',expires=0")
        self.assertEqual(self.preview()["eligible"], 0)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE files SET state='committed'")
            put(db,"bundle:dummy", {"files": {"other": {"base": item["hash"]}}, "done": {}})
        self.assertEqual(self.preview()["eligible"], 0)

    def test_approval_scope_confirmation_expiry_and_unauthorized_caller(self):
        item = self.add()
        a = self.preview()
        self.assertRaises(Problem, self.call, "panel", "storageClean", proof=a["proof"])
        self.assertRaises(Problem, self.clean, {"proof": "wrong"})
        for tool in ("storageClean", "storageAnalyze", "storagePolicy"):
            self.assertRaises(Problem, self.call, "codex", tool, confirm=True, proof=a["proof"])
        with patch("core.storage.now", return_value=now()+1800):
            self.assertRaises(Problem, self.clean, a)
        self.assertTrue(self.obj(item).exists())

    def test_no_orphan_gc_or_external_file_touch(self):
        obj = storage.blob(self.room, "b"*64)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b"other")
        cache = obj.with_name("."+"2"*12)
        cache.write_bytes(b"temporary")
        os.utime(cache, (1, 1))
        a = self.preview()
        self.assertEqual((a["unreferenced"], a["cache"], a["eligible"]), (1, 1, 0))
        self.assertEqual(self.clean(a)["removed"], 0)
        self.assertTrue(cache.exists() and obj.exists())

    def test_hardlink_rejected_and_task_change_after_preview(self):
        item = self.add()
        a = self.preview()
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE tasks SET stage='review'")
        self.assertEqual(self.clean(a)["removed"], 0)
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE tasks SET stage='accepted'")
        os.link(self.roots["codex"]/item["path"], self.base/"other")
        self.assertEqual(self.preview()["eligible"], 0)

    def test_interrupted_unlink_keeps_full_version_and_allows_retry(self):
        item = self.add()
        with patch.object(Path, "unlink", side_effect=PermissionError()):
            stats = storage._apply(self.lib, storage._scan(self.lib)[1])
        self.assertEqual(stats["skipped"], 1)
        self.assertEqual(self.call("panel","libraryPage",section="versions")["items"][0]["storage"], "full")
        self.assertTrue(self.obj(item).exists())
        self.assertEqual(self.clean(self.preview())["removed"], 1)

    def test_smart_idle_policy_and_manual_only(self):
        item = self.add()
        self.call("panel", "storagePolicy", policy="manual")
        storage._maintain(self.lib)
        self.assertTrue(self.obj(item).exists())
        self.call("panel", "storagePolicy", policy="smart")
        with patch("core.storage.now", return_value=now()+90000):
            storage._maintain(self.lib)
            self.assertFalse(self.obj(item).exists())
            with patch("core.storage._scan", side_effect=AssertionError()):
                storage._maintain(self.lib)

    def test_low_disk_warning_does_not_invalidate_board_each_poll(self):
        mock = type(shutil.disk_usage(self.base))
        with patch("core.storage.shutil.disk_usage", return_value=mock(1<<40, 1<<40, 1000)):
            board = self.call("panel","workbench")
            self.assertTrue(board["storageLow"])
        with patch("core.storage.shutil.disk_usage", return_value=mock(1<<40, 1<<40, 999)):
            self.assertEqual(self.call("panel","workbench",ifMatch=board["signature"]), {"unchanged":True})


class Retirement(Fixture):
    def setUp(self):
        super().setUp()
        self.items = [self.add("epoch_%d.pth" % i, b"old"+bytes([i]), gone=True, legacy=True) for i in range(2)]
        self.keep = self.add("current.pth", b"live", legacy=True)
        self.old = self.store(1)
        self.add("later.md", b"later")
        self.new = self.store(2)
        self.vault = backups._root(backups.settings(self.lib))
        self.proof = retention.proof(self.lib, self.rid, self.items)

    def retire(self):
        return retention.retire(self.lib, self.rid, self.items, approved=self.proof)

    def catalog(self):
        return backups._catalog(backups.settings(self.lib))

    def test_scoped_removed_objects_and_rollback_every_generation(self):
        before = self.catalog()
        hashes = {x["hash"] for x in self.items}
        dry = retention.verify(self.lib, self.rid, self.items)
        self.assertEqual(dry["bytes"], 16)
        self.assertEqual(len(dry["snapshots"]), 2)
        self.assertEqual(self.retire()["freed"], 16)
        after = self.catalog()
        self.assertEqual(set(before["snapshots"]), set(after["snapshots"]))
        for backup in [self.old, self.new]:
            a, b = [v["snapshots"][backup.name] for v in (before, after)]
            self.assertEqual({n: h for n,h in a["hashes"].items() if h not in hashes}, b["hashes"])
            self.assertEqual((a["at"],a["source"]), (b["at"],b["source"]))
            restored = restore_copy(backup, self.lib.root)
            self.assertEqual((restored/self.obj(self.keep).relative_to(self.lib.root)).read_bytes(), b"live")
            from contextlib import closing
            with closing(sqlite3.connect(restored/"rooms"/self.rid/"conversation.db")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM versions").fetchone()[0], 5 + int(backup == self.new))
            with database(restored/"rooms"/self.rid/"conversation.db",write=False,existing=True) as db:
                for item in self.items:
                    record=get(db,"storage:"+item["hash"])
                    self.assertEqual(record["mode"],"removed")
                    self.assertEqual(record["bytes"],item["bytes"])
                    self.assertEqual(record["versions"],item["versions"])
        for item in self.items:
            self.assertFalse(self.obj(item).exists())
            self.assertFalse((self.vault/"objects"/item["hash"]).exists())
        self.assertEqual(self.call("panel","libraryPage", section="versions",
                                   path=self.items[0]["path"])["items"][1]["storage"], "removed")
        self.assertRaises(Problem, self.retire)

    def test_changed_manifest_or_existing_project_file_rejected(self):
        with self.assertRaises(Problem):
            retention.retire(self.lib, self.rid, self.items[:1], approved=self.proof)
        (self.roots["codex"]/self.items[0]["path"]).write_bytes(b"new")
        self.assertRaises(Problem, self.retire)
        self.assertTrue(all(self.obj(x).exists() for x in self.items))
        backups._validate_pointers(self.catalog())

    def test_retained_object_corruption_aborts_before_change(self):
        before = self.catalog()
        (self.vault/"objects"/self.keep["hash"]).write_bytes(b"corrupt")
        self.assertRaises(Problem, self.retire)
        self.assertEqual(before, self.catalog())
        self.assertTrue(self.obj(self.items[0]).exists())

    def test_cross_reference_in_old_snapshot_rejected(self):
        data = self.catalog()
        snap = data["snapshots"][self.old.name]
        snap["hashes"]["exports/another"] = self.items[0]["hash"]
        before = {k: read_json(home()/"backups"/k/"library.json")["digest"] for k in data["snapshots"]}
        backups._write(self.vault, data)
        retention._pointers(data, before)
        self.assertRaises(Problem, self.retire)
        self.assertTrue(self.obj(self.items[0]).exists())

    def test_no_space_keeps_original_index_and_all_rollback_pointers(self):
        before = self.catalog()
        usage = type(shutil.disk_usage(self.base))
        with patch("core.retention.shutil.disk_usage", return_value=usage(1,1,0)):
            self.assertRaises(Problem, self.retire)
        self.assertEqual(before, self.catalog())
        backups._validate_pointers(self.catalog())

    def test_process_lost_while_frozen_before_catalog_switch(self):
        marker = self.lib.root/".switching"
        with patch("core.retention.b._write", side_effect=OSError("power loss")):
            self.assertRaises(OSError, self.retire)
        atomic(marker, dumps({"action":"retire", "proof":"someone else"}))
        self.assertRaises(Problem, self.retire)
        self.assertTrue(marker.exists())
        atomic(marker, dumps({"action":"retire", "proof":self.proof}))
        self.assertEqual(self.retire()["removed"], 4)
        self.assertFalse(marker.exists())
        backups._validate_pointers(self.catalog())

    def test_interrupt_between_catalog_and_pointer_is_resumable(self):
        with patch("core.retention._pointers", side_effect=OSError("interrupted")):
            self.assertRaises(OSError, self.retire)
        self.assertRaises(Problem, self.catalog)
        self.assertTrue(all(self.obj(x).exists() for x in self.items))
        self.assertEqual(self.retire()["removed"], 4)
        backups._validate_pointers(self.catalog())

    def test_partial_removal_retries_only_the_original_manifest(self):
        def partial(lib, rid, vault, items):
            self.obj(items[0]).unlink()
            raise PermissionError()
        with patch("core.retention._destroy", side_effect=partial):
            self.assertRaises(OSError, self.retire)
        self.assertEqual(self.retire()["removed"], 3)
        self.assertTrue(self.obj(self.keep).exists())
        backups._validate_pointers(self.catalog())

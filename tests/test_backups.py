"""Snapshot and installer safety tests, using only disposable rooms."""
from .support import RoomTest, patch, panel
from core import backups as b
from core.base import Problem, atomic, dumps, home, read_json
from core.creation import directory
from core.files import digest
from core.maintenance import storage_preview, migrate
from core.upgrade import snapshot, restore_copy, copy_library


class Backups(RoomTest):
    def setUp(self):
        super().setUp()
        self.rel="rooms/"+self.rid+"/artifacts/"
        self.file=self.lib.root/self.rel/"sample"
        self.file.write_bytes(b"A"*4096)

    def create(self,i):
        loc=home()/"backups"/("20260101-000000-%06x"%i)
        loc.mkdir(parents=True)
        snapshot(self.lib.root,loc)
        return loc

    def config(self,keep=1,dest=None):
        info=b.overview(self.lib)
        return panel(self.lib,"backupConfigure",dict(target=str(dest or info["path"]),keep=keep,
                     proof=info["proof"],confirm=True))

    def clean(self,info):
        return panel(self.lib,"backupClean",dict(proof=info["proof"],confirm=True))

    def test_storage_panel_reads_directory_entries_only(self):
        from core.maintenance import library_info
        for i in range(24):
            self.file.with_name(str(i)).write_bytes(bytes([i])*256)
        self.create(1)
        self.file.write_bytes(b"second")
        self.create(2)
        self.file.with_name("temp-wal").write_bytes(b"ignored")
        (self.lib.root/"other").write_bytes(b"ignored")
        full=library_info(self.lib)
        with patch("core.maintenance.relative_files",side_effect=AssertionError("full walk")), \
             patch("core.backups._object",side_effect=AssertionError("per-object resolution")), \
             patch("core.backups.digest",side_effect=AssertionError("content hash")):
            quick=panel(self.lib,"storage",{})
        self.assertEqual({key:quick[key] for key in full},full)
        self.assertGreater(quick["backup"]["reclaim"],0)
        with patch("core.backups._display_sizes",side_effect=AssertionError("display in cleanup")), \
             patch("core.maintenance._display_size",side_effect=AssertionError("display in migration")):
            self.assertEqual(storage_preview(self.lib,str(self.base/"move"))["bytes"],full["bytes"])
            self.assertEqual(self.clean(quick["backup"])["freed"],full["backup"]["reclaim"])

    def test_storage_panel_rejects_missing_objects_and_changed_data(self):
        self.create(1)
        self.file.write_bytes(b"new")
        self.create(2)
        obj=b._root(b.settings(self.lib))/"objects"/digest(self.file)
        obj.write_bytes(b"bad")
        quick=panel(self.lib,"storage",{})["backup"]
        self.assertRaises(Problem,self.clean,quick)
        self.assertTrue(obj.exists())
        obj.unlink()
        self.assertIn("error",panel(self.lib,"storage",{})["backup"])
        self.assertRaises(OSError,self.clean,quick)

    def test_retention_and_stale_preview(self):
        self.config(keep=2)
        a=self.create(1)
        c=self.create(2)
        stats=self.call("panel","storage")["backup"]
        self.assertEqual(stats["count"],2)
        self.assertGreaterEqual(stats["saved"],4096)
        self.assertEqual(stats["remove"],0)
        self.file.write_bytes(b"B"*8192)
        self.create(3)
        atomic(home()/"installed.json",dumps({"backup":a.name}))
        self.assertRaises(Problem,self.clean,stats)
        info=self.config()
        self.assertEqual(info["remove"],2)
        self.assertGreaterEqual(info["reclaim"],8192)
        out=self.clean(info)
        self.assertEqual(out,{"removed":2,"freed":info["reclaim"]})
        self.assertEqual(b.overview(self.lib)["count"],1)
        self.assertRaises(Problem,restore_copy,c,self.lib.root)
        recovered=restore_copy(a,self.lib.root)
        self.assertEqual((recovered/self.rel/"sample").read_bytes(),b"A"*4096)
        self.assertEqual(self.file.read_bytes(),b"B"*8192)

    def test_migration_keeps_unrelated_files_and_avoids_recursion(self):
        a=self.create(1)
        old=b._root(b.settings(self.lib))
        other=old/"manual"
        other.write_text("untouched")
        dest=self.base/"新位置"
        info=self.config(2,dest)
        self.assertEqual(other.read_text(),"untouched")
        self.assertFalse((old/"catalog.json").exists())
        self.assertEqual(info["path"],str(dest))
        self.assertRaises(Problem,directory,self.lib,str(dest/"project"),True)
        self.assertRaises(Problem,storage_preview,self.lib,str(dest/"nested"))
        self.assertRaises(Problem,self.config,1,self.roots["agy"]/"new")
        self.create(2)
        data=b._catalog(b.settings(self.lib))
        for s in data["snapshots"].values():
            self.assertFalse(any(name.startswith("backups/") for name in s["hashes"]))
        self.assertEqual(digest(restore_copy(a,self.lib.root)/self.rel/"sample"),digest(self.file))

    def test_library_move_keeps_vault(self):
        self.create(1)
        path=b.overview(self.lib)["path"]
        target=self.base/"second"
        migrate(self.lib,dict(source=str(self.lib.root),target=str(target),confirm=True))
        self.assertEqual(b.overview(self.lib)["path"],path)
        self.assertFalse((target/"backups"/b.VAULT).exists())
        result=self.create(2)
        restore_copy(result,target)

    def test_broken_object_blocks_cleanup_and_relocation(self):
        self.create(1)
        self.file.write_bytes(b"NEW")
        latest=self.create(2)
        root=b._root(b.settings(self.lib))
        stats=b.overview(self.lib)
        obj=root/"objects"/digest(self.file)
        obj.write_bytes(b"BAD")
        self.assertRaises(Problem,self.clean,stats)
        self.assertRaises(Problem,self.config,2,self.base/"other")
        self.assertRaises(Problem,restore_copy,latest,self.lib.root)
        self.assertEqual(b.overview(self.lib)["count"],2)
        self.assertEqual(self.file.read_bytes(),b"NEW")

    def test_bad_index_and_missing_pointer_preserved(self):
        a=self.create(1)
        self.create(2)
        root=b._root(b.settings(self.lib))
        stats=b.overview(self.lib)
        atomic(a/"library.json","{}")
        self.assertRaises(Problem,self.clean,stats)
        p=root/"catalog.json"
        data=read_json(p)
        data["snapshots"].pop(a.name)
        atomic(p,dumps(data))
        self.assertIn("error",self.call("panel","storage")["backup"])
        self.assertRaises(Problem,self.clean,stats)

    def test_failed_snapshot_no_orphans(self):
        a=self.create(1)
        root=b._root(b.settings(self.lib))
        before=set((root/"objects").iterdir())
        self.file.write_bytes(b"NEW")
        with patch("core.backups._write",side_effect=OSError("test")):
            self.assertRaises(OSError,self.create,2)
        self.assertEqual(before,set((root/"objects").iterdir()))
        restore_copy(a,self.lib.root)

    def test_legacy_restore(self):
        dest=self.base/"old"
        dest.mkdir()
        hashes=copy_library(self.lib.root,dest/"library")
        atomic(dest/"library.json",dumps({"source":str(self.lib.root),"hashes":hashes}))
        self.assertEqual(digest(restore_copy(dest,self.lib.root)/self.rel/"sample"),digest(self.file))

    def test_preserve_backups_on_request_during_installation(self):
        from core import backups
        stage=home()/"staging"/"20260101-120000-abcdef"
        stage.mkdir(parents=True)
        (stage/"file").write_text("owned")
        with patch.object(backups,"_clean",side_effect=AssertionError()):
            info=backups.finish(self.lib,stage,backups.staged_files(stage),keep_backups=True)
        self.assertEqual(info,{"removed":0,"freed":0,"issues":[],"retained":True})

    def test_stage_cleanup_only_unchanged(self):
        for sub,name in (("staging","20260101-000000-abcdef"),("incoming","a"*20)):
            stage=home()/sub/name
            stage.mkdir(parents=True)
            atomic(stage/"folder/item","one")
            files=b.staged_files(stage)
            atomic(stage/"folder/item","two")
            self.assertRaises(Problem,b.discard_stage,stage,files)
            self.assertTrue((stage/"folder/item").exists())
            atomic(stage/"folder/item","one")
            self.assertEqual(b.finish(self.lib,stage,files)["issues"],[])
            self.assertFalse(stage.exists())
        self.assertRaises(Problem,b.staged_files,self.base)

    def test_interrupted_prune_is_retryable(self):
        self.create(1)
        self.file.write_bytes(b"NEW")
        latest=self.create(2)
        stats=b.overview(self.lib)
        old=b._root(b.settings(self.lib))/"objects"
        original=type(old).unlink
        def held(path,*args,**kwargs):
            if path.parent==old:
                raise PermissionError("held")
            return original(path,*args,**kwargs)
        with patch.object(type(old),"unlink",held):
            self.assertRaises(PermissionError,self.clean,stats)
        restore_copy(latest,self.lib.root)
        info=b.overview(self.lib)
        self.assertEqual(info["count"],1)
        self.assertGreater(info["reclaim"],0)
        with patch("core.backups._object",side_effect=AssertionError("slow pending scan")):
            self.assertEqual(panel(self.lib,"storage",{})["backup"],info)
        self.clean(info)
        self.assertEqual(b.overview(self.lib)["reclaim"],0)

    def test_failed_move_preserves_source(self):
        a=self.create(1)
        cfg=b.settings(self.lib)
        with patch("core.backups._save_object",side_effect=OSError("disk")):
            self.assertRaises(OSError,self.config,2,self.base/"copy")
        self.assertEqual(b.settings(self.lib),cfg)
        restore_copy(a,self.lib.root)

    def test_wal_and_identical_attachments(self):
        import sqlite3
        from contextlib import closing
        second=self.file.with_name("copy")
        second.write_bytes(self.file.read_bytes())
        with closing(sqlite3.connect(self.lib.index)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE snapshot_test(value)")
            db.execute("INSERT INTO snapshot_test VALUES(42)")
            db.commit()
            a=self.create(1)
        restored=restore_copy(a,self.lib.root)
        with closing(sqlite3.connect(restored/"registry.db")) as db:
            self.assertEqual(db.execute("SELECT value FROM snapshot_test").fetchone()[0],42)
        self.assertGreaterEqual(b.overview(self.lib)["saved"],4096)
        self.assertEqual((restored/self.rel/"copy").read_bytes(),self.file.read_bytes())

    def test_permissions_limits_and_scopes(self):
        for n in (0,31,False):
            self.assertRaises(Problem,self.config,n)
        for k in ("backupClean","backupConfigure"):
            self.assertRaises(Problem,self.call,"codex",k,confirm=True)
            self.assertRaises(Problem,self.call,"panel",k)
        for path in ("../outside","rooms/../else","rooms/x:y","/windows","backups/dual-agent-v1"):
            self.assertRaises(Problem,b._safe_path,path)

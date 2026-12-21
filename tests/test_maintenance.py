from .support import *
from core.maintenance import migrate, storage_preview, busy, picked_folder_path, pick_folder
from core import updates as up
from core.base import data_root
from core.store import emit
from core.service import panel
import hashlib
import io
import zipfile


def release(v="4.3.8", pre=False, digest="a"*64):
    asset=up.asset_name(v)
    return {"tag_name":"v"+v,"prerelease":pre,"assets":[{"name":asset,"size":8192,
            "digest":"sha256:"+digest,"browser_download_url":f"https://github.com/{up.REPO}/releases/download/v{v}/{asset}"}]}


def archive(extra=None):
    content=io.BytesIO()
    with zipfile.ZipFile(content,"w") as out:
        for path,body in {"VERSION":"4.3.8","scripts/deploy.py":"# fixture",
                       "plugins/codex/plugin.json":dumps({"name":"codex-dual-agent","version":"4.3.8"}),
                       "plugins/antigravity/plugin.json":dumps({"name":"codex-dual-agent","version":"4.3.8"}),
                        **(extra or {})}.items():
            out.writestr("codex-dual-agent-4.3.8/"+path,body)
    blob=content.getvalue()
    return blob,{"size":len(blob),"sha":hashlib.sha256(blob).hexdigest(),"version":"4.3.8"}


class MaintenanceTest(RoomTest):
    def test_picker_drive_paths_only(self):
        cases=[
            ("D:/Projects/中文 空格/2\r\n",r"D:\Projects\中文 空格\2"),
            (r"d:\Data/test\results",r"d:\Data\test\results"),
            ("C:/","C:\\"),
            ("D:/Projects/a/../b",r"D:\Projects\a\..\b"),
            ("\r\n",""),("",""),
            ("../relative/item","../relative/item"),
            ("/tmp/local","/tmp/local"),
            ("https://example.org/a/b","https://example.org/a/b"),
            ("file:///D:/Project","file:///D:/Project"),
        ]
        for raw,want in cases:
            with self.subTest(raw=raw):
                self.assertEqual(picked_folder_path(raw),want)
                self.assertEqual(picked_folder_path(want),want)

    @unittest.skipUnless(os.name=="nt","Windows folder picker")
    def test_picker_result_and_cancel(self):
        with patch("core.maintenance.subprocess.run") as pick:
            pick.return_value.returncode=0
            pick.return_value.stdout="D:/Projects/项目 2\n"
            self.assertEqual(pick_folder(self.base)["path"],r"D:\Projects\项目 2")
            pick.return_value.stdout="\n"
            self.assertEqual(panel(self.lib,"pickFolder",{})["path"],"")

    @unittest.skipUnless(os.name=="nt","Windows path syntax")
    def test_slash_variants_match_one_project_and_store_native_form(self):
        from core.creation import directory
        from core.native import same_path
        folder=self.roots["agy"]/"稿件 与 图表"
        folder.mkdir()
        raw=folder.as_posix()
        self.assertTrue(same_path(raw,str(folder)))
        self.assertEqual(directory(self.lib,raw),str(folder))
        self.assertEqual(directory(self.lib,raw+"/"),str(folder))

    def test_migration_keeps_original_and_reopens(self):
        first=self.lib.root
        also=Library()
        target=self.base/"另一目录 空格"
        p=self.lib.path(self.rid)/"artifacts/example.md"
        p.write_text("evidence")
        self.task(text="归档测试")
        before=self.snap()
        target.mkdir()
        result=migrate(self.lib,{"target":str(target),"source":str(first),"confirm":True})
        self.assertEqual(result["rooms"],1)
        self.assertTrue((first/"registry.db").exists())
        self.assertTrue(p.is_file())
        self.assertEqual((target/p.relative_to(first)).read_text(),"evidence")
        self.assertEqual(self.lib.root,target)
        self.assertEqual(data_root(),target)
        self.assertEqual(also.root,target)
        self.assertEqual(panel(also,"snapshot",{"room":self.rid})["seq"],before["seq"])
        self.assertEqual(Library().find("agy",self.ids["agy"]),self.rid)
        self.assertEqual(len(self.snap()["tasks"]),1)
        with self.assertRaises(Problem):
            with database(first/"registry.db"):
                pass

    def test_storage_collision(self):
        for path in [self.lib.root,self.lib.root/"child",self.roots["codex"]/"nested",self.base]:
            self.assertRaises(Problem,storage_preview,self.lib,str(path))
        p=self.base/"other"
        p.mkdir()
        (p/"existing").touch()
        self.assertRaises(Problem,storage_preview,self.lib,str(p))
        t=self.task()
        self.act("agy",t,"start")
        self.assertRaises(Problem,storage_preview,self.lib,str(self.base/"free"))

    def test_migration_failure_stays_on_source(self):
        src=self.lib.root
        dest=self.base/"new"
        with patch("core.maintenance.copy_db",side_effect=OSError("copy error")):
            self.assertRaises(OSError,migrate,self.lib,dict(target=str(dest),source=str(src),confirm=True))
        self.assertEqual(self.lib.root,src)
        self.assertFalse((src/".switching").exists())
        self.assertEqual(self.task()["stage"],"assigned")

    def test_current_release_is_not_an_upgrade(self):
        current=release(up.__version__)
        with patch("core.updates.read_public",return_value=dumps([current]).encode()):
            self.assertIsNone(up.check()["candidate"])

    @patch("core.updates.__version__", "4.3.7")
    def test_release_selection(self):
        stable=release()
        beta=release("4.4.0-beta.1",True)
        older=release("3.9.9")
        with patch("core.updates.read_public",return_value=dumps([stable,beta,older]).encode()):
            self.assertEqual(up.check()["candidate"]["version"],"4.3.8")
            panel(self.lib,"updatePrefs",{"channel":"beta","autoCheck":False})
            self.assertEqual(up.check()["candidate"]["version"],"4.4.0-beta.1")
            self.assertGreater(up.semver("4.2.0"),up.semver("4.2.0-rc.7"))
        with patch("core.updates.read_public",return_value=dumps([older]).encode()):
            self.assertIsNone(up.check()["candidate"])

    @patch("core.updates.__version__", "4.3.7")
    def test_checked_update_requires_unchanged_source(self):
        bad=release()
        bad["assets"][0]["browser_download_url"]="https://other.invalid/release.zip"
        self.assertEqual(list(up.candidates([bad],"stable")),[])
        with patch("core.updates.read_public",return_value=dumps([release()]).encode()):
            info=panel(self.lib,"updateCheck",{})
        self.assertRaises(Problem,panel,self.lib,"updateApply",{"confirm":True,"sha":"different"})
        with patch("core.updates.subprocess.Popen") as launch:
            panel(self.lib,"updateApply",{"confirm":True,"sha":info["candidate"]["sha"]})
            launch.assert_called_once()
            self.assertRaises(Problem,panel,self.lib,"updateApply",{"confirm":True,"sha":info["candidate"]["sha"]})

    def test_archive_integrity(self):
        blob,meta=archive()
        up.extract_release(blob,meta,self.base/"ok")
        self.assertTrue((self.base/"ok/VERSION").exists())
        with self.assertRaises(Problem):
            up.extract_release(blob+b"!",meta,self.base/"no")
        for path in ("../sibling","core/../../outside","private.json","core/hidden:stream"):
            blob,meta=archive({path:"unused"})
            with self.assertRaises(Problem):
                up.extract_release(blob,meta,self.base/"refused")

    @patch("core.updates.__version__", "4.3.7")
    def test_offline_bundle(self):
        blob,meta=archive()
        release_dir=self.base/"releases"
        release_dir.mkdir()
        name=up.asset_name("4.3.8")
        (release_dir/name).write_bytes(blob)
        (release_dir/(name+".sha256")).write_text(meta["sha"]+"  "+name+"\n",encoding="ascii")
        panel(self.lib,"updatePrefs",{"localDir":str(release_dir)})
        with patch("core.updates.read_public",side_effect=OSError):
            result=up.check()
        self.assertEqual(result["candidate"]["source"],"local")
        self.assertEqual(up.download(result["candidate"]),blob)

    def test_status_and_user_only(self):
        a=self.call(PANEL,"storage")
        self.assertEqual(a["rooms"],1)
        self.assertRaises(Problem,self.call,"codex","storageApply",confirm=True)
        self.assertRaises(Problem,self.call,"agy","updateApply",confirm=True)

"""Install both plugins under a single user, or roll the latest install back."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from assemble import assemble, load, save, cp, SOURCE, NAME, MARKET, VERSION
sys.path.insert(0,str(SOURCE))
from core.adapters import codex_exe
from core.base import (Problem, atomic, codex_home, dumps, home, need, read_json, app_args)

SIDECAR=NAME+"/room"
SLOT=NAME+"@"+MARKET


def run(cmd,timeout=50,want_json=False,env=None):
    result=subprocess.run([str(v) for v in cmd],capture_output=True,text=True,encoding="utf8",errors="replace",
                          env=env,timeout=timeout,**app_args())
    if result.returncode:
        # Avoid echoing chat data or unrelated host output.
        reason=result.stderr.strip()[:360] or result.stdout.strip()[:360]
        raise Problem(f"{Path(cmd[0]).name} {cmd[1]} failed ({result.returncode}) {reason}")
    return json.loads(result.stdout) if want_json else result.stdout.strip()


def clean_location(p):
    absolute=Path(p).absolute()
    need(absolute.resolve()==absolute and absolute!=Path(absolute.anchor),"拒绝使用目录联接或根目录作为安装目标 "+str(absolute))
    return absolute


def assert_under(path,base):
    path=clean_location(path)
    base=clean_location(base)
    need(path!=base and path.is_relative_to(base),"操作范围超出了本次安装目录")
    return path


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_sha(dir):
    if not dir.is_dir():
        return ""
    h=hashlib.sha256()
    for p in sorted(dir.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.name.endswith(".pyc"):
            continue
        need(p.resolve()==p.absolute(),"旧插件含有链接，请先核对目录")
        h.update(p.relative_to(dir).as_posix().encode())
        h.update(file_sha(p).encode())
    return h.hexdigest()


def snapshot_tree(source,backup,base,backupbase):
    source=assert_under(source,base)
    backup=assert_under(backup,backupbase)
    need(source.is_dir() and not backup.exists(),"备份目标冲突或插件不存在")
    before=tree_sha(source)
    shutil.copytree(source,backup)
    need(tree_sha(backup)==before and tree_sha(source)==before,"插件在备份时变化，未切换版本")


def overlay(source,dest,root,snapshot,backup_root):
    # A live Windows MCP process may hold the plugin's cwd. Keep the directory
    # handle stable and replace individual files. The manifest is switched last.
    dest=assert_under(dest,root)
    target_files=set()
    if source is not None:
        source=clean_location(source)
        tree_sha(source)
        target_files={p.relative_to(source) for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    if dest.exists():
        tree_sha(dest)
        need(snapshot and tree_sha(snapshot)==tree_sha(dest),"当前文件与备份不符，未覆盖外部修改")
    for rel in sorted(target_files,key=lambda p:(p.name=="plugin.json",str(p))):
        wanted=source/rel
        out=assert_under(dest/rel,dest)
        if out.exists() and file_sha(out)==file_sha(wanted):
            continue
        if out.exists():
            need((snapshot/rel).is_file() and file_sha(out)==file_sha(snapshot/rel),"外部编辑冲突")
        atomic(out,wanted.read_bytes())
    if snapshot:
        for f in snapshot.rglob("*"):
            if not f.is_file() or "__pycache__" in f.parts:
                continue
            rel=f.relative_to(snapshot)
            if rel not in target_files:
                old=assert_under(dest/rel,dest)
                need(old.is_file() and file_sha(old)==file_sha(f),"旧版文件已被手动修改，保留现场")
                # Keep old components outside both plugin search paths.
                move_to=assert_under(backup_root/("retired-"+snapshot.name)/rel,backup_root)
                move_to.parent.mkdir(parents=True,exist_ok=True)
                if old.drive.lower()==move_to.drive.lower():
                    old.rename(move_to)
                else:
                    cp(old,move_to)
                    need(file_sha(move_to)==file_sha(old),"跨卷归档未通过校验")
                    old.unlink()
    if source is not None:
        need(tree_sha(source)==tree_sha(dest),"部署后的插件内容校验失败")
    elif dest.is_dir():
        for d in sorted((p for p in dest.rglob("*") if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
            if not any(d.iterdir()):
                assert_under(d,dest).rmdir()
        if not any(dest.iterdir()):
            try:
                dest.rmdir()
            except PermissionError:
                pass


def write_json(path,value):
    atomic(path,json.dumps(value,ensure_ascii=False,indent=2)+"\n")


class Install:
    def __init__(self,lab=None,data=None):
        self.lab=lab and Path(lab).resolve()
        if self.lab:
            self.lab.mkdir(parents=True,exist_ok=True)
            os.environ.update(CDA_HOME=str(self.lab/"app"),CODEX_HOME=str(self.lab/"codex"),
                              CDA_DATA=str(self.lab/"shared"),CDA_OFFLINE="1",CDA_TEST_LAB=str(self.lab),
                              ANTIGRAVITY_APP_DATA_DIR=str(self.lab/"gemini/antigravity"))
        self.app=clean_location(home())
        self.config=clean_location(self.lab/"gemini/config" if self.lab else Path.home()/".gemini/config")
        self.agypath=self.config/"plugins"/NAME
        self.cdx=clean_location(codex_home())
        self.market=self.app/"market"
        self.local=self.app/"location.json"
        self.record=self.app/"installed.json"
        self.old=read_json(self.record,{})
        existing=read_json(self.local,{})
        default=Path("D:/共享会话") if os.name=="nt" and Path("D:/共享会话").is_dir() else self.app/"data"
        self.data=clean_location(Path(existing.get("data") or self.lab/"shared") if self.lab else Path(data or existing.get("data") or default))
        if self.lab:
            assert_under(self.data,self.lab)
        if existing.get("data") and Path(existing["data"]).resolve()!=self.data:
            raise Problem("已安装版本请在协作中心的本地存储设置中迁移，避免跳过数据库校验")
        self.cli=codex_exe()
        self.agy=shutil.which("agy.exe") or shutil.which("agy")
        self.conf=self.config/"config.json"
        self.backups=self.app/"backups"
        self.python=self.app/"venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        self.environment={"CDA_HOME":str(self.app),"CDA_DATA":str(self.data),"CODEX_HOME":str(self.cdx)}
        if self.cli and Path(self.cli).suffix.lower() not in (".cmd",".bat"):
            self.environment["CDA_CODEX_CLI"]=str(Path(self.cli).resolve())
        if self.lab:
            self.environment.update(CDA_OFFLINE="1",CDA_TEST_LAB=str(self.lab),ANTIGRAVITY_APP_DATA_DIR=os.getenv("ANTIGRAVITY_APP_DATA_DIR"))

    def config_state(self):
        cfg=read_json(self.conf,{})
        return {section:cfg.get(section,{}).get(key) for section,key in (("plugins",NAME),("sidecars",SIDECAR))}

    def configure(self,restore=None):
        cfg=read_json(self.conf,{})
        for section,key in (("plugins",NAME),("sidecars",SIDECAR)):
            if restore is not None:
                previous=restore.get(section)
                if previous is None:
                    cfg.get(section,{}).pop(key,None)
                else:
                    cfg.setdefault(section,{})[key]=previous
            else:
                entry=cfg.setdefault(section,{}).setdefault(key,{})
                need(isinstance(entry,dict), "已有插件配置结构未知")
                entry["enabled"]=True
                if section=="sidecars":
                    entry.setdefault("schemaVersion",1)
        write_json(self.conf,cfg)

    def cplugin(self,*args):
        return run([self.cli,"plugin",*args,"--json"],want_json=True)

    def prepare(self):
        need(sys.version_info>=(3,10),"需要 Python 3.10 或更高版本")
        need(self.cli and self.agy,"需要安装 Codex CLI 和 Antigravity CLI")
        for d in (self.app,self.cdx,self.config/"plugins",self.data,self.backups):
            d.mkdir(parents=True,exist_ok=True)
        need(not self.data.is_relative_to(SOURCE) and not SOURCE.is_relative_to(self.data),
             "数据不得保存在源码树内，源码也不得放在会话数据里")
        if self.agypath.exists():
            assert_under(self.agypath,self.config/"plugins")
            need(load(self.agypath/"plugin.json")["name"]==NAME,"已存在同名的非目标插件")
            tree_sha(self.agypath)
        if self.market.exists():
            need(bool(self.old) and load(self.market/".agents/plugins/marketplace.json")["name"]==MARKET,
                 "该本地市场目录不是本安装程序管理的内容")
        if not self.python.is_file():
            run([sys.executable,"-B","-m","venv","--without-pip",self.app/"venv"],timeout=90)
        run([self.python,"-I","-c","import sqlite3,sys; assert sys.version_info>=(3,10); "
             "sqlite3.connect(':memory:').execute('create virtual table t using fts5(x)')"])
        need(not self.conf.is_symlink(),"请先检查配置文件链接")
        cfg=read_json(self.conf,{})
        need(isinstance(cfg,dict),"配置文件不是 JSON 对象")

    def register(self):
        expected=load(self.market/"plugins"/NAME/".codex-plugin/plugin.json")["version"]
        if not self.old:
            add=self.cplugin("marketplace","add",str(self.market))
            need(add.get("marketplaceName")==MARKET,"Codex 本地市场名称不符")
        data=self.cplugin("add",SLOT)
        need(data.get("version")==expected,"Codex 安装版本不符")
        installed=self.cplugin("list","--marketplace",MARKET)
        need(any(v["pluginId"]==SLOT and v["enabled"] and v["version"]==expected
                 for v in installed.get("installed",[])), "Codex 没有启用目标版本")
        return data

    def stop(self):
        if not self.local.is_file():
            return
        from core.host import running,runtime_call
        from core.store import Library
        lib=Library(read_json(self.local)["data"])
        info=running(lib)
        if info:
            runtime_call(info,"/runtime/shutdown")
            time.sleep(.8)

    def verify_installed(self):
        """Never silently overwrite a hand edit in either installed plugin."""
        for path,key in ((self.market,"marketHash"),(self.agypath,"agyHash")):
            previous=self.old.get(key)
            if previous:
                need(tree_sha(path)==previous,"已安装的插件文件发生变化，请先保留并核对手动修改。")

    def install(self,plugin_only=False,*,keep_backups=False):
        if plugin_only:
            old_version=self.old.get("version","")
            compatible=(old_version.split(".")[:2]==VERSION.split(".")[:2] or
                        (VERSION in ("4.4.0","4.4.1") and old_version in ("4.3.7","4.3.8")))
            need(compatible and
                 (self.data/"registry.db").is_file() and self.local.is_file(),
                 "仅插件更新要求本机已安装兼容版本并保留原共享库。")
            for dest in (self.agypath,self.market/"plugins"/NAME):
                need((dest/"core/schema.py").read_bytes().replace(b"\r\n",b"\n")==
                     (SOURCE/"core/schema.py").read_bytes().replace(b"\r\n",b"\n"),
                     "共享库结构发生变化，请使用普通升级。")
        self.prepare()
        if self.old:
            # Upgrade installed components only. Do not re-register the marketplace,
            # change trust, enable a disabled host plugin, or edit the host config.
            installed=self.cplugin("list","--marketplace",MARKET).get("installed",[])
            selected=next((x for x in installed if x["pluginId"]==SLOT),None)
            need(selected and selected.get("enabled") and
                 Path(selected["source"]["path"]).resolve()==self.market/"plugins"/NAME,
                 "本地插件未启用或来源已变化，请先在客户端核对")
            need(self.market.is_dir() and self.agypath.is_dir(),"插件目录缺失，请先核对当前安装")
            self.verify_installed()
            need(not (self.config_state().get("plugins") or {}).get("enabled") is False,
                 "Antigravity 的插件已禁用，保持原设置")
            from core.maintenance import busy
            from core.store import Library
            from core.upgrade import patch_in_use
            lib=Library(self.data)
            need(not patch_in_use(lib) and (plugin_only or not busy(lib)),
                 "请先处理执行中任务、待发消息、未交接文件或配对草稿，再升级。")
        key=time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]
        backup=assert_under(self.backups/key,self.backups)
        stage=assert_under(self.app/"staging"/key,self.app)
        backup.mkdir(parents=True)
        stage.mkdir(parents=True)
        target=self.market/"plugins"/NAME
        agy,market=assemble(stage,self.python,agy_path=self.agypath,codex_path=target,env=self.environment)
        result=run([self.agy,"plugin","validate",agy,"--strict","--json"],want_json=True)
        need(result["components"]["sidecars"]==1 and result["components"]["mcpServers"]==1,"Antigravity 清单不完整")
        previous={"agy":self.agypath.is_dir(),"market":self.market.is_dir(),"config":self.config_state(),
                  "location":read_json(self.local),"previous":self.old,"stamp":key}
        prior=Path(os.environ.get("ANTIGRAVITY_APP_DATA_DIR",self.config.parent/"antigravity"))/"plugin_data"/NAME/"state.json"
        if not self.old and prior.is_file() and not prior.is_symlink():
            cp(prior,backup/"v3-binding-snapshot.json")
        previous["previous"]={"version":self.old.get("version"),"backup":self.old.get("backup")} if self.old else {}
        if self.old:
            cp(self.record,backup/"installed-before.json")
        previous["managedConfig"]=not bool(self.old)
        write_json(backup/"before.json",previous)
        from core import backups
        from core.store import Library
        from core.host import owner
        from core.upgrade import snapshot_guard, snapshot
        from contextlib import nullcontext
        files=backups.staged_files(stage)
        # The panel updater holds maintenance.lock across its installer subprocess.
        managed=SOURCE.parent==self.app/"incoming"
        with nullcontext() if managed else owner(self.app/"maintenance.lock"):
            if self.old:
                need(read_json(self.record,{})==self.old,"安装状态已变化，请重新核对。")
                self.verify_installed()
            if plugin_only:
                with snapshot_guard(self.data,backup,plugin_only=True):
                    self.stop()
                    result=self.apply(agy,market,previous,backup,key,plugin_only=True)
            else:
                self.stop()
                if self.old:
                    snapshot(self.data,backup)
                result=self.apply(agy,market,previous,backup,key)
            result["cleanup"]=backups.finish(Library(self.data),stage,files,keep_backups=keep_backups)
            return result

    def apply(self,agy,market,previous,backup,key,*,plugin_only=False):
        changed=[]
        try:
            for name,dest,src,root in (("agy",self.agypath,agy,self.config/"plugins"),
                                       ("market",self.market,market,self.app)):
                if dest.exists():
                    snapshot_tree(dest,backup/name,root,backup)
                changed.append(name)
                overlay(src,dest,root,backup/name if previous[name] else None,backup)
            if not previous.get("location"):
                write_json(self.local,{"data":str(self.data)})
            if previous["managedConfig"]:
                self.configure()
                changed.append("config")
            from core.store import Library
            Library(self.data)
            changed.append("registered")
            plugin=self.register()
            if not self.lab:
                listing=run([self.agy,"plugin","list","--json"],want_json=True)
                plugins=listing if isinstance(listing,list) else listing.get("plugins",[])
                need(any(p.get("name")==NAME and p.get("version")==VERSION and p.get("enabled") for p in plugins),
                     "Antigravity 没有列出启用的 "+VERSION)
            write_json(self.record,{"version":VERSION,"backup":key,"data":str(self.data),"pluginOnly":plugin_only,
                "agyHash":tree_sha(self.agypath),"marketHash":tree_sha(self.market),
                "codexCache":plugin["installedPath"],"config":self.config_state()})
            from core.upgrade import repair
            if plugin_only:
                coverage={"skipped":True,"added":0}
            else:
                coverage=repair(Library(self.data))
        except Exception:
            self.rollback(backup,changed)
            raise
        return {"installed":VERSION,"history":coverage,"backup":str(backup),"data":str(self.data),"codex":plugin["installedPath"],
                "antigravity":str(self.agypath),"next":"在客户端重新加载插件，并到 Codex 桌面端「设置 → 钩子」审阅双向协作插件。"}

    def rollback(self,backup,changed):
        previous=load(backup/"before.json")
        errors=[]
        if "registered" in changed and not previous["market"]:
            try:
                listing=self.cplugin("list","--marketplace",MARKET)
                if any(p["pluginId"]==SLOT for p in listing.get("installed",[])):
                    self.cplugin("remove",SLOT)
                self.cplugin("marketplace","remove",MARKET)
            except (Problem,OSError) as ex:
                errors.append(str(ex))
        if "config" in changed and previous.get("managedConfig",True):
            self.configure(previous["config"])
        for name,path,root in (("agy",self.agypath,self.config/"plugins"),("market",self.market,self.app)):
            if name not in changed:
                continue
            retained=backup/("restored-"+name+"-"+uuid.uuid4().hex[:6])
            if path.exists():
                snapshot_tree(path,retained,root,backup)
            overlay(backup/name if previous[name] else None,path,root,
                    retained if retained.is_dir() else None,backup)
        # Storage selection belongs to the user's latest migration. Do not
        # rewind this pointer, even across a full uninstall and reinstall.
        if not self.local.exists() and previous["location"]:
            write_json(self.local,previous["location"])
        if (backup/"installed-before.json").is_file():
            write_json(self.record,load(backup/"installed-before.json"))
        elif self.record.is_file():
            self.record.rename(backup/"installed-v4.json")
        if previous["market"] and "registered" in changed:
            self.register()
        if errors:
            raise Problem("文件已回滚，请核对 Codex 市场："+str(errors[0])[:180])

    def uninstall(self,restore_library=False):
        need(self.old,"未发现本工具管理的安装")
        self.verify_installed()
        backup=assert_under(self.backups/self.old["backup"],self.backups)
        need(backup.parent==self.backups and (backup/"before.json").is_file(),"未找到回滚记录")
        previous=load(backup/"before.json")
        need(previous["stamp"]==self.old["backup"],"回滚记录不匹配")
        need(self.config_state()==self.old["config"] or self.config_state()==previous["config"] or
             all(isinstance(v,dict) for v in self.config_state().values()),"插件配置已由外部调整，请核对")
        from core.upgrade import patch_in_use, restore_copy
        from core.store import Library
        from core.maintenance import busy
        check=patch_in_use if self.old.get("pluginOnly") and not restore_library else busy
        need(not patch_in_use(Library(self.data)),"请先处理待发消息和未完成的编辑。")
        need(not check(Library(self.data)),"协作仍在工作或有待应用的编辑，请处理后再回滚")
        self.stop()
        restored=restore_copy(backup,self.data) if restore_library else None
        self.rollback(backup,["agy","market","config","registered"])
        if restored:
            write_json(self.local,{"data":str(restored),"previous":str(self.data)})
        return {"restored":True,"dataRetained":str(self.data),"backup":str(backup),
                "activeData":str(restored or self.data)}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("install","uninstall"))
    p.add_argument("--lab",type=Path)
    p.add_argument("--data",type=Path)
    p.add_argument("--plugin-only",action="store_true",help="Patch compatible plugin files without importing or changing room history")
    p.add_argument("--keep-backups",action="store_true",help="Skip retention cleanup for this install only")
    p.add_argument("--restore-library",action="store_true",help="Restore a verified upgrade snapshot to a separate folder on rollback")
    args=p.parse_args()
    if (args.plugin_only or args.keep_backups) and args.action!="install":
        p.error("--plugin-only and --keep-backups require install")
    if args.restore_library and args.action!="uninstall":
        p.error("--restore-library requires uninstall")
    try:
        app=Install(args.lab,args.data)
        print(dumps(app.install(args.plugin_only,keep_backups=args.keep_backups) if args.action=="install" else app.uninstall(args.restore_library)))
    except (Problem,OSError,ValueError,KeyError,subprocess.SubprocessError) as e:
        print("安装或回滚失败：" +str(e)[:440],file=sys.stderr)
        raise SystemExit(1)

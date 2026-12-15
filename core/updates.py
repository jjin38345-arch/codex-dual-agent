"""Release checks use the configured public GitHub repository or a chosen local bundle.
Installation is explicit, digest checked, and delegated to the same reversible installer.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import urllib.parse
import zipfile

from . import __version__
from .base import Problem, app_args, atomic, body, dumps, home, need, now, read_json, token

REPO="jjin38345-arch/codex-dual-agent"
VERSION_PATTERN=r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-(?:alpha|beta|rc)\.[1-9]\d*)?"
DEFAULTS={"channel":"stable","autoCheck":False,"localDir":""}
LIMIT=32*1024*1024
_lock=threading.Lock()


def semver(text):
    need(isinstance(text,str) and re.fullmatch(VERSION_PATTERN,text),"安装包版本号无效")
    digits,_,pre=text.partition("-")
    rank=3 if not pre else ["alpha","beta","rc"].index(pre.split(".")[0])
    return tuple(map(int,digits.split(".")))+(rank,0 if not pre else int(pre.split(".")[1]))


def asset_name(v):
    semver(v)
    return "codex-dual-agent-"+v+"-windows.zip"


def settings():
    return {**DEFAULTS,**read_json(home()/"updates.json",{})}


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        parsed=urllib.parse.urlparse(newurl)
        need(parsed.scheme=="https" and parsed.hostname in ("github.com","api.github.com",
             "release-assets.githubusercontent.com","objects.githubusercontent.com"),
             "下载地址不属于 GitHub 发布服务")
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def read_public(url,limit):
    headers={"Accept":"application/vnd.github+json" if url.startswith("https://api.github.com/") else "application/octet-stream",
             "User-Agent":"Codex-Dual-Agent/"+__version__}
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.build_opener(GitHubRedirect()).open(req,timeout=10) as response:
        payload=response.read(limit+1)
    need(len(payload)<=limit,"发布资产超出大小限制")
    return payload


def candidates(items,channel):
    for r in items:
        v=str(r.get("tag_name","")).removeprefix("v")
        if not re.fullmatch(VERSION_PATTERN,v) or r.get("draft"):
            continue
        if channel=="stable" and ("-" in v or r.get("prerelease")):
            continue
        for file in r.get("assets",[]):
            expected=f"https://github.com/{REPO}/releases/download/{r['tag_name']}/{asset_name(v)}"
            if (file.get("name")==asset_name(v) and file.get("browser_download_url")==expected and
                0 < file.get("size",0) <= LIMIT and re.fullmatch(r"sha256:[0-9a-f]{64}",file.get("digest") or "")):
                yield {"version":v,"sha":file["digest"][7:],"source":"github","url":expected,
                       "notes":str(r.get("body") or "")[:1700],"size":file["size"]}


def local_candidates(directory,channel):
    if not directory:
        return
    from .maintenance import folder
    path=folder(directory)
    need(path.is_dir(),"本地发布文件夹不存在")
    for p in path.glob("codex-dual-agent-*-windows.zip"):
        v=p.name[len("codex-dual-agent-"):-len("-windows.zip")]
        if not re.fullmatch(VERSION_PATTERN,v) or ("-" in v and channel=="stable"):
            continue
        sha=p.with_suffix(".zip.sha256")
        if not sha.is_file() or p.resolve()!=p or sha.resolve()!=sha or sha.stat().st_size>512:
            continue
        match=re.fullmatch(r"([0-9a-f]{64})\s+\*?"+re.escape(p.name),sha.read_text("ascii").strip())
        if match and 0<p.stat().st_size<=LIMIT:
            yield {"version":v,"source":"local","sha":match[1],"size":p.stat().st_size,
                   "notes":"本机发布包 · "+p.name,"path":str(p)}


def check():
    with _lock:
        prefs=settings()
        found=[]
        message=""
        try:
            items=json.loads(read_public(f"https://api.github.com/repos/{REPO}/releases?per_page=60",3*1024*1024))
            found=list(candidates(items,prefs["channel"]))
            if not found:
                message="当前渠道暂无可校验的公开安装包。"
        except urllib.error.HTTPError as ex:
            message="暂无可访问的公开发布（404）。" if ex.code==404 else f"更新服务返回 {ex.code}，请稍后再试。"
        except (OSError,ValueError,TypeError,AttributeError):
            message="无法访问 GitHub 发布服务，已保留当前版本。"
        try:
            found+=list(local_candidates(prefs["localDir"],prefs["channel"]))
        except (ValueError,OSError):
            message+=" 本地发布目录不可用。"
        found.sort(key=lambda c:semver(c["version"]), reverse=True)
        item=found[0] if found and semver(found[0]["version"])>semver(__version__) else None
        record={"checked":now(),"candidate":item,"channel":prefs["channel"],
                "message":("发现可用版本 "+item["version"] if item else message or "当前已是本渠道最新版本。")}
        atomic(home()/"update-check.json",dumps(record))
        return record


def extract_release(payload,expected,target):
    """The update package is always the Windows ZIP, not a random source archive."""
    import io
    need(len(payload)==expected["size"]<=LIMIT and hashlib.sha256(payload).hexdigest()==expected["sha"],
         "SHA-256 校验失败，未安装")
    v=expected["version"]
    prefix="codex-dual-agent-"+v
    names=set()
    total=0
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        need(len(archive.infolist())<=300,"安装包文件数异常")
        for item in archive.infolist():
            name=item.filename
            path=PurePosixPath(name)
            need(name.startswith(prefix+"/") and "\\" not in name and ":" not in name and
                 all(c not in ("",".","..") and not c.endswith((" ",".")) for c in name.split("/")) and
                 not item.is_dir() and not stat.S_ISLNK(item.external_attr>>16) and
                 name.casefold() not in names, "安装包中的路径不合规")
            names.add(name.casefold())
            rel=PurePosixPath(*path.parts[1:])
            need(rel.parts[0] in ("core","plugins","ui","scripts","docs","tests","VERSION","LICENSE",
                "README.md","CHANGELOG.md","AI_SETUP.md","install.ps1","uninstall.ps1","Open-Panel.ps1",
                "Install.cmd","Open-Panel.cmd",".gitignore",".gitattributes"),"安装包包含未声明的组件")
            dest=target.joinpath(*rel.parts)
            need(dest.resolve().is_relative_to(target.resolve()),"安装路径越界")
            total+=item.file_size
            need(total<=64*1024*1024,"解包大小异常")
            atomic(dest,archive.read(item))
    need((target/"VERSION").read_text("utf8").strip()==v and (target/"scripts/deploy.py").is_file(),
         "安装包版本与发布信息不一致")
    for s in ("codex","antigravity"):
        manifest=read_json(target/"plugins"/s/"plugin.json",{})
        need(manifest.get("version")==v and manifest.get("name")=="codex-dual-agent","双端版本不一致")


def download(info):
    if info["source"]=="local":
        path=Path(info["path"])
        need(path.parent==Path(settings()["localDir"]) and path.name==asset_name(info["version"])
             and path.resolve()==path and path.stat().st_size<=LIMIT,"本地更新源已改变")
        return path.read_bytes()
    v=info["version"]
    need(info["url"] in (f"https://github.com/{REPO}/releases/download/{tag}/{asset_name(v)}"
                         for tag in ("v"+v,v)), "发布源不匹配")
    return read_public(info["url"],LIMIT)


def result(state,detail):
    atomic(home()/"update-job.json",dumps({"state":state,"detail":detail,"time":now()}))


def install_job(job):
    from .maintenance import busy,owner
    from .store import Library
    try:
        with owner(home()/"maintenance.lock"):
            lib=Library()
            data=read_json(home()/"update-check.json",{})
            candidate=data.get("candidate") or {}
            need(job==candidate.get("sha") and semver(candidate["version"])>semver(__version__),
                 "更新信息已变化，请重新检查")
            need(not busy(lib),"当前有任务正在执行，请稍后更新")
            result("running","正在下载并校验安装包…")
            payload=download(candidate)
            dest=home()/"incoming"/token()
            dest.mkdir(parents=True,exist_ok=False)
            extract_release(payload,candidate,dest)
            from .backups import staged_files,discard_stage
            files=staged_files(dest)
            need(not busy(lib),"下载期间有新任务开始，已取消安装")
            result("running","已校验，正在备份并升级双端…")
            opts=[]
            if os.environ.get("CDA_OFFLINE")=="1":
                lab=Path(os.environ["CDA_TEST_LAB"]).resolve()
                need(home()==lab/"app" and lib.root.is_relative_to(lab),"隔离安装目录不一致")
                opts=["--lab",str(lab)]
            proc=subprocess.run([sys.executable,"-B","-X","utf8",str(dest/"scripts/deploy.py"),
                                 "install","--data",str(lib.root),*opts],cwd=dest,stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL,timeout=1800,**app_args())
            need(proc.returncode==0,"更新未成功，请检查本地备份和安装器日志")
            try:
                discard_stage(dest,files)
                warning=""
            except (ValueError,OSError):
                warning="安装暂存有改动或占用，已保留。"
            result("success","安装完成，请在两端重新加载插件并审阅钩子。"+warning)
    except Exception as e:
        result("failed",str(e) if isinstance(e,Problem) else "更新失败，详情类型 "+type(e).__name__)


def preferences():
    data=read_json(home()/"update-check.json",{})
    if data.get("candidate"):
        data["candidate"]={k:v for k,v in data["candidate"].items() if k not in ("url","path")}
    return {**settings(),**data,"repo":REPO,"version":__version__,
            "job":read_json(home()/"update-job.json",{})}


def manage(lib,name,args):
    from .maintenance import folder,busy
    if name=="updatePrefs":
        prefs=settings()
        if "channel" in args:
            need(args["channel"] in ("stable","beta"),"请选择稳定版或测试版")
            prefs["channel"]=args["channel"]
        if "autoCheck" in args:
            prefs["autoCheck"]=args["autoCheck"] is True
        if "localDir" in args:
            prefs["localDir"]=str(folder(args["localDir"])) if args["localDir"] else ""
        atomic(home()/"updates.json",dumps(prefs))
        atomic(home()/"update-check.json","{}")
    elif name=="updateCheck":
        check()
    elif name=="updateApply":
        status=preferences()
        candidate=status.get("candidate") or {}
        need(args.get("confirm") is True and candidate and candidate.get("sha")==args.get("sha")
             and status["checked"]>now()-43200,"发布信息已更新，请重新检查并核对来源")
        need(not busy(lib),"请在任务完成、文件已提交后再更新")
        job=status["job"]
        need(job.get("state")!="running" or now()-job.get("time",0)>300,"已有更新进行中")
        result("running","正在准备更新…")
        env={k:v for k,v in os.environ.items() if not k.startswith("ANTIGRAVITY_") or k=="ANTIGRAVITY_APP_DATA_DIR"}
        subprocess.Popen([sys.executable,"-B","-X","utf8","-m","core.updates",candidate["sha"]],
                         cwd=Path(__file__).resolve().parents[1],stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,**app_args())
    return preferences()


def check_if_due():
    prefs=settings()
    if prefs["autoCheck"] and not _lock.locked() and now()-read_json(home()/"update-check.json",{}).get("checked",0)>43200:
        threading.Thread(target=check,daemon=True).start()


if __name__=="__main__":
    install_job(sys.argv[1])

"""Reproducible Windows/source bundles. No network calls and no automatic publication."""
from __future__ import annotations
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
if __package__:
    from .assemble import SOURCE,VERSION,assemble
else:
    from assemble import SOURCE,VERSION,assemble
sys.path.insert(0,str(SOURCE))
from core import __version__
from core.base import Problem,need
from core.updates import asset_name,extract_release

ROOT_FILES=("VERSION LICENSE README.md AI_SETUP.md CHANGELOG.md .gitignore .gitattributes install.ps1 "
            "uninstall.ps1 Install.cmd Open-Panel.cmd Open-Panel.ps1").split()
COMPONENTS={
    "core":"__init__ __main__ access assignment background batches adapters appview backups base capabilities context creation native desktop agenda intent delivery doctor editing files history hooks host lifecycle "
           "alerts assets coordination generated links maintenance mcp pairing presence recovery relay review schema service spaces store storage retention "
           "updates upgrade volumes win_notice workbench workflow",
    "scripts":"assemble benchmark check_pair deploy release verify_host",
    "tests":"__init__ support test_workflow test_backups test_history test_maintenance test_transport test_spaces test_creation test_agenda test_suggestions test_docs test_editing test_background test_batches test_quiet test_links test_reliability test_pairing test_lean test_handoff test_workbench test_volumes test_generated test_execution test_storage",
}
OTHERS="""scripts/publish.ps1
ui/embed.js
ui/index.html
ui/mark.svg
ui/panel.js
ui/sidebar.js
ui/pairing.js
ui/settings.js
ui/workbench.js
ui/tasks.js
ui/chat.js
ui/library.js
ui/navigation.js
ui/workspace.css
ui/dialogs.css
ui/style.css
plugins/marketplace.json
plugins/antigravity/plugin.json
plugins/antigravity/mcp_config.json
plugins/antigravity/hooks.json
plugins/antigravity/rules/AGENTS.md
plugins/antigravity/sidecars/room/sidecar.json
plugins/codex/hooks/hooks.json
plugins/codex/mcp.json
plugins/codex/plugin.json
plugins/shared/entry.py
plugins/shared/openai.yaml
plugins/shared/SKILL.md
docs/DEVELOPMENT.md
docs/GUIDE.md
docs/PROMPTS.md
docs/README_EN.md
docs/INSTALL_PROMPT.txt
docs/RELEASE.md
docs/images/workflow.png
docs/images/workflow-en.png
docs/images/workflow-mobile.png
docs/images/workflow-mobile-en.png
docs/images/pair-controls.png
docs/images/notice.png
docs/images/execution.png
docs/images/pending.png
docs/images/pending-files.png
docs/images/qa.png
docs/images/step-dark.png
docs/images/silent-pair.png
docs/images/confirm-idle.png
docs/images/confirm-idle-mobile.png
docs/images/chat.png
docs/images/overview.png
docs/images/sidebar.png
docs/images/pairing.png
docs/images/creation.png
docs/images/editing.png
docs/images/existing.png
docs/images/autonomy.png
docs/images/drawer.png
docs/images/small.png
docs/images/updates.png""".split()
PRIVATE=[
    r"(?i)(?:[A-Z]:[/\\]+(?:users|codex|antigravity|agent|共享会话)[/\\]|/Users/[\w.-]+/)",
    r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    r"(?i)\b(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9_]{20,}|github_pat_[a-z0-9_]{15,}|cda4_[a-f0-9]{28,})\b",
    r"(?i)-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
    r"(?i)\b[\w.+-]+@(?:gmail\.com|qq\.com|outlook\.com|foxmail\.com)\b",
]


def whitelist():
    names=set(ROOT_FILES+OTHERS)
    for dirname,files in COMPONENTS.items():
        names.update(dirname+"/"+f+".py" for f in files.split())
    return sorted(names)


def source_files():
    for name in whitelist():
        p=SOURCE/name
        need(p.is_file() and p.resolve()==p and not p.is_symlink(),"未找到普通源文件 "+name)
        yield p


def scan():
    from core.assets import ASSETS,validate
    validate()
    need({"ui/"+name for name in ASSETS.values()}<=set(whitelist()),"面板有资源未列入发布清单")
    need(__version__==VERSION,"运行时与版本文件不符")
    for component in ("codex","antigravity"):
        data=json.loads((SOURCE/"plugins"/component/"plugin.json").read_text("utf8"))
        need(data["version"]==VERSION and data["name"]=="codex-dual-agent","清单版本不一致")
    need("version:'"+VERSION+"'" in (SOURCE/"ui/embed.js").read_text("utf8"),"界面版本不一致")
    for p in source_files():
        if p.suffix==".png":
            need(p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),"示意图不是 PNG")
            continue
        text=p.read_text("utf-8-sig")
        if p.suffix==".json":
            json.loads(text)
        if p.suffix==".py":
            ast.parse(text,filename=str(p))
        for pattern in PRIVATE:
            need(not re.search(pattern,text),"发布检查未通过，含私有标识 "+p.name)
    if (SOURCE/".git").exists():
        tracked=subprocess.check_output(["git","ls-files","-z"],cwd=SOURCE).decode().split("\0")
        need(not set(tracked).difference(whitelist()+[""]),"Git 中存在不属于发布清单的文件")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def release_summary(changelog, version):
    """Use only this version's user-facing changes, preserving the author's wording."""
    headings=("新增功能","问题修复")
    groups={name:[] for name in headings}
    current=False
    group=None
    for line in changelog.splitlines():
        if line.startswith("## "):
            if current:
                break
            current=line[3:].strip().removeprefix("v")==version
            continue
        if not current:
            continue
        if line.startswith("### "):
            group=groups.get(line[4:].strip())
        elif group is not None and line.strip():
            group.append(line.rstrip())
    sections=["### "+name+"\n\n"+"\n".join(items) for name,items in groups.items() if items]
    need(sections,f"请在 CHANGELOG.md 的 ## {version} 下填写新增功能或问题修复。")
    return "\n\n".join(sections)


def release_notes():
    summary=release_summary((SOURCE/"CHANGELOG.md").read_text("utf-8-sig"),VERSION)
    guide=(SOURCE/"docs/RELEASE.md").read_text("utf-8-sig").strip()
    return summary+"\n\n"+guide+"\n"


def build():
    scan()
    target=SOURCE/"dist"
    target.mkdir(exist_ok=True)
    need(target.resolve()==target,"发布目录不能重定向")
    notes=target/"RELEASE.md"
    need(notes.resolve()==notes and not notes.is_symlink(),"发布说明路径不能重定向")
    notes.write_text(release_notes(),encoding="utf-8",newline="\n")
    windows=target/asset_name(VERSION)
    source=target/("codex-dual-agent-"+VERSION+"-source.zip")
    with zipfile.ZipFile(source,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in source_files():
            name=p.relative_to(SOURCE).as_posix()
            info=zipfile.ZipInfo("codex-dual-agent-"+VERSION+"/"+name,(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            raw=p.read_bytes()
            if p.suffix!=".png":
                raw=raw.replace(b"\r\n",b"\n")
                if p.suffix in (".cmd",".ps1"):
                    raw=raw.replace(b"\n",b"\r\n")
            z.writestr(info,raw,compresslevel=9)
    # The Windows archive includes the prebuilt panel without the development test suite.
    with zipfile.ZipFile(source) as z,zipfile.ZipFile(windows,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as release:
        for item in z.infolist():
            rel=item.filename.split("/",1)[1]
            if rel.startswith("tests/") or rel in (".gitignore",".gitattributes","scripts/release.py","scripts/benchmark.py","scripts/publish.ps1"):
                continue
            release.writestr(item,z.read(item),compresslevel=9)
    prompt=target/"Dual-Agent-AI-Install.txt"
    prompt.write_bytes((SOURCE/"docs/INSTALL_PROMPT.txt").read_bytes().replace(b"\r\n",b"\n"))
    print(digest(prompt),prompt.name)
    for path in (windows,source):
        sha=digest(path)
        path.with_suffix(".zip.sha256").write_text(sha+"  "+path.name+"\n",encoding="ascii")
        print(sha,path.name)
    with tempfile.TemporaryDirectory() as folder:
        temp=Path(folder).resolve()
        extract_release(windows.read_bytes(),dict(version=VERSION,size=windows.stat().st_size,sha=digest(windows)),temp/"verify")
    return windows


def main():
    import verify_host
    need(verify_host.SLOT=="codex-dual-agent@dual-agent-local","诊断入口与市场名不符")
    subprocess.run([sys.executable,"-B","-X","utf8","-m","unittest","discover","-q"],cwd=SOURCE,check=True)
    node=shutil.which("node")
    if node:
        from core.assets import SCRIPTS
        for script in [*SCRIPTS,"embed.js"]:
            subprocess.run([node,"--check",str(SOURCE/"ui"/script)],check=True)
    with tempfile.TemporaryDirectory() as folder:
        agy,market=assemble(Path(folder)/"staged",sys.executable)
        subprocess.run(["agy","plugin","validate",str(agy),"--strict","--json"],check=True)
    build()


if __name__=="__main__":
    main()

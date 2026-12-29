"""Materialize relocatable plugin templates for a specific local Python runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE=Path(__file__).resolve().parents[1]
NAME="codex-dual-agent"
MARKET="dual-agent-local"
VERSION=(SOURCE/"VERSION").read_text().strip()


def load(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def cp(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,dst)


def assemble(target,python,agy_path=None,codex_path=None,env=None):
    target=Path(target).resolve()
    agy=target/"antigravity"
    market=target/"market"
    codex=market/"plugins"/NAME
    python=str(Path(python).resolve())
    need_files=[SOURCE/"plugins"/"marketplace.json", SOURCE/"ui"/"mark.svg"]
    for f in need_files:
        if not f.is_file():
            raise ValueError("缺少插件源文件")
    cp(need_files[0],market/".agents"/"plugins"/"marketplace.json")
    if str(SOURCE) not in sys.path:
        sys.path.insert(0,str(SOURCE))
    from core.adapters import codex_exe
    from core.assets import validate
    validate(SOURCE/"ui")
    settings=dict(env or {k:os.environ[k] for k in ("CDA_HOME","CDA_DATA","CDA_OFFLINE") if os.environ.get(k)})
    cli=codex_exe(settings.pop("CDA_CODEX_CLI",None))
    if cli:
        settings["CDA_CODEX_CLI"]=cli
    for component,dest,location in (("antigravity",agy,agy_path),("codex",codex,codex_path)):
        base=SOURCE/"plugins"/component
        installed=Path(location or dest).resolve()
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in (".md",".json"):
                cp(path,dest/path.relative_to(base))
        for path in (SOURCE/"core").glob("*.py"):
            cp(path,dest/"core"/path.name)
        for path in (SOURCE/"ui").iterdir():
            if path.is_file() and path.suffix in (".html",".css",".js",".svg"):
                cp(path,dest/"ui"/path.name)
        validate(dest/"ui")
        cp(need_files[1],dest/"assets"/"mark.svg")
        shared=SOURCE/"plugins"/"shared"
        cp(shared/"entry.py",dest/"entry.py")
        sk=dest/"skills"/NAME
        cp(shared/"SKILL.md",sk/"SKILL.md")
        if component=="codex":
            cp(shared/"openai.yaml",sk/"agents"/"openai.yaml")
        if (SOURCE/"LICENSE").exists():
            cp(SOURCE/"LICENSE",dest/"LICENSE")
        host=component=="codex"
        mcp=dest/("mcp.json" if host else "mcp_config.json")
        config=load(mcp)
        command=[python,"-B","-X","utf8",str(installed/"entry.py")]
        config["mcpServers"]["bridge"]={"command":python,"args":command[1:]+["mcp","codex" if host else "agy"],"env":settings}
        if host:
            # Codex 0.177.1 lists hooks but omits local stdio on the schema 1.0 loader.
            # Materialize one supported Codex manifest, never two competing definitions.
            cfg=load(dest/"plugin.json")
            manifest={k:cfg[k] for k in ("name","description","version","author","license")}
            manifest.update(interface=cfg["extensions"]["com.openai"]["interface"],skills="./skills/",
                          hooks="./hooks/hooks.json",mcpServers="./.mcp.json")
            save(dest/".codex-plugin/plugin.json",manifest)
            (dest/"plugin.json").unlink()
            mcp.unlink()
            mcp=dest/".mcp.json"
            config.pop("$schema",None)
            config["mcpServers"]["dual_room"]=config["mcpServers"].pop("bridge")
        save(mcp,config)
        hooks=dest/("hooks/hooks.json" if host else "hooks.json")
        config=load(hooks)
        entries=config["hooks" if host else "collaboration"]
        for event,records in entries.items():
            if event=="enabled":
                continue
            for r in records:
                for h in r.get("hooks",[r]):
                    h["command"]=subprocess.list2cmdline(command+["hook","codex" if host else "agy",event])
        save(hooks,config)
        if not host:
            f=dest/"sidecars/room/sidecar.json"
            cfg=load(f)
            fingerprint=hashlib.sha256()
            for folder in ("core","ui"):
                for item in sorted((dest/folder).iterdir()):
                    if item.is_file():
                        fingerprint.update(item.name.encode()+item.read_bytes())
            cfg.update(command=python,args=command[1:]+["sidecar"],
                       env={**settings,"CDA_BUILD":fingerprint.hexdigest()[:16]})
            save(f,cfg)
    return agy,market


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("target",type=Path)
    p.add_argument("--python",type=Path,default=Path(sys.executable))
    a=p.parse_args()
    print(assemble(a.target,a.python))

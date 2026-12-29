from pathlib import Path
import json
import os
import platform
import shutil
import sqlite3
import sys
from . import __version__
from .base import agy_home,codex_home,home,read_json,now
from .adapters import codex_exe


def doctor(lib):
    from .host import pulse
    from .volumes import support
    agy_config=agy_home().parent/"config"
    plugin=agy_config/"plugins"/"codex-dual-agent"
    market=codex_home()/"plugins/cache/dual-agent-local/codex-dual-agent"
    caches = sorted({p.parent.name if p.parent.name!=".codex-plugin" else p.parent.parent.name
                     for p in market.glob("**/plugin.json")})
    sidecars = read_json(agy_config/"config.json",{}).get("sidecars",{})
    relay=pulse(lib)
    hooks=read_json(plugin/"hooks.json",{})
    return {"version":__version__,"python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
        "codexCli":bool(codex_exe()),"agyCli":bool(shutil.which("agy")),"zstd":support(),
        "codexInstalled":__version__ in caches,"codexCache":caches,
        "agyVersion":read_json(plugin/"plugin.json",{}).get("version"),
        "agyHooks":bool(hooks),"sidecarConfigured":sidecars.get("codex-dual-agent/room",{}).get("enabled",False),
        "sidecarOnline":bool(relay),"agentapi":relay.get("agentapi",False),
        "data":str(lib.root),"activeRooms":len(lib.list()),
        "hint":"安装不等于已授权。请在 Codex 桌面端「设置 → 钩子」审阅双向协作插件，实际就绪以配对会话的钩子和回执为准。"}

"""Read-only discovery. Does not change trust, resume chats or invoke any models."""
from pathlib import Path
import json
import os
import subprocess
import sys
import threading
from assemble import SOURCE, NAME, MARKET, VERSION
SLOT=NAME+"@"+MARKET
sys.path.insert(0,str(SOURCE))
from core.base import app_args,home,dumps,need
from core.adapters import codex_exe


def inspect(include_mcp=False):
    market=home()/"market/.agents/plugins/marketplace.json"
    cli=codex_exe()
    need(cli,"未找到 Codex CLI，请检查桌面安装或 CDA_CODEX_CLI。")
    proc=subprocess.Popen([cli,"app-server","--stdio"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,encoding="utf8",errors="replace",**app_args())
    timer=threading.Timer(35,proc.kill)
    timer.start()
    def rpc(idx,method,params):
        payload={"method":method,"params":params}
        if idx:
            payload.update(id=idx)
        proc.stdin.write(dumps(payload)+"\n")
        proc.stdin.flush()
        if not idx:
            return
        for line in proc.stdout:
            result=json.loads(line)
            if result.get("id")!=idx:
                continue
            need("result" in result,method+" unavailable")
            return result["result"]
        raise RuntimeError("Codex App Server timed out")
    try:
        rpc(1,"initialize",{"clientInfo":{"name":"dual_agent_check","title":"Dual Agent","version":VERSION},
                            "capabilities":{"experimentalApi":True}})
        rpc(None,"initialized",{})
        hooks=rpc(2,"hooks/list",{"cwds":[str(Path.cwd())]})["data"]
        records=[h for item in hooks for h in item["hooks"] if h.get("key","").startswith(SLOT+":")]
        pl=rpc(3,"plugin/read",{"pluginName":NAME,"marketplacePath":str(market)})["plugin"]
        out={"enabled":pl["summary"]["enabled"],"mcp":pl["mcpServers"],"hooks":len(records),
             "trust":sorted({str(r.get("trustStatus",r.get("trust"))) for r in records}),
             "skills":len(pl["skills"]),"version":pl["summary"].get("localVersion") or pl["summary"].get("version")}
        if not out["version"]:
            listing=subprocess.run([cli,"plugin","list","--marketplace",MARKET,"--json"],
                                   capture_output=True,text=True,encoding="utf8",timeout=12,**app_args())
            if listing.returncode==0:
                installed=json.loads(listing.stdout).get("installed",[])
                out["version"]=next((p["version"] for p in installed if p["pluginId"]==SLOT),None)
        if include_mcp:
            seen=rpc(4,"mcpServerStatus/list",{})["data"]
            server=next((s for s in seen if s.get("pluginId")==SLOT and s.get("name")=="dual_room"),{})
            out.update(toolCount=len(server.get("tools",{})),startupError=bool(server.get("toolsError")))
        return out
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=5)
        proc.stdout.close()
        proc.stdin.close()


if __name__=="__main__":
    print(dumps(inspect("--mcp" in sys.argv)))

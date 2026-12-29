"""Native MCP Apps surface. UI operations are not registered on plain CLI connections."""
from __future__ import annotations
import base64
import json
from pathlib import Path
import secrets
import threading
import time

from . import __version__
from .base import Problem, dumps, need, now, token
from .service import panel
from .host import UI, etag, pulse, PANEL_IDLE

URI=f"ui://dual-agent/center-{__version__}.html"
MIME="text/html;profile=mcp-app"


def html():
    from .assets import validate, SCRIPTS, STYLES
    data=validate(UI)
    js="\n;\n".join((UI/name).read_text("utf8") for name in ["embed.js",*SCRIPTS])
    for name in ["preload.js",*SCRIPTS]:
        data=data.replace(f'<script src="/{name}" defer></script>',"")
    for name in STYLES:
        data=data.replace(f'<link rel="stylesheet" href="/{name}">',"<style>"+(UI/name).read_text("utf8")+"</style>")
    svg=base64.b64encode((UI/"mark.svg").read_bytes()).decode("ascii")
    return (data.replace('"/mark.svg"','"data:image/svg+xml;base64,'+svg+'"')
            .replace('</body>',"<script>"+js.replace("</script>",r"<\/script>")+"</script></body>"))


class AppView:
    def __init__(self,side):
        self.side=side
        self.enabled=False
        self.global_view=False
        self.grants={}
        self.lock=threading.Lock()

    def negotiate(self,params):
        caps=params.get("capabilities") or {}
        exts=caps.get("extensions") or {}
        self.global_view=self.side=="agy" and "com.google.antigravity/ui" in exts
        self.enabled=self.global_view or "io.modelcontextprotocol/ui" in exts
        with self.lock:
            self.grants.clear()

    def tools(self):
        if not self.enabled:
            return []
        meta={"ui":{"resourceUri":URI,"visibility":["model","app"]}}
        # The bundled Sidecar owns the conversation pane. MCP owns the full-width view.
        if self.global_view:
            meta["com.google.antigravity/ui"]={"entrypoints":[{"type":"global","title":"协作中心"}]}
        return [{"name":"room_center","title":"协作中心",
                 "description":"打开已配对项目的协作中心。仅在请求查看面板时调用。",
                 "_meta":meta,"inputSchema":{"type":"object","properties":{},"additionalProperties":False}},
                {"name":"room_ui","title":"协作中心交互","description":"Only for the native interactive view.",
                 "_meta":{"ui":{"visibility":["app"]}},
                 "inputSchema":{"type":"object","required":["key","action","args"],"properties":{
                     "key":{"type":"string"},"action":{"type":"string"},"args":{"type":"object"},"visible":{"type":"boolean"}}}}]

    def handle(self,lib,name,args,*,host_session=None):
        need(self.enabled,"当前宿主未协商 UI 能力")
        if name=="room_center":
            key=token(24)
            with self.lock:
                self.grants={k:v for k,v in self.grants.items() if v>now()}
                self.grants[key]=now()+PANEL_IDLE
            # MCP _meta is delivered only to the view, never text or model-visible structuredContent.
            return {"content":[{"type":"text","text":"协作中心已就绪。"}],"_meta":{"viewKey":key}}
        need(name=="room_ui","未知面板操作")
        key=args.get("key")
        with self.lock:
            moment=now()
            if not isinstance(key,str) or self.grants.get(key,0)<=moment:
                if isinstance(key,str):
                    self.grants.pop(key,None)
                return {"isError":True,"content":[{"type":"text","text":"视图已过期，请重新连接协作中心。"}],
                        "_meta":{"panelError":"expired"}}
            if args.get("visible",True) is True:
                self.grants[key]=moment+PANEL_IDLE
        a=args["args"]
        op=args["action"]
        need(isinstance(a,dict),"视图参数无效")
        if op=="roomRoute":
            data={"state":"home"} if self.global_view else panel(lib,op,{"side":self.side,"session":host_session})
        elif op=="watch":
            # Keep calls short: inactive views are throttled by the host.
            latest=etag(lib,a["room"])
            data={"changed":latest!=a.get("signature"),"removed":latest=="removed"}
        else:
            sig=etag(lib,a["room"]) if op in ("snapshot","roomView") else None
            data=panel(lib,op,a)
            if op in ("snapshot","roomView"):
                data.update(signature=sig,relay=pulse(lib),issues={})
        return {"content":[{"type":"text","text":"本机视图已更新。"}],"_meta":{"panel":data}}

    def resource(self,request):
        need(self.enabled,"宿主不支持交互视图")
        item={"name":"Dual Agent","uri":URI,"title":"协作中心","mimeType":MIME}
        if request["method"]=="resources/list":
            return {"resources":[item]}
        need(request.get("params",{}).get("uri")==URI,"未找到界面资源")
        return {"contents":[{"uri":URI,"mimeType":MIME,"text":html(),
                             "_meta":{"ui":{"prefersBorder":False,"csp":{"connectDomains":[],"resourceDomains":[]}}}}]}

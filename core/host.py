"""Local authenticated UI, lifecycle and two transport pumps. No cloud account or model SDK."""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import http.server
import ipaddress
import json
import mimetypes
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

from . import __version__
from .assets import ASSETS
from .adapters import agentapi
from .base import (SIDES, Problem, agy_home, app_args, atomic, data_root, dumps, get, home, need,
                   now, read_json, rows, scalar, token)
from .delivery import deliver
from .history import sync, unchanged
from .service import panel
from .store import Library, current_seq

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
OFFLINE = os.environ.get("CDA_OFFLINE")=="1"
PANEL_IDLE=12*3600


def host_file(lib):
    cfg=read_json(home()/"location.json",{})
    key=cfg.get("serviceKey") or hashlib.sha256(str(lib.root).encode()).hexdigest()[:12]
    need(len(key)==12 and all(c in "0123456789abcdef" for c in key),"无效的服务标识")
    return home() / ("host-"+key+".json")


def pulse(lib):
    f = home() / "sidecar.json"
    data = read_json(f,{})
    return data if data.get("data")==str(lib.root) and now()-data.get("time",0)<15 else {}


def runtime_call(info, path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", int(info["port"]), timeout=2)
    try:
        conn.request("POST", path, dumps(data or {}).encode(),
                     {"Authorization":"Bearer " + info["secret"],"Content-Type":"application/json"})
        res = conn.getresponse()
        need(res.status==200, "本机协作服务未就绪")
        return json.loads(res.read())
    finally:
        conn.close()


def running(lib):
    try:
        info = read_json(host_file(lib))
        if info and runtime_call(info,"/runtime/ping").get("data")==str(lib.root):
            return info
    except (OSError, KeyError, ValueError, http.client.HTTPException):
        pass


def ensure_host(lib):
    current = running(lib)
    if current:
        return current
    home().mkdir(parents=True,exist_ok=True)
    opts = app_args() if os.name=="nt" else {"start_new_session":True}
    env = dict(os.environ)
    # Sidecar credentials are only needed inside the dedicated host-managed relay.
    for key in list(env):
        if key.startswith("ANTIGRAVITY_") and key!="ANTIGRAVITY_APP_DATA_DIR":
            env.pop(key)
    env["CDA_DATA"] = str(lib.root)
    child = subprocess.Popen([sys.executable,"-B","-X","utf8","-m","core","host"],
                             cwd=ROOT, stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,env=env,**opts)
    for _ in range(50):
        time.sleep(.1)
        current = running(lib)
        if current:
            return current
    raise Problem("未能启动本机协作服务，请运行 doctor")


def panel_url(lib,*,side="",session=None):
    info = ensure_host(lib)
    code = runtime_call(info,"/runtime/ticket",{"side":side,"session":session})["ticket"]
    return f"http://127.0.0.1:{info['port']}/#ticket={code}"


def open_panel(lib,*,alert="",side="",session=None):
    url = panel_url(lib,side=side,session=session)
    if alert:
        url+="&"+urllib.parse.urlencode({"event":alert})
    if os.name=="nt":
        os.startfile(url)
    else:
        webbrowser.open(url,new=2)
    return {"opened":True,"hint":"请在本机窗口完成配对或查看共享面板"}


def etag(lib,rid):
    if not (lib.path(rid)/"conversation.db").is_file():
        return "removed"
    with lib.connect(rid,False) as db:
        draft=get(db,"pendingEdit",{})
        data = [current_seq(db),get(db,"room")["epoch"],get(db,"display",{}),draft.get("state"),draft.get("key"),
                rows(db,"SELECT side,read_seq,hook_seen,last_sync FROM peers"),
                scalar(db,"SELECT max(updated) FROM outbox"),bool(pulse(lib)),get(db,"repairGeneration"),
                get(db,"relayCheck",{}).get("state"),get(db,"relayHealth",{}).get("at"),
                [get(db,"repair:"+s,{}).get("state") for s in SIDES]]
    return hashlib.sha256(dumps(data).encode()).hexdigest()[:16]


def watch_stamp(path):
    # A cheap change hint, never a substitute for authorization or the actual etag.
    result=[]
    for entry in (path,path.with_name(path.name+"-wal")):
        try:
            st=entry.stat()
            result.append((st.st_size,st.st_mtime_ns,st.st_ino))
        except FileNotFoundError:
            result.append(None)
    return result


class LocalServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 24

    def __init__(self,lib,port=0,*,sidecar=False):
        self.lib = lib
        self.sidecar = sidecar
        if not sidecar:
            from .links import Broker
            self.links=Broker()
        self.secret = token(32)
        self.sdk = os.getenv("ANTIGRAVITY_SIDECAR_UI_TOKEN","") if sidecar else ""
        self.tickets = {}
        self.destinations = {}
        self.sessions = {}
        self.lock = threading.Lock()
        self.seen = now()
        self.done = threading.Event()
        self.issues = {}
        super().__init__(("127.0.0.1",port),Handler)

    def get_request(self):
        request, address = super().get_request()
        request.settimeout(25)
        return request,address

    def handle_error(self,request,client_address):
        return

    def exchange(self, ticket):
        with self.lock:
            need(isinstance(ticket,str),"入口已过期，请重新打开面板")
            entry=self.destinations.pop(ticket,None)
            need(self.tickets.pop(ticket,0)>now(),"入口已过期，请重新打开面板")
            key = token(28)
            self.sessions[key] = now() + PANEL_IDLE
            return {"session":key,**({"entry":entry} if entry else {})}

    def validate_panel(self,key,*,visible):
        # Sliding idle expiry only while authenticated. Replayed tickets and
        # expired or previous-process keys can never recreate a local session.
        with self.lock:
            t=now()
            if not key or self.sessions.get(key,0)<=t:
                self.sessions.pop(key,None)
                return False
            if visible:
                self.sessions[key]=t+PANEL_IDLE
            return True

    def issue(self,source=None):
        entry=None
        if source and source.get("side") in SIDES:
            from .workbench import route
            entry=route(self.lib,source)
        with self.lock:
            for table in (self.tickets,self.sessions):
                for key, expiry in list(table.items()):
                    if expiry <= now():
                        table.pop(key,None)
                        self.destinations.pop(key,None)
            ticket = token(22)
            self.tickets[ticket] = now()+90
            if entry:
                self.destinations[ticket]=entry
        return {"ticket":ticket}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self, data, status=200, mime="application/json; charset=utf-8"):
        raw = data if isinstance(data,bytes) else dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'; " +
                         ("" if self.server.sidecar else "frame-ancestors 'none'"))
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def local(self):
        return self.headers.get("Host","") in (
            f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if not self.local() and not self.server.sidecar:
            return self.reply({},403)
        if path=="/preload.js":
            sdk = agy_home()/"lib/node_modules/sidecar_sdk/preload.js"
            return self.reply(sdk.read_bytes() if self.server.sidecar and sdk.is_file() else b"",
                              mime="application/javascript; charset=utf-8")
        if path not in ASSETS:
            return self.reply({},404)
        f = UI / ASSETS[path]
        mime = {".js":"application/javascript",".css":"text/css",".svg":"image/svg+xml",
                ".html":"text/html"}[f.suffix]
        self.reply(f.read_bytes(),mime=mime+"; charset=utf-8")

    def do_POST(self):
        s = self.server
        path = urllib.parse.urlsplit(self.path).path
        try:
            if not s.sidecar:
                if not self.local() or self.headers.get("Origin") not in (None,
                       "http://127.0.0.1:" + str(s.server_port), "http://localhost:" + str(s.server_port)):
                    # Windows can reset a socket closed with an unread request body. Drain
                    # bounded bytes only. Never parse or route a cross-origin operation.
                    length=self.headers.get("Content-Length","")
                    if length.isdecimal() and len(length)<=7 and 0<int(length)<=1_000_000:
                        self.rfile.read(int(length))
                    return self.reply({"error":"仅允许本机面板访问"},403)
            n = int(self.headers.get("Content-Length","0"))
            need(0<n<=1_000_000 and self.headers.get_content_type()=="application/json","请求格式无效")
            args = json.loads(self.rfile.read(n))
            need(isinstance(args,dict),"请求格式无效")
            auth = self.headers.get("Authorization","").removeprefix("Bearer ")
            if path.startswith("/runtime/") and not s.sidecar:
                if not secrets.compare_digest(auth.encode(),s.secret.encode()):
                    return self.reply({},403)
                s.seen = now()
                if path=="/runtime/link":
                    return self.reply(s.links.handle(args))
                if path=="/runtime/ping":
                    return self.reply({"version":__version__,"data":str(s.lib.root)})
                if path=="/runtime/ticket":
                    return self.reply(s.issue(args))
                if path=="/runtime/shutdown":
                    s.done.set()
                    return self.reply({"closing":True})
                return self.reply({},404)
            if path=="/exchange" and not s.sidecar:
                return self.reply(s.exchange(args.get("ticket")))
            if s.sidecar:
                supplied = self.headers.get("X-Sidecar-Token","")
                ok = bool(s.sdk) and secrets.compare_digest(supplied.encode(),s.sdk.encode())
            else:
                ok = s.validate_panel(auth,visible=path.startswith("/api/") and self.headers.get("X-Panel-Visible")!="0")
            if not ok:
                return self.reply({"code":"panel_expired","error":"面板连接已过期，请重新连接。原配对和任务不受影响。"},401)
            s.seen = now()
            need(path.startswith("/api/"),"请求路径无效")
            action = path[5:]
            if action in ("snapshot","roomView"):
                sig = etag(s.lib,args["room"])
                data = panel(s.lib,action,args)
                data.update({"signature":sig,"relay":pulse(s.lib),"issues":s.issues.get(args["room"],{})})
            elif action == "watch":
                # One long poll per open view, not a model/tool polling loop.
                signature = args.get("signature")
                dbpath=s.lib.path(args["room"])/"conversation.db"
                previous=watch_stamp(dbpath)
                latest=etag(s.lib,args["room"])
                for turn in range(35):
                    if latest!=signature or s.done.wait(.45):
                        break
                    if select.select([self.connection],[],[],0)[0] and not self.connection.recv(1,socket.MSG_PEEK):
                        break  # Do not strand a half-closed native WebView connection.
                    stamp=watch_stamp(dbpath)
                    # Periodic full checks also cover liveness, WAL reuse and delayed file timestamps.
                    if previous!=stamp or turn%8==7 or turn==34:
                        latest=etag(s.lib,args["room"])
                        previous=stamp
                data = {"changed":signature!=latest, "removed":latest=="removed"}
            else:
                data = panel(s.lib,action,args)
            self.reply(data)
        except Problem as ex:
            self.reply({"error":str(ex)},409)
        except (TypeError,ValueError,KeyError,AttributeError):
            self.reply({"error":"参数格式不正确，请检查输入。"},400)
        except (ConnectionError,OSError):
            self.reply({"error":"本地文件暂时不可用"},409)
        except Exception as exc:
            self.reply({"error":"本机服务异常：" + type(exc).__name__},500)


def pump(server):
    lib, sidecar = server.lib, server.sidecar
    tick = 0
    recovery = {}
    probes = {}
    renewals = {}
    diagnosticians = {}
    dispatchers = {}
    hints = {}

    def send_queued(rid,problems):
        try:
            if not server.done.is_set():
                deliver(lib,rid,"agy",sidecar=True,alive=server.alive)
                problems.pop("relay",None)
        except Exception as ex:
            problems["relay"]="待投递：" + type(ex).__name__

    def diagnose(rid,problems):
        from .relay import diagnose as verify
        try:
            verify(lib,rid)
            problems.pop("route",None)
        except Exception:
            problems["route"]="消息接口暂时无法核对。"

    def renew(rid,problems):
        from .batches import maintain
        try:
            maintain(lib,rid)
            problems.pop("files",None)
        except Exception as exc:
            problems["files"]="租约等待核对：" + type(exc).__name__

    def inspect_activity(rid,side):
        from .presence import probe
        try:
            probe(lib,rid,side)
        except Exception as exc:
            server.issues.setdefault(rid,{})["probe"]="状态待核实：" + type(exc).__name__

    def recover(rid):
        from .delivery import recover_queue
        try:
            recover_queue(lib,rid,progress=lambda:setattr(server,"seen",now()))
        except (OSError,ValueError):
            return

    upkeep = None
    while not server.done.is_set() and (not sidecar or server.alive()):
        try:
            if not OFFLINE and not sidecar and tick%300==60 and not (upkeep and upkeep.is_alive()):
                from .storage import if_due
                upkeep = threading.Thread(target=if_due, args=(lib,), daemon=True, name="local-storage")
                upkeep.start()
            if not OFFLINE and not sidecar and tick%300==0:
                from .updates import check_if_due
                check_if_due()
            if sidecar and tick%5==0:
                # A reader can briefly hold the heartbeat file on Windows. Keep polling tasks.
                try:
                    atomic(home()/"sidecar.json",dumps({"time":now(),"data":str(lib.root),"version":__version__,
                           "agentapi":bool(agentapi() and os.environ.get("ANTIGRAVITY_LS_ADDRESS")),
                           "ui":bool(server.sdk),"build":os.environ.get("CDA_BUILD","")}))
                except PermissionError:
                    pass
                ensure_host(lib)
            if not sidecar and now()-server.seen>600:
                server.done.set()
                break
            active = lib.list()
            ids={room["id"] for room in active}
            hints={k:v for k,v in hints.items() if k[0] in ids}
            root=lib.root
            if dispatchers:
                dispatchers={k:v for k,v in dispatchers.items() if v.is_alive()}
            if diagnosticians:
                diagnosticians={k:v for k,v in diagnosticians.items() if v.is_alive()}
            if renewals:
                renewals={k:v for k,v in renewals.items() if v.is_alive()}
            if probes:
                probes={k:v for k,v in probes.items() if k in ids or v.is_alive()}
            for room in active:
                rid = room["id"]
                problems = server.issues.setdefault(rid,{})
                if not sidecar:
                    for side in SIDES:
                        try:
                            hint=hints.setdefault((rid,side),{})
                            if unchanged(hint,root):
                                continue
                            sync(lib,rid,side,native=not OFFLINE,hint=hint)
                            problems.pop(side,None)
                        except Exception as ex:
                            problems[side] = "待读取：" + type(ex).__name__
                    if not OFFLINE and tick%10==0:
                        from .recovery import supplement
                        try:
                            supplement(lib,rid)
                            problems.pop("handoff",None)
                        except (OSError,ValueError):
                            problems["handoff"]="交接暂时无法核实，保留原待办"
                    if tick%30==0 and rid not in renewals:
                        from .batches import due as lease_due
                        try:
                            with lib.connect(rid,False) as db:
                                check=lease_due(db)
                            if check:
                                worker=threading.Thread(target=renew,args=(rid,problems),daemon=True)
                                renewals[rid]=worker
                                worker.start()
                        except (OSError,ValueError):
                            problems["files"]="租约等待核对"
                target = "agy" if sidecar else "codex"
                if not OFFLINE and (not sidecar or os.environ.get("ANTIGRAVITY_LS_ADDRESS")):
                    try:
                        from .relay import requested
                        from .presence import probe_due
                        from .delivery import due_for_worker
                        with lib.connect(rid,False) as db:
                            diagnostic=sidecar and rid not in diagnosticians and requested(db)
                            probing=(rid not in probes or not probes[rid].is_alive()) and probe_due(db,target,now())
                            pending=rid not in dispatchers and due_for_worker(db,target)
                        if diagnostic:
                            work=threading.Thread(target=diagnose,args=(rid,problems),daemon=True)
                            diagnosticians[rid]=work
                            work.start()
                        if probing:
                            problems.pop("probe",None)
                            probes[rid]=threading.Thread(target=inspect_activity,args=(rid,target),daemon=True)
                            probes[rid].start()
                        if sidecar:
                            # Neither a slow metadata lookup nor a blocked native
                            # send should suspend the heartbeat or another room.
                            if pending:
                                work=threading.Thread(target=send_queued,args=(rid,problems),daemon=True)
                                dispatchers[rid]=work
                                work.start()
                            continue
                        if pending:
                            deliver(lib,rid,target)
                        if not sidecar and tick%5==0 and (rid not in recovery or not recovery[rid].is_alive()):
                            with lib.connect(rid,False) as db:
                                due=scalar(db,"SELECT 1 FROM outbox o JOIN meta m ON m.key='resume:'||o.id "
                                           "WHERE o.target='codex' AND o.reason='smoke' AND o.state='queued' AND "
                                           "json_extract(m.value,'$.tried')=0 AND json_extract(m.value,'$.due')<=?",now())
                            if due:
                                recovery[rid]=threading.Thread(target=recover,args=(rid,),daemon=True)
                                recovery[rid].start()
                        problems.pop("relay",None)
                    except Exception as ex:
                        problems["relay"] = "待投递：" + type(ex).__name__
            tick+=1
        except Exception as ex:
            print("Bridge worker: " + type(ex).__name__,file=sys.stderr)
        server.done.wait(1.15)


@contextlib.contextmanager
def owner(path):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open("a+b") as f:
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def serve(lib,sidecar=False):
    from .lifecycle import lifetime
    info = host_file(lib)
    guard = owner(info.with_suffix(".lock")) if not sidecar else contextlib.nullcontext()
    port = int(os.environ.get("ANTIGRAVITY_SIDECAR_WEB_PORT","0")) if sidecar else 0
    if sidecar:
        need(0<port<=65535 and os.getenv("ANTIGRAVITY_SIDECAR_UI_TOKEN"), "请由 Antigravity 加载 Sidecar")
    with guard, lifetime(sidecar,ROOT) as alive, LocalServer(lib,port,sidecar=sidecar) as server:
        server.alive=alive
        if not alive():
            return
        if not sidecar:
            atomic(info,dumps({"port":server.server_port,"secret":server.secret,"pid":os.getpid(),
                               "version":__version__}))
        if sidecar and not OFFLINE:
            from .links import heartbeat
            threading.Thread(target=heartbeat,args=(lib,"agy",server.done),daemon=True,
                             name="dual-sidecar-link").start()
        worker = threading.Thread(target=pump,args=(server,),daemon=True)
        worker.start()
        if not OFFLINE:
            from .creation import run as creation_loop
            threading.Thread(target=creation_loop,args=(server,),daemon=True).start()
            if not sidecar:
                from .alerts import run as notify
                threading.Thread(target=notify,args=(server,),daemon=True,name="dual-notifications").start()
        server.timeout=.6
        try:
            while not server.done.is_set() and alive():
                server.handle_request()
        finally:
            server.done.set()
            if not sidecar:
                info.unlink(missing_ok=True)

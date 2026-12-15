import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch
from core.base import *
from core.store import Library, room_snapshot
from core.service import dispatch, panel


class RoomTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        env = patch.dict(os.environ, {"CODEX_HOME":str(self.base / "codex-home"),
            "ANTIGRAVITY_APP_DATA_DIR":str(self.base / "agy-home"),"CDA_HOME":str(self.base / "app"),
            "CDA_DATA":str(self.base / "shared"),"CDA_OFFLINE":"1"})
        env.start()
        self.addCleanup(env.stop)
        self.lib = Library()
        self.ids = {s:str(uuid.uuid4()) for s in SIDES}
        self.roots = {s:self.base / s for s in SIDES}
        for path in self.roots.values():
            path.mkdir()
        self.opts = {**self.ids, "confirm":True, "name":"测试写作",
                     **{s+"Root":str(p) for s,p in self.roots.items()}, "readonly":["original"]}
        self.rid = self.lib.pair(self.opts)["id"]
        self.refresh()

    def refresh(self):
        with self.lib.connect(self.rid,False) as db:
            self.epoch = get(db,"room")["epoch"]
            self.refs = dict(db.execute("SELECT side,ref FROM peers"))

    def call(self, actor, tool, **a):
        args = {"room":self.rid,"epoch":self.epoch,**a}
        if actor=="panel":
            return panel(self.lib,tool,args)
        return dispatch(self.lib,actor,tool,{"ref":self.refs[actor],**args})

    def idle_for_delivery(self,side):
        """A full quiet interval has elapsed since the last arrival and host Stop."""
        from core.presence import observe
        with self.lib.connect(self.rid) as db:
            db.execute("UPDATE outbox SET created=? WHERE target=? AND state='waiting'",(now()-6,side))
            put(db,"presence:"+side,{})
            observe(db,side,"idle","test",now()-6)

    def task(self,actor="codex",text="写方法",**args):
        return self.call(actor,"room_task",text=text,**args)

    def act(self,side,t,action,**args):
        return self.call(side,"room_task",task=t["id"],rev=t["rev"],action=action,**args)

    def snap(self):
        return self.call("panel","snapshot")

"""One private registry, one WAL per paired room, immutable event versions."""
from __future__ import annotations

import json
from pathlib import Path
import re
import secrets
import sqlite3
from contextlib import contextmanager
from .base import (ROOM_ID, SIDES, MODES, Problem, atomic, body, data_root, database, dumps,
                   fingerprint, get, identity, need, now, one, put, rows, scalar, schema, scrub, token)
from .schema import INDEX, ROOM


def emit(db, source, kind, text, *, task="", origin=None, at=None, detail=None):
    text = scrub(text)
    if not text:
        return 0
    revision = 1
    info = detail or {}
    if origin:
        old = one(db, "SELECT seq,text,revision,detail FROM events WHERE source=? AND origin=? AND current=1",
                  source, origin)
        if old:
            previous = json.loads(old["detail"])
            if old["text"] == text or (previous.get("full") and not info.get("full")):
                return old["seq"]
            revision = old["revision"] + 1
            db.execute("UPDATE events SET current=0 WHERE seq=?", (old["seq"],))
            if get(db, "fts"):
                db.execute("DELETE FROM search_index WHERE rowid=?", (old["seq"],))
    seq = db.execute("INSERT INTO events(at,source,kind,task,origin,revision,text,detail) VALUES(?,?,?,?,?,?,?,?)",
                     (at if at is not None else now(), source, kind, task, origin, revision, text, dumps(info))).lastrowid
    if get(db, "fts"):
        db.execute("INSERT INTO search_index(rowid,text) VALUES(?,?)", (seq, text))
    return seq


def current_seq(db):
    return scalar(db, "SELECT coalesce(max(seq),0) FROM events")


_QA_OPEN="<send_user_message_question_reply>"
_QA_CLOSE="</send_user_message_question_reply>"


def answer_text(text):
    """Render only the visible answers. Never replace the original searchable record."""
    if not text.startswith(_QA_OPEN) or not text.endswith(_QA_CLOSE):
        return text
    try:
        pairs=json.loads(text[len(_QA_OPEN):-len(_QA_CLOSE)])
        if isinstance(pairs,list) and pairs and all(isinstance(x,dict) and isinstance(x.get("answer"),str)
                and isinstance(x.get("question",""),str) for x in pairs):
            return "问答记录（仅供参考）\n"+"\n".join(
                ("问 · "+x["question"]+"\n" if x.get("question") else "")+"答 · "+x["answer"] for x in pairs)
    except (ValueError,RecursionError):
        pass
    return text


def read_field(db,visibility=None,*,raw=False):
    field="text"
    if not raw:
        db.create_function("answer_text",1,answer_text,deterministic=True)
        field="(CASE WHEN kind='user' AND text GLOB '<send_user_message_question_reply>*' THEN answer_text(text) ELSE text END)"
    return "review_text("+field+")" if visibility and visibility.tasks else field


def search(db, args, visibility=None, *, summary=None):
    query = str(args.get("query") or "").strip()[:500]
    terms, params = [], []
    if visibility and visibility.tasks:
        terms.append("NOT "+visibility.sql(db))
    if args.get("conversation"):
        terms.append("kind NOT IN ('claim','file','receipt','delivery')")
    if not args.get("versions"):
        terms.append("current=1")
    if query and len(query) >= 3 and get(db, "fts") and not args.get("versions"):
        terms.append("seq IN (SELECT rowid FROM search_index WHERE search_index MATCH ?)")
        params.append('"' + query.replace('"', '""') + '"')
    elif query:
        terms.append("instr(lower(text),lower(?))>0")
        params.append(query)
    for name, clause in (("source","source=?"),("task","task=?"),("kind","kind=?"),
                         ("from","at>=?"),("to","at<=?"),("seq","seq=?"),("after","seq>?"),
                         ("before","seq<?"),("origin","origin=?")):
        if args.get(name) is not None and args.get(name) != "":
            terms.append(clause)
            params.append(args[name])
    if summary is not None and args.get("collapseFiles") and not (query or args.get("seq") or args.get("kind")):
        same=" AND ".join([*terms,"kind IN ('file','claim')"])
        summary["folded"]=scalar(db,"SELECT count(*) FROM events WHERE "+same,*params)
        terms.append("kind NOT IN ('file','claim')")
    order = "seq ASC" if args.get("after") else "seq DESC"
    if args.get("timeline"):
        order = "at DESC,seq DESC"
    where = (" WHERE " + " AND ".join(terms)) if terms else ""
    limit = min(150, max(1, int(args.get("limit") or 35)))
    offset = max(0, int(args.get("pageOffset") or 0))
    start = max(0, int(args.get("offset") or 0))
    length = min(max(100, int(args.get("length") or (8000 if args.get("seq") else 500))), 32000)
    raw=bool(args.get("seq") and (not visibility or visibility.actor=="panel"))
    value=read_field(db,visibility,raw=raw)
    fields = f"seq,at,source,kind,task,origin,revision,current,detail,length({value}) AS size,substr({value},?,?) AS text"
    result = rows(db, f"SELECT {fields} FROM events{where} ORDER BY {order} LIMIT ? OFFSET ?",
                  start + 1, length, *params, limit, offset)
    for item in result:
        item["detail"] = json.loads(item["detail"])
        if item["kind"]=="decision":
            item["decisionValid"]=bool(scalar(db,"SELECT valid FROM decisions WHERE id=?",item["detail"].get("id")))
        item["next"] = start + length if item["size"] > start + length else None
    return result


def room_snapshot(db):
    meta = get(db, "room")
    from .access import grants
    meta["seq"] = current_seq(db)
    meta["access"]=grants(db)
    change=get(db,"pendingEdit",{})
    if change:
        meta["editPending"]={key:change.get(key) for key in ("key","replace","state","detail","updated")}
    meta["peers"] = rows(db, "SELECT side,session,root,synced,read_seq,last_seen,model,profile,"
                         "last_sync,adapter,problem,gaps,hook_seen,hook_seq FROM peers ORDER BY side")
    for peer in meta["peers"]:
        side=peer["side"]
        peer.update(volumes=get(db,side+":volumes",{}),lastVisible=get(db,side+":lastVisible",0),
                    pendingContext=get(db,"context:"+side,{}).get("count",0))
        for key in ("profile", "gaps"):
            peer[key] = json.loads(peer[key])
    meta["tasks"] = rows(db, "SELECT * FROM tasks ORDER BY updated DESC LIMIT 150")
    meta["opinions"] = rows(db, "SELECT * FROM opinions")
    meta["decisions"] = rows(db, "SELECT * FROM decisions ORDER BY id DESC LIMIT 150")
    meta["files"] = rows(db, "SELECT * FROM files ORDER BY updated DESC LIMIT 200")
    meta["versions"] = rows(db, "SELECT * FROM versions ORDER BY id DESC LIMIT 100")
    meta["outbox"] = rows(db, "SELECT id,target,task,reason,state,detail,created,updated,tries,seq "
                          "FROM outbox ORDER BY updated DESC LIMIT 80")
    for note in meta["outbox"]:
        note["displayState"]=note["state"]
        if note["state"]=="waiting":
            note["displayState"]="merged" if "合并" in note["detail"] else "registered"
        if note["state"]=="queued":
            note["displayState"]="notified"
        if note["state"]=="fetched" and note["task"]:
            stage=scalar(db,"SELECT stage FROM tasks WHERE id=?",note["task"])
            if stage in ("running","accepted","cancelled"):
                note["taskState"]=stage
    meta["evidence"] = rows(db, "SELECT id,source,origin,size,hash,kind FROM evidence LIMIT 100")
    meta["fts"] = get(db, "fts")
    return meta


def normalize_root(value):
    if not value:
        return ""
    path = Path(value).expanduser()
    need(path.is_absolute() and path.is_dir() and path.resolve() != Path(path.anchor),
         "工作目录应为已存在的项目文件夹，留空则仅协作会话")
    return str(path.resolve())


class Library:
    def __init__(self, base=None):
        self._follow = base is None
        self._root = Path(base or data_root()).resolve()
        if not self.index.exists():
            for sub in ("rooms", "backups"):
                (self.root / sub).mkdir(parents=True, exist_ok=True)
            if not (self.root / "settings.json").exists():
                atomic(self.root / "settings.json", dumps({"mode": "auto", "schema": 4}))
        if not self.index.exists() or self.index.stat().st_size==0:
            with database(self.index) as db:
                schema(db, INDEX)

    @property
    def root(self):
        if self._follow:
            latest=data_root()
            if latest!=self._root and (latest/"registry.db").is_file():
                self._root=latest
        return self._root

    def follow(self,path):
        self._root=Path(path).resolve()

    @property
    def index(self):
        return self.root/"registry.db"

    def path(self, rid):
        need(isinstance(rid, str) and ROOM_ID.fullmatch(rid), "房间编号无效")
        path = self.root / "rooms" / rid
        need(path.resolve() == path, "不允许重定向共享目录")
        return path

    @contextmanager
    def connect(self, rid, write=True):
        path = self.path(rid) / "conversation.db"
        need(path.is_file() and path.resolve()==path and path.stat().st_nlink==1, "共享会话已移除或不可用")
        with database(path, write=write, existing=True) as db:
            meta=get(db,"room",{})
            need(meta.get("id")==rid and meta.get("state")!="deleting","共享会话已移除或不可用")
            yield db

    def find(self, side, session):
        need(side in SIDES, "客户端无效")
        with database(self.index, write=False) as db:
            return scalar(db, f"SELECT id FROM rooms WHERE {side}=? AND active=1", session)

    def list(self, all_rooms=False):
        with database(self.index, write=False) as db:
            return rows(db, "SELECT id,name,active,created FROM rooms " +
                        ("" if all_rooms else "WHERE active=1 ") + "ORDER BY created DESC")

    def offer(self, side, session):
        session = identity(session, side)
        code = secrets.token_hex(5).upper()
        with database(self.index) as db:
            db.execute("DELETE FROM offers WHERE expires<? OR used=1", (now(),))
            db.execute("INSERT INTO offers VALUES(?,?,?,?,0)",
                       (fingerprint(code), side, session, now() + 600))
        return {"code": code, "validSeconds": 600, "side": side}

    def resolve(self, db, side, value):
        code = str(value).strip().upper()
        if re.fullmatch("[A-F0-9]{10}", code):
            row = one(db, "SELECT session FROM offers WHERE codehash=? AND side=? AND expires>=? AND used=0",
                      fingerprint(code), side, now())
            need(row, "配对码不匹配、已过期或已使用")
            return row["session"]
        return identity(value, side)

    def preview(self, args):
        with database(self.index, write=False) as db:
            return {s: self.resolve(db, s, args.get(s)) for s in SIDES}

    def pair(self, args, *, creation="", evidence=None, prepare=None):
        # Only a local, deliberate panel/CLI action can approve pairing.
        need(args.get("confirm") is True, "配对前请确认双方会话和本地归档范围")
        ids = self.preview(args)
        from .spaces import title
        name = title(args.get("name") or "共享会话")
        mode = args.get("mode", "auto")
        need(mode in MODES, "协商模式无效")
        roots = {s: normalize_root(args.get(s + "Root")) for s in SIDES}
        for p in roots.values():
            if p:
                from .backups import separate
                separate(Path(p))
                need(not (self.root.is_relative_to(p) or Path(p).is_relative_to(self.root)),
                     "会话数据必须和项目文件夹隔离")
        readonly = args.get("readonly", [])
        need(isinstance(readonly, list) and all(isinstance(v, str) and v for v in readonly),
             "只读区域格式无效")
        lead, handoff = args.get("lead","codex"), args.get("handoff","selected")
        need(lead in SIDES and handoff in ("selected","local","draft"),"请核对牵头方和交接方式。")
        from .files import relative
        paths = args.get("deliverables",[])
        need(isinstance(paths,list) and len(paths)<=100,"请逐行填写允许交接的文件。")
        paths = [relative(x) for x in paths]
        from .access import levels
        permissions=levels(roots,args.get("access"))
        with database(self.index) as idx:
            if prepare:
                need(scalar(idx,"SELECT 1 FROM rooms WHERE id=? AND active=1",prepare["source"]),"原配对已变化")
            for s in SIDES:
                need(self.resolve(idx, s, args.get(s)) == ids[s], "配对码已更新")
                need(not scalar(idx, f"SELECT id FROM rooms WHERE {s}=? AND active=1 AND id<>?", ids[s],prepare["source"] if prepare else ""),
                     "该聊天已绑定，请先打开已有房间或解绑")
                idx.execute("UPDATE offers SET used=1 WHERE side=? AND session=?", (s, ids[s]))
            rid = prepare["dest"] if prepare else token()
            path = self.path(rid)
            for sub in ("artifacts", "checkpoints", "exports"):
                (path / sub).mkdir(parents=True, exist_ok=True)
            meta = {"id": rid, "name": name, "mode": mode, "state": "active", "epoch": 1,
                    "created": now(), "lead": lead, "readonly": readonly, "schema": 4,
                    "handoff":handoff, "deliverables":paths, "creation":creation, "native":evidence or {},
                    "access":permissions,"strictFiles":bool(creation or args.get("strictFiles"))}
            if prepare:
                meta["state"]="staged"
            with database(path / "conversation.db") as db:
                schema(db, ROOM)
                previous=get(db,"room")
                if previous:
                    need(prepare and previous.get("creation")==creation and previous["state"]=="staged"
                         and dict(db.execute("SELECT side,session FROM peers"))==ids,"临时配对不可复用")
                    return previous
                try:
                    db.execute("CREATE VIRTUAL TABLE search_index USING fts5(text,tokenize='trigram')")
                    put(db, "fts", True)
                except sqlite3.OperationalError:
                    put(db, "fts", False)
                put(db, "room", meta)
                for s in SIDES:
                    db.execute("INSERT INTO peers(side,session,root,ref) VALUES(?,?,?,?)",
                               (s, ids[s], roots[s], "cda4_" + token(18)))
                emit(db, "panel", "pair", "已确认两端聊天，本地历史仅供参考。")
            if not prepare:
                idx.execute("INSERT INTO rooms VALUES(?,?,?,?,?,1)", (rid, name, *ids.values(), meta["created"]))
        return meta

    def retire(self, rid):
        # Mark the room closed before dropping the registry index.
        with self.connect(rid, False) as db:
            need(get(db, "room")["state"] == "unbound", "房间仍在使用")
        with database(self.index) as idx:
            idx.execute("UPDATE rooms SET active=0 WHERE id=?", (rid,))

    def export(self, rid):
        path = self.path(rid) / "exports" / ("conversation-" + token(5) + ".json")
        with self.connect(rid, False) as db:
            data = room_snapshot(db)
            data["events"] = rows(db, "SELECT * FROM events ORDER BY at,seq")
            need(path.resolve()==path, "导出目录发生了重定向")
            atomic(path, dumps(data))
        return {"path": str(path), "count": len(data["events"])}

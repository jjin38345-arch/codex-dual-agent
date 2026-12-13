"""Shared types, local storage, redaction, and canonical identifiers."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

SIDES = ("codex", "agy")
MODES = ("auto", "always", "off")
PANEL = "panel"
MAX_TEXT = 128_000
ROOM_ID = re.compile(r"[0-9a-f]{20}")
TASK_ID = re.compile(r"[\w.-]{1,80}")
UUID_TEXT = r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"


class Problem(ValueError):
    """A displayable validation or state transition error."""


def need(condition, message):
    if not condition:
        raise Problem(message)


def dumps(val):
    return json.dumps(val, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read_json(path, fallback=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return fallback


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "-" + secrets.token_hex(6))
    try:
        with tmp.open("xb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def now():
    return time.time()


def iso(t=None):
    return datetime.fromtimestamp(now() if t is None else t, timezone.utc).isoformat(timespec="milliseconds")


def timestamp(value):
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e11 else value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):
        return now()


def token(length=10):
    return secrets.token_hex(length)


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def opposite(side):
    need(side in SIDES, "未知客户端")
    return "agy" if side == "codex" else "codex"


def identity(value, side):
    value = str(value).strip()
    if side == "codex":
        match = re.fullmatch(r"(?:codex://threads/)?(" + UUID_TEXT + r")/?", value, re.I)
    else:
        value = value.replace("\\", "/")
        match = re.fullmatch(r"(?:(?:antigravity|agy)://(?:chat|conversations?)/|.*/brain/)?("
                             + UUID_TEXT + r")(?:/\.system_generated/logs/transcript(?:_full)?\.jsonl|/)?", value, re.I)
    need(match and side in SIDES, "请输入正确的聊天链接或 UUID")
    return str(uuid.UUID(match[1]))


def home():
    return Path(os.environ.get("CDA_HOME", Path.home() / ".codex-dual-agent")).resolve()


def data_root():
    config = read_json(home() / "location.json", {})
    return Path(config.get("data") or os.getenv("CDA_DATA") or home() / "data").resolve()


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()


def agy_home():
    return Path(os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or Path.home() / ".gemini" / "antigravity").resolve()


# Only content explicitly selected by a host adapter passes through this filter.
_SECRET = re.compile(
    r"(?i)(?:\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{15,}|github_pat_[a-z0-9_]{12,}|AIza[\w-]{28,}|"
    r"AKIA[A-Z0-9]{16}|eyJ[\w-]{8,}\.[\w-]{5,}\.[\w-]+)\b|"
    r"(?:bearer\s+)[^\s,;]+|(?:[a-z0-9_]{0,45}(?:api[-_]?key|access[-_]?token|auth_token|password|passwd|secret|"
    r"token|cookie|authorization|cda_ref|密码|密钥|令牌))[\x22']?\s*[:=：]\s*(?:\x22[^\x22\n]*\x22|'[^'\n]*'|[^\s,;]+)|"
    r"cda4_[a-f0-9]{32,}|://[^/\s:@]+:[^/\s@]+@)"
)
_PRIVATE = re.compile(r"-----BEGIN [^\n]*?PRIVATE KEY-----.*?(?:-----END [^\n]*?PRIVATE KEY-----|\Z)", re.S)
_HIDDEN = re.compile(r"(?is)<(thinking|think|analysis|system-reminder|system_reminder|"
                     r"environment_context|ADDITIONAL_METADATA|INSTRUCTIONS|developer_instructions|"
                     r"system_instructions|user_instructions|app-context|permissions instructions)\b[^>]*>.*?(?:</\1>|\Z)")


def scrub(text):
    text = str(text).replace("\x00", "")
    return _SECRET.sub("[已脱敏]", _PRIVATE.sub("[已脱敏]", _HIDDEN.sub("", text))).strip()


def body(value, limit=MAX_TEXT):
    need(isinstance(value, str) and 0 < len(value.strip()) <= limit, f"请输入 1 至 {limit} 个字符")
    text = scrub(value)
    need(text, "未发现可共享的正文")
    return text


def only(row):
    return dict(row) if row is not None else None


def rows(db, sql, *args):
    return [dict(row) for row in db.execute(sql, args)]


def one(db, sql, *args):
    return only(db.execute(sql, args).fetchone())


def scalar(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    return row[0] if row else None


@contextmanager
def database(path, *, write=True, existing=False):
    # A reader racing with explicit deletion must never recreate an empty database.
    uri = Path(path).as_uri()+"?mode=rw" if existing else path
    db = sqlite3.connect(uri, uri=existing, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        if write:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            file=Path(path)
            root=file.parent if file.name=="registry.db" else file.parents[2]
            if (root/".moved").exists():
                raise Problem("存储目录已变更，请刷新")
            switch=root/".switching"
            if switch.exists() and now()-switch.stat().st_mtime<7200:
                raise Problem("正在校验并切换数据目录，请稍后重试")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def schema(db, ddl):
    # executescript implicitly commits. Keep migration and first insert atomic.
    for stmt in ddl.strip().split(";"):
        if stmt.strip():
            db.execute(stmt)


def get(db, key, default=None):
    raw = scalar(db, "SELECT value FROM meta WHERE key=?", key)
    return json.loads(raw) if raw is not None else default


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, dumps(value)))


def app_args():
    return {"creationflags": 0x08000000} if os.name == "nt" else {}

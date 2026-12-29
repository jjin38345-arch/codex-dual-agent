"""Read immutable Codex segments without unpacking logs to disk or holding a SQLite writer."""
from __future__ import annotations

from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import zlib

from .base import Problem, app_args, dumps, fingerprint, need

# Compressed inputs are untrusted, including the declared frame and line sizes.
HEADER_LIMIT = 4 << 20
LINE_LIMIT = 32 << 20
STREAM_LIMIT = 2 << 30
VISIBLE_LIMIT = 32 << 20
FORMAT = "当前格式暂不支持，已保留原历史，可用宿主回读"
CORRUPT = "压缩分卷不完整或损坏，已保留原历史"
NO_ZSTD = "缺少 Zstandard 解压支持，可用宿主回读或安装解压工具"


def compressed(path):
    return path.suffix.lower() != ".jsonl"


def decoder():
    """Use a known absolute location. Never run a project-local binary found on PATH."""
    name = "zstd.exe" if os.name == "nt" else "zstd"
    prefix = Path(sys.base_prefix)
    candidates = [os.environ.get("CDA_ZSTD_EXE"), prefix/"Library"/"bin"/name, prefix/"bin"/name]
    if os.name == "nt":
        if os.environ.get("ProgramFiles"):
            candidates.append(Path(os.environ["ProgramFiles"])/"zstd"/name)
    else:
        candidates.extend((Path("/usr/bin/zstd"),Path("/usr/local/bin/zstd")))
    for item in candidates:
        if not item:
            continue
        path=Path(item)
        try:
            if path.is_absolute() and path.name.lower()==name and path.is_file() and path.resolve()==path:
                return path
        except (OSError,ValueError,RuntimeError):
            continue


def support():
    try:
        from compression import zstd
        return "stdlib"
    except ImportError:
        return "zstd" if decoder() else "unavailable"


@contextmanager
def zstd_cli(raw, header_only):
    exe=decoder()
    need(exe,NO_ZSTD)
    # Input is already open, and stdout is consumed incrementally. Never pass a chat name.
    with subprocess.Popen([str(exe),"-d","-c","-q","-M128MB"],cwd=str(exe.parent),stdin=raw,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,**app_args()) as proc:
        timer=threading.Timer(90,proc.kill)
        timer.daemon=True
        timer.start()
        try:
            yield proc.stdout
            if not header_only:
                need(proc.wait(timeout=5)==0,CORRUPT)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)


@contextmanager
def decoded(path, *, header_only=False):
    need(path.is_file() and path.resolve()==path and path.stat().st_nlink==1,"日志位置发生变化")
    try:
        with path.open("rb") as raw:
            ext=path.suffix.lower()
            if ext==".jsonl":
                yield raw
            elif ext==".gz":
                with gzip.GzipFile(fileobj=raw,mode="rb") as stream:
                    yield stream
            elif ext in (".zst",".zstd"):
                try:
                    from compression import zstd
                except ImportError:
                    with zstd_cli(raw,header_only) as stream:
                        yield stream
                else:
                    try:
                        with zstd.open(raw, "rb", options={zstd.DecompressionParameter.window_log_max:27}) as stream:
                            yield stream
                    except zstd.ZstdError:
                        raise Problem(CORRUPT) from None
            else:
                raise Problem(FORMAT)
    except (EOFError,zlib.error,subprocess.SubprocessError,gzip.BadGzipFile):
        raise Problem(CORRUPT) from None


def header(stream):
    try:
        meta=json.loads(stream.readline(HEADER_LIMIT))
    except (ValueError,UnicodeError):
        raise Problem("日志开头不完整") from None
    need(isinstance(meta,dict) and meta.get("type")=="session_meta"
         and isinstance(meta.get("payload"),dict),"日志开头不完整")
    return meta["payload"].get("id")


def signature(path,session):
    stat=path.stat()
    need(stat.st_nlink==1 and path.resolve()==path,"日志位置发生变化")
    return "compressed-1/"+fingerprint(dumps([session,stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]))


def prepare(path,session,previous=None):
    """Validate all frames and IDs before offering any selected messages to the importer."""
    from .adapters import codex_record
    mark=signature(path,session)
    if previous and previous['mark']==mark:
        return mark, None, previous["offset"],previous["line"],json.loads(previous["gaps"])
    messages=[]
    count=total=visible=0
    with decoded(path) as stream:
        while True:
            line=stream.readline((LINE_LIMIT if count else HEADER_LIMIT)+1)
            if not line:
                break
            total+=len(line)
            need(total<=STREAM_LIMIT and len(line)<=(LINE_LIMIT if count else HEADER_LIMIT),
                 "分卷或单条记录过大，请通过宿主回读")
            count+=1
            try:
                row=json.loads(line)
            except (ValueError,UnicodeError,RecursionError):
                raise Problem(CORRUPT) from None
            need(isinstance(row,dict),CORRUPT)
            if count==1 or row.get("type")=="session_meta":
                need(row.get("type")=="session_meta" and isinstance(row.get("payload"),dict)
                     and row["payload"].get("id")==session,"日志会话编号不匹配")
            rec=codex_record(row,count)
            if rec and rec[1]:
                visible+=len(rec[1])
                need(visible<=VISIBLE_LIMIT and len(messages)<100000,"可见归档过大，请通过宿主回读")
                messages.append(rec)
    need(count>0 and signature(path,session)==mark,CORRUPT)
    return mark,messages,total,count,[]


def merge(db,path,session,prepared):
    from .history import ingest
    mark,messages,total,count,gaps=prepared
    need(signature(path,session)==mark,"分卷已变化，等待重新核验")
    if messages is not None:
        for rec in messages:
            ingest(db,"codex",rec,via="rollout",archive=True,immutable=True)
        db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,?,?,?,?)",
                   (str(path),total,mark,count,-1,dumps(gaps)))
    return gaps

INDEX = """
CREATE TABLE IF NOT EXISTS rooms(
 id TEXT PRIMARY KEY, name TEXT, codex TEXT, agy TEXT, created REAL, active INTEGER DEFAULT 1);
CREATE UNIQUE INDEX IF NOT EXISTS bound_codex ON rooms(codex) WHERE active=1;
CREATE UNIQUE INDEX IF NOT EXISTS bound_agy ON rooms(agy) WHERE active=1;
CREATE TABLE IF NOT EXISTS offers(
 codehash TEXT PRIMARY KEY, side TEXT, session TEXT, expires REAL, used INTEGER DEFAULT 0);
"""
ROOM = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, source TEXT, kind TEXT, task TEXT,
 origin TEXT, revision INTEGER DEFAULT 1, text TEXT, detail TEXT, current INTEGER DEFAULT 1,
 UNIQUE(source,origin,revision));
CREATE INDEX IF NOT EXISTS by_origin ON events(source,origin,current);
CREATE INDEX IF NOT EXISTS by_time ON events(current,at,seq);
CREATE INDEX IF NOT EXISTS by_task ON events(task,seq);
CREATE TABLE IF NOT EXISTS peers(
 side TEXT PRIMARY KEY, session TEXT, root TEXT, ref TEXT, synced INTEGER DEFAULT 0,
 read_seq INTEGER DEFAULT 0, last_seen REAL DEFAULT 0, model TEXT DEFAULT '', profile TEXT DEFAULT '{}',
 last_sync REAL DEFAULT 0, adapter TEXT DEFAULT '', problem TEXT DEFAULT '', gaps TEXT DEFAULT '[]',
 hook_seq INTEGER DEFAULT 0, delivered TEXT DEFAULT '', hook_seen REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS cursors(
 path TEXT PRIMARY KEY, offset INTEGER, mark TEXT, line INTEGER, last_step INTEGER, gaps TEXT);
CREATE TABLE IF NOT EXISTS tasks(
 id TEXT PRIMARY KEY, text TEXT, lead TEXT, owner TEXT, stage TEXT, round INTEGER DEFAULT 0,
 rev INTEGER DEFAULT 1, parent TEXT, consult INTEGER, proposal TEXT DEFAULT '', result TEXT DEFAULT '',
 accepted TEXT DEFAULT '', created REAL, updated REAL, spec TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS opinions(
 task TEXT, side TEXT, text TEXT, PRIMARY KEY(task,side));
CREATE TABLE IF NOT EXISTS decisions(
 id INTEGER PRIMARY KEY, task TEXT, text TEXT, author TEXT, at REAL, valid INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS files(
 path TEXT PRIMARY KEY COLLATE NOCASE, task TEXT, owner TEXT, epoch INTEGER, revision INTEGER, base TEXT,
 mirror TEXT, expires REAL, version INTEGER, state TEXT, hash TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS versions(
 id INTEGER PRIMARY KEY, path TEXT, task TEXT, owner TEXT, hash TEXT, at REAL, note TEXT);
CREATE TABLE IF NOT EXISTS outbox(
 id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, target TEXT, task TEXT, rev INTEGER, epoch INTEGER,
 seq INTEGER, reason TEXT, state TEXT, detail TEXT, created REAL, updated REAL, tries INTEGER DEFAULT 0,
 after REAL DEFAULT 0, parent TEXT, depth INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS by_delivery ON outbox(target,state,after);
CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, digest TEXT, value TEXT);
CREATE TABLE IF NOT EXISTS evidence(
 id TEXT PRIMARY KEY, source TEXT, origin TEXT, path TEXT, size INTEGER, hash TEXT, kind TEXT);
"""

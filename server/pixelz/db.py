"""SQLite storage. One connection per thread (FastAPI runs sync endpoints in a thread pool), WAL mode.

Modules add their own tables with `register_schema(sql)` at import time; `init()` creates everything.
"""
import json
import sqlite3
import threading

from . import config

_local = threading.local()
_schemas = []
_lock = threading.RLock()          # serialises multi-statement write sections


def register_schema(sql: str):
    _schemas.append(sql)


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=30000")
        _local.conn = c
    return c


def q(sql, args=()):
    return conn().execute(sql, args).fetchall()


def q1(sql, args=()):
    return conn().execute(sql, args).fetchone()


def x(sql, args=()):
    cur = conn().execute(sql, args)
    return cur.lastrowid


class tx:
    """with db.tx(): ...  — immediate transaction + process-wide lock."""

    def __enter__(self):
        _lock.acquire()
        try:
            conn().execute("BEGIN IMMEDIATE")
        except BaseException:              # e.g. "database is locked" after busy_timeout: never keep the lock
            _lock.release()
            raise
        return self

    def __exit__(self, et, ev, tb):
        c = conn()
        try:
            if et is None:
                try:
                    c.execute("COMMIT")
                except BaseException:      # failed COMMIT leaves the transaction open on this thread's connection
                    if c.in_transaction:
                        c.execute("ROLLBACK")
                    raise
            elif c.in_transaction:
                c.execute("ROLLBACK")
        finally:
            _lock.release()
        return False


def jdump(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def jload(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except ValueError:
        return default


CORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated INTEGER);

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  sdk_id TEXT UNIQUE NOT NULL,
  channel TEXT, channel_no TEXT, platform TEXT, lang TEXT,
  display_name TEXT NOT NULL DEFAULT '',
  name_flag TEXT NOT NULL DEFAULT '',
  level INTEGER NOT NULL DEFAULT 1,
  base_city_level INTEGER NOT NULL DEFAULT 0,
  zone INTEGER NOT NULL DEFAULT 1,
  download_last_count INTEGER NOT NULL DEFAULT 2,
  download_day TEXT,
  created INTEGER NOT NULL, last_login INTEGER, last_seen INTEGER,
  banned INTEGER NOT NULL DEFAULT 0, ban_reason TEXT,
  hacker_reports INTEGER NOT NULL DEFAULT 0,
  server_command TEXT NOT NULL DEFAULT '',
  note TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS users_name ON users(display_name) WHERE display_name <> '';

CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created INTEGER NOT NULL, last_seen INTEGER, active INTEGER NOT NULL DEFAULT 1, ip TEXT, device TEXT
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS profile (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, key TEXT NOT NULL, value TEXT NOT NULL,
  updated INTEGER, PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS saves (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  slot TEXT NOT NULL,                      -- playerAllData (auto) | playerAllDataByHand (manual)
  data TEXT NOT NULL, level TEXT, display_name TEXT, updatedat INTEGER NOT NULL,
  PRIMARY KEY (user_id, slot)
);
CREATE TABLE IF NOT EXISTS save_history (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, slot TEXT NOT NULL,
  data TEXT NOT NULL, level TEXT, updatedat INTEGER NOT NULL, source TEXT
);
CREATE INDEX IF NOT EXISTS save_history_user ON save_history(user_id, slot, id);

CREATE TABLE IF NOT EXISTS marks (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, key TEXT NOT NULL, value TEXT,
  count INTEGER NOT NULL DEFAULT 1, first_ts INTEGER, last_ts INTEGER, PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS oplog (
  id INTEGER PRIMARY KEY, user_id INTEGER, key TEXT, value TEXT, ts INTEGER
);
CREATE INDEX IF NOT EXISTS oplog_user ON oplog(user_id, id);

CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, method TEXT, http_method TEXT, path TEXT, ip TEXT,
  user_id INTEGER, category TEXT NOT NULL,    -- ok | unknown_method | unknown_params | error | bad_signature | bad_token | decode_error | non_api
  http_status INTEGER, req_headers TEXT, req_body TEXT, req_plain TEXT, params TEXT,
  resp_json TEXT, resp_code INTEGER, duration_ms REAL, error TEXT, note TEXT
);
CREATE INDEX IF NOT EXISTS requests_cat ON requests(category, id);
CREATE INDEX IF NOT EXISTS requests_method ON requests(method, id);
CREATE INDEX IF NOT EXISTS requests_user ON requests(user_id, id);
"""
register_schema(CORE_SCHEMA)


def init():
    c = conn()
    for s in _schemas:
        c.executescript(s)

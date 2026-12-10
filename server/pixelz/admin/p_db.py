"""Generic DB browser (every table, incl. guild/mine tables added by other modules), read-only SQL console, log files."""
import json
import os
import pathlib
import sqlite3
import time

from fastapi import Depends, Request
from starlette.responses import FileResponse, Response

from .. import config, db
from .base import Bad, Form, audit, form, get, paginate, post, qident, redirect, render, table_names

OPS = {"eq": "=", "ne": "<>", "like": "LIKE", "gt": ">", "lt": "<", "ge": ">=", "le": "<=", "null": "IS NULL",
       "notnull": "IS NOT NULL"}


def _cols(table):
    return [dict(r) for r in db.q("PRAGMA table_info(%s)" % qident(table))]


def _has_rowid(table):
    try:
        db.q1("SELECT rowid FROM %s LIMIT 1" % qident(table))
        return True
    except sqlite3.Error:
        return False


def _table(table):
    if table not in table_names():
        raise Bad("no such table %r" % table)
    return table


def _where(cols, col, op, val):
    names = [c["name"] for c in cols]
    if not col or col not in names or op not in OPS:
        return "", []
    if op in ("null", "notnull"):
        return " WHERE %s %s" % (qident(col), OPS[op]), []
    if op == "like" and "%" not in val:
        val = "%" + val + "%"
    return " WHERE %s %s ?" % (qident(col), OPS[op]), [val]


def _coerce(col, v):
    t = (col.get("type") or "").upper()
    if "INT" in t and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    if any(x in t for x in ("REAL", "FLOA", "DOUB")):
        try:
            return float(v.strip())
        except ValueError:
            return v
    return v


@get("/db")
def db_index(request: Request):
    tables = []
    for t in table_names():
        n = db.q1("SELECT COUNT(*) c FROM %s" % qident(t))["c"]
        tables.append({"name": t, "rows": n, "cols": len(_cols(t))})
    size = os.path.getsize(config.DB_PATH) if os.path.isfile(config.DB_PATH) else 0
    return render(request, "db_index.html", "DB browser", tables=tables, size=size, path=config.DB_PATH)


# SQL console: a mode=ro connection alone still lets ATTACH / VACUUM INTO create files anywhere on disk and
# ATTACH read any other SQLite file, and a runaway query would block a worker thread forever.
SQL_READ_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
SQL_PRAGMA_WRITE = {"optimize", "wal_checkpoint", "shrink_memory", "incremental_vacuum", "query_only"}
SQL_TIMEOUT = 20.0


def _sql_authorizer(action, arg1, arg2, dbname, source):
    if action in SQL_READ_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and (arg1 or "").lower() not in SQL_PRAGMA_WRITE \
            and (arg2 is None or (arg1 or "").lower() in ("table_info", "table_xinfo", "index_list", "index_info",
                                                          "index_xinfo", "foreign_key_list", "foreign_key_check",
                                                          "integrity_check", "quick_check", "table_list")):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@get("/db/sql")
def db_sql(request: Request, q: str = "", limit: int = 500):
    cols, rows, err, took = [], [], None, None
    if q.strip():
        t0 = time.time()
        try:
            uri = pathlib.Path(config.DB_PATH).resolve().as_uri() + "?mode=ro"
            c = sqlite3.connect(uri, uri=True, timeout=10)
            try:
                c.execute("PRAGMA query_only=ON")
                c.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
                c.set_authorizer(_sql_authorizer)
                deadline = time.time() + SQL_TIMEOUT
                c.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 10000)
                cur = c.execute(q)
                cols = [d[0] for d in (cur.description or [])]
                rows = cur.fetchmany(max(1, min(limit, 5000)))
            finally:
                c.close()
        except (sqlite3.Error, OverflowError) as e:
            err = "%s: %s" % (type(e).__name__, e)
            if "not authorized" in str(e) or "authorization denied" in str(e):
                err += " (read-only console: only SELECT and read-only PRAGMAs are allowed)"
            elif "interrupted" in str(e):
                err += " (query took longer than %d s)" % SQL_TIMEOUT
        took = round((time.time() - t0) * 1000, 1)
    return render(request, "db_sql.html", "SQL console", q=q, cols=cols, rows=rows, sql_err=err, took=took, limit=limit,
                  tables=table_names())


@get("/db/{table}")
def db_table(request: Request, table: str, page: int = 1, col: str = "", op: str = "eq", val: str = "",
             order: str = "", desc: int = 1, per: int = 50):
    if table not in table_names():
        return Response("no such table", status_code=404)
    cols = _cols(table)
    rowid = _has_rowid(table)
    w, args = _where(cols, col, op, val)
    names = [c["name"] for c in cols]
    order_sql = ""
    if order in names:
        order_sql = " ORDER BY %s %s" % (qident(order), "DESC" if desc else "ASC")
    elif rowid:
        order_sql = " ORDER BY rowid %s" % ("DESC" if desc else "ASC")
    per = max(10, min(per, 500))
    p = paginate(db.q1("SELECT COUNT(*) c FROM %s%s" % (qident(table), w), args)["c"], page, per)
    sel = ("rowid AS __rowid__, " if rowid else "") + "*"
    rows = db.q("SELECT %s FROM %s%s%s LIMIT ? OFFSET ?" % (sel, qident(table), w, order_sql), args + [p["per"], p["offset"]])
    schema = db.q1("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))["sql"]
    fks = [dict(r) for r in db.q("PRAGMA foreign_key_list(%s)" % qident(table))]
    return render(request, "db_table.html", table, table=table, cols=cols, rows=rows, p=p, rowid=rowid, schema=schema,
                  f={"col": col, "op": op, "val": val, "order": order, "desc": desc, "per": per}, ops=OPS, fks=fks)


@get("/db/{table}/row/{rid}")
def db_row(request: Request, table: str, rid: int):
    if table not in table_names():
        return Response("no such table", status_code=404)
    r = db.q1("SELECT rowid AS __rowid__, * FROM %s WHERE rowid=?" % qident(table), (rid,))
    if r is None:
        return Response("no such row", status_code=404)
    return render(request, "db_row.html", "%s row %d" % (table, rid), table=table, cols=_cols(table), r=r, rid=rid)


@get("/db/{table}/new")
def db_new(request: Request, table: str):
    if table not in table_names():
        return Response("no such table", status_code=404)
    return render(request, "db_row.html", "%s new row" % table, table=table, cols=_cols(table), r=None, rid=None)


def _values(f: Form, cols):
    vals = {}
    for c in cols:
        n = c["name"]
        if f.bool("__null__" + n):
            vals[n] = None
        elif f.has("c_" + n):
            vals[n] = _coerce(c, f.get("c_" + n))
    return vals


@post("/db/{table}/row/{rid}/update")
def db_update(request: Request, table: str, rid: int, f: Form = Depends(form)):
    _table(table)
    cols = _cols(table)
    old = db.q1("SELECT * FROM %s WHERE rowid=?" % qident(table), (rid,))
    if old is None:
        raise Bad("row is gone")
    vals = _values(f, cols)
    changed = {k: v for k, v in vals.items() if old[k] != v}
    if changed:
        db.x("UPDATE %s SET %s WHERE rowid=?" % (qident(table), ", ".join("%s=?" % qident(k) for k in changed)),
             list(changed.values()) + [rid])
        audit(request, "db.update", "%s/%d" % (table, rid),
              {"old": {k: old[k] for k in changed}, "new": changed})
    return redirect("/admin/db/%s/row/%d" % (table, rid), msg="%d column(s) changed" % len(changed))


@post("/db/{table}/insert")
def db_insert(request: Request, table: str, f: Form = Depends(form)):
    _table(table)
    cols = _cols(table)
    vals = {k: v for k, v in _values(f, cols).items() if not (v == "" and not f.bool("__empty__" + k))}
    if not vals:
        raise Bad("no values")
    rid = db.x("INSERT INTO %s(%s) VALUES(%s)" % (qident(table), ",".join(qident(k) for k in vals),
                                                ",".join("?" * len(vals))), list(vals.values()))
    audit(request, "db.insert", "%s/%s" % (table, rid), vals)
    return redirect("/admin/db/%s/row/%s" % (table, rid) if rid else "/admin/db/" + table, msg="row inserted")


@post("/db/{table}/row/{rid}/delete")
def db_delete(request: Request, table: str, rid: int, f: Form = Depends(form)):
    _table(table)
    old = db.q1("SELECT * FROM %s WHERE rowid=?" % qident(table), (rid,))
    db.x("DELETE FROM %s WHERE rowid=?" % qident(table), (rid,))
    audit(request, "db.delete", "%s/%d" % (table, rid), dict(old) if old else None)
    return redirect("/admin/db/" + table, msg="row %d deleted" % rid)


@post("/db/{table}/delete_where")
def db_delete_where(request: Request, table: str, f: Form = Depends(form)):
    _table(table)
    cols = _cols(table)
    w, args = _where(cols, f.s("col"), f.s("op"), f.get("val"))
    if not w:
        raise Bad("a filter is required for bulk delete")
    n = db.q1("SELECT COUNT(*) c FROM %s%s" % (qident(table), w), args)["c"]
    if f.int("expect", -1) != n:
        raise Bad("row count changed (expected %s, now %d) — reload and retry" % (f.s("expect"), n))
    db.x("DELETE FROM %s%s" % (qident(table), w), args)
    audit(request, "db.delete_where", table, {"where": w, "args": args, "deleted": n})
    return redirect("/admin/db/" + table, msg="%d row(s) deleted" % n)


# ------------------------------------------------------------------ log files

def _log_path(name):
    name = os.path.basename(name)
    p = os.path.join(config.LOG_DIR, name)
    if not os.path.isfile(p):
        raise Bad("no such log file")
    return p


def _tail(path, n, q=""):
    """Last n lines (matching q) without reading the whole file when possible."""
    size = os.path.getsize(path)
    block = 1 << 16
    data = b""
    pos = size
    want = n if not q else n * 50
    with open(path, "rb") as fh:
        while pos > 0 and data.count(b"\n") <= want:
            step = min(block, pos)
            pos -= step
            fh.seek(pos)
            data = fh.read(step) + data
            if len(data) > 64 * 1024 * 1024:
                break
    lines = data.decode("utf-8", "replace").splitlines()
    if pos > 0 and lines:
        lines = lines[1:]           # partial first line
    if q:
        lines = [ln for ln in lines if q.lower() in ln.lower()]
    return lines[-n:]


@get("/logs")
def logs(request: Request):
    files = []
    if os.path.isdir(config.LOG_DIR):
        for n in sorted(os.listdir(config.LOG_DIR)):
            p = os.path.join(config.LOG_DIR, n)
            if os.path.isfile(p):
                st = os.stat(p)
                files.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime)})
    return render(request, "logs.html", "Log files", files=files, logdir=config.LOG_DIR)


@get("/logs/{name}")
def log_view(request: Request, name: str, n: int = 200, q: str = ""):
    try:
        p = _log_path(name)
    except Bad:
        return Response("no such log file", status_code=404)
    n = max(1, min(n, 5000))
    out = []
    for ln in reversed(_tail(p, n, q)):
        try:
            obj = json.loads(ln)
        except ValueError:
            obj = None
        out.append({"raw": ln, "obj": obj if isinstance(obj, dict) else None})
    return render(request, "log_view.html", name, name=os.path.basename(name), lines=out, n=n, q=q,
                  size=os.path.getsize(p))


@get("/logs/{name}/download")
def log_download(request: Request, name: str):
    try:
        p = _log_path(name)
    except Bad:
        return Response("no such log file", status_code=404)
    return FileResponse(p, filename=os.path.basename(p), media_type="text/plain")


@post("/logs/{name}/truncate")
def log_truncate(request: Request, name: str, f: Form = Depends(form)):
    p = _log_path(name)
    size = os.path.getsize(p)
    with open(p, "w", encoding="utf-8"):
        pass
    audit(request, "logs.truncate", os.path.basename(p), {"size": size})
    return redirect("/admin/logs", msg="%s truncated (%d bytes)" % (os.path.basename(p), size))

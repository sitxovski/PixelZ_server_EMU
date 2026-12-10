"""Admin UI plumbing: HTTP Basic auth, CSRF, audit log, template rendering, form parsing, small helpers.

Every page module registers its routes on `pages` (auth-protected). `router` (prefix /admin) carries the
unauthenticated static files and includes `pages` once all modules are imported (see __init__.py).
"""
import datetime as dt
import functools
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import urllib.parse

import jinja2
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.datastructures import UploadFile
from starlette.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from .. import config, db, settings

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(config.SERVER_DIR)

# ------------------------------------------------------------------ credentials / secrets


def _load_password() -> str:
    if config.ADMIN_PASSWORD:
        return config.ADMIN_PASSWORD
    path = os.path.join(config.DATA_DIR, "admin_password.txt")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            pw = f.read().strip()
        if pw:
            return pw
    pw = secrets.token_urlsafe(12)
    with open(path, "w", encoding="utf-8") as f:
        f.write(pw + "\n")
    print("=" * 72)
    print("Admin UI: /admin   user: %s   password: %s" % (config.ADMIN_USER, pw))
    print("(generated once, stored in %s)" % path)
    print("=" * 72, flush=True)
    return pw


def _load_secret() -> bytes:
    path = os.path.join(config.DATA_DIR, "admin_secret.key")
    if os.path.isfile(path):
        with open(path, "rb") as f:
            s = f.read().strip()
        if len(s) >= 32:
            return s
    s = secrets.token_hex(32).encode()
    with open(path, "wb") as f:
        f.write(s)
    return s


ADMIN_PASSWORD = _load_password()
SECRET = _load_secret()


def csrf_token() -> str:
    return hmac.new(SECRET, b"csrf|" + config.ADMIN_USER.encode() + b"|" + ADMIN_PASSWORD.encode(),
                    hashlib.sha256).hexdigest()[:40]


# ------------------------------------------------------------------ audit table

AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_audit (
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, user TEXT, ip TEXT, action TEXT NOT NULL, target TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS admin_audit_ts ON admin_audit(id);
"""
db.register_schema(AUDIT_SCHEMA)
db.conn().executescript(AUDIT_SCHEMA)        # app.py already ran db.init() before importing us


def audit(request: Request, action: str, target="", detail=None):
    if detail is not None and not isinstance(detail, str):
        detail = db.jdump(detail)
    if detail and len(detail) > 20000:
        detail = detail[:20000] + "…"
    db.x("INSERT INTO admin_audit(ts,user,ip,action,target,detail) VALUES(?,?,?,?,?,?)",
         (int(time.time()), getattr(request.state, "admin", ""), request.client.host if request.client else "",
          action, str(target), detail))


# ------------------------------------------------------------------ auth

_basic = HTTPBasic(auto_error=False)


def require_admin(request: Request, cred: HTTPBasicCredentials = Depends(_basic)):
    ok = cred is not None and hmac.compare_digest(cred.username.encode(), config.ADMIN_USER.encode()) \
        and hmac.compare_digest(cred.password.encode(), ADMIN_PASSWORD.encode())
    if not ok:
        raise HTTPException(401, "admin login required", headers={"WWW-Authenticate": 'Basic realm="pixelz admin"'})
    request.state.admin = cred.username


router = APIRouter(prefix="/admin")
pages = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/static/{name}", include_in_schema=False)
def static(name: str):
    path = os.path.join(HERE, "static", os.path.basename(name))
    if not os.path.isfile(path):
        return Response(status_code=404)
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ forms

class Bad(Exception):
    """User-facing validation error -> redirect back with an error message."""


class Form:
    def __init__(self):
        self.d = {}
        self.files = {}

    def add(self, k, v):
        self.d.setdefault(k, []).append(v)

    def has(self, k):
        return k in self.d

    def get(self, k, default=""):
        v = self.d.get(k)
        return v[0] if v else default

    def s(self, k, default=""):
        return self.get(k, default).strip()

    def getlist(self, k):
        return list(self.d.get(k, []))

    def int(self, k, default=None):
        v = self.s(k)
        if v == "":
            if default is None:
                raise Bad("field '%s' is required" % k)
            return default
        try:
            return int(float(v))
        except (ValueError, OverflowError):
            raise Bad("field '%s' must be a number, got %r" % (k, v)) from None

    def opt_int(self, k):
        v = self.s(k)
        return None if v == "" else self.int(k)

    def bool(self, k):
        return self.get(k, "") not in ("", "0", "false", "off")

    def ts(self, k):
        """datetime-local (UTC) or unix seconds -> int | None."""
        return parse_ts(self.s(k))

    def json(self, k, default=None):
        v = self.get(k).strip()
        if v == "":
            return default
        try:
            return json.loads(v)
        except ValueError as e:
            raise Bad("field '%s': invalid JSON (%s)" % (k, e)) from None

    def file(self, k):
        return self.files.get(k)          # (filename, bytes) or None


async def form(request: Request) -> Form:
    fd = await request.form(max_part_size=64 * 1024 * 1024, max_fields=20000)
    f = Form()
    for k, v in fd.multi_items():
        if isinstance(v, UploadFile):
            data = await v.read()
            if v.filename and data:
                f.files[k] = (v.filename, data)
        else:
            f.add(k, v)
    if not hmac.compare_digest(f.get("_csrf"), csrf_token()):
        raise HTTPException(403, "bad or missing CSRF token — reload the page and try again")
    return f


def back_url(request: Request, default="/admin/"):
    ref = request.headers.get("referer", "")
    if ref:
        u = urllib.parse.urlsplit(ref)
        if u.path.startswith("/admin"):
            qs = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in ("msg", "err")]
            return u.path + ("?" + urllib.parse.urlencode(qs) if qs else "")
    return default


def redirect(url: str, msg=None, err=None):
    extra = {}
    if msg:
        extra["msg"] = msg
    if err:
        extra["err"] = err
    if extra:
        url, hash_, frag = url.partition("#")          # the query must come before a #fragment
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(extra) + hash_ + frag
    return RedirectResponse(url, status_code=303)


def post(path):
    """Register an auth+CSRF protected POST action. Bad/ValueError -> back to the referring page with an error."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            request = kw.get("request")
            try:
                return fn(*a, **kw)
            except (Bad, ValueError, OverflowError, KeyError, sqlite3.Error) as e:
                return redirect(back_url(request), err="%s: %s" % (type(e).__name__, e) if not isinstance(e, Bad)
                                else str(e))
        pages.post(path, include_in_schema=False)(wrapper)
        return fn
    return deco


def get(path, **kw):
    return pages.get(path, include_in_schema=False, **kw)


# ------------------------------------------------------------------ time helpers

def _blank(v):
    return v is None or isinstance(v, jinja2.Undefined) or v == ""


def parse_ts(v):
    v = (v or "").strip()
    if v == "":
        return None
    if v.lstrip("-").isdigit():
        return int(v)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(dt.datetime.strptime(v, fmt).replace(tzinfo=dt.timezone.utc).timestamp())
        except ValueError:
            pass
    raise Bad("bad date/time %r (use YYYY-MM-DDTHH:MM, UTC, or unix seconds)" % v)


def fmt_ts(v, with_sec=True):
    if _blank(v) or v in (0, "0"):
        return "—"
    try:
        t = dt.datetime.fromtimestamp(float(v), dt.timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return str(v)
    return t.strftime("%Y-%m-%d %H:%M:%S" if with_sec else "%Y-%m-%d %H:%M")


def to_dtl(v):
    """unix -> value for <input type=datetime-local step=1> (UTC)."""
    if _blank(v):
        return ""
    try:
        return dt.datetime.fromtimestamp(int(float(v)), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def ago(v, now=None):
    if _blank(v) or not v:
        return "never"
    now = now if now is not None else settings.now()
    d = int(now - float(v))
    future = d < 0
    d = abs(d)
    if d < 60:
        s = "%ds" % d
    elif d < 3600:
        s = "%dm" % (d // 60)
    elif d < 86400:
        s = "%dh %dm" % (d // 3600, d % 3600 // 60)
    else:
        s = "%dd %dh" % (d // 86400, d % 86400 // 3600)
    return ("in " + s) if future else (s + " ago")


def duration(sec):
    sec = 0 if _blank(sec) else int(sec or 0)
    neg = sec < 0
    sec = abs(sec)
    out = "%dd %02dh %02dm" % (sec // 86400, sec % 86400 // 3600, sec % 3600 // 60) if sec >= 86400 else \
        "%dh %02dm %02ds" % (sec // 3600, sec % 3600 // 60, sec % 60)
    return ("-" if neg else "") + out


def jpretty(v):
    if _blank(v):
        return ""
    if isinstance(v, (bytes, str)):
        try:
            v = json.loads(v)
        except ValueError:
            return v if isinstance(v, str) else v.decode("utf-8", "replace")
    return json.dumps(v, ensure_ascii=False, indent=2, sort_keys=False)


def jcompact(v):
    return db.jdump(v)


def trunc(s, n=80):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:n] + "…"


def day_start(ts):
    return int(ts) - int(ts) % 86400


# ------------------------------------------------------------------ rendering

env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(HERE, "templates")),
                         autoescape=jinja2.select_autoescape(["html"]), trim_blocks=True, lstrip_blocks=True)
env.filters.update(ts=fmt_ts, dtl=to_dtl, ago=ago, jpretty=jpretty, jcompact=jcompact, trunc=trunc, duration=duration)

NAV = [
    ("Overview", [("/admin/", "Dashboard"), ("/admin/requests", "Request journal"),
                  ("/admin/requests/attention", "Needs attention"), ("/admin/audit", "Admin audit")]),
    ("Players", [("/admin/players", "Players"), ("/admin/mail", "Mail & gifts"), ("/admin/grants", "Web grants"),
                 ("/admin/orders", "Orders"), ("/admin/codes", "Gift codes")]),
    ("Game", [("/admin/events", "Festival / lottery"), ("/admin/calendar", "Calendar & seasons"),
              ("/admin/ranks", "Leaderboards"), ("/admin/news", "Login news"), ("/admin/items", "Item catalog")]),
    ("Server", [("/admin/settings", "Settings"), ("/admin/hotupdate", "Hot update"), ("/admin/db", "DB browser"),
                ("/admin/logs", "Log files")]),
]


def _active(path):
    best = ""
    for _, items in NAV:
        for href, _ in items:
            h = href.rstrip("/") or "/admin"
            if (path == href or path.rstrip("/") == h or path.startswith(h + "/")) and len(h) > len(best):
                best = h
    return best


# admin pages must not be framed by other sites (clickjacking of the POST buttons) or cached by proxies
SECURITY_HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                    "Referrer-Policy": "same-origin"}


def render(request: Request, tpl: str, title="", **ctx):
    def qs(**changes):
        params = dict(request.query_params)
        params.pop("msg", None)
        params.pop("err", None)
        for k, v in changes.items():
            if v is None:
                params.pop(k, None)
            else:
                params[k] = v
        return "?" + urllib.parse.urlencode(params)

    base = {
        "request": request, "title": title, "csrf": csrf_token(), "nav": NAV, "active": _active(request.url.path),
        "msg": request.query_params.get("msg"), "err": request.query_params.get("err"), "qs": qs,
        "game_now": settings.now(), "real_now": int(time.time()), "admin_user": getattr(request.state, "admin", ""),
        "maintenance": settings.get("maintenance"), "version_state": settings.get("version_state"),
        "time_offset": int(settings.get("time_offset") or 0),
    }
    base.update(ctx)
    return HTMLResponse(env.get_template(tpl).render(**base), headers=SECURITY_HEADERS)


def paginate(total, page, per):
    pages_n = max(1, (total + per - 1) // per)
    page = max(1, min(page, pages_n))
    return {"total": total, "page": page, "per": per, "pages": pages_n, "offset": (page - 1) * per}


def to_int(v, default=None):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def table_names():
    return [r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                    "ORDER BY name")]


def table_exists(name):
    return db.q1("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)) is not None


def qident(name):
    return '"' + str(name).replace('"', '""') + '"'

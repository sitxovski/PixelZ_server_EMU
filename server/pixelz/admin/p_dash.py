"""Dashboard, admin audit log, item catalog (page + items.json for the rewards picker)."""
import time

from fastapi import Depends, Request
from starlette.responses import JSONResponse

from .. import db, settings
from ..handlers import core as h_core
from ..handlers import events as h_events
from . import gde
from .base import Form, audit, day_start, form, get, paginate, post, redirect, render, to_int

CATEGORIES = ["ok", "unknown_method", "unknown_params", "error", "api_error", "bad_signature", "bad_token",
              "decode_error", "non_api"]
ATTENTION = ("unknown_method", "unknown_params", "error", "api_error", "decode_error")


@get("/")
def dashboard(request: Request):
    now = settings.now()
    real = time.time()
    stats = {
        "total": db.q1("SELECT COUNT(*) c FROM users")["c"],
        "online": db.q1("SELECT COUNT(*) c FROM users WHERE last_seen>=?", (now - 300,))["c"],
        "active24": db.q1("SELECT COUNT(*) c FROM users WHERE last_seen>=?", (now - 86400,))["c"],
        "new_today": db.q1("SELECT COUNT(*) c FROM users WHERE created>=?", (day_start(now),))["c"],
        "banned": db.q1("SELECT COUNT(*) c FROM users WHERE banned=1")["c"],
        "sessions": db.q1("SELECT COUNT(*) c FROM sessions WHERE active=1 AND last_seen>=?", (now - 300,))["c"],
        "pending_orders": db.q1("SELECT COUNT(*) c FROM orders WHERE status=0")["c"],
        "pending_grants": db.q1("SELECT COUNT(*) c FROM web_grants WHERE delivered IS NULL")["c"],
    }
    cats = {r["category"]: r["c"] for r in db.q("SELECT category, COUNT(*) c FROM requests WHERE ts>=? GROUP BY category",
                                                 (real - 86400,))}
    cat_rows = [(c, cats.get(c, 0)) for c in CATEGORIES]
    cat_max = max([n for _, n in cat_rows] + [1])
    top_methods = db.q("SELECT method, COUNT(*) c, AVG(duration_ms) ms FROM requests WHERE ts>=? AND method IS NOT NULL "
                       "GROUP BY method ORDER BY c DESC LIMIT 12", (real - 86400,))
    latest_bad = db.q("SELECT id, ts, method, path, category, user_id, error, note FROM requests WHERE category IN (%s) "
                      "ORDER BY id DESC LIMIT 12" % ",".join("?" * len(ATTENTION)), ATTENTION)
    ev, nxt = h_core.season_pair(now)
    fest = h_events.active("festival", now)
    lot = h_events.active("lottery", now)
    upcoming = db.q("SELECT * FROM events WHERE enabled=1 AND startat>? ORDER BY startat LIMIT 4", (now,))
    recent_users = db.q("SELECT id, display_name, level, last_seen, created FROM users ORDER BY last_seen DESC LIMIT 8")
    audit_rows = db.q("SELECT * FROM admin_audit ORDER BY id DESC LIMIT 8")
    return render(request, "dashboard.html", "Dashboard", stats=stats, cat_rows=cat_rows, cat_max=cat_max,
                  top_methods=top_methods, latest_bad=latest_bad, season=ev, next_season=nxt, fest=fest, lot=lot,
                  upcoming=upcoming, recent_users=recent_users, audit_rows=audit_rows, real_now_f=real,
                  charge_mode=settings.get("charge_mode"))


@post("/quick/maintenance")
def quick_maintenance(request: Request, f: Form = Depends(form)):
    on = f.bool("on")
    settings.set("maintenance", on)
    audit(request, "settings.set", "maintenance", on)
    return redirect("/admin/", msg="maintenance %s" % ("ON" if on else "off"))


@get("/audit")
def audit_page(request: Request, page: int = 1, action: str = "", target: str = ""):
    where, args = [], []
    if action:
        where.append("action LIKE ?")
        args.append(action + "%")
    if target:
        where.append("target LIKE ?")
        args.append("%" + target + "%")
    w = (" WHERE " + " AND ".join(where)) if where else ""
    p = paginate(db.q1("SELECT COUNT(*) c FROM admin_audit" + w, args)["c"], page, 100)
    rows = db.q("SELECT * FROM admin_audit" + w + " ORDER BY id DESC LIMIT ? OFFSET ?", args + [p["per"], p["offset"]])
    actions = [r["action"] for r in db.q("SELECT DISTINCT action FROM admin_audit ORDER BY action")]
    return render(request, "audit.html", "Admin audit", rows=rows, p=p, action=action, target=target, actions=actions)


@get("/items.json")
def items_json(request: Request):
    cat = gde.catalog()
    out = [{"key": i["key"], "label": " / ".join(x for x in (i["en"], i["ru"]) if x) or i["cn"]} for i in cat["items"]]
    out += [{"key": c["key"], "label": "ChargeRoot: " + (c["en"] or c["cn"])} for c in cat["charges"]]
    return JSONResponse(out, headers={"Cache-Control": "max-age=600"})


@get("/items")
def items_page(request: Request, q: str = "", type: str = "", page: int = 1):
    cat = gde.catalog()
    items = cat["items"]
    if q:
        ql = q.lower()
        items = [i for i in items if ql in i["key"].lower() or ql in i["en"].lower() or ql in i["ru"].lower()
                 or ql in i["cn"]]
    if type != "":
        items = [i for i in items if str(i["type"]) == type]
    types = sorted({i["type"] for i in cat["items"]}, key=lambda t: (t is None, t))
    p = paginate(len(items), to_int(page, 1), 200)
    return render(request, "items.html", "Item catalog", cat=cat, items=items[p["offset"]:p["offset"] + p["per"]], p=p,
                  q=q, type=type, types=types)

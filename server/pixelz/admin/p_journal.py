"""Request journal: filtered list, detail, 'needs attention' grouping, JSONL export, pruning."""
import json
import time

from fastapi import Depends, Request
from starlette.responses import Response, StreamingResponse

from .. import db
from .base import Bad, Form, audit, form, get, paginate, parse_ts, post, redirect, render, to_int
from .p_dash import ATTENTION, CATEGORIES


def _filters(cat="", method="", user="", q="", since="", until="", ip=""):
    where, args = [], []
    if cat == "problems":
        where.append("category IN (%s)" % ",".join("?" * len(ATTENTION)))
        args += list(ATTENTION)
    elif cat:
        where.append("category=?")
        args.append(cat)
    if method:
        if "%" in method or "*" in method:
            where.append("(method LIKE ? OR path LIKE ?)")
            args += [method.replace("*", "%")] * 2
        else:
            where.append("(method=? OR path=?)")
            args += [method, method]
    if user:
        uid = to_int(user)
        if uid is None:
            raise Bad("user must be a numeric id")
        where.append("user_id=?")
        args.append(uid)
    if ip:
        where.append("ip=?")
        args.append(ip)
    if q:
        where.append("(req_plain LIKE ? OR resp_json LIKE ? OR error LIKE ? OR note LIKE ? OR path LIKE ? OR req_body LIKE ?)")
        args += ["%" + q + "%"] * 6
    s, u = parse_ts(since), parse_ts(until)
    if s is not None:
        where.append("ts>=?")
        args.append(s)
    if u is not None:
        where.append("ts<?")
        args.append(u)
    return (" WHERE " + " AND ".join(where)) if where else "", args


@get("/requests")
def journal(request: Request, cat: str = "", method: str = "", user: str = "", q: str = "", since: str = "",
            until: str = "", ip: str = "", page: int = 1, per: int = 100):
    try:
        w, args = _filters(cat, method, user, q, since, until, ip)
        err = None
    except Bad as e:
        w, args, err = "", [], str(e)
    per = max(10, min(per, 1000))
    total = db.q1("SELECT COUNT(*) c FROM requests" + w, args)["c"]
    p = paginate(total, page, per)
    rows = db.q("SELECT id, ts, method, http_method, path, ip, user_id, category, http_status, resp_code, duration_ms, "
                "substr(req_plain,1,300) AS plain, substr(error,1,300) AS error, note FROM requests" + w +
                " ORDER BY id DESC LIMIT ? OFFSET ?", args + [p["per"], p["offset"]])
    methods = [r["method"] for r in db.q("SELECT DISTINCT method FROM requests WHERE method IS NOT NULL ORDER BY method")]
    f = dict(cat=cat, method=method, user=user, q=q, since=since, until=until, ip=ip, per=per)
    return render(request, "journal.html", "Request journal", rows=rows, p=p, f=f, categories=CATEGORIES,
                  methods=methods, ferr=err)


@get("/requests.jsonl")
def journal_export(request: Request, cat: str = "", method: str = "", user: str = "", q: str = "", since: str = "",
                   until: str = "", ip: str = "", limit: int = 100000):
    try:
        w, args = _filters(cat, method, user, q, since, until, ip)
    except Bad as e:
        return Response(str(e), status_code=400, media_type="text/plain")
    limit = max(1, min(limit, 1000000))

    def gen():
        last = None
        sent = 0
        while sent < limit:
            ww = w + ((" AND " if w else " WHERE ") + "id<?" if last is not None else "")
            rows = db.q("SELECT * FROM requests" + ww + " ORDER BY id DESC LIMIT 1000",
                        args + ([last] if last is not None else []))
            if not rows:
                break
            for r in rows:
                d = dict(r)
                for k in ("req_headers", "params"):
                    d[k] = db.jload(d[k], d[k])
                yield json.dumps(d, ensure_ascii=False) + "\n"
                sent += 1
                if sent >= limit:
                    break
            last = rows[-1]["id"]

    name = "requests_%s.jsonl" % time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Content-Disposition": 'attachment; filename="%s"' % name})


@get("/requests/attention")
def attention(request: Request, days: int = 30):
    since = time.time() - max(1, days) * 86400
    groups = {}
    for c in ATTENTION:
        groups[c] = db.q("SELECT COALESCE(method, path) AS m, COUNT(*) c, MIN(ts) first, MAX(ts) last, MAX(id) last_id, "
                         "COUNT(DISTINCT user_id) users FROM requests WHERE category=? AND ts>=? "
                         "GROUP BY COALESCE(method, path) ORDER BY last DESC", (c, since))
    # unknown params: which keys exactly
    keys = db.q("SELECT method, note, COUNT(*) c, MAX(id) last_id, MAX(ts) last FROM requests "
                "WHERE category='unknown_params' AND ts>=? GROUP BY method, note ORDER BY last DESC LIMIT 200", (since,))
    errors = db.q("SELECT method, substr(error, -400) AS tail, COUNT(*) c, MAX(id) last_id, MAX(ts) last FROM requests "
                  "WHERE category='error' AND ts>=? GROUP BY method, substr(error, -400) ORDER BY last DESC LIMIT 100",
                  (since,))
    api_codes = db.q("SELECT method, resp_code, COUNT(*) c, MAX(id) last_id, MAX(ts) last FROM requests "
                     "WHERE category='api_error' AND ts>=? GROUP BY method, resp_code ORDER BY last DESC LIMIT 100", (since,))
    return render(request, "attention.html", "Needs attention", groups=groups, keys=keys, errors=errors,
                  api_codes=api_codes, days=days)


@get("/requests/{rid}")
def journal_detail(request: Request, rid: int):
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if r is None:
        return Response("no such request", status_code=404)
    prev = db.q1("SELECT id FROM requests WHERE id<? ORDER BY id DESC LIMIT 1", (rid,))
    nxt = db.q1("SELECT id FROM requests WHERE id>? ORDER BY id LIMIT 1", (rid,))
    params = db.jload(r["params"], None)
    return render(request, "journal_detail.html", "Request #%d" % rid, r=r, params=params,
                  headers=db.jload(r["req_headers"], None), prev=prev, nxt=nxt)


@post("/requests/prune")
def prune(request: Request, f: Form = Depends(form)):
    days = f.int("days", 0)
    cat = f.s("cat")
    if days < 0:
        raise Bad("days must be >= 0")
    where, args = ["ts<?"], [time.time() - days * 86400]
    if cat:
        where.append("category=?")
        args.append(cat)
    n = db.q1("SELECT COUNT(*) c FROM requests WHERE " + " AND ".join(where), args)["c"]
    db.x("DELETE FROM requests WHERE " + " AND ".join(where), args)
    audit(request, "requests.prune", cat or "*", {"older_than_days": days, "deleted": n})
    return redirect("/admin/requests", msg="deleted %d journal entries" % n)


@post("/requests/dismiss")
def dismiss(request: Request, f: Form = Depends(form)):
    cat, m = f.s("cat"), f.s("method")
    if cat not in ATTENTION:
        raise Bad("bad category")
    if f.s("note"):
        n = db.q1("SELECT COUNT(*) c FROM requests WHERE category=? AND method=? AND note=?", (cat, m, f.get("note")))["c"]
        db.x("DELETE FROM requests WHERE category=? AND method=? AND note=?", (cat, m, f.get("note")))
    else:
        n = db.q1("SELECT COUNT(*) c FROM requests WHERE category=? AND COALESCE(method,path)=?", (cat, m))["c"]
        db.x("DELETE FROM requests WHERE category=? AND COALESCE(method,path)=?", (cat, m))
    audit(request, "requests.dismiss", "%s %s" % (cat, m), {"deleted": n})
    return redirect("/admin/requests/attention", msg="dismissed %d entries (%s %s)" % (n, cat, m))


@post("/requests/{rid}/delete")
def delete_one(request: Request, rid: int, f: Form = Depends(form)):
    db.x("DELETE FROM requests WHERE id=?", (rid,))
    audit(request, "requests.delete", rid)
    return redirect("/admin/requests", msg="deleted request #%d" % rid)

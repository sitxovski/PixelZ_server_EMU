"""Gift codes (user.useVerifyCode): create single / bulk random, edit, enable/disable, usage stats, export."""
import secrets
import time
import urllib.parse

from fastapi import Depends, Request
from starlette.responses import Response

from .. import db, settings
from . import gde
from .base import Bad, Form, audit, back_url, form, get, paginate, post, redirect, render
from .p_gifts import _rewards

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O/1/I


def _where(q, show, now):
    where, args = [], []
    if q:
        where.append("(code LIKE ? OR type LIKE ? OR note LIKE ?)")
        args += ["%" + q + "%"] * 3
    if show == "enabled":
        where.append("enabled=1")
    elif show == "disabled":
        where.append("enabled=0")
    elif show == "active":
        where.append("enabled=1 AND (start IS NULL OR start<=?) AND (end IS NULL OR end>?) AND (max_uses=0 OR uses<max_uses)")
        args += [now, now]
    elif show == "exhausted":
        where.append("max_uses>0 AND uses>=max_uses")
    return (" WHERE " + " AND ".join(where)) if where else "", args


@get("/codes")
def codes(request: Request, q: str = "", show: str = "", page: int = 1):
    now = settings.now()
    w, args = _where(q, show, now)
    p = paginate(db.q1("SELECT COUNT(*) c FROM codes" + w, args)["c"], page, 100)
    rows = db.q("SELECT * FROM codes" + w + " ORDER BY created DESC, code LIMIT ? OFFSET ?", args + [p["per"], p["offset"]])
    stats = db.q1("SELECT COUNT(*) n, SUM(uses) uses, SUM(enabled) en FROM codes")
    types = db.q("SELECT type, COUNT(*) n, SUM(uses) uses FROM codes GROUP BY type ORDER BY n DESC LIMIT 30")
    return render(request, "codes.html", "Gift codes", rows=rows, p=p, q=q, show=show, stats=stats, types=types,
                  rewards_label=gde.rewards_label, jload=db.jload, now=now)


def _gen(n_chars, prefix):
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(n_chars))


@post("/codes/create")
def codes_create(request: Request, f: Form = Depends(form)):
    rewards = _rewards(f)
    if not rewards:
        raise Bad("add at least one reward")
    typ, mx = f.s("type"), f.int("max_uses", 0)
    start, end = f.ts("start"), f.ts("end")
    enabled = 1 if f.bool("enabled") else 0
    now = settings.now()
    if f.s("mode") == "bulk":
        count = f.int("count", 10)
        length = f.int("length", 10)
        if not 1 <= count <= 10000 or not 4 <= length <= 32:
            raise Bad("count 1..10000, length 4..32")
        prefix = f.s("prefix").upper()
        note = f.s("note") or "batch %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        made = []
        with db.tx():
            while len(made) < count:
                c = _gen(length, prefix)
                if db.q1("SELECT 1 FROM codes WHERE code=?", (c,)):
                    continue
                db.x("INSERT INTO codes(code,type,rewards,max_uses,uses,start,end,enabled,note,created) "
                     "VALUES(?,?,?,?,0,?,?,?,?,?)", (c, typ, db.jdump(rewards), mx, start, end, enabled, note, now))
                made.append(c)
        audit(request, "code.create_bulk", note, {"count": count, "type": typ, "rewards": rewards, "max_uses": mx})
        return redirect("/admin/codes?q=%s" % urllib.parse.quote(note, safe=""),
                        msg="created %d codes (note %r) — use 'Export' to download them" % (count, note))
    code = f.s("code")
    if not code:
        code = _gen(10, "")
    if any(ch.isspace() for ch in code):
        raise Bad("code must not contain spaces")
    if db.q1("SELECT 1 FROM codes WHERE code=?", (code,)):
        raise Bad("code %s already exists" % code)
    db.x("INSERT INTO codes(code,type,rewards,max_uses,uses,start,end,enabled,note,created) VALUES(?,?,?,?,0,?,?,?,?,?)",
         (code, typ, db.jdump(rewards), mx, start, end, enabled, f.s("note") or None, now))
    audit(request, "code.create", code, {"type": typ, "rewards": rewards, "max_uses": mx})
    return redirect("/admin/codes/view?code=%s" % urllib.parse.quote(code, safe=""), msg="code %s created" % code)


@get("/codes/export")
def codes_export(request: Request, q: str = "", show: str = ""):
    w, args = _where(q, show, settings.now())
    rows = db.q("SELECT code FROM codes" + w + " ORDER BY code", args)
    return Response("\n".join(r["code"] for r in rows) + "\n", media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="codes.txt"'})


@get("/codes/view")
def code_view(request: Request, code: str):
    c = db.q1("SELECT * FROM codes WHERE code=?", (code,))
    if c is None:
        return Response("no such code", status_code=404)
    uses = db.q("SELECT cu.*, u.display_name FROM code_uses cu LEFT JOIN users u ON u.id=cu.user_id WHERE cu.code=? "
                "ORDER BY cu.ts DESC", (code,))
    return render(request, "code.html", "Code %s" % code, c=c, uses=uses, rewards=db.jload(c["rewards"], []),
                  rewards_label=gde.rewards_label)


@post("/codes/edit")
def code_edit(request: Request, f: Form = Depends(form)):
    code = f.s("code")
    if db.q1("SELECT 1 FROM codes WHERE code=?", (code,)) is None:
        raise Bad("no such code")
    rewards = _rewards(f)
    vals = {"type": f.s("type"), "rewards": db.jdump(rewards), "max_uses": f.int("max_uses", 0), "start": f.ts("start"),
            "end": f.ts("end"), "enabled": 1 if f.bool("enabled") else 0, "note": f.s("note") or None}
    db.x("UPDATE codes SET " + ",".join("%s=?" % k for k in vals) + " WHERE code=?", list(vals.values()) + [code])
    audit(request, "code.edit", code, vals)
    return redirect("/admin/codes/view?code=%s" % urllib.parse.quote(code, safe=""), msg="saved")


@post("/codes/bulk")
def codes_bulk(request: Request, f: Form = Depends(form)):
    sel = f.getlist("code")
    op = f.s("op")
    if not sel:
        raise Bad("nothing selected")
    with db.tx():
        for c in sel:
            if op == "enable":
                db.x("UPDATE codes SET enabled=1 WHERE code=?", (c,))
            elif op == "disable":
                db.x("UPDATE codes SET enabled=0 WHERE code=?", (c,))
            elif op == "delete":
                db.x("DELETE FROM code_uses WHERE code=?", (c,))
                db.x("DELETE FROM codes WHERE code=?", (c,))
            elif op == "reset":
                db.x("DELETE FROM code_uses WHERE code=?", (c,))
                db.x("UPDATE codes SET uses=0 WHERE code=?", (c,))
            else:
                raise Bad("unknown operation")
    audit(request, "code.bulk_" + op, "%d codes" % len(sel), sel[:200])
    return redirect(back_url(request, "/admin/codes"), msg="%s: %d code(s)" % (op, len(sel)))

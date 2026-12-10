"""Mail & gifts (personal / broadcast, i18n, rewards, reOrder), web grants (gold / ChargeRoot packages), orders."""
import secrets
import time

from fastapi import Depends, Request
from starlette.responses import Response

from .. import db, game, settings
from ..handlers import charge as h_charge
from . import gde
from .base import Bad, Form, audit, back_url, form, get, paginate, post, redirect, render

LANGS = ["en", "ru", "de", "fr", "es", "pt", "tr", "jp", "kr", "tw", "cn"]
ORDER_STATUS = {h_charge.CREATED: "created (pending)", h_charge.APPROVED: "approved (waiting for client)",
                h_charge.DELIVERING: "delivering", h_charge.DELIVERED: "delivered", h_charge.DENIED: "denied"}


def _rewards(f: Form, key="rewards"):
    rw = f.json(key, []) or []
    if f.s(key + "_raw"):
        rw = f.json(key + "_raw", [])
    if not isinstance(rw, list):
        raise Bad("rewards must be a list")
    out = []
    for r in rw:
        if not isinstance(r, dict) or not str(r.get("name", "")).strip():
            raise Bad("each reward needs a name (GDE item key)")
        try:
            cnt = int(r.get("count", 1))
        except (TypeError, ValueError):
            raise Bad("reward count must be an integer") from None
        if cnt <= 0:
            raise Bad("reward count must be > 0")
        out.append({"name": str(r["name"]).strip(), "count": cnt})
    return out


def _user_ids(s):
    ids = []
    for part in s.replace(";", ",").replace(" ", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise Bad("bad player id %r" % part)
        if game.user(int(part)) is None:
            raise Bad("no such player %s" % part)
        ids.append(int(part))
    return ids


def _i18n(f: Form):
    tr = {}
    for lang in LANGS:
        t, c = f.get("title_" + lang).strip(), f.get("content_" + lang).strip()
        if t or c:
            tr[lang] = {k: v for k, v in (("title", t), ("content", c)) if v}
    extra = f.s("lang_other")
    if extra:
        t, c = f.get("title_other").strip(), f.get("content_other").strip()
        if t or c:
            tr[extra] = {k: v for k, v in (("title", t), ("content", c)) if v}
    return tr


# ------------------------------------------------------------------ mail

@get("/mail")
def mail_list(request: Request, user: str = "", kind: str = "", deleted: str = "", q: str = "", page: int = 1):
    where, args = [], []
    if user:
        if not user.isdigit():
            user = ""
        else:
            where.append("(m.user_id=? OR m.user_id IS NULL)")
            args.append(int(user))
    if kind == "personal":
        where.append("m.user_id IS NOT NULL")
    elif kind == "broadcast":
        where.append("m.user_id IS NULL")
    if deleted != "1":
        where.append("m.deleted=0")
    if q:
        where.append("(m.title LIKE ? OR m.content LIKE ? OR m.note LIKE ?)")
        args += ["%" + q + "%"] * 3
    w = (" WHERE " + " AND ".join(where)) if where else ""
    p = paginate(db.q1("SELECT COUNT(*) c FROM mails m" + w, args)["c"], page, 100)
    rows = db.q("SELECT m.*, u.display_name, (SELECT COUNT(*) FROM mail_claims c WHERE c.mail_id=m.id) AS claims "
                "FROM mails m LEFT JOIN users u ON u.id=m.user_id" + w + " ORDER BY m.id DESC LIMIT ? OFFSET ?",
                args + [p["per"], p["offset"]])
    return render(request, "mail.html", "Mail & gifts", rows=rows, p=p, user=user, kind=kind, deleted=deleted, q=q,
                  langs=LANGS, charge_keys=gde.charge_keys(), rewards_label=gde.rewards_label, jload=db.jload,
                  players_total=db.q1("SELECT COUNT(*) c FROM users")["c"])


@post("/mail/send")
def mail_send(request: Request, f: Form = Depends(form)):
    target = f.s("target") or "player"
    title, content = f.get("title").strip(), f.get("content").strip()
    if not title and not content:
        raise Bad("title or content required")
    rewards = _rewards(f)
    tr = _i18n(f)
    start, end = f.ts("start"), f.ts("end")
    if start and end and end <= start:
        raise Bad("end must be after start")
    re_order = f.s("re_order")
    now = settings.now()
    ids = [None] if target == "broadcast" else _user_ids(f.s("user_ids"))
    if not ids:
        raise Bad("enter at least one player id (or choose broadcast)")
    made = []
    with db.tx():
        for uid in ids:
            made.append(db.x("INSERT INTO mails(user_id,title,content,i18n,rewards,re_order,start,end,created,note) "
                             "VALUES(?,?,?,?,?,?,?,?,?,?)",
                             (uid, title, content, db.jdump(tr) if tr else None, db.jdump(rewards), re_order, start, end,
                              now, f.s("note") or None)))
    audit(request, "mail.send", "broadcast" if target == "broadcast" else ",".join(map(str, ids)),
          {"ids": made, "title": title, "rewards": rewards, "re_order": re_order, "start": start, "end": end})
    return redirect("/admin/mail", msg="sent %d mail(s): #%s" % (len(made), ", #".join(map(str, made))))


@get("/mail/{mid}")
def mail_detail(request: Request, mid: int):
    m = db.q1("SELECT * FROM mails WHERE id=?", (mid,))
    if m is None:
        return Response("no such mail", status_code=404)
    claims = db.q("SELECT c.*, u.display_name FROM mail_claims c LEFT JOIN users u ON u.id=c.user_id WHERE c.mail_id=? "
                  "ORDER BY c.ts DESC", (mid,))
    return render(request, "mail_detail.html", "Mail #%d" % mid, m=m, claims=claims, rewards=db.jload(m["rewards"], []),
                  i18n=db.jload(m["i18n"], {}) or {}, langs=LANGS, charge_keys=gde.charge_keys(),
                  rewards_label=gde.rewards_label)


@post("/mail/{mid}/edit")
def mail_edit(request: Request, mid: int, f: Form = Depends(form)):
    if db.q1("SELECT 1 FROM mails WHERE id=?", (mid,)) is None:
        raise Bad("no such mail")
    rewards = _rewards(f)
    tr = _i18n(f)
    vals = (f.get("title").strip(), f.get("content").strip(), db.jdump(tr) if tr else None, db.jdump(rewards),
            f.s("re_order"), f.ts("start"), f.ts("end"), f.s("note") or None, mid)
    db.x("UPDATE mails SET title=?, content=?, i18n=?, rewards=?, re_order=?, start=?, end=?, note=? WHERE id=?", vals)
    audit(request, "mail.edit", mid, {"title": vals[0], "rewards": rewards})
    return redirect("/admin/mail/%d" % mid, msg="mail saved")


@post("/mail/{mid}/delete")
def mail_delete(request: Request, mid: int, f: Form = Depends(form)):
    db.x("UPDATE mails SET deleted=1 WHERE id=?", (mid,))
    audit(request, "mail.delete", mid)
    return redirect(back_url(request, "/admin/mail"), msg="mail #%d hidden (soft-deleted)" % mid)


@post("/mail/{mid}/restore")
def mail_restore(request: Request, mid: int, f: Form = Depends(form)):
    db.x("UPDATE mails SET deleted=0 WHERE id=?", (mid,))
    audit(request, "mail.restore", mid)
    return redirect(back_url(request, "/admin/mail"), msg="mail #%d restored" % mid)


@post("/mail/{mid}/purge")
def mail_purge(request: Request, mid: int, f: Form = Depends(form)):
    with db.tx():
        db.x("DELETE FROM mail_claims WHERE mail_id=?", (mid,))
        db.x("DELETE FROM mails WHERE id=?", (mid,))
    audit(request, "mail.purge", mid)
    return redirect("/admin/mail", msg="mail #%d and its claims deleted permanently" % mid)


@post("/mail/{mid}/claims/delete")
def mail_claims_delete(request: Request, mid: int, f: Form = Depends(form)):
    uid = f.opt_int("user_id")
    if uid is None:
        n = db.q1("SELECT COUNT(*) c FROM mail_claims WHERE mail_id=?", (mid,))["c"]
        db.x("DELETE FROM mail_claims WHERE mail_id=?", (mid,))
    else:
        n = 1
        db.x("DELETE FROM mail_claims WHERE mail_id=? AND user_id=?", (mid, uid))
    audit(request, "mail.claims.delete", mid, {"user_id": uid, "count": n})
    return redirect(back_url(request, "/admin/mail/%d" % mid), msg="claim(s) reset — mail can be claimed again")


# ------------------------------------------------------------------ web grants

@get("/grants")
def grants(request: Request, user: str = "", show: str = "", page: int = 1):
    where, args = [], []
    if user.isdigit():
        where.append("g.user_id=?")
        args.append(int(user))
    if show == "pending":
        where.append("g.delivered IS NULL")
    w = (" WHERE " + " AND ".join(where)) if where else ""
    p = paginate(db.q1("SELECT COUNT(*) c FROM web_grants g" + w, args)["c"], page, 100)
    rows = db.q("SELECT g.*, u.display_name FROM web_grants g LEFT JOIN users u ON u.id=g.user_id" + w +
                " ORDER BY g.id DESC LIMIT ? OFFSET ?", args + [p["per"], p["offset"]])
    return render(request, "grants.html", "Web grants", rows=rows, p=p, user=user, show=show,
                  charges=gde.catalog()["charges"], charge_keys=gde.charge_keys())


@post("/grants/give")
def grants_give(request: Request, f: Form = Depends(form)):
    ids = _user_ids(f.s("user_id") or f.s("user_ids"))
    if not ids:
        raise Bad("player id required")
    rk = f.s("root_key") or "card"
    if rk != "card" and rk not in gde.charge_keys():
        raise Bad("unknown root key %r" % rk)
    point = f.int("point", 0) if rk == "card" else 0
    if rk == "card" and point <= 0:
        raise Bad("points must be > 0 for a gold card")
    now = settings.now()
    made = []
    with db.tx():
        for uid in ids:
            no = "ADM%d%s" % (int(time.time()), secrets.token_hex(3).upper())
            db.x("INSERT INTO web_grants(user_id,order_no,root_key,point,created,note) VALUES(?,?,?,?,?,?)",
                 (uid, no, rk, str(point), now, f.s("note") or None))
            made.append(no)
    audit(request, "grant.give", ",".join(map(str, ids)), {"root_key": rk, "point": point, "orders": made})
    what = "%d gold" % point if rk == "card" else rk
    return redirect(back_url(request, "/admin/grants"), msg="queued %s for %d player(s); delivered within ~45 s while "
                                                            "the game runs" % (what, len(ids)))


@post("/grants/{gid}/delete")
def grants_delete(request: Request, gid: int, f: Form = Depends(form)):
    db.x("DELETE FROM web_grants WHERE id=?", (gid,))
    audit(request, "grant.delete", gid)
    return redirect(back_url(request, "/admin/grants"), msg="grant #%d deleted" % gid)


@post("/grants/{gid}/redeliver")
def grants_redeliver(request: Request, gid: int, f: Form = Depends(form)):
    db.x("UPDATE web_grants SET delivered=NULL WHERE id=?", (gid,))
    audit(request, "grant.redeliver", gid)
    return redirect(back_url(request, "/admin/grants"), msg="grant #%d will be delivered again" % gid)


# ------------------------------------------------------------------ orders

@get("/orders")
def orders(request: Request, status: str = "", user: str = "", page: int = 1):
    where, args = [], []
    if status != "" and status.lstrip("-").isdigit():
        where.append("o.status=?")
        args.append(int(status))
    if user.isdigit():
        where.append("o.user_id=?")
        args.append(int(user))
    w = (" WHERE " + " AND ".join(where)) if where else ""
    p = paginate(db.q1("SELECT COUNT(*) c FROM orders o" + w, args)["c"], page, 100)
    rows = db.q("SELECT o.*, u.display_name FROM orders o LEFT JOIN users u ON u.id=o.user_id" + w +
                " ORDER BY o.created DESC LIMIT ? OFFSET ?", args + [p["per"], p["offset"]])
    counts = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM orders GROUP BY status")}
    return render(request, "orders.html", "Orders", rows=rows, p=p, status=status, user=user, statuses=ORDER_STATUS,
                  counts=counts, charge_mode=settings.get("charge_mode"),
                  free_iap=settings.get("free_iap") if "free_iap" in settings.DEFS else None)


@post("/orders/status")
def orders_status(request: Request, f: Form = Depends(form)):
    no = f.s("order_no")
    st = f.int("status")
    if st not in ORDER_STATUS:
        raise Bad("bad status")
    if db.q1("SELECT 1 FROM orders WHERE order_no=?", (no,)) is None:
        raise Bad("no such order")
    db.x("UPDATE orders SET status=?, updated=? WHERE order_no=?", (st, settings.now(), no))
    audit(request, "order.status", no, {"status": ORDER_STATUS[st]})
    return redirect(back_url(request, "/admin/orders"), msg="order %s → %s" % (no, ORDER_STATUS[st]))


@post("/orders/approve_all")
def orders_approve_all(request: Request, f: Form = Depends(form)):
    n = db.q1("SELECT COUNT(*) c FROM orders WHERE status=?", (h_charge.CREATED,))["c"]
    db.x("UPDATE orders SET status=?, updated=? WHERE status=?", (h_charge.APPROVED, settings.now(), h_charge.CREATED))
    audit(request, "order.approve_all", "", {"count": n})
    return redirect("/admin/orders", msg="approved %d pending order(s)" % n)


@post("/orders/delete")
def orders_delete(request: Request, f: Form = Depends(form)):
    no = f.s("order_no")
    db.x("DELETE FROM orders WHERE order_no=?", (no,))
    audit(request, "order.delete", no)
    return redirect(back_url(request, "/admin/orders"), msg="order %s deleted" % no)


@post("/orders/charge_mode")
def orders_charge_mode(request: Request, f: Form = Depends(form)):
    mode = f.s("mode")
    if mode not in ("deny", "grant"):
        raise Bad("mode must be deny or grant")
    settings.set("charge_mode", mode)
    audit(request, "settings.set", "charge_mode", mode)
    return redirect("/admin/orders", msg="charge_mode = %s" % mode)

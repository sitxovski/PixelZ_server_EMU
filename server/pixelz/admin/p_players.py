"""Players: search, player page (account, sessions, profile, cloud saves, marks, oplog, ranks, social, mail, payments)."""
import urllib.parse

from fastapi import Depends, Request
from starlette.responses import Response

from .. import db, game, settings
from ..handlers import ranks as h_ranks
from . import gde, saves
from .base import Bad, Form, audit, back_url, form, get, paginate, post, qident, redirect, render, table_exists, table_names

TABS = [("account", "Account"), ("profile", "Profile"), ("saves", "Cloud saves"), ("marks", "Marks"),
        ("oplog", "Oplog"), ("ranks", "Ranks"), ("social", "Friends"), ("mail", "Mail"), ("payments", "Payments & codes")]
SORTS = {"last_seen": "last_seen DESC", "created": "created DESC", "id": "id", "level": "level DESC",
         "name": "display_name COLLATE NOCASE", "reports": "hacker_reports DESC"}


def _user_or_404(uid):
    u = game.user(uid)
    if u is None:
        raise Bad("no such player %s" % uid)
    return u


@get("/players")
def players(request: Request, q: str = "", sort: str = "last_seen", show: str = "", page: int = 1):
    now = settings.now()
    where, args = [], []
    if q:
        qs_ = q.strip()
        cond = "(display_name LIKE ? OR sdk_id LIKE ? OR note LIKE ?"
        args += ["%" + qs_ + "%"] * 3
        if qs_.isdigit():
            cond += " OR id=?"
            args.append(int(qs_))
        where.append(cond + ")")
    if show == "online":
        where.append("last_seen>=?")
        args.append(now - 300)
    elif show == "banned":
        where.append("banned=1")
    elif show == "reported":
        where.append("hacker_reports>0")
    elif show == "new":
        where.append("created>=?")
        args.append(now - 86400)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    p = paginate(db.q1("SELECT COUNT(*) c FROM users" + w, args)["c"], page, 100)
    rows = db.q("SELECT * FROM users" + w + " ORDER BY " + SORTS.get(sort, SORTS["last_seen"]) + " LIMIT ? OFFSET ?",
                args + [p["per"], p["offset"]])
    if q and len(rows) == 1 and p["page"] == 1 and q.strip().isdigit() and rows[0]["id"] == int(q.strip()):
        return redirect("/admin/players/%d" % rows[0]["id"])
    return render(request, "players.html", "Players", rows=rows, p=p, q=q, sort=sort, show=show, sorts=list(SORTS))


@get("/players/{uid}")
def player(request: Request, uid: int, tab: str = "account", page: int = 1, mq: str = ""):
    u = game.user(uid)
    if u is None:
        return Response("no such player", status_code=404)
    now = settings.now()
    ctx = {"u": u, "tab": tab, "tabs": TABS, "now": now}
    online = (u["last_seen"] or 0) >= now - 300
    ctx["online"] = online
    if tab == "account":
        ctx["sessions"] = db.q("SELECT * FROM sessions WHERE user_id=? ORDER BY created DESC LIMIT 50", (uid,))
        ctx["req_count"] = db.q1("SELECT COUNT(*) c FROM requests WHERE user_id=?", (uid,))["c"]
        ctx["last_reqs"] = db.q("SELECT id, ts, method, category FROM requests WHERE user_id=? ORDER BY id DESC LIMIT 10",
                                (uid,))
    elif tab == "profile":
        rows = {r["key"]: r for r in db.q("SELECT * FROM profile WHERE user_id=? ORDER BY key", (uid,))}
        keys = list(rows) + [k for k in game.PROFILE_DEFAULTS if k not in rows]
        ctx["profile"] = [{"key": k, "value": rows[k]["value"] if k in rows else game.PROFILE_DEFAULTS.get(k),
                           "stored": k in rows, "updated": rows[k]["updated"] if k in rows else None} for k in keys]
    elif tab == "saves":
        slots = {r["slot"]: r for r in db.q("SELECT user_id, slot, level, display_name, updatedat, length(data) AS size, "
                                             "data FROM saves WHERE user_id=?", (uid,))}
        info = []
        for s in saves.SLOTS:
            r = slots.get(s)
            info.append({"slot": s, "label": saves.SLOT_LABEL[s], "row": r,
                         "records": len(saves.parse(r["data"])) if r else 0})
        ctx["slots"] = info
        ctx["history"] = db.q("SELECT id, slot, level, updatedat, source, length(data) AS size FROM save_history "
                              "WHERE user_id=? ORDER BY id DESC", (uid,))
    elif tab == "marks":
        ctx["marks"] = db.q("SELECT * FROM marks WHERE user_id=? AND key LIKE ? ORDER BY key", (uid, "%" + mq + "%"))
        ctx["mq"] = mq
    elif tab == "oplog":
        where, args = "user_id=?", [uid]
        if mq:
            where += " AND (key LIKE ? OR value LIKE ?)"
            args += ["%" + mq + "%"] * 2
        p = paginate(db.q1("SELECT COUNT(*) c FROM oplog WHERE " + where, args)["c"], page, 200)
        ctx["p"] = p
        ctx["mq"] = mq
        ctx["oplog"] = db.q("SELECT * FROM oplog WHERE " + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                            args + [p["per"], p["offset"]])
    elif tab == "ranks":
        rows = db.q("SELECT r.*, l.likes FROM ranks r LEFT JOIN rank_likes l ON l.board=r.board AND l.user_id=r.user_id "
                    "WHERE r.user_id=? ORDER BY r.board", (uid,))
        ctx["ranks"] = [dict(r, pos=h_ranks.position(r["board"], uid), dir=h_ranks.direction(r["board"])) for r in rows]
        ctx["rank_last"] = db.q("SELECT * FROM rank_last WHERE user_id=? ORDER BY board", (uid,))
    elif tab == "social":
        ctx["friends"] = db.q("SELECT f.*, u.display_name, u.level, u.last_seen FROM friends f LEFT JOIN users u "
                              "ON u.id=f.friend_id WHERE f.user_id=? ORDER BY f.since", (uid,))
        ctx["req_in"] = db.q("SELECT r.*, u.display_name FROM friend_requests r LEFT JOIN users u ON u.id=r.from_id "
                             "WHERE r.to_id=? ORDER BY r.ts", (uid,))
        ctx["req_out"] = db.q("SELECT r.*, u.display_name FROM friend_requests r LEFT JOIN users u ON u.id=r.to_id "
                              "WHERE r.from_id=? ORDER BY r.ts", (uid,))
        ctx["gifts"] = db.q("SELECT g.*, u.display_name FROM friend_gifts g LEFT JOIN users u ON u.id=g.from_id "
                            "WHERE g.to_id=? ORDER BY g.id DESC LIMIT 100", (uid,))
        ctx["visits"] = db.q("SELECT * FROM visits WHERE target=? OR from_user=? ORDER BY id DESC LIMIT 100", (uid, uid))
        ctx["friend_cap"] = settings.get("friend_cap")
    elif tab == "mail":
        ctx["mails"] = db.q("SELECT m.*, c.ts AS claimed_ts FROM mails m LEFT JOIN mail_claims c ON c.mail_id=m.id "
                            "AND c.user_id=? WHERE m.user_id=? OR m.user_id IS NULL ORDER BY m.id DESC LIMIT 300",
                            (uid, uid))
        ctx["rewards_label"] = gde.rewards_label
        ctx["jload"] = db.jload
    elif tab == "payments":
        ctx["orders"] = db.q("SELECT * FROM orders WHERE user_id=? ORDER BY created DESC", (uid,))
        ctx["grants"] = db.q("SELECT * FROM web_grants WHERE user_id=? ORDER BY id DESC", (uid,))
        ctx["codes"] = db.q("SELECT cu.*, c.rewards FROM code_uses cu LEFT JOIN codes c ON c.code=cu.code "
                            "WHERE cu.user_id=? ORDER BY cu.ts DESC", (uid,))
        ctx["charge_keys"] = gde.charge_keys()
        ctx["rewards_label"] = gde.rewards_label
        ctx["jload"] = db.jload
        ctx["order_status"] = ORDER_STATUS
    ctx["other_tables"] = other_tables(uid)
    return render(request, "player.html", "Player %d" % uid, **ctx)


# tables handled explicitly by the player page / delete; anything else with a user column is linked generically
COVERED = {"users", "sessions", "profile", "saves", "save_history", "marks", "oplog", "requests", "ranks", "rank_last",
           "rank_likes", "visits", "friends", "friend_requests", "friend_gifts", "mails", "mail_claims", "orders",
           "web_grants", "code_uses", "codes", "events", "settings", "admin_audit"}
USER_COLS = ("user_id", "leader_id")


def other_tables(uid):
    """[(table, column, rows)] for tables of other modules (guild, mine, ...) that reference this player."""
    out = []
    for t in table_names():
        if t in COVERED:
            continue
        cols = [r["name"] for r in db.q("PRAGMA table_info(%s)" % qident(t))]
        for c in USER_COLS:
            if c in cols:
                n = db.q1("SELECT COUNT(*) c FROM %s WHERE %s=?" % (qident(t), qident(c)), (uid,))["c"]
                if n:
                    out.append((t, c, n))
    return out


ORDER_STATUS = {0: "created (pending)", 1: "approved", 4: "delivering", 2: "delivered", 3: "denied"}


# ------------------------------------------------------------------ account actions

@post("/players/{uid}/account")
def account_save(request: Request, uid: int, f: Form = Depends(form)):
    u = _user_or_404(uid)
    name = f.s("display_name")
    if name and db.q1("SELECT 1 FROM users WHERE lower(display_name)=lower(?) AND id<>?", (name, uid)):
        raise Bad("name %r is already used by another player" % name)
    vals = {"display_name": name, "name_flag": f.get("name_flag"), "level": f.int("level", 1),
            "base_city_level": f.int("base_city_level", 0), "zone": f.int("zone", 1),
            "download_last_count": f.int("download_last_count", 0), "hacker_reports": f.int("hacker_reports", 0),
            "note": f.get("note")}
    changed = {k: v for k, v in vals.items() if u[k] != v and not (u[k] is None and v == "")}
    if changed:
        db.x("UPDATE users SET " + ",".join("%s=?" % k for k in changed) + " WHERE id=?", list(changed.values()) + [uid])
        if "display_name" in changed:
            game.profile_set(uid, {"displayName": name}, settings.now())
        audit(request, "player.edit", uid, changed)
    return redirect("/admin/players/%d" % uid, msg="saved %d field(s)" % len(changed))


@post("/players/{uid}/ban")
def ban(request: Request, uid: int, f: Form = Depends(form)):
    _user_or_404(uid)
    reason = f.s("reason")
    db.x("UPDATE users SET banned=1, ban_reason=? WHERE id=?", (reason, uid))
    if f.bool("kick"):
        db.x("UPDATE sessions SET active=0 WHERE user_id=?", (uid,))
    audit(request, "player.ban", uid, {"reason": reason})
    return redirect("/admin/players/%d" % uid, msg="player banned")


@post("/players/{uid}/unban")
def unban(request: Request, uid: int, f: Form = Depends(form)):
    _user_or_404(uid)
    db.x("UPDATE users SET banned=0 WHERE id=?", (uid,))
    audit(request, "player.unban", uid)
    return redirect("/admin/players/%d" % uid, msg="player unbanned")


@post("/players/{uid}/kick")
def kick(request: Request, uid: int, f: Form = Depends(form)):
    _user_or_404(uid)
    n = db.q1("SELECT COUNT(*) c FROM sessions WHERE user_id=? AND active=1", (uid,))["c"]
    db.x("UPDATE sessions SET active=0 WHERE user_id=?", (uid,))
    audit(request, "player.kick", uid, {"sessions": n})
    return redirect(back_url(request), msg="deactivated %d session(s) — client gets -996 on its next call" % n)


@post("/players/{uid}/sessions/delete")
def sessions_delete(request: Request, uid: int, f: Form = Depends(form)):
    tok = f.s("token")
    if tok:
        db.x("DELETE FROM sessions WHERE user_id=? AND token=?", (uid, tok))
    else:
        db.x("DELETE FROM sessions WHERE user_id=? AND active=0", (uid,))
    audit(request, "player.sessions.delete", uid, {"token": tok[:8] + "…" if tok else "inactive"})
    return redirect("/admin/players/%d" % uid, msg="session(s) deleted")


@post("/players/{uid}/command")
def command(request: Request, uid: int, f: Form = Depends(form)):
    _user_or_404(uid)
    cmd = f.s("server_command")
    db.x("UPDATE users SET server_command=? WHERE id=?", (cmd, uid))
    audit(request, "player.server_command", uid, cmd)
    return redirect("/admin/players/%d" % uid, msg="server_command set to %r (sent once at next login)" % cmd if cmd
                    else "server_command cleared")


@post("/players/{uid}/delete")
def delete_player(request: Request, uid: int, f: Form = Depends(form)):
    u = _user_or_404(uid)
    if f.s("confirm") != str(uid):
        raise Bad("type the player id to confirm deletion")
    other = other_tables(uid)
    lead = [t for t, c, n in other if c == "leader_id"]
    if lead:
        raise Bad("player is a leader in %s — transfer leadership or delete that row first" % ", ".join(lead))
    with db.tx():
        for t, c, n in other:
            db.x("DELETE FROM %s WHERE %s=?" % (qident(t), qident(c)), (uid,))
        for t, col in (("ranks", "user_id"), ("rank_last", "user_id"), ("rank_likes", "user_id"), ("visits", "target"),
                       ("visits", "from_user"), ("friends", "user_id"), ("friends", "friend_id"),
                       ("friend_requests", "from_id"), ("friend_requests", "to_id"), ("friend_gifts", "to_id"),
                       ("friend_gifts", "from_id"), ("mails", "user_id"), ("mail_claims", "user_id"),
                       ("orders", "user_id"), ("web_grants", "user_id"), ("code_uses", "user_id"), ("oplog", "user_id")):
            if table_exists(t):
                db.x("DELETE FROM %s WHERE %s=?" % (t, col), (uid,))
        db.x("DELETE FROM users WHERE id=?", (uid,))     # sessions/profile/saves/history/marks cascade
    audit(request, "player.delete", uid, {"sdk_id": u["sdk_id"], "name": u["display_name"],
                                          "other_tables": {t: n for t, c, n in other}})
    return redirect("/admin/players", msg="player %d deleted" % uid)


# ------------------------------------------------------------------ profile

@post("/players/{uid}/profile/set")
def profile_set(request: Request, uid: int, f: Form = Depends(form)):
    _user_or_404(uid)
    key = f.s("key")
    if not key:
        raise Bad("key required")
    val = f.get("value")
    game.profile_set(uid, {key: val}, settings.now())
    audit(request, "player.profile.set", uid, {"key": key, "value": val[:2000]})
    return redirect("/admin/players/%d?tab=profile" % uid, msg="profile %s saved" % key)


@post("/players/{uid}/profile/delete")
def profile_delete(request: Request, uid: int, f: Form = Depends(form)):
    key = f.s("key")
    db.x("DELETE FROM profile WHERE user_id=? AND key=?", (uid, key))
    audit(request, "player.profile.delete", uid, {"key": key})
    return redirect("/admin/players/%d?tab=profile" % uid, msg="profile %s reset to default" % key)


# ------------------------------------------------------------------ saves

def _slot(slot):
    if slot not in saves.SLOTS:
        raise Bad("unknown slot %r" % slot)
    return slot


@get("/players/{uid}/save/{slot}")
def save_view(request: Request, uid: int, slot: str, hid: int = 0, q: str = ""):
    u = game.user(uid)
    if u is None or slot not in saves.SLOTS:
        return Response("not found", status_code=404)
    if hid:
        row = db.q1("SELECT id, data, level, updatedat, source FROM save_history WHERE id=? AND user_id=?", (hid, uid))
    else:
        row = db.q1("SELECT data, level, updatedat FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    recs = saves.parse(row["data"]) if row else []
    shown = [r for r in recs if not q or q.lower() in (r["key"] or r["raw"]).lower() or q.lower() in (r["value"] or "").lower()]
    uids = sorted({r["uid"] for r in recs if r["uid"] is not None})
    return render(request, "save_view.html", "Save %s" % slot, u=u, slot=slot, row=row, recs=shown, total=len(recs),
                  q=q, hid=hid, uids=uids, label=saves.SLOT_LABEL[slot])


@get("/players/{uid}/save/{slot}/download")
def save_download(request: Request, uid: int, slot: str, hid: int = 0):
    if slot not in saves.SLOTS:             # also keeps the Content-Disposition file name clean
        return Response("not found", status_code=404)
    if hid:
        row = db.q1("SELECT data, updatedat FROM save_history WHERE id=? AND user_id=?", (hid, uid))
    else:
        row = db.q1("SELECT data, updatedat FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    if row is None:
        return Response("no save", status_code=404)
    name = "save_%d_%s_%s%s.txt" % (uid, slot, row["updatedat"], "_h%d" % hid if hid else "")
    return Response(row["data"], media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % name})


@post("/players/{uid}/save/{slot}/upload")
def save_upload(request: Request, uid: int, slot: str, f: Form = Depends(form)):
    _user_or_404(uid)
    _slot(slot)
    fl = f.file("file")
    blob = fl[1].decode("utf-8-sig", "replace") if fl else f.get("data")
    blob = blob.strip("\r\n")
    if not blob or "###" not in blob:
        raise Bad("empty or invalid save (expected '<uid>@Key###value' records joined by '@@@')")
    if f.bool("rewrite_uid"):
        blob = saves.rewrite_uid(blob, uid)
    lvl = f.s("level") or None
    saves.write(uid, slot, blob, "admin:upload", lvl)
    audit(request, "player.save.upload", uid, {"slot": slot, "size": len(blob), "file": fl[0] if fl else None,
                                                "rewrite_uid": f.bool("rewrite_uid")})
    return redirect("/admin/players/%d?tab=saves" % uid, msg="save %s replaced (%d bytes, %d records)" %
                    (slot, len(blob), len(saves.parse(blob))))


@post("/players/{uid}/save/{slot}/restore")
def save_restore(request: Request, uid: int, slot: str, f: Form = Depends(form)):
    _user_or_404(uid)
    hid = f.int("hid")
    h = db.q1("SELECT * FROM save_history WHERE id=? AND user_id=?", (hid, uid))
    if h is None:
        raise Bad("no such history entry")
    target = _slot(f.s("target") or slot)
    saves.write(uid, target, h["data"], "admin:restore#%d" % hid, h["level"])
    audit(request, "player.save.restore", uid, {"history_id": hid, "from_slot": h["slot"], "slot": target})
    return redirect("/admin/players/%d?tab=saves" % uid, msg="history #%d restored into %s" % (hid, target))


@post("/players/{uid}/save/{slot}/copy")
def save_copy(request: Request, uid: int, slot: str, f: Form = Depends(form)):
    _slot(slot)
    other = [s for s in saves.SLOTS if s != slot][0]
    row = db.q1("SELECT * FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    if row is None:
        raise Bad("slot %s is empty" % slot)
    saves.write(uid, other, row["data"], "admin:copy-from-" + slot, row["level"])
    audit(request, "player.save.copy", uid, {"from": slot, "to": other})
    return redirect("/admin/players/%d?tab=saves" % uid, msg="copied %s → %s" % (slot, other))


@post("/players/{uid}/save/{slot}/delete")
def save_delete(request: Request, uid: int, slot: str, f: Form = Depends(form)):
    _slot(slot)
    db.x("DELETE FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    audit(request, "player.save.delete", uid, {"slot": slot})
    return redirect("/admin/players/%d?tab=saves" % uid, msg="slot %s deleted (history kept)" % slot)


@post("/players/{uid}/save/{slot}/record")
def save_record(request: Request, uid: int, slot: str, f: Form = Depends(form)):
    _slot(slot)
    row = db.q1("SELECT data, level FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    recs = saves.parse(row["data"]) if row else []
    key = f.s("key")
    if not key or "###" in key or "@" in key:
        raise Bad("bad record key")
    value = f.get("value")
    if "@@@" in value:
        raise Bad("value must not contain '@@@'")
    op = f.s("op") or "set"
    idx = f.opt_int("i")
    hit = [r for r in recs if r["key"] == key and (idx is None or r["i"] == idx)]
    if op == "delete":
        if not hit:
            raise Bad("record %s not found" % key)
        recs = [r for r in recs if r not in hit[:1]]
        msg = "record %s deleted" % key
    elif hit:
        old = hit[0]["value"]
        hit[0]["value"] = value
        msg = "record %s updated" % key
        value = {"old": old[:1000], "new": value[:1000]}
    else:
        recs.append({"uid": str(uid), "key": key, "value": value})
        msg = "record %s added" % key
    blob = saves.build(recs)
    saves.write(uid, slot, blob, "admin:record", row["level"] if row else None)
    audit(request, "player.save.record", uid, {"slot": slot, "key": key, "op": op, "value": value})
    return redirect("/admin/players/%d/save/%s?q=%s" % (uid, slot, urllib.parse.quote(f.s("q"), safe="")), msg=msg)


# ------------------------------------------------------------------ marks / oplog

@post("/players/{uid}/marks/set")
def marks_set(request: Request, uid: int, f: Form = Depends(form)):
    key = f.s("key")
    if not key:
        raise Bad("key required")
    now = settings.now()
    cnt = f.int("count", 1)
    db.x("INSERT INTO marks(user_id,key,value,count,first_ts,last_ts) VALUES(?,?,?,?,?,?) "
         "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value, count=excluded.count, last_ts=excluded.last_ts",
         (uid, key, f.get("value"), cnt, now, now))
    audit(request, "player.mark.set", uid, {"key": key, "value": f.get("value"), "count": cnt})
    return redirect("/admin/players/%d?tab=marks" % uid, msg="mark %s saved" % key)


@post("/players/{uid}/marks/delete")
def marks_delete(request: Request, uid: int, f: Form = Depends(form)):
    keys = f.getlist("key")
    pref = f.s("prefix")
    n = 0
    if pref or f.bool("all"):
        n = db.q1("SELECT COUNT(*) c FROM marks WHERE user_id=? AND key LIKE ?", (uid, pref + "%"))["c"]
        db.x("DELETE FROM marks WHERE user_id=? AND key LIKE ?", (uid, pref + "%"))
    for k in keys:
        db.x("DELETE FROM marks WHERE user_id=? AND key=?", (uid, k))
        n += 1
    audit(request, "player.mark.delete", uid, {"keys": keys, "prefix": pref})
    return redirect("/admin/players/%d?tab=marks" % uid, msg="%d mark(s) deleted" % n)


@post("/players/{uid}/oplog/clear")
def oplog_clear(request: Request, uid: int, f: Form = Depends(form)):
    n = db.q1("SELECT COUNT(*) c FROM oplog WHERE user_id=?", (uid,))["c"]
    db.x("DELETE FROM oplog WHERE user_id=?", (uid,))
    audit(request, "player.oplog.clear", uid, {"deleted": n})
    return redirect("/admin/players/%d?tab=oplog" % uid, msg="%d oplog rows deleted" % n)


# ------------------------------------------------------------------ social

@post("/players/{uid}/friends/add")
def friends_add(request: Request, uid: int, f: Form = Depends(form)):
    fid = f.int("friend_id")
    _user_or_404(uid)
    _user_or_404(fid)
    if fid == uid:
        raise Bad("cannot befriend yourself")
    now = settings.now()
    with db.tx():
        db.x("DELETE FROM friend_requests WHERE (from_id=? AND to_id=?) OR (from_id=? AND to_id=?)", (uid, fid, fid, uid))
        db.x("INSERT OR IGNORE INTO friends(user_id,friend_id,since) VALUES(?,?,?)", (uid, fid, now))
        db.x("INSERT OR IGNORE INTO friends(user_id,friend_id,since) VALUES(?,?,?)", (fid, uid, now))
    audit(request, "player.friend.add", uid, {"friend": fid})
    return redirect("/admin/players/%d?tab=social" % uid, msg="now friends with %d" % fid)


@post("/players/{uid}/friends/remove")
def friends_remove(request: Request, uid: int, f: Form = Depends(form)):
    fid = f.int("friend_id")
    db.x("DELETE FROM friends WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)", (uid, fid, fid, uid))
    audit(request, "player.friend.remove", uid, {"friend": fid})
    return redirect("/admin/players/%d?tab=social" % uid, msg="friendship with %d removed" % fid)


@post("/players/{uid}/friend_requests/delete")
def friend_req_delete(request: Request, uid: int, f: Form = Depends(form)):
    a, b = f.int("from_id"), f.int("to_id")
    db.x("DELETE FROM friend_requests WHERE from_id=? AND to_id=?", (a, b))
    audit(request, "player.friend_request.delete", uid, {"from": a, "to": b})
    return redirect("/admin/players/%d?tab=social" % uid, msg="request deleted")


@post("/players/{uid}/friend_gifts/clear")
def friend_gifts_clear(request: Request, uid: int, f: Form = Depends(form)):
    db.x("DELETE FROM friend_gifts WHERE to_id=? OR from_id=?", (uid, uid))
    audit(request, "player.friend_gifts.clear", uid)
    return redirect("/admin/players/%d?tab=social" % uid, msg="friend gifts cleared (daily limit reset)")


# ------------------------------------------------------------------ codes used

@post("/players/{uid}/code_uses/delete")
def code_use_delete(request: Request, uid: int, f: Form = Depends(form)):
    code = f.s("code")
    with db.tx():
        if db.q1("SELECT 1 FROM code_uses WHERE code=? AND user_id=?", (code, uid)):
            db.x("DELETE FROM code_uses WHERE code=? AND user_id=?", (code, uid))
            db.x("UPDATE codes SET uses=MAX(0,uses-1) WHERE code=?", (code,))
    audit(request, "player.code_use.delete", uid, {"code": code})
    return redirect(back_url(request), msg="code %s can be used again by %d" % (code, uid))


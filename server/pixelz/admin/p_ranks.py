"""Leaderboards: boards overview, sorted board view, entry edit/delete, direction + daily-board settings."""
import urllib.parse

from fastapi import Depends, Request

from .. import db, game, settings
from ..handlers import ranks as h_ranks
from .base import Bad, Form, audit, back_url, form, get, paginate, post, redirect, render

KNOWN_BOARDS = ["base_city_level", "season_level_<N>", "b_floor_level_<N>", "ji_xian_time", "ying_jiu_time",
                "instance_time_<dif>_<chapter>", "game_jewel_score", "speed_battle_floor", "kuang_dong_floor", "boss_damage"]


def _board_url(b):
    return "/admin/ranks/board?b=" + urllib.parse.quote(b, safe="")


@get("/ranks")
def ranks(request: Request):
    boards = db.q("SELECT board, COUNT(*) n, MIN(value) mn, MAX(value) mx, MAX(updated) upd FROM ranks GROUP BY board "
                  "ORDER BY board")
    rows = [dict(b, dir=h_ranks.direction(b["board"]), daily=h_ranks.is_daily(b["board"])) for b in boards]
    return render(request, "ranks.html", "Leaderboards", boards=rows, dirs=settings.get("rank_boards") or {},
                  daily=settings.get("daily_rank_boards") or [], known=KNOWN_BOARDS,
                  length_max=settings.get("rank_length_max"))


@get("/ranks/board")
def board(request: Request, b: str, page: int = 1):
    total = db.q1("SELECT COUNT(*) c FROM ranks WHERE board=?", (b,))["c"]
    p = paginate(total, page, 100)
    rows = h_ranks.ordered(b, p["offset"] + p["per"])[p["offset"]:]
    out = []
    for i, r in enumerate(rows):
        u = game.user(r["user_id"])
        likes = db.q1("SELECT likes FROM rank_likes WHERE board=? AND user_id=?", (b, r["user_id"]))
        out.append(dict(r, pos=p["offset"] + i + 1, name=game.display_name(u), exists=u is not None,
                        likes=likes["likes"] if likes else 0))
    last = db.q("SELECT l.*, u.display_name FROM rank_last l LEFT JOIN users u ON u.id=l.user_id WHERE l.board=? "
                "ORDER BY l.rank LIMIT 100", (b,))
    return render(request, "rank_board.html", "Board %s" % b, b=b, rows=out, p=p, last=last,
                  dir=h_ranks.direction(b), daily=h_ranks.is_daily(b))


@post("/ranks/entry")
def entry(request: Request, f: Form = Depends(form)):
    b, uid = f.s("board"), f.int("user_id")
    if not b:
        raise Bad("board required")
    if game.user(uid) is None:
        raise Bad("no such player %d" % uid)
    value = max(-h_ranks.INT32, min(h_ranks.INT32, f.int("value")))
    now = settings.now()
    with db.tx():
        cur = db.q1("SELECT * FROM ranks WHERE board=? AND user_id=?", (b, uid))
        if cur is None:
            db.x("INSERT INTO ranks(board,user_id,value,day,updated) VALUES(?,?,?,?,?)",
                 (b, uid, value, game.utc_day(now), now))
        else:
            db.x("UPDATE ranks SET value=? WHERE board=? AND user_id=?", (value, b, uid))
        if f.has("likes") and f.s("likes") != "":
            db.x("INSERT INTO rank_likes(board,user_id,likes) VALUES(?,?,?) ON CONFLICT(board,user_id) "
                 "DO UPDATE SET likes=excluded.likes", (b, uid, f.int("likes")))
    audit(request, "rank.set", "%s/%d" % (b, uid), {"value": value, "old": cur["value"] if cur else None,
                                                     "likes": f.s("likes") or None})
    return redirect(back_url(request, _board_url(b)), msg="%s: %d = %d" % (b, uid, value))


@post("/ranks/entry/delete")
def entry_delete(request: Request, f: Form = Depends(form)):
    b, uid = f.s("board"), f.int("user_id")
    db.x("DELETE FROM ranks WHERE board=? AND user_id=?", (b, uid))
    audit(request, "rank.delete", "%s/%d" % (b, uid))
    return redirect(back_url(request, _board_url(b)), msg="removed %d from %s" % (uid, b))


@post("/ranks/board/delete")
def board_delete(request: Request, f: Form = Depends(form)):
    b = f.s("board")
    n = db.q1("SELECT COUNT(*) c FROM ranks WHERE board=?", (b,))["c"]
    with db.tx():
        db.x("DELETE FROM ranks WHERE board=?", (b,))
        if f.bool("with_likes"):
            db.x("DELETE FROM rank_likes WHERE board=?", (b,))
            db.x("DELETE FROM rank_last WHERE board=?", (b,))
    audit(request, "rank.board_clear", b, {"entries": n, "with_likes": f.bool("with_likes")})
    return redirect("/admin/ranks", msg="board %s cleared (%d entries)" % (b, n))


@post("/ranks/direction")
def direction(request: Request, f: Form = Depends(form)):
    prefix, d = f.s("prefix"), f.s("dir")
    if not prefix:
        raise Bad("prefix required")
    cfg = dict(settings.get("rank_boards") or {})
    if d == "remove":
        cfg.pop(prefix, None)
    elif d in ("asc", "desc"):
        cfg[prefix] = d
    else:
        raise Bad("dir must be asc, desc or remove")
    settings.set("rank_boards", cfg)
    audit(request, "settings.set", "rank_boards", cfg)
    return redirect("/admin/ranks", msg="direction %s → %s" % (prefix, d))


@post("/ranks/daily")
def daily(request: Request, f: Form = Depends(form)):
    b = f.s("board")
    if not b:
        raise Bad("board required")
    lst = list(settings.get("daily_rank_boards") or [])
    if f.bool("on"):
        if b not in lst:
            lst.append(b)
    else:
        lst = [x for x in lst if x != b]
    settings.set("daily_rank_boards", lst)
    audit(request, "settings.set", "daily_rank_boards", lst)
    return redirect("/admin/ranks", msg="daily boards: %s" % ", ".join(lst))

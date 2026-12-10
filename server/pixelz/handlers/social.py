"""Friends: graph, requests, daily gifts (likes). Spec: docs/api_db/notes/user_social_charge.md.

FriendPlayer (strict, ALL strings): displayName, userid, level (decimal string), flag (never null; "" = none),
lastLoginTime (unix seconds string). Gifts reach the recipient via user.getNotice.friendLike (handled in mail.py).
"""
import random

from .. import db, game, settings
from ..registry import api

db.register_schema("""
CREATE TABLE IF NOT EXISTS friends (
  user_id INTEGER NOT NULL, friend_id INTEGER NOT NULL, since INTEGER, PRIMARY KEY (user_id, friend_id)
);
CREATE TABLE IF NOT EXISTS friend_requests (
  from_id INTEGER NOT NULL, to_id INTEGER NOT NULL, ts INTEGER, PRIMARY KEY (from_id, to_id)
);
CREATE TABLE IF NOT EXISTS friend_gifts (
  id INTEGER PRIMARY KEY, to_id INTEGER NOT NULL, from_id INTEGER NOT NULL, ts INTEGER, delivered INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS friend_gifts_to ON friend_gifts(to_id, delivered);
""")


def friend_player(uid: int) -> dict:
    u = game.user(uid)
    return {"displayName": game.display_name(u), "userid": str(uid), "level": str(game.level_of(u)),
            "flag": game.name_flag(u), "lastLoginTime": str(int(u["last_seen"] or u["last_login"] or 0)) if u else ""}


def friend_count(uid: int) -> int:
    return db.q1("SELECT COUNT(*) c FROM friends WHERE user_id=?", (uid,))["c"]


def _target(ctx):
    t = ctx.p_id("userid")
    return t if t and t != ctx.uid and game.user(t) is not None else None


@api("user.getFriendList", params=["rankCount", "random"])
def get_friend_list(ctx):
    """Friends (random=True: random sample for the map list, rankCount=6)."""
    n = max(1, min(ctx.p_int("rankCount", 50), 200))
    ids = [r["friend_id"] for r in db.q("SELECT friend_id FROM friends WHERE user_id=? ORDER BY since", (ctx.uid,))]
    if ctx.p("random").lower() == "true":
        random.shuffle(ids)
    return {"list": [friend_player(i) for i in ids[:n]]}


@api("user.getFriendRequestList", params=["rankCount"])
def get_requests(ctx):
    """Pending incoming requests (senders)."""
    n = max(1, min(ctx.p_int("rankCount", 50), 200))
    rows = db.q("SELECT from_id FROM friend_requests WHERE to_id=? ORDER BY ts LIMIT ?", (ctx.uid, n))
    return {"list": [friend_player(r["from_id"]) for r in rows]}


@api("user.sendFriendRequest", params=["userid"])
def send_request(ctx):
    """ok:false (JSON bool) only when the target's list is full (client: 对方好友已满)."""
    t = _target(ctx)
    if t is None:
        return {"ok": True}
    cap = int(settings.get("friend_cap"))
    if friend_count(t) >= cap:
        return {"ok": False}
    with db.tx():
        if db.q1("SELECT 1 FROM friends WHERE user_id=? AND friend_id=?", (ctx.uid, t)):
            return {"ok": True}
        if db.q1("SELECT 1 FROM friend_requests WHERE from_id=? AND to_id=?", (t, ctx.uid)):
            _make_friends(ctx.uid, t, ctx.now)      # both asked each other -> friends
            return {"ok": True}
        db.x("INSERT OR REPLACE INTO friend_requests(from_id,to_id,ts) VALUES(?,?,?)", (ctx.uid, t, ctx.now))
    return {"ok": True}


def _make_friends(a, b, now):
    db.x("DELETE FROM friend_requests WHERE (from_id=? AND to_id=?) OR (from_id=? AND to_id=?)", (a, b, b, a))
    db.x("INSERT OR IGNORE INTO friends(user_id,friend_id,since) VALUES(?,?,?)", (a, b, now))
    db.x("INSERT OR IGNORE INTO friends(user_id,friend_id,since) VALUES(?,?,?)", (b, a, now))


@api("user.acceptFriendRequest", params=["userid"])
def accept(ctx):
    """Client is optimistic (response unread): create the mutual friendship if caps allow."""
    t = _target(ctx)
    if t is None:
        return {"ok": True}
    cap = int(settings.get("friend_cap"))
    with db.tx():
        if not db.q1("SELECT 1 FROM friend_requests WHERE from_id=? AND to_id=?", (t, ctx.uid)):
            return {"ok": False}
        if friend_count(ctx.uid) >= cap or friend_count(t) >= cap:
            db.x("DELETE FROM friend_requests WHERE from_id=? AND to_id=?", (t, ctx.uid))
            return {"ok": False}
        _make_friends(ctx.uid, t, ctx.now)
    return {"ok": True}


@api("user.refuseFriendRequest", params=["userid"])
def refuse(ctx):
    t = _target(ctx)
    if t is not None:
        db.x("DELETE FROM friend_requests WHERE from_id=? AND to_id=?", (t, ctx.uid))
    return {"ok": True}


@api("user.deleteFriend", params=["userid"])
def delete_friend(ctx):
    """Synchronous delete (client immediately re-requests getFriendList)."""
    t = _target(ctx)
    if t is not None:
        with db.tx():
            db.x("DELETE FROM friends WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)",
                 (ctx.uid, t, t, ctx.uid))
    return {"ok": True}


@api("user.likeFriend", params=["userid"])
def like_friend(ctx):
    """Daily gift to a friend: sender reward is local; recipient gets it via getNotice.friendLike once."""
    t = _target(ctx)
    if t is not None and db.q1("SELECT 1 FROM friends WHERE user_id=? AND friend_id=?", (ctx.uid, t)):
        day_start = ctx.now - ctx.now % 86400
        if not db.q1("SELECT 1 FROM friend_gifts WHERE to_id=? AND from_id=? AND ts>=?", (t, ctx.uid, day_start)):
            db.x("INSERT INTO friend_gifts(to_id,from_id,ts) VALUES(?,?,?)", (t, ctx.uid, ctx.now))
    return {"ok": True}

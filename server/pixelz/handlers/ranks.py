"""Leaderboards and the social bits attached to them.

user.updateRank / user.getRank / user.like / user.visitPlayer / user.invitePlayer / user.getClosePlayers
Spec: docs/api_db/notes/user_core.md. Board names: base_city_level, season_level_<N>, b_floor_level_<N>,
ji_xian_time, ying_jiu_time, instance_time_<dif>_<chapter>, game_jewel_score, speed_battle_floor,
kuang_dong_floor, boss_damage. The server owns the sort direction (settings.rank_boards); client `revert` is only logged.
"""
from .. import db, game, settings
from ..registry import api

INT32 = 2 ** 31 - 1

db.register_schema("""
CREATE TABLE IF NOT EXISTS ranks (
  board TEXT NOT NULL, user_id INTEGER NOT NULL, value INTEGER NOT NULL, day TEXT, updated INTEGER,
  PRIMARY KEY (board, user_id)
);
CREATE INDEX IF NOT EXISTS ranks_board ON ranks(board, value);
CREATE TABLE IF NOT EXISTS rank_last (            -- previous day's final position on daily boards
  board TEXT NOT NULL, user_id INTEGER NOT NULL, rank INTEGER NOT NULL, day TEXT, PRIMARY KEY (board, user_id)
);
CREATE TABLE IF NOT EXISTS rank_likes (
  board TEXT NOT NULL, user_id INTEGER NOT NULL, likes INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (board, user_id)
);
CREATE TABLE IF NOT EXISTS visits (
  id INTEGER PRIMARY KEY, target INTEGER NOT NULL, from_user INTEGER NOT NULL, from_name TEXT, kind TEXT NOT NULL,
  ts INTEGER, delivered INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS visits_target ON visits(target, delivered);
""")


def direction(board: str) -> str:
    cfg = settings.get("rank_boards") or {}
    best = ""
    for prefix in cfg:
        if board.startswith(prefix) and len(prefix) > len(best):
            best = prefix
    return cfg.get(best, "desc") if best else "desc"


def is_daily(board: str) -> bool:
    return board in (settings.get("daily_rank_boards") or [])


def roll_daily(board: str, now: int):
    """On the first access of a new UTC day: snapshot yesterday's positions into rank_last and clear the board."""
    if not is_daily(board):
        return
    today = game.utc_day(now)
    old = db.q1("SELECT day FROM ranks WHERE board=? AND day<>? LIMIT 1", (board, today))
    if old is None:
        return
    with db.tx():
        # re-check under the write lock: a concurrent request may have rolled the board already (its second
        # snapshot would then overwrite rank_last with today's few rows)
        if db.q1("SELECT 1 FROM ranks WHERE board=? AND day<>? LIMIT 1", (board, today)) is None:
            return
        rows = ordered(board, 10 ** 6, include_today_only=False)
        db.x("DELETE FROM rank_last WHERE board=?", (board,))
        for i, r in enumerate(rows, 1):
            db.x("INSERT INTO rank_last(board,user_id,rank,day) VALUES(?,?,?,?)", (board, r["user_id"], i, r["day"]))
        db.x("DELETE FROM ranks WHERE board=? AND day<>?", (board, today))


def ordered(board: str, limit: int, include_today_only=False):
    order = "ASC" if direction(board) == "asc" else "DESC"
    return db.q("SELECT * FROM ranks WHERE board=? ORDER BY value %s, updated ASC LIMIT ?" % order, (board, limit))


def position(board: str, uid: int):
    r = db.q1("SELECT value, updated FROM ranks WHERE board=? AND user_id=?", (board, uid))
    if r is None:
        return False
    op = "<" if direction(board) == "asc" else ">"
    n = db.q1("SELECT COUNT(*) c FROM ranks WHERE board=? AND (value %s ? OR (value=? AND updated<?))" % op,
              (board, r["value"], r["value"], r["updated"]))["c"]
    return n + 1


def row_json(board: str, r):
    u = game.user(r["user_id"])
    likes = db.q1("SELECT likes FROM rank_likes WHERE board=? AND user_id=?", (board, r["user_id"]))
    return {"rankValue": int(max(-INT32, min(INT32, r["value"]))), "userid": str(r["user_id"]),
            "displayName": game.display_name(u), "like": str(likes["likes"] if likes else 0),
            "nameFlag": game.name_flag(u)}


def pending_visitors(uid: int, kind: str):
    rows = db.q("SELECT * FROM visits WHERE target=? AND kind=? AND delivered=0 ORDER BY id", (uid, kind))
    if rows:
        db.x("UPDATE visits SET delivered=1 WHERE target=? AND kind=? AND delivered=0", (uid, kind))
    return [{"userid": str(r["from_user"]), "displayName": r["from_name"] or ""} for r in rows]


@api("user.updateRank", params=["rankName", "rankValue", "revert"])
def update_rank(ctx):
    """Keep the best value per (board, user). revert=1 (lower is better) is logged; direction comes from settings."""
    board = ctx.p("rankName")
    value = max(-INT32, min(INT32, ctx.p_int("rankValue")))
    if not board:
        return {"ok": False}
    roll_daily(board, ctx.now)
    if ctx.p("revert") and (direction(board) == "asc") != (ctx.p("revert") == "1"):
        ctx.extra["revert_mismatch"] = "%s revert=%s server=%s" % (board, ctx.p("revert"), direction(board))
    better = "<" if direction(board) == "asc" else ">"
    today = game.utc_day(ctx.now)
    with db.tx():
        cur = db.q1("SELECT value FROM ranks WHERE board=? AND user_id=?", (board, ctx.uid))
        if cur is None:
            db.x("INSERT INTO ranks(board,user_id,value,day,updated) VALUES(?,?,?,?,?)",
                 (board, ctx.uid, value, today, ctx.now))
        elif (value < cur["value"]) if better == "<" else (value > cur["value"]):
            db.x("UPDATE ranks SET value=?, day=?, updated=? WHERE board=? AND user_id=?",
                 (value, today, ctx.now, board, ctx.uid))
    return {"ok": True}


@api("user.getRank", params=["rankName", "length"])
def get_rank(ctx):
    """rank[] sorted (RankDataForOnePlayer: strings + int rankValue, like numeric string), myRankNo false|int,
    lastMyRankNo on daily boards, visitors[]/invitees[] delivered once."""
    board = ctx.p("rankName")
    roll_daily(board, ctx.now)
    n = max(1, min(ctx.p_int("length", 20), int(settings.get("rank_length_max"))))
    data = {"myRankNo": position(board, ctx.uid), "rank": [row_json(board, r) for r in ordered(board, n)]}
    if is_daily(board) or board.startswith(("ying_jiu_time", "game_jewel_score", "speed_battle_floor", "boss_damage")):
        last = db.q1("SELECT rank FROM rank_last WHERE board=? AND user_id=?", (board, ctx.uid))
        data["lastMyRankNo"] = int(last["rank"]) if last else False
    with db.tx():
        vis = pending_visitors(ctx.uid, "visit")
        inv = pending_visitors(ctx.uid, "invite")
    if vis:
        data["visitors"] = vis
    if inv:
        data["invitees"] = inv
    return data


@api("user.like", params=["userid", "itemName", "rankName"])
def like(ctx):
    """Like a player on a board (board name arrives as itemName). Reward is granted client-side."""
    target = ctx.p_id("userid")
    board = ctx.p("itemName") or ctx.p("rankName")
    if target and board:
        db.x("INSERT INTO rank_likes(board,user_id,likes) VALUES(?,?,1) "
             "ON CONFLICT(board,user_id) DO UPDATE SET likes=likes+1", (board, target))
    return {"ok": True}


def _visit(ctx, kind):
    target = ctx.p_id("userid")
    if target and target != ctx.uid:
        db.x("INSERT INTO visits(target,from_user,from_name,kind,ts) VALUES(?,?,?,?,?)",
             (target, ctx.uid, ctx.p("displayName") or game.display_name(ctx.user), kind, ctx.now))
    return {"ok": True}


@api("user.visitPlayer", params=["userid", "displayName"])
def visit_player(ctx):
    """Record a shelter visit; shown to the target once as getRank.visitors[]."""
    return _visit(ctx, "visit")


@api("user.invitePlayer", params=["userid", "displayName"])
def invite_player(ctx):
    """Record a fight invite from the map list; shown to the target once as getRank.invitees[]."""
    return _visit(ctx, "invite")


@api("user.getClosePlayers")
def close_players(ctx):
    """Players with a base-city level close to mine; rankValue = their base city level."""
    mine = int(ctx.user["base_city_level"] or 0)
    rows = db.q("SELECT id, base_city_level FROM users WHERE id<>? AND banned=0 "
                "ORDER BY ABS(base_city_level-?), last_seen DESC LIMIT 20", (ctx.uid, mine))
    rank = []
    for r in rows:
        u = game.user(r["id"])
        rank.append({"rankValue": int(r["base_city_level"] or 0), "userid": str(r["id"]),
                     "displayName": game.display_name(u), "like": "0", "nameFlag": game.name_flag(u)})
    pos = db.q1("SELECT COUNT(*) c FROM users WHERE base_city_level>?", (mine,))["c"] + 1
    return {"myRankNo": int(pos), "rank": rank}

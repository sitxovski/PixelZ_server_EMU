"""Guilds (联盟): membership, applications, sign-in / donate / chapter commits, zone ranks and guild bosses.

Spec: docs/api_db/notes/guild.md (all 30 guild.* methods, error codes -10000..-10023, object shapes).
Typing (LitJson): `ok` is a real JSON bool; ints are parsed from ToString() so digit strings are fine (we mirror the live
server: strings, `membercount` as a JSON number in list/rank rows); `iscommander` must be "1"; boss_id "1".."5".
Floats (remaining_hp/boss_hp/percent) are culture-parsed by the client -> HP is kept integral, percent uses '.'
(fine with the culture patch, see docs/client_patches.md).

Guesses (not proven by client code) are marked GUESS below; their numbers live in settings (admin-editable).
"""
import random
import re

from .. import db, game, settings
from ..registry import ApiError, api
from .mail import NOTICE_EXTRA

settings.DEFS.update({
    "guild_create_level": (1, "Min player level (users.level) to create a guild (-10000). Client also charges 80 gold", "int"),
    "guild_capacity_base": (19, "Guild member capacity = base + guild level (live data: total = 19 + level)", "int"),
    "guild_level_exp": ([2000, 4000, 7000, 11000, 16000, 22000, 30000, 40000, 52000, 66000, 82000, 100000, 120000,
                         145000, 175000, 210000, 250000, 300000, 360000],
                        "GUESS: exp needed to go from level N to N+1 (index N-1); max level = len+1. "
                        "`exp` is kept per level (remainder carries over)", "json"),
    "guild_max_applications": (5, "Max pending guild applications per player (-10010)", "int"),
    "guild_impeach_days": (5, "Leader offline >= N days -> members may impeach (client hint: 5天未上线可弹劾)", "int"),
    "guild_commit_cap": (5000, "Sanity cap for client-chosen exp/contribution per sign/donate/chapter call", "int"),
    "guild_chapter_daily_max": (20, "GUESS: max guild.commitGuildChapter per player per day (-10017)", "int"),
    "guild_chapter_step": (5, "GUESS: guild chapter progress (%) added per chapter participation; 100% -> next chapter", "int"),
    "guild_chapter_max": (40, "Number of guild chapters (client UI has 40)", "int"),
    "guild_boss_hp": ({"1": 2000000, "2": 3000000, "3": 4000000, "4": 5000000, "5": 6000000},
                      "GUESS: max HP per boss id (终结者I..V); damage comes from the client fight", "json"),
    "guild_boss_weights": ({"1": 40, "2": 25, "3": 18, "4": 11, "5": 6}, "Spawn weights per boss id", "json"),
    "guild_boss_lifetime": (86400, "GUESS: seconds until a found boss escapes (expire_time)", "int"),
    "guild_boss_times": (3, "GUESS: challenges per player per boss (boss_times)", "int"),
    "guild_boss_daily": (5, "GUESS: boss challenges per player per day (total_times)", "int"),
    "guild_boss_max_alive": (5, "Max alive bosses per guild; finding more does nothing", "int"),
    "guild_boss_keep": (86400, "Killed/escaped bosses stay visible in the list for N seconds", "int"),
})

db.register_schema("""
CREATE TABLE IF NOT EXISTS guilds (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL COLLATE NOCASE UNIQUE, zone INTEGER NOT NULL DEFAULT 1,
  leader_id INTEGER NOT NULL, level INTEGER NOT NULL DEFAULT 1, exp INTEGER NOT NULL DEFAULT 0,
  total_exp INTEGER NOT NULL DEFAULT 0, announcement TEXT NOT NULL DEFAULT '', review INTEGER NOT NULL DEFAULT 0,
  chapter INTEGER NOT NULL DEFAULT 1, chapterschedule INTEGER NOT NULL DEFAULT 0, created INTEGER, updated INTEGER
);
CREATE TABLE IF NOT EXISTS guild_members (
  user_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
  joined INTEGER, contribution INTEGER NOT NULL DEFAULT 0,
  boss_seen INTEGER NOT NULL DEFAULT 0              -- highest guild_bosses.id seen in the boss list (red dot)
);
CREATE INDEX IF NOT EXISTS guild_members_guild ON guild_members(guild_id);
CREATE TABLE IF NOT EXISTS guild_applies (
  user_id INTEGER NOT NULL, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, ts INTEGER,
  PRIMARY KEY (user_id, guild_id)
);
CREATE INDEX IF NOT EXISTS guild_applies_guild ON guild_applies(guild_id);
CREATE TABLE IF NOT EXISTS guild_logs (            -- sign | donate | chapter
  id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, kind TEXT NOT NULL,
  day TEXT NOT NULL, user_id INTEGER, name TEXT, type INTEGER, goodkey TEXT, exp INTEGER, contribution INTEGER, ts INTEGER
);
CREATE INDEX IF NOT EXISTS guild_logs_g ON guild_logs(guild_id, kind, day);
CREATE INDEX IF NOT EXISTS guild_logs_u ON guild_logs(user_id, kind, day);
CREATE TABLE IF NOT EXISTS guild_bosses (
  id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, boss_id TEXT NOT NULL,
  hp INTEGER NOT NULL, max_hp INTEGER NOT NULL, finder_id INTEGER, finder_name TEXT NOT NULL DEFAULT '',
  killer_id INTEGER, killer_name TEXT NOT NULL DEFAULT '', kill_time INTEGER NOT NULL DEFAULT 0,
  expire_time INTEGER NOT NULL, created INTEGER
);
CREATE INDEX IF NOT EXISTS guild_bosses_g ON guild_bosses(guild_id, expire_time);
CREATE TABLE IF NOT EXISTS guild_boss_users (       -- challenges used per player per boss + damage dealt
  boss INTEGER NOT NULL REFERENCES guild_bosses(id) ON DELETE CASCADE, user_id INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0, damage INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (boss, user_id)
);
CREATE TABLE IF NOT EXISTS guild_boss_daily (
  user_id INTEGER NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS guild_boss_logs (        -- type 1 found, 2 killed, 3 damage (percent of max HP)
  id INTEGER PRIMARY KEY, boss INTEGER NOT NULL REFERENCES guild_bosses(id) ON DELETE CASCADE,
  user_id INTEGER, username TEXT, type INTEGER NOT NULL, percent REAL NOT NULL DEFAULT 0, ts INTEGER
);
CREATE INDEX IF NOT EXISTS guild_boss_logs_b ON guild_boss_logs(boss, id);
""")

E_LEVEL, E_NAME_LEN, E_NAME_EXISTS, E_NAME_BAD = -10000, -10001, -10002, -10003
E_GUILD, E_FULL, E_PERM, E_NO_QUICK, E_SYS, E_MAX_APPLY = -10005, -10006, -10007, -10008, -10009, -10010
E_LEADER_QUIT, E_NO_GUILD, E_IMPEACH = -10011, -10012, -10013
E_SIGN_COIN, E_SIGN_GOLD, E_DONATED, E_DAILY = -10014, -10015, -10016, -10017
E_KILLED, E_BOSS_DAILY, E_BOSS_TIMES, E_BOSS, E_ESCAPED = -10019, -10020, -10021, -10022, -10023

RANK_LIMIT = 100
LOG_LIMIT = 50
BOSS_IDS = ("1", "2", "3", "4", "5")       # keys of GuildConst.dictOperateBossData; anything else crashes the client list


# ------------------------------------------------------------------ helpers
def today(ctx) -> str:
    return game.utc_day(ctx.now)


def _sint(v) -> str:
    return str(int(v or 0))


def _fnum(v) -> str:
    """Float without exponent / trailing zeros ('12.5', '3'); '.' decimal (culture-patched client)."""
    s = ("%.2f" % float(v)).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def uname(u) -> str:
    """Name for leader/log fields (empty display names would show as blank)."""
    n = game.display_name(u)
    return n if n else ("Player%d" % u["id"] if u is not None else "")


def capacity(g) -> int:
    return int(settings.get("guild_capacity_base")) + int(g["level"])


def level_table():
    t = settings.get("guild_level_exp") or []
    return [max(1, int(x)) for x in t] or [1000]


def next_level_exp(level: int) -> int:
    t = level_table()
    return t[min(level, len(t)) - 1]


def member_count(gid: int) -> int:
    return db.q1("SELECT COUNT(*) c FROM guild_members WHERE guild_id=?", (gid,))["c"]


def guild_of(uid: int):
    """(member row, guild row) or (None, None)."""
    m = db.q1("SELECT * FROM guild_members WHERE user_id=?", (uid,))
    if m is None:
        return None, None
    g = db.q1("SELECT * FROM guilds WHERE id=?", (m["guild_id"],))
    return (m, g) if g is not None else (None, None)


def need_guild(ctx):
    m, g = guild_of(ctx.uid)
    if g is None:
        raise ApiError(E_NO_GUILD, "not in a guild")
    return m, g


def need_leader(ctx):
    m, g = need_guild(ctx)
    if g["leader_id"] != ctx.uid:
        raise ApiError(E_PERM, "not the leader")
    return m, g


def target_uid(ctx, key="userid"):
    return ctx.p_id(key)


def rank_order_sql():
    return "ORDER BY g.level DESC, g.total_exp DESC, g.chapter DESC, g.chapterschedule DESC, g.id ASC"


def ranked_guilds(zone=None, limit=RANK_LIMIT):
    where, args = ("WHERE g.zone=?", (zone,)) if zone is not None else ("", ())
    return db.q("SELECT g.*, (SELECT COUNT(*) FROM guild_members m WHERE m.guild_id=g.id) AS mc "
                "FROM guilds g %s %s LIMIT ?" % (where, rank_order_sql()), args + (limit,))


def zone_rank(g) -> int:
    """1-based position of the guild in its zone ranking (0 = not in the top RANK_LIMIT)."""
    for i, r in enumerate(ranked_guilds(g["zone"]), 1):
        if r["id"] == g["id"]:
            return i
    return 0


def rank_json(g, zone=False) -> dict:
    """GuildRankData row (live shape: strings except membercount)."""
    lu = game.user(g["leader_id"])
    out = {"guildid": str(g["id"]), "guildname": g["name"], "commandername": uname(lu), "level": _sint(g["level"]),
           "membercount": int(g["mc"] if "mc" in g.keys() else member_count(g["id"])), "chapter": _sint(g["chapter"]),
           "total": str(capacity(g))}
    if zone:
        out["zoneid"] = str(g["zone"])
    return out


def own_guild_json(ctx, m, g) -> dict:
    """GuildData.setUserGuildInfo: key order matters (a missing key aborts the rest)."""
    lu = game.user(g["leader_id"])
    leader = g["leader_id"] == ctx.uid
    applies = db.q1("SELECT COUNT(*) c FROM guild_applies WHERE guild_id=?", (g["id"],))["c"] if leader else 0
    return {"guildid": str(g["id"]), "guildname": g["name"], "commandername": uname(lu), "level": _sint(g["level"]),
            "total": str(capacity(g)), "membercount": str(member_count(g["id"])), "exp": _sint(g["exp"]),
            "announcement": g["announcement"] or "", "next_level_exp": str(next_level_exp(g["level"])),
            "guildapply": str(applies), "rank": str(zone_rank(g)), "commanderid": str(g["leader_id"]),
            "iscommander": "1" if leader else "0", "jointime": _sint(m["joined"]), "review": "1" if g["review"] else "0",
            "chapter": _sint(g["chapter"]), "chapterschedule": _sint(g["chapterschedule"])}


def add_member(uid: int, gid: int, now: int):
    db.x("DELETE FROM guild_applies WHERE user_id=?", (uid,))
    seen = db.q1("SELECT COALESCE(MAX(id),0) m FROM guild_bosses WHERE guild_id=?", (gid,))["m"]
    db.x("INSERT INTO guild_members(user_id,guild_id,joined,contribution,boss_seen) VALUES(?,?,?,0,?)",
         (uid, gid, now, seen))


def add_exp(gid: int, exp: int, now: int):
    """Add guild exp; level up while exp >= next_level_exp (remainder carries; capped at max level)."""
    g = db.q1("SELECT level, exp FROM guilds WHERE id=?", (gid,))
    level, cur = int(g["level"]), int(g["exp"]) + exp
    t = level_table()
    max_level = len(t) + 1
    while level < max_level and cur >= t[level - 1]:
        cur -= t[level - 1]
        level += 1
    if level >= max_level:
        cur = min(cur, t[-1])
    db.x("UPDATE guilds SET level=?, exp=?, total_exp=total_exp+?, updated=? WHERE id=?", (level, cur, exp, now, gid))


def clamp_commit(ctx, key) -> int:
    return max(0, min(ctx.p_int(key, 0), int(settings.get("guild_commit_cap"))))


NAME_BAD = re.compile(r"[\x00-\x1f\x7f<>\"'\\/%&;=`|#@$^*{}\[\]]")


# ------------------------------------------------------------------ guild info / list / create / join
@api("guild.getUserGuildInfo")
def get_user_guild_info(ctx):
    """Own guild object or {} (client then shows the guild list)."""
    m, g = guild_of(ctx.uid)
    return {"guild": own_guild_json(ctx, m, g) if g is not None else {}}


@api("guild.getGuildList")
def get_guild_list(ctx):
    """Guilds of the player's zone in rank order; applystatus = own pending application; full = chapter (GUESS)."""
    mine = {r["guild_id"] for r in db.q("SELECT guild_id FROM guild_applies WHERE user_id=?", (ctx.uid,))}
    out = []
    for g in ranked_guilds(int(ctx.user["zone"] or 1)):
        r = rank_json(g)
        out.append({"guildid": r["guildid"], "guildname": r["guildname"], "commandername": r["commandername"],
                    "level": r["level"], "total": r["total"], "membercount": r["membercount"],
                    "applystatus": 1 if g["id"] in mine else 0, "full": int(g["chapter"])})
    return {"ranks": out}


@api("guild.createGuild", params=["guild_name"])
def create_guild(ctx):
    """New level-1 guild in the player's zone, player = leader. Client charges the 80 gold after ok:true."""
    name = str(ctx.p("guild_name")).strip()
    if game.level_of(ctx.user) < int(settings.get("guild_create_level")):
        raise ApiError(E_LEVEL, "level too low")
    if not 4 <= len(name.encode("utf-8")) <= 16:          # client: Encoding.Default byte length 4..16
        raise ApiError(E_NAME_LEN, "bad name length")
    if NAME_BAD.search(name):
        raise ApiError(E_NAME_BAD, "bad characters")
    with db.tx():
        if db.q1("SELECT 1 FROM guild_members WHERE user_id=?", (ctx.uid,)):
            raise ApiError(E_SYS, "already in a guild")
        if db.q1("SELECT 1 FROM guilds WHERE name=?", (name,)):
            raise ApiError(E_NAME_EXISTS, "name exists")
        gid = db.x("INSERT INTO guilds(name,zone,leader_id,level,exp,announcement,review,chapter,chapterschedule,"
                   "created,updated) VALUES(?,?,?,1,0,'',0,1,0,?,?)",
                   (name, int(ctx.user["zone"] or 1), ctx.uid, ctx.now, ctx.now))
        add_member(ctx.uid, gid, ctx.now)
    ctx.extra["guild"] = gid
    return {"ok": True}


@api("guild.joinGuildQuick")
def join_quick(ctx):
    """Best-ranked non-full auto-accept guild of the player's zone (-10008 if none)."""
    with db.tx():
        if db.q1("SELECT 1 FROM guild_members WHERE user_id=?", (ctx.uid,)):
            raise ApiError(E_SYS, "already in a guild")
        for g in ranked_guilds(int(ctx.user["zone"] or 1), 10 ** 6):
            if not g["review"] and g["mc"] < capacity(g):
                add_member(ctx.uid, g["id"], ctx.now)
                ctx.extra["guild"] = g["id"]
                return {"ok": True}
    raise ApiError(E_NO_QUICK, "no guild to join")


def _guild_param(ctx):
    t = ctx.p_id("guildid")
    g = db.q1("SELECT * FROM guilds WHERE id=?", (t,)) if t else None
    if g is None:
        raise ApiError(E_GUILD, "no such guild")
    return g


@api("guild.applyGuild", params=["guildid"])
def apply_guild(ctx):
    """review=0 -> joined now (type 2); else pending application (type 1)."""
    with db.tx():
        g = _guild_param(ctx)
        if db.q1("SELECT 1 FROM guild_members WHERE user_id=?", (ctx.uid,)):
            raise ApiError(E_SYS, "already in a guild")
        if member_count(g["id"]) >= capacity(g):
            raise ApiError(E_FULL, "guild full")
        if not g["review"]:
            add_member(ctx.uid, g["id"], ctx.now)
            return {"ok": True, "type": 2}
        if not db.q1("SELECT 1 FROM guild_applies WHERE user_id=? AND guild_id=?", (ctx.uid, g["id"])):
            n = db.q1("SELECT COUNT(*) c FROM guild_applies WHERE user_id=?", (ctx.uid,))["c"]
            if n >= int(settings.get("guild_max_applications")):
                raise ApiError(E_MAX_APPLY, "too many applications")
            db.x("INSERT INTO guild_applies(user_id,guild_id,ts) VALUES(?,?,?)", (ctx.uid, g["id"], ctx.now))
    return {"ok": True, "type": 1}


@api("guild.cancelApplyGuild", params=["guildid"])
def cancel_apply(ctx):
    t = ctx.p_id("guildid")
    if t:
        db.x("DELETE FROM guild_applies WHERE user_id=? AND guild_id=?", (ctx.uid, t))
    return {"ok": True}


# ------------------------------------------------------------------ leader: applications / settings
def _applicant(uid):
    u = game.user(uid)
    return {"userid": str(uid), "displayname": game.display_name(u), "flag": game.name_flag(u),
            "level": str(game.level_of(u))}


@api("guild.getGuildApply", params=["guildid"])
def get_guild_apply(ctx):
    """Pending applications of the own guild (leader only)."""
    _, g = need_leader(ctx)
    rows = db.q("SELECT user_id FROM guild_applies WHERE guild_id=? ORDER BY ts", (g["id"],))
    return {"users": [_applicant(r["user_id"]) for r in rows]}


@api("guild.setAutoReview", params=["review"])
def set_auto_review(ctx):
    """review "0" = auto-accept, "1" = applications need approval."""
    _, g = need_leader(ctx)
    db.x("UPDATE guilds SET review=?, updated=? WHERE id=?", (1 if str(ctx.p("review")) == "1" else 0, ctx.now, g["id"]))
    return {"ok": True}


@api("guild.approveGuildApply", params=["userid"])
def approve_apply(ctx):
    t = target_uid(ctx)
    stale = False
    with db.tx():
        _, g = need_leader(ctx)
        if not db.q1("SELECT 1 FROM guild_applies WHERE user_id=? AND guild_id=?", (t, g["id"])):
            raise ApiError(E_GUILD, "no such application")
        if db.q1("SELECT 1 FROM guild_members WHERE user_id=?", (t,)):
            db.x("DELETE FROM guild_applies WHERE user_id=?", (t,))     # raising inside tx would roll this back
            stale = True
        else:
            if member_count(g["id"]) >= capacity(g):
                raise ApiError(E_FULL, "guild full")
            add_member(t, g["id"], ctx.now)
    if stale:
        raise ApiError(E_GUILD, "applicant already joined a guild")
    return {"ok": True}


@api("guild.rejectGuildApply", params=["userid"])
def reject_apply(ctx):
    _, g = need_leader(ctx)
    db.x("DELETE FROM guild_applies WHERE user_id=? AND guild_id=?", (target_uid(ctx), g["id"]))
    return {"ok": True}


# ------------------------------------------------------------------ members
def impeachable(g, now) -> bool:
    lu = game.user(g["leader_id"])
    last = int((lu["last_seen"] or lu["last_login"] or 0) if lu is not None else 0)
    return now - last >= int(settings.get("guild_impeach_days")) * 86400


@api("guild.getGuildMembers", params=["guildid"])
def get_members(ctx):
    """Own guild members (leader first, then contribution). impeach=1 on the leader row when impeachable."""
    m, g = guild_of(ctx.uid)
    if g is None:
        return {"members": []}
    imp = impeachable(g, ctx.now)
    out = []
    for r in db.q("SELECT * FROM guild_members WHERE guild_id=? ORDER BY (user_id=?) DESC, contribution DESC, joined",
                  (g["id"], g["leader_id"])):
        u = game.user(r["user_id"])
        last = int((u["last_seen"] or u["last_login"] or 0) if u is not None else 0)
        out.append({"userid": str(r["user_id"]), "name": game.display_name(u), "flag": game.name_flag(u),
                    "level": str(game.level_of(u)), "updatedat": str(last), "contribution": _sint(r["contribution"]),
                    "impeach": "1" if (r["user_id"] == g["leader_id"] and imp) else "0"})
    return {"members": out}


def _delete_guild(gid):
    db.x("DELETE FROM guilds WHERE id=?", (gid,))       # cascades members/applies/logs/bosses


@api("guild.quitGuild")
def quit_guild(ctx):
    """Leader may only quit as the last member (the guild is then disbanded, GUESS)."""
    with db.tx():
        _, g = need_guild(ctx)
        if g["leader_id"] == ctx.uid:
            if member_count(g["id"]) > 1:
                raise ApiError(E_LEADER_QUIT, "leader must transfer first")
            _delete_guild(g["id"])
            ctx.extra["disbanded"] = g["id"]
        else:
            db.x("DELETE FROM guild_members WHERE user_id=?", (ctx.uid,))
    return {"ok": True}


def _member_of(gid, uid):
    return db.q1("SELECT * FROM guild_members WHERE user_id=? AND guild_id=?", (uid, gid))


@api("guild.kickGuildMember", params=["userid"])
def kick_member(ctx):
    t = target_uid(ctx)
    with db.tx():
        _, g = need_leader(ctx)
        if t == ctx.uid or _member_of(g["id"], t) is None:
            raise ApiError(E_GUILD, "not a member")
        db.x("DELETE FROM guild_members WHERE user_id=?", (t,))
    return {"ok": True}


@api("guild.transferGuild", params=["userid"])
def transfer_guild(ctx):
    t = target_uid(ctx)
    with db.tx():
        _, g = need_leader(ctx)
        if t == ctx.uid or _member_of(g["id"], t) is None:
            raise ApiError(E_PERM, "target not a member")
        db.x("UPDATE guilds SET leader_id=?, updated=? WHERE id=?", (t, ctx.now, g["id"]))
    return {"ok": True}


@api("guild.impeachGuildCommander", params=["userid"])
def impeach(ctx):
    """A member replaces a leader who has been offline >= guild_impeach_days."""
    with db.tx():
        _, g = need_guild(ctx)
        t = target_uid(ctx)
        if g["leader_id"] == ctx.uid or (t and t != g["leader_id"]) or not impeachable(g, ctx.now):
            raise ApiError(E_IMPEACH, "cannot impeach")
        db.x("UPDATE guilds SET leader_id=?, updated=? WHERE id=?", (ctx.uid, ctx.now, g["id"]))
    return {"ok": True}


@api("guild.updateGuildAnnouncement", params=["announcement"])
def update_announcement(ctx):
    _, g = need_leader(ctx)
    db.x("UPDATE guilds SET announcement=?, updated=? WHERE id=?", (str(ctx.p("announcement"))[:300], ctx.now, g["id"]))
    return {"ok": True}


# ------------------------------------------------------------------ sign / donate / chapter (client-chosen amounts)
def _log(kind, g, ctx, typ=0, goodkey="", exp=0, contribution=0):
    db.x("INSERT INTO guild_logs(guild_id,kind,day,user_id,name,type,goodkey,exp,contribution,ts) "
         "VALUES(?,?,?,?,?,?,?,?,?,?)",
         (g["id"], kind, today(ctx), ctx.uid, game.display_name(ctx.user), typ, goodkey, exp, contribution, ctx.now))


def _credit(ctx, g, exp, contribution):
    add_exp(g["id"], exp, ctx.now)
    db.x("UPDATE guild_members SET contribution=contribution+? WHERE user_id=?", (contribution, ctx.uid))


@api("guild.sign", params=["type", "exp", "contribution"])
def sign(ctx):
    """Fire-and-forget. Once per type (1 coin / 2 gold) per day."""
    typ = 2 if str(ctx.p("type")) == "2" else 1
    exp, con = clamp_commit(ctx, "exp"), clamp_commit(ctx, "contribution")
    with db.tx():
        _, g = need_guild(ctx)
        if db.q1("SELECT 1 FROM guild_logs WHERE user_id=? AND kind='sign' AND day=? AND type=?",
                 (ctx.uid, today(ctx), typ)):
            raise ApiError(E_SIGN_GOLD if typ == 2 else E_SIGN_COIN, "already signed")
        _credit(ctx, g, exp, con)
        _log("sign", g, ctx, typ=typ, exp=exp, contribution=con)
    return {"ok": True}


@api("guild.donate", params=["goodkey", "exp", "contribution"])
def donate(ctx):
    """Fire-and-forget. Once per item key per day."""
    key = str(ctx.p("goodkey")).strip()[:64]
    exp, con = clamp_commit(ctx, "exp"), clamp_commit(ctx, "contribution")
    with db.tx():
        _, g = need_guild(ctx)
        if not key or db.q1("SELECT 1 FROM guild_logs WHERE user_id=? AND kind='donate' AND day=? AND goodkey=?",
                            (ctx.uid, today(ctx), key)):
            raise ApiError(E_DONATED, "already donated")
        _credit(ctx, g, exp, con)
        _log("donate", g, ctx, goodkey=key, exp=exp, contribution=con)
    return {"ok": True}


@api("guild.commitGuildChapter", params=["exp", "contribution"])
def commit_chapter(ctx):
    """Fire-and-forget chapter participation: exp/contribution + guild chapter progress (GUESS: fixed step %)."""
    exp, con = clamp_commit(ctx, "exp"), clamp_commit(ctx, "contribution")
    with db.tx():
        _, g = need_guild(ctx)
        n = db.q1("SELECT COUNT(*) c FROM guild_logs WHERE user_id=? AND kind='chapter' AND day=?",
                  (ctx.uid, today(ctx)))["c"]
        if n >= int(settings.get("guild_chapter_daily_max")):
            raise ApiError(E_DAILY, "daily count used up")
        _credit(ctx, g, exp, con)
        _log("chapter", g, ctx, exp=exp, contribution=con)
        chapter, sched = int(g["chapter"]), int(g["chapterschedule"]) + int(settings.get("guild_chapter_step"))
        cmax = int(settings.get("guild_chapter_max"))
        while sched >= 100 and chapter < cmax:
            chapter, sched = chapter + 1, sched - 100
        if chapter >= cmax:
            sched = min(sched, 100)
        db.x("UPDATE guilds SET chapter=?, chapterschedule=? WHERE id=?", (chapter, sched, g["id"]))
    return {"ok": True}


def _logs(ctx, kind):
    _, g = need_guild(ctx)
    return g, db.q("SELECT * FROM guild_logs WHERE guild_id=? AND kind=? AND day=? ORDER BY id DESC LIMIT ?",
                   (g["id"], kind, today(ctx), LOG_LIMIT))


@api("guild.getGuildSignLog")
def get_sign_log(ctx):
    """Today's sign log of the own guild (-10012 without a guild, like live)."""
    _, rows = _logs(ctx, "sign")
    return {"logs": [{"userid": str(r["user_id"]), "name": r["name"] or "", "type": str(r["type"]),
                      "exp": str(r["exp"]), "contribution": str(r["contribution"])} for r in rows]}


@api("guild.getGuildDonateLog")
def get_donate_log(ctx):
    _, rows = _logs(ctx, "donate")
    return {"logs": [{"userid": str(r["user_id"]), "name": r["name"] or "", "goodkey": r["goodkey"] or "",
                      "exp": str(r["exp"]), "contribution": str(r["contribution"])} for r in rows]}


@api("guild.getGuildChapterLog")
def get_chapter_log(ctx):
    _, rows = _logs(ctx, "chapter")
    return {"logs": [{"name": r["name"] or ""} for r in rows]}


# ------------------------------------------------------------------ ranks
@api("guild.getGuildZoneRank")
def get_zone_rank(ctx):
    """Guilds of the player's zone (users.zone), level/exp/chapter order."""
    return {"guilds": [rank_json(g) for g in ranked_guilds(int(ctx.user["zone"] or 1))]}


@api("guild.getGuildBigZoneRank")
def get_big_zone_rank(ctx):
    """All guilds of the server, with zoneid."""
    return {"guilds": [rank_json(g, zone=True) for g in ranked_guilds(None)]}


# ------------------------------------------------------------------ bosses
def _boss_used(boss_id, uid) -> int:
    r = db.q1("SELECT used FROM guild_boss_users WHERE boss=? AND user_id=?", (boss_id, uid))
    return int(r["used"]) if r else 0


def _daily_used(ctx) -> int:
    r = db.q1("SELECT used FROM guild_boss_daily WHERE user_id=? AND day=?", (ctx.uid, today(ctx)))
    return int(r["used"]) if r else 0


def boss_times_left(b, uid) -> int:
    return max(0, int(settings.get("guild_boss_times")) - _boss_used(b["id"], uid))


def daily_left(ctx) -> int:
    return max(0, int(settings.get("guild_boss_daily")) - _daily_used(ctx))


def boss_json(b, uid) -> dict:
    return {"boss_id": b["boss_id"], "cache_id": str(b["id"]), "remaining_hp": str(int(b["hp"])),
            "boss_hp": str(int(b["max_hp"])), "expire_time": str(int(b["expire_time"])),
            "find_username": b["finder_name"] or "", "kill_username": b["killer_name"] or "",
            "kill_time": str(int(b["kill_time"])), "boss_times": str(boss_times_left(b, uid))}


def guild_bosses(gid, now):
    keep = int(settings.get("guild_boss_keep"))
    return db.q("SELECT * FROM guild_bosses WHERE guild_id=? AND "
                "((kill_time=0 AND expire_time>?) OR kill_time>?) "      # alive, escaped or killed recently
                "ORDER BY id DESC LIMIT 30", (gid, now - keep, now - keep))


def alive(b, now) -> bool:
    return int(b["kill_time"]) < 1 and int(b["expire_time"]) > now


def spawn_boss(ctx, g):
    n = db.q1("SELECT COUNT(*) c FROM guild_bosses WHERE guild_id=? AND kill_time=0 AND expire_time>?",
              (g["id"], ctx.now))["c"]
    if n >= int(settings.get("guild_boss_max_alive")):
        return None
    weights = settings.get("guild_boss_weights") or {}
    ids = [i for i in BOSS_IDS if int(weights.get(i, 0)) > 0] or list(BOSS_IDS)
    bid = random.choices(ids, weights=[max(1, int(weights.get(i, 1))) for i in ids])[0]
    hp_cfg = settings.get("guild_boss_hp") or {}
    hp = max(1, int(hp_cfg.get(bid, 1000000)))
    cid = db.x("INSERT INTO guild_bosses(guild_id,boss_id,hp,max_hp,finder_id,finder_name,expire_time,created) "
               "VALUES(?,?,?,?,?,?,?,?)", (g["id"], bid, hp, hp, ctx.uid, uname(ctx.user),
                                           ctx.now + int(settings.get("guild_boss_lifetime")), ctx.now))
    db.x("INSERT INTO guild_boss_logs(boss,user_id,username,type,percent,ts) VALUES(?,?,?,1,0,?)",
         (cid, ctx.uid, uname(ctx.user), ctx.now))
    return cid


@api("guild.getGuildBossList", params=["status"])
def get_boss_list(ctx):
    """status=1: the player just found a boss (spawn one, finder = player). Returns alive + recently ended bosses."""
    m, g = guild_of(ctx.uid)
    if g is None:
        return {"boss": []}                                    # live answer for a player without guild
    with db.tx():
        if str(ctx.p("status")) == "1":
            ctx.extra["spawned"] = spawn_boss(ctx, g)
        db.x("UPDATE guild_members SET boss_seen=(SELECT COALESCE(MAX(id),0) FROM guild_bosses WHERE guild_id=?) "
             "WHERE user_id=?", (g["id"], ctx.uid))
    return {"boss": [boss_json(b, ctx.uid) for b in guild_bosses(g["id"], ctx.now)]}


@api("guild.searchGuildBoss")
def search_boss(ctx):
    """No C# caller (Lua-only, response keys unknown): answer ok + the boss list without spawning (GUESS)."""
    m, g = guild_of(ctx.uid)
    return {"ok": True, "boss": [boss_json(b, ctx.uid) for b in guild_bosses(g["id"], ctx.now)] if g else []}


def _boss_param(ctx, check_state=True):
    _, g = need_guild(ctx)
    t = ctx.p_id("cache_id")
    b = db.q1("SELECT * FROM guild_bosses WHERE id=? AND guild_id=?", (t, g["id"])) if t else None
    if b is None:
        raise ApiError(E_BOSS, "invalid boss")
    if check_state:
        if int(b["kill_time"]) > 0:
            raise ApiError(E_KILLED, "boss killed")
        if int(b["expire_time"]) <= ctx.now:
            raise ApiError(E_ESCAPED, "boss escaped")
    return g, b


@api("guild.getGuildBossInfo", params=["cache_id"])
def get_boss_info(ctx):
    _, b = _boss_param(ctx)
    return {"boss": {"remaining_hp": str(int(b["hp"])), "total_times": str(daily_left(ctx)),
                     "boss_times": str(boss_times_left(b, ctx.uid))}}


@api("guild.getGuildBossLog", params=["cache_id"])
def get_boss_log(ctx):
    _, b = _boss_param(ctx, check_state=False)
    rows = db.q("SELECT * FROM guild_boss_logs WHERE boss=? ORDER BY id DESC LIMIT ?", (b["id"], LOG_LIMIT))
    return {"logs": [{"username": r["username"] or "", "type": str(r["type"]), "percent": _fnum(r["percent"])}
                     for r in rows]}


@api("guild.checkGuildBossChallengeStatus", params=["cache_id"])
def check_challenge(ctx):
    """Validate and consume one challenge (daily + per boss) before the fight (GUESS: consumed here)."""
    with db.tx():
        _, b = _boss_param(ctx)
        if daily_left(ctx) < 1:
            raise ApiError(E_BOSS_DAILY, "daily challenges used up")
        if boss_times_left(b, ctx.uid) < 1:
            raise ApiError(E_BOSS_TIMES, "boss challenges used up")
        db.x("INSERT INTO guild_boss_daily(user_id,day,used) VALUES(?,?,1) "
             "ON CONFLICT(user_id,day) DO UPDATE SET used=used+1", (ctx.uid, today(ctx)))
        db.x("INSERT INTO guild_boss_users(boss,user_id,used,damage) VALUES(?,?,1,0) "
             "ON CONFLICT(boss,user_id) DO UPDATE SET used=used+1", (b["id"], ctx.uid))
    return {"ok": True}


@api("guild.commitGuildBossDamage", params=["cache_id", "damage"])
def commit_boss_damage(ctx):
    """hp -= damage (comma decimals accepted); log type 3 (percent of max HP) and type 2 on the kill."""
    dmg = max(0, int(round(ctx.p_float("damage", 0.0))))
    with db.tx():
        _, b = _boss_param(ctx)
        dmg = min(dmg, int(b["hp"]))
        if dmg <= 0:
            return {"ok": True}
        hp = int(b["hp"]) - dmg
        name = uname(ctx.user)
        db.x("INSERT INTO guild_boss_users(boss,user_id,used,damage) VALUES(?,?,0,?) "
             "ON CONFLICT(boss,user_id) DO UPDATE SET damage=damage+excluded.damage", (b["id"], ctx.uid, dmg))
        db.x("INSERT INTO guild_boss_logs(boss,user_id,username,type,percent,ts) VALUES(?,?,?,3,?,?)",
             (b["id"], ctx.uid, name, dmg * 100.0 / max(1, int(b["max_hp"])), ctx.now))
        if hp <= 0:
            db.x("UPDATE guild_bosses SET hp=0, kill_time=?, killer_id=?, killer_name=? WHERE id=?",
                 (ctx.now, ctx.uid, name, b["id"]))
            db.x("INSERT INTO guild_boss_logs(boss,user_id,username,type,percent,ts) VALUES(?,?,?,2,0,?)",
                 (b["id"], ctx.uid, name, ctx.now))
            ctx.extra["killed"] = b["id"]
        else:
            db.x("UPDATE guild_bosses SET hp=? WHERE id=?", (hp, b["id"]))
    return {"ok": True}


def notice_boss(ctx) -> dict:
    """user.getNotice red dots: boss = an alive boss this player can still challenge today;
    boss_search = a boss was found in the guild since the player last opened the boss list (GUESS for both)."""
    m, g = guild_of(ctx.uid)
    if g is None:
        return {"boss": 0, "boss_search": 0}
    bosses = [b for b in guild_bosses(g["id"], ctx.now) if alive(b, ctx.now)]
    can = daily_left(ctx) > 0 and any(boss_times_left(b, ctx.uid) > 0 for b in bosses)
    new = any(int(b["id"]) > int(m["boss_seen"] or 0) and b["finder_id"] != ctx.uid for b in bosses)
    return {"boss": 1 if can else 0, "boss_search": 1 if new else 0}


NOTICE_EXTRA.append(notice_boss)

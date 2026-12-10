"""Guild mine war (矿脉): ore totals, buffs/debuffs, logs and ranking per guild per fight day.

Spec: docs/api_db/notes/festival_mine.md (mine.*). The four commit calls are fire-and-forget (response ignored).
Fight days are Tue/Thu/Sat (client: ClacUtil.getDayOfWeek on the device-local clock; the server uses UTC +
`mine_tz_hours`). On other days info/log/rank report the last fight day (the client claims the rank reward then)
and commits are ignored (code 0, the client never reads it).
`level` floats come in the device culture ("0,03") -> parsed leniently, stored and sent back with '.'.
"""
import datetime as dt

from .. import db, game, settings
from ..registry import ApiError, api
from .guild import E_GUILD, E_NO_GUILD, guild_of, rank_json, uname

settings.DEFS.update({
    "mine_fight_days": ([2, 4, 6], "Mine war fight days, ISO weekday (1 = Monday). Client UI says Tue/Thu/Sat", "json"),
    "mine_tz_hours": (0, "Hour offset added to UTC to decide the mine fight day", "int"),
    "mine_mineral_cap": (2000, "Sanity cap for one mine.commitMineral delta (5 s flush; sweep sends 102)", "int"),
})

db.register_schema("""
CREATE TABLE IF NOT EXISTS mine_guild_day (
  guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, day TEXT NOT NULL,
  mineral INTEGER NOT NULL DEFAULT 0, updated INTEGER, PRIMARY KEY (guild_id, day)
);
CREATE INDEX IF NOT EXISTS mine_guild_day_d ON mine_guild_day(day, mineral);
CREATE TABLE IF NOT EXISTS mine_member_day (
  guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, day TEXT NOT NULL, user_id INTEGER NOT NULL,
  mineral INTEGER NOT NULL DEFAULT 0, activities INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id, day, user_id)
);
CREATE TABLE IF NOT EXISTS mine_buffs (             -- kind 1 = own buff, 2 = debuff received from another guild
  id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, day TEXT NOT NULL,
  kind INTEGER NOT NULL, type INTEGER NOT NULL, level TEXT NOT NULL, from_user INTEGER, from_guild INTEGER, ts INTEGER
);
CREATE INDEX IF NOT EXISTS mine_buffs_g ON mine_buffs(guild_id, day);
CREATE TABLE IF NOT EXISTS mine_logs (              -- type 0 ore, 1 buff, 2 debuff; guild_id = guild that sees the line
  id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL REFERENCES guilds(id) ON DELETE CASCADE, day TEXT NOT NULL,
  type INTEGER NOT NULL, user_id INTEGER, username TEXT, guildname TEXT, buff INTEGER NOT NULL DEFAULT 0,
  level TEXT NOT NULL DEFAULT '0', mineral INTEGER NOT NULL DEFAULT 0, ts INTEGER
);
CREATE INDEX IF NOT EXISTS mine_logs_g ON mine_logs(guild_id, day, id);
""")

E_CLOSED, E_OWN_DEBUFF = -11000, -11004
LOG_LIMIT = 50
RANK_LIMIT = 100


def fight_day(now: int):
    """(day 'YYYY-MM-DD' of the current or last fight day, open_today). None day if no fight days configured."""
    days = {int(d) for d in (settings.get("mine_fight_days") or [])}
    d = game.utc_datetime(now + int(settings.get("mine_tz_hours") or 0) * 3600).date()
    for back in range(8):
        x = d - dt.timedelta(days=back)
        if x.isoweekday() in days:
            return x.isoformat(), back == 0
    return None, False


def _level(v: float) -> str:
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def guild_mineral(gid, day) -> int:
    r = db.q1("SELECT mineral FROM mine_guild_day WHERE guild_id=? AND day=?", (gid, day))
    return int(r["mineral"]) if r else 0


def mine_rank(gid, day) -> int:
    """1-based rank among guilds with ore on that day; 0 = unranked."""
    if not day:
        return 0
    me = db.q1("SELECT mineral, updated FROM mine_guild_day WHERE guild_id=? AND day=? AND mineral>0", (gid, day))
    if me is None:
        return 0
    n = db.q1("SELECT COUNT(*) c FROM mine_guild_day WHERE day=? AND mineral>0 AND "
              "(mineral>? OR (mineral=? AND (updated<? OR (updated=? AND guild_id<?))))",
              (day, me["mineral"], me["mineral"], me["updated"], me["updated"], gid))["c"]
    return n + 1


def _open_member(ctx):
    """Player's guild + today's fight day, or None when commits must be ignored."""
    m, g = guild_of(ctx.uid)
    if g is None:
        ctx.extra["ignored"] = "no guild"
        return None, None
    day, open_ = fight_day(ctx.now)
    if not open_:
        ctx.extra["ignored"] = "not a fight day"
        return g, None
    return g, day


def _member_row(gid, day, uid):
    db.x("INSERT OR IGNORE INTO mine_member_day(guild_id,day,user_id) VALUES(?,?,?)", (gid, day, uid))


@api("mine.commitActivity")
def commit_activity(ctx):
    """Entering the mine / sweep: participation counter (stats only)."""
    g, day = _open_member(ctx)
    if day:
        with db.tx():
            _member_row(g["id"], day, ctx.uid)
            db.x("UPDATE mine_member_day SET activities=activities+1 WHERE guild_id=? AND day=? AND user_id=?",
                 (g["id"], day, ctx.uid))
    return {}


@api("mine.commitMineral", params=["mineral"])
def commit_mineral(ctx):
    """Ore delta -> guild total of the fight day (+ member share, log type 0)."""
    n = max(0, min(ctx.p_int("mineral", 0), int(settings.get("mine_mineral_cap"))))
    g, day = _open_member(ctx)
    if day and n > 0:
        with db.tx():
            db.x("INSERT INTO mine_guild_day(guild_id,day,mineral,updated) VALUES(?,?,?,?) "
                 "ON CONFLICT(guild_id,day) DO UPDATE SET mineral=mineral+excluded.mineral, updated=excluded.updated",
                 (g["id"], day, n, ctx.now))
            _member_row(g["id"], day, ctx.uid)
            db.x("UPDATE mine_member_day SET mineral=mineral+? WHERE guild_id=? AND day=? AND user_id=?",
                 (n, g["id"], day, ctx.uid))
            db.x("INSERT INTO mine_logs(guild_id,day,type,user_id,username,guildname,mineral,ts) VALUES(?,?,0,?,?,?,?,?)",
                 (g["id"], day, ctx.uid, uname(ctx.user), g["name"], n, ctx.now))
    return {}


@api("mine.commitBuff", params=["buff", "level"])
def commit_buff(ctx):
    """Buff for the own guild (GDE guild_buff_*: type + value); log type 1."""
    typ, lv = ctx.p_int("buff", 0), _level(ctx.p_float("level", 0.0))
    g, day = _open_member(ctx)
    if day and typ:
        with db.tx():
            db.x("INSERT INTO mine_buffs(guild_id,day,kind,type,level,from_user,from_guild,ts) VALUES(?,?,1,?,?,?,?,?)",
                 (g["id"], day, typ, lv, ctx.uid, g["id"], ctx.now))
            db.x("INSERT INTO mine_logs(guild_id,day,type,user_id,username,guildname,buff,level,ts) "
                 "VALUES(?,?,1,?,?,?,?,?,?)", (g["id"], day, ctx.uid, uname(ctx.user), g["name"], typ, lv, ctx.now))
    return {}


@api("mine.commitDebuff", params=["guildid", "buff", "level"])
def commit_debuff(ctx):
    """Debuff on another guild: stored in the target's buff list; log type 2 for both guilds (GUESS: attacker too)."""
    typ, lv = ctx.p_int("buff", 0), _level(ctx.p_float("level", 0.0))
    t = str(ctx.p("guildid")).strip()
    m, g = guild_of(ctx.uid)
    if g is None:
        raise ApiError(E_NO_GUILD, "not in a guild")
    if t == str(g["id"]):
        raise ApiError(E_OWN_DEBUFF, "cannot debuff own guild")
    tid = ctx.p_id("guildid")
    target = db.q1("SELECT * FROM guilds WHERE id=?", (tid,)) if tid else None
    if target is None:
        raise ApiError(E_GUILD, "no such guild")
    day, open_ = fight_day(ctx.now)
    if not open_ or not typ:
        ctx.extra["ignored"] = "not a fight day" if not open_ else "no buff type"
        return {}
    with db.tx():
        db.x("INSERT INTO mine_buffs(guild_id,day,kind,type,level,from_user,from_guild,ts) VALUES(?,?,2,?,?,?,?,?)",
             (target["id"], day, typ, lv, ctx.uid, g["id"], ctx.now))
        for gid in (target["id"], g["id"]):
            db.x("INSERT INTO mine_logs(guild_id,day,type,user_id,username,guildname,buff,level,ts) "
                 "VALUES(?,?,2,?,?,?,?,?,?)", (gid, day, ctx.uid, uname(ctx.user), g["name"], typ, lv, ctx.now))
    ctx.extra["target"] = target["id"]
    return {}


@api("mine.getGuildMineInfo")
def get_mine_info(ctx):
    """mine = {rank, mineral, buff[{name,level}]} for the current (or last) fight day; {} without a guild."""
    m, g = guild_of(ctx.uid)
    if g is None:
        return {"mine": {}}
    day, _ = fight_day(ctx.now)
    if not day:
        return {"mine": {"rank": 0, "mineral": 0, "buff": []}}
    buffs = db.q("SELECT type, level FROM mine_buffs WHERE guild_id=? AND day=? ORDER BY id", (g["id"], day))
    return {"mine": {"rank": mine_rank(g["id"], day), "mineral": guild_mineral(g["id"], day),
                     "buff": [{"name": str(b["type"]), "level": b["level"]} for b in buffs]}}


@api("mine.getGuildMineLog")
def get_mine_log(ctx):
    """Newest first: ore / buff / debuff lines visible to the own guild (all values strings)."""
    m, g = guild_of(ctx.uid)
    day, _ = fight_day(ctx.now)
    if g is None or not day:
        return {"logs": []}
    rows = db.q("SELECT * FROM mine_logs WHERE guild_id=? AND day=? ORDER BY id DESC LIMIT ?", (g["id"], day, LOG_LIMIT))
    return {"logs": [{"userid": str(r["user_id"]), "username": r["username"] or "", "guildname": r["guildname"] or "",
                      "buff": str(r["buff"]), "level": r["level"] or "0", "mineral": str(r["mineral"]),
                      "type": str(r["type"]), "time": str(r["ts"])} for r in rows]}


@api("mine.getGuildMineRank")
def get_mine_rank(ctx):
    """All guilds (also the debuff target list), ore desc for the current/last fight day (ties: earlier first)."""
    day, _ = fight_day(ctx.now)
    rows = db.q("SELECT g.*, (SELECT COUNT(*) FROM guild_members m WHERE m.guild_id=g.id) AS mc, "
                "COALESCE(d.mineral,0) AS ore, d.updated AS ore_ts FROM guilds g "
                "LEFT JOIN mine_guild_day d ON d.guild_id=g.id AND d.day=? "
                "ORDER BY ore DESC, (d.updated IS NULL), d.updated ASC, g.id ASC LIMIT ?",   # same tie-break as mine_rank()
                (day or "", RANK_LIMIT))
    out = []
    for g in rows:
        r = rank_json(g)
        r["mineral"] = int(g["ore"])
        out.append(r)
    m, own = guild_of(ctx.uid)
    if own is not None and all(r["guildid"] != str(own["id"]) for r in out):
        r = rank_json(own)
        r["mineral"] = guild_mineral(own["id"], day) if day else 0
        out.append(r)
    return {"rank": out}

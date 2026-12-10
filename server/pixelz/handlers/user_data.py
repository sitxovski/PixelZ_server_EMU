"""Cloud saves, profile columns, marks, operation log, rollback, ban reports, gift codes.

Spec: docs/api_db/notes/user_core.md (getPlayerBigDataList/getPlayerBigData/savePlayerBigData/savePlayerData/rollback/
operationlog/mark/useVerifyCode/ban/getOtherPlayerData).
"""
import re

from .. import db, game
from ..registry import ApiError, api

SLOTS = ("playerAllData", "playerAllDataByHand")     # auto, manual
HISTORY_KEEP = 30
NAME_BAD = re.compile(r"[|@#&=\r\n\t]")

db.register_schema("""
CREATE TABLE IF NOT EXISTS codes (
  code TEXT PRIMARY KEY, type TEXT NOT NULL DEFAULT '', rewards TEXT NOT NULL DEFAULT '[]',
  max_uses INTEGER NOT NULL DEFAULT 0, uses INTEGER NOT NULL DEFAULT 0,
  start INTEGER, end INTEGER, enabled INTEGER NOT NULL DEFAULT 1, note TEXT, created INTEGER
);
CREATE TABLE IF NOT EXISTS code_uses (
  code TEXT NOT NULL, user_id INTEGER NOT NULL, type TEXT, ts INTEGER, PRIMARY KEY (code, user_id)
);
""")


def _num(s):
    """Non-negative int from a client string, or None ('²'.isdigit() is True but int() rejects it; huge values
    would overflow SQLite)."""
    s = str(s or "").strip()
    return int(s) if 0 < len(s) <= 9 and s.isascii() and s.isdigit() else None


# ------------------------------------------------------------------ cloud saves
@api("user.savePlayerBigData", params=["playerAllData", "playerAllDataByHand", "level"])
def save_big(ctx):
    """Store a save slot verbatim (blob of '<uid>@Key###value' records joined by '@@@'); keep history."""
    keys = [k for k in ctx.p("keys").split("|") if k]
    slot = next((k for k in keys if k in SLOTS), None) or next((k for k in SLOTS if k in ctx.params), None)
    if slot is None:
        raise ApiError(-1, "no save slot in request")
    blob = ctx.params.get(slot, "")
    if not blob or "###" not in blob:
        ctx.extra["rejected"] = "empty/invalid blob"
        return {"ok": False}
    level = ctx.p("level", str(game.level_of(ctx.user)))
    with db.tx():
        db.x("INSERT INTO saves(user_id,slot,data,level,display_name,updatedat) VALUES(?,?,?,?,?,?) "
             "ON CONFLICT(user_id,slot) DO UPDATE SET data=excluded.data, level=excluded.level, "
             "display_name=excluded.display_name, updatedat=excluded.updatedat",
             (ctx.uid, slot, blob, level, game.display_name(ctx.user), ctx.now))
        db.x("INSERT INTO save_history(user_id,slot,data,level,updatedat,source) VALUES(?,?,?,?,?,?)",
             (ctx.uid, slot, blob, level, ctx.now, "client"))
        db.x("DELETE FROM save_history WHERE user_id=? AND slot=? AND id NOT IN (SELECT id FROM save_history "
             "WHERE user_id=? AND slot=? ORDER BY id DESC LIMIT ?)", (ctx.uid, slot, ctx.uid, slot, HISTORY_KEEP))
        if _num(level) is not None:
            db.x("UPDATE users SET level=MAX(level,?) WHERE id=?", (_num(level), ctx.uid))
    return {"ok": True}


@api("user.getPlayerBigDataList")
def big_list(ctx):
    """Save slots for the download dialog: BigDataObj {level:string, displayName, updatedat:long, byhand:int}."""
    rows = db.q("SELECT * FROM saves WHERE user_id=? ORDER BY slot", (ctx.uid,))
    out = [{"level": str(r["level"] or "1"), "updatedat": int(r["updatedat"]),
            "displayName": r["display_name"] or game.display_name(ctx.user),
            "byhand": 1 if r["slot"] == "playerAllDataByHand" else 0} for r in rows]
    out.sort(key=lambda x: x["byhand"])
    return {"list": out}


@api("user.getPlayerBigData")
def big_get(ctx):
    """Return the slot named in keys byte-for-byte. No save -> code != 0 (client: 没有存档记录)."""
    slot = ctx.p("keys")
    if slot not in SLOTS:
        raise ApiError(-1, "unknown slot")
    r = db.q1("SELECT * FROM saves WHERE user_id=? AND slot=?", (ctx.uid, slot))
    if r is None or not r["data"]:
        raise ApiError(-10001, "no save")
    return {"bigdata": r["data"], "bigdataUpdatedat": str(r["updatedat"]), "timerange": "2147483647"}


@api("user.rollback", params=["timestamp", "timerange"])
def rollback(ctx):
    """Client applied a downloaded save (fire-and-forget) — audit only."""
    db.x("INSERT INTO oplog(user_id,key,value,ts) VALUES(?,?,?,?)",
         (ctx.uid, "rollback", "%s|%s" % (ctx.p("timestamp"), ctx.p("timerange")), ctx.now))
    return {"ok": True}


# ------------------------------------------------------------------ profile
@api("user.savePlayerData", params=[
    "level", "BaseCityLevel", "BFloorLevel", "SeasonLevel", "download_last_count", "nameFlag", "displayName",
    "base_info", "equip_list", "weapon_list", "item_about_list_1", "item_about_list_2", "item_about_list_3",
    "item_about_list", "prop_info", "pet_info", "pet_info_2", "follower_info", "bodyTool_info", "skin_info", "s_s_info",
    "player_skin", "kit_info", "ji_jia_list", "wing_info", "eq_break_info"])
def save_player_data(ctx):
    """Store profile columns listed in keys. displayName: unique, else ok:false (client: 名称重复…)."""
    keys = [k for k in ctx.p("keys").split("|") if k]
    vals = {k: ctx.params.get(k, "") for k in keys}
    with db.tx():
        if "displayName" in vals:
            name = vals["displayName"].strip()
            if not name or len(name) > 24 or NAME_BAD.search(name) or name.upper() == "NULL":
                return {"ok": False}
            other = db.q1("SELECT id FROM users WHERE lower(display_name)=lower(?) AND id<>?", (name, ctx.uid))
            if other is not None:
                return {"ok": False}
            db.x("UPDATE users SET display_name=? WHERE id=?", (name, ctx.uid))
            vals["displayName"] = name
        if "nameFlag" in vals:
            db.x("UPDATE users SET name_flag=? WHERE id=?", (vals["nameFlag"], ctx.uid))
        if _num(vals.get("level")) is not None:
            db.x("UPDATE users SET level=? WHERE id=?", (_num(vals["level"]), ctx.uid))
        if _num(vals.get("BaseCityLevel")) is not None:
            db.x("UPDATE users SET base_city_level=? WHERE id=?", (_num(vals["BaseCityLevel"]), ctx.uid))
        dlc = str(vals.get("download_last_count", "")).strip()
        if _num(dlc.lstrip("-")) is not None:
            db.x("UPDATE users SET download_last_count=? WHERE id=?", (0 if dlc.startswith("-") else _num(dlc), ctx.uid))
        game.profile_set(ctx.uid, vals, ctx.now)
    return {"ok": True}


@api("game.getOtherPlayerData", params=["userid"])
def other_player(ctx):
    """Requested profile keys of another player, verbatim strings; defaults for missing (never JSON null)."""
    keys = [k for k in ctx.p("keys").split("|") if k]
    target = ctx.p("userid")
    tu = game.user(ctx.p_id("userid")) if ctx.p_id("userid") else None
    out = {}
    for k in keys:
        if k == "userid":
            out[k] = str(target)
        elif k == "displayName":
            out[k] = game.display_name(tu)
        elif tu is None:
            out[k] = game.PROFILE_DEFAULTS.get(k, "null")
        else:
            out[k] = game.profile_get(tu["id"], k, "null")
    if "item_about_list_1" in out and "item_about_list_2" not in out:
        out["item_about_list_2"] = "end"
    out.setdefault("userid", str(target))
    return out


# ------------------------------------------------------------------ analytics / anti-cheat
@api("user.mark", params=["key", "value"])
def mark(ctx):
    """Progress/analytics marks (tut#N, map#chapter#c_a, map#chapter_dead#c_a)."""
    db.x("INSERT INTO marks(user_id,key,value,count,first_ts,last_ts) VALUES(?,?,?,1,?,?) "
         "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value, count=count+1, last_ts=excluded.last_ts",
         (ctx.uid, ctx.p("key"), ctx.p("value", "1"), ctx.now, ctx.now))
    return {"ok": True}


@api("user.operationlog", params=["key", "value"])
def operation_log(ctx):
    """Audit log: gold/silver deltas, reward_by_charge, hacker reports."""
    db.x("INSERT INTO oplog(user_id,key,value,ts) VALUES(?,?,?,?)", (ctx.uid, ctx.p("key"), ctx.p("value"), ctx.now))
    return {"ok": True}


@api("user.ban")
def ban_report(ctx):
    """Client anti-cheat tripped. Not auto-banned (false positives); counted for the admin."""
    db.x("UPDATE users SET hacker_reports=hacker_reports+1 WHERE id=?", (ctx.uid,))
    db.x("INSERT INTO oplog(user_id,key,value,ts) VALUES(?,?,?,?)", (ctx.uid, "ban_report", "", ctx.now))
    return {"ok": True}


# ------------------------------------------------------------------ gift codes
@api("user.useVerifyCode", params=["code"])
def use_code(ctx):
    """Gift code: ok + rewards[{name,count}] or ok:false + msg used|type_invalid|invalid."""
    code = ctx.p("code").strip()
    with db.tx():
        c = db.q1("SELECT * FROM codes WHERE code=?", (code,))
        if c is None or not c["enabled"] or (c["start"] and ctx.now < c["start"]) or (c["end"] and ctx.now >= c["end"]):
            return {"ok": False, "msg": "invalid"}
        if db.q1("SELECT 1 FROM code_uses WHERE code=? AND user_id=?", (code, ctx.uid)):
            return {"ok": False, "msg": "used"}
        if c["max_uses"] and c["uses"] >= c["max_uses"]:
            return {"ok": False, "msg": "used"}
        if c["type"] and db.q1("SELECT 1 FROM code_uses WHERE user_id=? AND type=?", (ctx.uid, c["type"])):
            return {"ok": False, "msg": "type_invalid"}
        db.x("INSERT INTO code_uses(code,user_id,type,ts) VALUES(?,?,?,?)", (code, ctx.uid, c["type"], ctx.now))
        db.x("UPDATE codes SET uses=uses+1 WHERE code=?", (code,))
    rewards = [{"name": str(r["name"]), "count": int(r["count"])} for r in db.jload(c["rewards"], [])]
    return {"ok": True, "rewards": rewards}

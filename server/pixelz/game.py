"""Shared game-domain helpers (users, profile columns, time)."""
import datetime as dt
import secrets

from . import db, settings

PROFILE_DEFAULTS = {
    # defaults observed for a fresh account on the original server (game.getOtherPlayerData)
    "base_info": "NULL|1|1|0|1,1|0|0|0|0",
    "equip_list": "null|null|null|null|null|null|null",
    "weapon_list": "null|null|null|null",
    "item_about_list_1": "end", "item_about_list_2": "end", "item_about_list_3": "end", "item_about_list": "end",
    "prop_info": "1|0|0|0|0|0|0|0",
    "pet_info": "null", "pet_info_2": "null", "follower_info": "null", "bodyTool_info": "null",
    "skin_info": "0,0,0,0,0,0,0,0,0,0,0,0", "s_s_info": "", "player_skin": "0", "kit_info": "null",
    "ji_jia_list": "null|null|null|null|null|null|null|null", "wing_info": "null",
    "eq_break_info": "0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0",
    "displayName": "",
}


EPOCH = dt.datetime(1970, 1, 1)


def utc_datetime(ts) -> dt.datetime:
    """Naive UTC datetime of a unix time. Not utcfromtimestamp(): deprecated since 3.12 and raises OSError on Windows
    for negative values (possible with a large negative admin time_offset)."""
    return EPOCH + dt.timedelta(seconds=int(ts))


def utc_day(ts: int) -> str:
    return utc_datetime(ts).strftime("%Y-%m-%d")


def new_token() -> str:
    return secrets.token_hex(20)


def user(uid: int):
    return db.q1("SELECT * FROM users WHERE id=?", (uid,))


def profile_get(uid: int, key: str, default=None):
    r = db.q1("SELECT value FROM profile WHERE user_id=? AND key=?", (uid, key))
    if r is not None:
        return r["value"]
    return PROFILE_DEFAULTS.get(key, default)


def profile_set(uid: int, values: dict, now: int):
    for k, v in values.items():
        db.x("INSERT INTO profile(user_id,key,value,updated) VALUES(?,?,?,?) "
             "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
             (uid, k, "" if v is None else str(v), now))


def display_name(u) -> str:
    return (u["display_name"] or "") if u is not None else ""


def level_of(u) -> int:
    return int(u["level"] or 1) if u is not None else 1


def name_flag(u) -> str:
    return (u["name_flag"] or "") if u is not None else ""


def server_zone() -> int:
    return int(settings.get("zone") or 1)

"""Server-controlled game settings (stored as JSON in the `settings` table, editable in the admin UI).

Every key has a default + description here; `get(key)` returns the stored value or the default.
"""
import time

from . import db

# key -> (default, description, kind)   kind: bool|int|str|json|text
DEFS = {
    # ---- server / login gate
    "version_state": ("open", "account.login versionState: open | sleep1 (not open yet) | sleep2 (test ended) | "
                              "sleep3 (maintenance) | close (client outdated) | sleep<...> (opens on day/hour)", "str"),
    "maintenance": (False, "Reject every call except login/version with code -899 (server closed message)", "bool"),
    "time_offset": (0, "Seconds added to the real clock for every time the server reports (test events in the future)", "int"),
    "strict_signature": (False, "Reject requests with a wrong herot1 signature (HTTP 404, like the original). "
                                "Off = accept but log as bad_signature", "bool"),
    "single_session": (True, "A new login invalidates older tokens (old device gets code -996)", "bool"),
    "first_user_id": (7100000, "First id given to new accounts", "int"),
    "zone": (1, "Server zone id sent at login (guild zone ranks use it)", "int"),
    # ---- login flags
    "is_open_rank": (True, "login isOpenRank", "bool"),
    "open_level": (200, "login open_level", "int"),
    "open_b_level": (40, "login open_b_level", "int"),
    "auto_save_sec": (180, "login auto_save_sec (auto cloud backup period, seconds; integer)", "int"),
    "download_per_day": (2, "Cloud save downloads allowed per day (login download_last_count)", "int"),
    "open_ad": ("open", "login open_ad: open | close — shows the rewarded-ad buttons (ads are served by the free_ads hotfix)", "str"),
    "free_iap": (True, "Patched client: every in-app purchase succeeds instantly for free (login pixelz_free_iap). "
                       "Off = normal flow via user.pay / user.pullChargeResult (charge_mode)", "bool"),
    "free_ads": (True, "Patched client: every rewarded ad is skipped and rewarded instantly (login pixelz_free_ads)", "bool"),
    "test_ad": ("false", "login test_ad", "str"),
    "open_mine_status": (True, "login open_mine_status (guild mine war)", "bool"),
    "open_mecha_status": (True, "login open_mecha_status", "bool"),
    "operate": (True, "login operate (also enables Halloween decor)", "bool"),
    "open_christmas_status": (True, "login open_christmas_status (really the wing-list button switch; keep true)", "bool"),
    "material_warehouse": ({"id": "20200717", "start": 1594944000, "end": 1595808000},
                           "Version-update bonus event (21 Active_Chapter stages): id + window (unix s). New id = new event",
                           "json"),
    "android_ad_code": ([], "login android_ad_code", "json"),
    "ios_ad_code": ([], "login ios_ad_code", "json"),
    # ---- seasons (50-day cycle, verified against live seasons 56/57)
    "season": ({"anchor_no": 56, "anchor_st": 1795564800, "length_days": 50, "override": None},
               "Season calendar. override = {seasonNo, seasonST, seasonET, seasonET_T, curWeek} to force", "json"),
    # ---- festive hotfix calendar (Lua hotfix in the patched APK); null = client uses built-in yearly dates
    "festive_calendar": (None, "Windows for christmas/newyear/decor/halloween: {name:[start,end)} unix s; null = client "
                               "built-in yearly calendar", "json"),
    # ---- content
    "login_news": ([], "game.getNewsPublic news[] (raw JSON items shown on the login screen)", "json"),
    "hot_update": ({"enabled": False, "id": 0, "url": ""}, "game.getVersion: {enabled, id, url} -> client downloads the zip "
                                                           "(lua/asset bundles) into persistentDataPath", "json"),
    "friend_cap": (50, "Max friends per player (client UI assumes 50)", "int"),
    "rank_length_max": (100, "Max rows returned by user.getRank", "int"),
    "rank_boards": ({"ji_xian_time": "asc", "ying_jiu_time": "asc", "instance_time_": "asc",
                     "game_jewel_score": "desc", "boss_damage": "desc"},
                    "Sort direction per rank board prefix (asc = lower is better); default desc", "json"),
    "daily_rank_boards": (["boss_damage", "ying_jiu_time", "game_jewel_score"],
                          "Boards that reset daily (00:00 UTC); yesterday's rank -> lastMyRankNo", "json"),
    "charge_mode": ("grant", "user.pullChargeResult when free_iap is off: grant (ok:true, free) | deny (wait for admin approval)", "str"),
}


def get(key):
    row = db.q1("SELECT value FROM settings WHERE key=?", (key,))
    if row is None:
        return DEFS[key][0] if key in DEFS else None
    return db.jload(row["value"], DEFS.get(key, (None,))[0])


def set(key, value):
    db.x("INSERT INTO settings(key,value,updated) VALUES(?,?,?) "
         "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
         (key, db.jdump(value), int(time.time())))


def all_settings():
    out = {}
    for k, (d, desc, kind) in DEFS.items():
        out[k] = {"value": get(k), "default": d, "desc": desc, "kind": kind}
    return out


def now() -> int:
    """Game clock (UTC unix seconds) = real clock + admin time_offset."""
    return int(time.time()) + int(get("time_offset") or 0)

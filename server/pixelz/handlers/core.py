"""account.login, game.getVersion, game.getServerTime, game.getNewsPublic, user.getEvent.

Spec: docs/api_db/notes/core.md, user_core.md (getEvent), notes_time_mechanics.md (seasons).
"""
from .. import db, game, settings
from ..registry import ApiError, api

WEEK = 7 * 86400


def season_pair(now: int):
    """(event, nextEvent) as SeasonResultData: seasonNo string, curWeek int, seasonST/ET/ET_T long."""
    cfg = settings.get("season") or {}
    ov = cfg.get("override")
    L = max(1, int(cfg.get("length_days") or 50)) * 86400
    if ov:
        ev = {"seasonNo": str(ov["seasonNo"]), "curWeek": int(ov.get("curWeek", 1)), "seasonST": int(ov["seasonST"]),
              "seasonET": int(ov["seasonET"]), "seasonET_T": int(ov.get("seasonET_T", int(ov["seasonET"]) - 86400))}
        st = ev["seasonET"]
        nxt = {"seasonNo": str(int(ev["seasonNo"]) + 1), "curWeek": -1, "seasonST": st, "seasonET": st + L,
               "seasonET_T": st + L - 86400}
        return ev, nxt
    n0, st0 = int(cfg.get("anchor_no", 56)), int(cfg.get("anchor_st", 1795564800))
    n = n0 + (now - st0) // L
    st = st0 + (n - n0) * L
    ev = {"seasonNo": str(n), "curWeek": int((now - st) // WEEK + 1), "seasonST": st, "seasonET": st + L,
          "seasonET_T": st + L - 86400}
    nxt = {"seasonNo": str(n + 1), "curWeek": -1, "seasonST": st + L, "seasonET": st + 2 * L,
           "seasonET_T": st + 2 * L - 86400}
    return ev, nxt


def current_season_no(now: int) -> int:
    return int(season_pair(now)[0]["seasonNo"])


@api("game.getVersion", params=["version", "platform", "server"], auth=False)
def get_version(ctx):
    """Resource hot-update check. update!=0 + url -> client downloads the zip into persistentDataPath."""
    hu = settings.get("hot_update") or {}
    if hu.get("enabled") and hu.get("url"):
        return {"update": 1, "id": int(hu.get("id") or 0), "url": hu["url"]}
    return {"update": 0, "id": 0, "url": ""}


@api("game.getServerTime", params=["gold"])
def get_server_time(ctx):
    """Authoritative UTC clock (anti speed-hack, day changes). `gold` = client gold value (logged)."""
    if "gold" in ctx.params:
        ctx.extra["gold"] = ctx.params["gold"]
    return {"time": ctx.now}


@api("game.getNewsPublic", params=["lang"], auth=False)
def get_news_public(ctx):
    """Login-screen news popup: news[] = {title, content} (MainGame_1.uiOpenNews)."""
    items = settings.get("login_news") or []
    out = []
    for it in items:
        if it.get("lang") and it["lang"] != ctx.p("lang"):
            continue
        if it.get("start") and ctx.now < int(it["start"]) or it.get("end") and ctx.now >= int(it["end"]):
            continue
        out.append({"title": str(it.get("title", "")), "content": str(it.get("content", ""))})
    return {"news": out}


def _new_user_id():
    r = db.q1("SELECT MAX(id) AS m FROM users")
    first = int(settings.get("first_user_id"))
    return max(first, (r["m"] or 0) + 1)


@api("account.login", params=["channel", "lang", "sdkId", "platform", "sdkToken", "channelNo"], auth=False)
def login(ctx):
    """Find/create the account by sdkId, issue a session token, return the login config (core.md)."""
    sdk_id = ctx.p("sdkId").strip()
    if not sdk_id:
        raise ApiError(-997, "missing sdkId")
    with db.tx():
        u = db.q1("SELECT * FROM users WHERE sdk_id=?", (sdk_id,))
        if u is None:
            uid = _new_user_id()
            db.x("INSERT INTO users(id,sdk_id,channel,channel_no,platform,lang,created,zone,download_last_count,download_day)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (uid, sdk_id, ctx.p("channel"), ctx.p("channelNo"), ctx.p("platform"), ctx.p("lang"), ctx.now,
                  game.server_zone(), int(settings.get("download_per_day")), game.utc_day(ctx.now)))
            ctx.extra["new_account"] = True
        else:
            uid = u["id"]
        u = game.user(uid)
        if u["banned"]:
            raise ApiError(-995, "banned")
        day = game.utc_day(ctx.now)
        dl = u["download_last_count"]
        if u["download_day"] != day:
            dl = int(settings.get("download_per_day"))
        token = game.new_token()
        if settings.get("single_session"):
            db.x("UPDATE sessions SET active=0 WHERE user_id=?", (uid,))
        db.x("INSERT INTO sessions(token,user_id,created,last_seen,active,ip,device) VALUES(?,?,?,?,1,?,?)",
             (token, uid, ctx.now, ctx.now, ctx.ip, ctx.headers.get("hero-device", "")))
        cmd = u["server_command"] or ""
        db.x("UPDATE users SET last_login=?, last_seen=?, lang=?, platform=?, channel=?, channel_no=?, "
             "download_last_count=?, download_day=?, server_command='' WHERE id=?",
             (ctx.now, ctx.now, ctx.p("lang"), ctx.p("platform"), ctx.p("channel"), ctx.p("channelNo"), dl, day, uid))
    ctx.user = game.user(uid)
    ev, nxt = season_pair(ctx.now)
    mw = settings.get("material_warehouse") or {}
    data = {
        "isOpenRank": bool(settings.get("is_open_rank")),
        "versionState": str(settings.get("version_state")),
        "user": {"id": int(uid)},
        "event": ev, "nextEvent": nxt,
        "zone": int(ctx.user["zone"] or game.server_zone()),
        "access_token": token,
        "download_last_count": int(dl),
        "open_level": int(settings.get("open_level")),
        "android_ad_code": settings.get("android_ad_code") or [],
        "ios_ad_code": settings.get("ios_ad_code") or [],
        "open_ad": str(settings.get("open_ad")),
        "test_ad": str(settings.get("test_ad")),
        "auto_save_sec": int(settings.get("auto_save_sec")),
        "open_b_level": int(settings.get("open_b_level")),
        "server_command": cmd,
        "open_mine_status": bool(settings.get("open_mine_status")),
        "open_mecha_status": bool(settings.get("open_mecha_status")),
        "open_christmas_status": bool(settings.get("open_christmas_status")),
        "material_warehouse_start_time": int(mw.get("start", 0)),
        "material_warehouse_end_time": int(mw.get("end", 0)),
        "material_warehouse_id": int(mw["id"]) if str(mw.get("id", "")).isdigit() else mw.get("id", 0),
        "operate": bool(settings.get("operate")),
    }
    data["pixelz_free_iap"] = bool(settings.get("free_iap"))      # free_iap_ads Lua hotfix in the patched APK
    data["pixelz_free_ads"] = bool(settings.get("free_ads"))
    fc = settings.get("festive_calendar")
    if fc:
        data["festive_calendar"] = fc          # consumed by the festive Lua hotfix in the patched APK
    return data


@api("user.getEvent")
def get_event(ctx):
    """Season info for the pass UI: event / nextEvent (SeasonResultData). data.time is Int32.Parse'd by the client."""
    ev, nxt = season_pair(ctx.now)
    return {"event": ev, "nextEvent": nxt}

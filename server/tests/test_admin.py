"""End-to-end test of the admin UI (/admin) against a RUNNING server: every page + every POST action.

Usage: python -I server/tests/test_admin.py [base_url] [admin_password] [--keep] [--destructive]
       (defaults: http://127.0.0.1:8092/  and env PIXELZ_ADMIN_PASSWORD or "test"; user = PIXELZ_ADMIN_USER or "admin")
Creates its own players through the real game protocol (tools/hero_client.py) and checks that admin actions are
visible to the game API. Exit code 1 on any failure.
Use a throwaway server instance: while it runs, the test changes global settings that real players would see (game
clock, maintenance, festival, season, news...). Every setting it touches is restored at the end, its players, mails,
codes, events and ranks are deleted. --destructive also truncates a real log file (unknown_params.jsonl).
"""
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import zipfile

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hero_client import HeroClient  # noqa: E402
import testlib  # noqa: E402

ARGS = [x for x in sys.argv[1:] if not x.startswith("--")]
BASE = testlib.base_url("http://127.0.0.1:8092/")
PASSWORD = ARGS[1] if len(ARGS) > 1 else os.environ.get("PIXELZ_ADMIN_PASSWORD", "test")
USER = os.environ.get("PIXELZ_ADMIN_USER", "admin")
fails = []
counts = {"get": 0, "post": 0}
LOCAL = [False]          # local DB == tested server's DB (set in main)
# every setting the test changes: snapshotted first, restored at the end
TOUCHED = ("charge_mode", "open_level", "is_open_rank", "open_ad", "android_ad_code", "time_offset", "version_state",
           "maintenance", "login_news", "festive_calendar", "material_warehouse", "season", "rank_boards",
           "daily_rank_boards", "hot_update", "zone")


def check(name, cond, info=""):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(info)[:400]))
    if not cond:
        fails.append(name)
    return cond


web = httpx.Client(base_url=BASE.rstrip("/"), auth=(USER, PASSWORD), follow_redirects=False, timeout=60)
CSRF = None


def page(path, expect=200, contains=None):
    counts["get"] += 1
    r = web.get(path)
    ok = check("GET %s -> %d" % (path, expect), r.status_code == expect, "%s %s" % (r.status_code, r.text[-600:]))
    if ok and contains:
        check("GET %s contains %r" % (path, contains), contains in r.text, r.text[:300])
    return r


def act(path, data=None, files=None, ok=True, follow=True):
    """POST an admin action; expect 303 back to a page without err (ok=True) or with err (ok=False)."""
    counts["post"] += 1
    d = {"_csrf": CSRF}
    d.update(data or {})
    r = web.post(path, data=d, files=files, headers={"Referer": BASE + "admin/"})
    if r.status_code != 303:
        check("POST %s -> 303" % path, False, "%s %s" % (r.status_code, r.text[-800:]))
        return r
    loc = r.headers["location"]
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
    if ok:
        check("POST %s ok" % path, "err" not in q, q.get("err"))
    else:
        check("POST %s rejected" % path, "err" in q, loc)
    if follow:
        f = web.get(loc)
        check("  follow %s -> 200" % loc.split("?")[0], f.status_code == 200, "%s %s" % (f.status_code, f.text[-500:]))
    return r


def setting_raw(key):
    """-> (rowid, raw JSON text) of a stored setting, (None, None) when it is not stored (= default)."""
    r = web.get("/admin/db/settings", params={"col": "key", "op": "eq", "val": key})
    m = re.search(r'/admin/db/settings/row/(\d+)"', r.text)
    if not m:
        return None, None
    p = web.get("/admin/db/settings/row/" + m.group(1)).text
    v = re.search(r'<textarea name="c_value"[^>]*>(.*?)</textarea>', p, re.S)
    return m.group(1), html.unescape(v.group(1)) if v else None


def restore_settings(snap):
    for key, raw in snap.items():
        rid, cur = setting_raw(key)
        if raw is None:
            if rid is not None:
                act("/admin/settings/reset", {"key": key}, follow=False)
        elif rid is None:
            act("/admin/db/settings/insert", {"c_key": key, "c_value": raw, "c_updated": str(int(time.time()))},
                follow=False)
        elif cur != raw:
            act("/admin/db/settings/row/%s/update" % rid, {"c_value": raw}, follow=False)
    check("settings restored", all(setting_raw(k)[1] == v for k, v in snap.items()))


def sql_scalar(q):
    r = web.get("/admin/db/sql", params={"q": q})
    m = re.search(r'<td class="wrap small">(.*?)</td>', r.text, re.S)
    return html.unescape(m.group(1)) if m else None


def gcall(c, m, p=None, with_token=True):
    r = c.call(m, p or {}, with_token=with_token)
    return r.get("response") if isinstance(r.get("response"), dict) else {"_raw": r}


def login(sdk):
    c = HeroClient(base=BASE, lang="ru")
    r = gcall(c, "account.login", {"channel": "leiting", "lang": "ru", "sdkId": sdk, "platform": "android",
                                   "sdkToken": "x", "channelNo": "310001"}, with_token=False)
    if r.get("code") == 0:
        c.token = r["data"]["access_token"]
    return c, r


def main():
    global CSRF
    t = str(int(time.time()))
    # ---------------------------------------------------------------- auth + csrf
    check("no auth -> 401", httpx.get(BASE + "admin/").status_code == 401)
    check("wrong password -> 401", httpx.get(BASE + "admin/", auth=(USER, "nope")).status_code == 401)
    check("static without auth", httpx.get(BASE + "admin/static/admin.css").status_code == 200)
    r = page("/admin/")
    m = re.search(r'name="_csrf" value="([0-9a-f]+)"', r.text)
    if not check("csrf token on page", m is not None):
        return 1
    CSRF = m.group(1)
    r = web.post("/admin/settings/set", data={"key": "zone", "value": "1"})
    check("POST without csrf -> 403", r.status_code == 403, r.status_code)
    r = web.post("/admin/settings/set", data={"key": "zone", "value": "1", "_csrf": "bad"})
    check("POST with bad csrf -> 403", r.status_code == 403, r.status_code)
    check("anti-framing header", web.get("/admin/").headers.get("x-frame-options") == "DENY")
    snap = {k: setting_raw(k)[1] for k in TOUCHED}
    try:
        run(t, snap)
    finally:
        restore_settings(snap)
    print("\n%d GET + %d POST checked" % (counts["get"], counts["post"]))
    print("%d failures" % len(fails) if fails else "ALL OK")
    return 1 if fails else 0


def run(t, snap):
    news_n = len(json.loads(snap["login_news"])) if snap["login_news"] else 0       # keep the server's own news

    # ---------------------------------------------------------------- game traffic: two players
    act("/admin/orders/charge_mode", {"mode": "deny"})          # orders must wait for approval in this test
    a, la = login("adm_a_" + t)
    b, lb = login("adm_b_" + t)
    ua, ub = la["data"]["user"]["id"], lb["data"]["user"]["id"]
    LOCAL[0] = testlib.local_db_has("adm_a_" + t)
    gcall(a, "user.savePlayerData", {"keys": "displayName|level", "displayName": "AdmA" + t[-5:], "level": "7"})
    blob = "%d@Time_For_Reg###06.12.2026 10:56:12@@@%d@Player_cur_exp###7810@@@%d@Gold###500" % (ua, ua, ua)
    gcall(a, "user.savePlayerBigData", {"keys": "playerAllDataByHand|level", "playerAllDataByHand": blob, "level": "7"})
    gcall(a, "user.updateRank", {"rankName": "base_city_level", "rankValue": "9"})
    gcall(b, "user.updateRank", {"rankName": "base_city_level", "rankValue": "4"})
    gcall(a, "user.mark", {"key": "tut#1", "value": "1"})
    gcall(a, "user.mark", {"key": "tut#2", "value": "1"})
    gcall(a, "user.operationlog", {"key": "gold", "value": "+5_100_test"})
    gcall(a, "user.pay", {"orderNo": "ADMTEST" + t, "status": "0", "root_key": "charge_1", "productId": "com.mrxw.p3"})
    gcall(a, "game.adminTestUnknown" + t[-3:])                      # unknown method -> needs attention
    gcall(a, "user.mark", {"key": "x", "value": "1", "weird": "1"})   # unknown params

    # ---------------------------------------------------------------- read-only pages
    for p in ["/admin/", "/admin/requests", "/admin/requests?cat=problems", "/admin/requests?cat=ok&method=user.*",
              "/admin/requests?user=%d" % ua, "/admin/requests?q=Gold&since=2020-01-01T00:00", "/admin/requests?user=abc",
              "/admin/requests/attention", "/admin/requests/attention?days=1", "/admin/audit", "/admin/players",
              "/admin/players?q=AdmA&show=online&sort=level", "/admin/players?show=banned", "/admin/mail",
              "/admin/mail?user=%d&kind=personal&deleted=1" % ua, "/admin/grants", "/admin/grants?show=pending",
              "/admin/orders", "/admin/orders?status=0", "/admin/codes", "/admin/codes?show=active", "/admin/events",
              "/admin/events/new?kind=festival", "/admin/events/new?kind=lottery", "/admin/calendar", "/admin/ranks",
              "/admin/ranks/board?b=base_city_level", "/admin/news", "/admin/items", "/admin/items?q=gold&type=9",
              "/admin/settings", "/admin/hotupdate", "/admin/db", "/admin/db/sql",
              "/admin/db/sql?q=SELECT+id,display_name+FROM+users", "/admin/logs"]:
        page(p)
    page("/admin/players?q=%d" % ua, expect=303)
    r = web.get("/admin/items.json")
    check("items.json", r.status_code == 200 and isinstance(r.json(), list), r.status_code)
    check("items.json has other2", any(i["key"] == "other2" for i in r.json()) or r.json() == [], "")
    r = web.get("/admin/requests.jsonl?cat=unknown_method")
    check("journal jsonl export", r.status_code == 200 and "unknown_method" in r.text, r.text[:200])
    rid = re.search(r'/admin/requests/(\d+)"', web.get("/admin/requests?user=%d" % ua).text).group(1)  # our own
    page("/admin/requests/" + rid)
    page("/admin/requests/999999999", expect=404)
    check("attention lists unknown method", "game.adminTestUnknown" in web.get("/admin/requests/attention").text)
    page("/admin/db/sql?q=DELETE+FROM+users", contains="read-only console")     # read-only console refuses writes
    for q in ("ATTACH DATABASE 'adm_attach_%s.db' AS x" % t, "VACUUM INTO 'adm_vacuum_%s.db'" % t, "PRAGMA query_only=OFF"):
        page("/admin/db/sql?q=" + urllib.parse.quote(q), contains="read-only console")
    page("/admin/db/sql?q=PRAGMA+table_info(users)", contains="display_name")
    for tab in ["account", "profile", "saves", "marks", "oplog", "ranks", "social", "mail", "payments"]:
        page("/admin/players/%d?tab=%s" % (ua, tab))
    page("/admin/players/999999999", expect=404)
    page("/admin/players/%d/save/playerAllDataByHand" % ua, contains="Player_cur_exp")
    page("/admin/players/%d/save/playerAllData" % ua)
    r = web.get("/admin/players/%d/save/playerAllDataByHand/download" % ua)
    check("save download byte-exact", r.status_code == 200 and r.text == blob, r.text[:200])
    for tname in [m.group(1) for m in re.finditer(r'href="/admin/db/([a-z_0-9]+)"', web.get("/admin/db").text)]:
        if tname == "sql":
            continue
        page("/admin/db/" + tname)
    page("/admin/db/users?col=id&op=eq&val=%d" % ua, contains="adm_a_" + t)
    page("/admin/db/users?col=display_name&op=like&val=Adm&order=id&desc=0&per=25")
    page("/admin/db/nope", expect=404)
    page("/admin/logs/unknown_methods.jsonl")
    page("/admin/logs/unknown_methods.jsonl?n=5&q=adminTest")
    check("log download", web.get("/admin/logs/unknown_methods.jsonl/download").status_code == 200)
    page("/admin/logs/nope.jsonl", expect=404)

    # ---------------------------------------------------------------- settings
    act("/admin/settings/set", {"key": "open_level", "value": "150"})
    act("/admin/settings/set", {"key": "is_open_rank", "value": "false"})
    act("/admin/settings/set", {"key": "open_ad", "value": "close"})
    act("/admin/settings/set", {"key": "android_ad_code", "value": '["x"]'})
    act("/admin/settings/set", {"key": "android_ad_code", "value": "{bad json"}, ok=False)
    act("/admin/settings/set", {"key": "open_level", "value": "abc"}, ok=False)
    act("/admin/settings/set", {"key": "no_such_key", "value": "1"}, ok=False)
    lg = login("adm_a_" + t)[1]["data"]
    check("settings visible at login", lg["open_level"] == 150 and lg["isOpenRank"] is False and lg["android_ad_code"] == ["x"], lg)
    for k in ("open_level", "is_open_rank", "open_ad", "android_ad_code"):
        act("/admin/settings/reset", {"key": k})
    a, _ = login("adm_a_" + t)
    act("/admin/settings/time", {"mode": "shift", "shift": "86400"})
    st = gcall(a, "game.getServerTime")["data"]["time"]
    check("time offset applied", abs(st - (time.time() + int(snap["time_offset"] or 0) + 86400)) < 30, st)
    act("/admin/settings/time", {"mode": "target", "target": "2030-01-01T00:00:00"})
    act("/admin/settings/time", {"mode": "offset", "offset": "3600"})
    act("/admin/settings/time", {"mode": "reset"})
    act("/admin/settings/state", {"version_state": "sleep3", "maintenance": "1"})
    check("maintenance -> -899", gcall(a, "user.getNotice").get("code") == -899)
    act("/admin/quick/maintenance", {"on": ""})
    act("/admin/settings/state", {"version_state": "open"})
    check("maintenance off", gcall(a, "user.getNotice").get("code") == 0)

    # ---------------------------------------------------------------- login news
    act("/admin/news/save", {"title": "Hello " + t, "content": "Body", "lang": "", "start": "", "end": ""})
    act("/admin/news/save", {"title": "RU only", "content": "x", "lang": "ru"})
    act("/admin/news/save", {"title": "", "content": ""}, ok=False)
    c0 = HeroClient(base=BASE)
    nw = gcall(c0, "game.getNewsPublic", {"lang": "en"}, with_token=False)["data"]["news"]
    check("news served", any(n["title"] == "Hello " + t for n in nw) and not any(n["title"] == "RU only" for n in nw), nw)
    act("/admin/news/save", {"i": str(news_n), "title": "Hello2 " + t, "content": "Body2", "end": "2000-01-01T00:00"})
    act("/admin/news/move", {"i": str(news_n + 1), "d": "-1"})
    act("/admin/news/delete", {"i": str(news_n)})
    act("/admin/news/delete", {"i": str(news_n)})
    act("/admin/news/delete", {"i": str(news_n + 5)}, ok=False)

    # ---------------------------------------------------------------- players
    act("/admin/players/%d/account" % ua, {"display_name": "Renamed" + t[-5:], "name_flag": "ru", "level": "12",
                                            "base_city_level": "3", "zone": "2", "download_last_count": "5",
                                            "hacker_reports": "0", "note": "vip"})
    act("/admin/players/%d/account" % ub, {"display_name": "Renamed" + t[-5:], "level": "1"}, ok=False)  # dup name
    o = gcall(b, "game.getOtherPlayerData", {"keys": "userid|displayName", "userid": str(ua)})["data"]
    check("rename visible", o["displayName"] == "Renamed" + t[-5:], o)
    act("/admin/players/%d/command" % ua, {"server_command": "mustBackDb"})
    a, lg = login("adm_a_" + t)
    check("server_command delivered once", lg["data"]["server_command"] == "mustBackDb", lg["data"].get("server_command"))
    check("server_command cleared", login("adm_a_" + t)[1]["data"]["server_command"] == "")
    a, _ = login("adm_a_" + t)
    act("/admin/players/%d/kick" % ua)
    check("kick -> -996", gcall(a, "user.getNotice").get("code") == -996)
    act("/admin/players/%d/sessions/delete" % ua)
    act("/admin/players/%d/ban" % ub, {"reason": "test", "kick": "1"})
    check("ban -> login -995", login("adm_b_" + t)[1].get("code") == -995)
    act("/admin/players/%d/unban" % ub)
    b, lb2 = login("adm_b_" + t)
    check("unban -> login ok", lb2.get("code") == 0, lb2)
    a, _ = login("adm_a_" + t)
    act("/admin/players/%d/profile/set" % ua, {"key": "base_info", "value": "X|1|2|3|1,1|0|0|0|0"})
    o = gcall(b, "game.getOtherPlayerData", {"keys": "userid|base_info", "userid": str(ua)})["data"]
    check("profile edit visible", o["base_info"] == "X|1|2|3|1,1|0|0|0|0", o)
    act("/admin/players/%d/profile/delete" % ua, {"key": "base_info"})
    act("/admin/players/%d/profile/set" % ua, {"key": "", "value": "x"}, ok=False)
    # saves
    act("/admin/players/%d/save/playerAllDataByHand/record" % ua, {"key": "Gold", "value": "999999"})
    g = gcall(a, "user.getPlayerBigData", {"keys": "playerAllDataByHand"})["data"]["bigdata"]
    check("save record edit", "%d@Gold###999999" % ua in g and g.count("@@@") == 2, g)
    act("/admin/players/%d/save/playerAllDataByHand/record" % ua, {"key": "NewKey", "value": "1"})
    act("/admin/players/%d/save/playerAllDataByHand/record" % ua, {"key": "NewKey", "op": "delete"})
    act("/admin/players/%d/save/playerAllDataByHand/record" % ua, {"key": "Missing", "op": "delete"}, ok=False)
    act("/admin/players/%d/save/playerAllDataByHand/copy" % ua)
    check("copy to auto slot", gcall(a, "user.getPlayerBigData", {"keys": "playerAllData"}).get("code") == 0)
    other = "123@Foo###bar@@@123@Gold###1"
    act("/admin/players/%d/save/playerAllData/upload" % ua, {"rewrite_uid": "1", "level": "8"},
        files={"file": ("s.txt", other.encode(), "text/plain")})
    g = gcall(a, "user.getPlayerBigData", {"keys": "playerAllData"})["data"]["bigdata"]
    check("upload + uid rewrite", g == "%d@Foo###bar@@@%d@Gold###1" % (ua, ua), g)
    act("/admin/players/%d/save/playerAllData/upload" % ua, {"data": "garbage"}, ok=False)
    act("/admin/players/%d/save/badslot/upload" % ua, {"data": other}, ok=False)
    hist = re.findall(r'save/playerAllDataByHand\?hid=(\d+)', web.get("/admin/players/%d?tab=saves" % ua).text)
    check("history listed", len(hist) >= 2, hist)
    if hist:
        page("/admin/players/%d/save/playerAllDataByHand?hid=%s" % (ua, hist[-1]))
        r = web.get("/admin/players/%d/save/playerAllDataByHand/download?hid=%s" % (ua, hist[-1]))
        check("history download = original upload", r.text == blob, r.text[:100])
        act("/admin/players/%d/save/playerAllDataByHand/restore" % ua, {"hid": hist[-1], "target": "playerAllDataByHand"})
        g = gcall(a, "user.getPlayerBigData", {"keys": "playerAllDataByHand"})["data"]["bigdata"]
        check("restore from history", g == blob, g)
    act("/admin/players/%d/save/playerAllData/delete" % ua)
    check("slot deleted", gcall(a, "user.getPlayerBigData", {"keys": "playerAllData"}).get("code") != 0)
    # marks / oplog
    act("/admin/players/%d/marks/set" % ua, {"key": "tut#9", "value": "1", "count": "2"})
    act("/admin/players/%d/marks/delete" % ua, {"key": ["tut#9", "tut#1"]})
    act("/admin/players/%d/marks/delete" % ua, {"prefix": "tut#"})
    page("/admin/players/%d?tab=marks&mq=tut" % ua)
    page("/admin/players/%d?tab=oplog&mq=gold" % ua, contains="+5_100_test")
    act("/admin/players/%d/oplog/clear" % ua)
    # friends
    act("/admin/players/%d/friends/add" % ua, {"friend_id": str(ub)})
    fl = gcall(a, "user.getFriendList", {"rankCount": "50", "random": "False"})["data"]["list"]
    check("admin friend add", [x["userid"] for x in fl] == [str(ub)], fl)
    act("/admin/players/%d/friends/add" % ua, {"friend_id": str(ua)}, ok=False)
    act("/admin/players/%d/friends/remove" % ua, {"friend_id": str(ub)})
    gcall(b, "user.sendFriendRequest", {"userid": str(ua)})
    act("/admin/players/%d/friend_requests/delete" % ua, {"from_id": str(ub), "to_id": str(ua)})
    check("friend request deleted", gcall(a, "user.getFriendRequestList", {"rankCount": "50"})["data"]["list"] == [])
    act("/admin/players/%d/friend_gifts/clear" % ua)

    # ---------------------------------------------------------------- mail
    rw = '[{"name":"other2","count":100},{"name":"material12","count":5}]'
    act("/admin/mail/send", {"target": "player", "user_ids": str(ua), "title": "Gift " + t, "content": "c",
                             "title_ru": "Подарок " + t, "content_ru": "к", "rewards": rw, "re_order": ""})
    act("/admin/mail/send", {"target": "broadcast", "title": "All " + t, "content": "x", "rewards": "[]",
                             "start": "2000-01-01T00:00", "end": "2099-01-01T00:00:00"})
    act("/admin/mail/send", {"target": "player", "user_ids": "999999999", "title": "x", "rewards": "[]"}, ok=False)
    act("/admin/mail/send", {"target": "player", "user_ids": str(ua), "title": "x",
                             "rewards": '[{"name":"other2","count":0}]'}, ok=False)
    act("/admin/mail/send", {"target": "player", "user_ids": str(ua), "title": "", "content": ""}, ok=False)
    news = gcall(a, "user.getNews", {"lang": "ru"})["data"]["news"]
    mine = [n for n in news if n["title"] == "Подарок " + t]
    check("mail delivered (ru i18n)", len(mine) == 1 and mine[0]["rewards"] == [{"name": "other2", "count": 100},
                                                                                 {"name": "material12", "count": 5}], news)
    bc = [n["id"] for n in gcall(b, "user.getNews", {"lang": "en"})["data"]["news"] if n["title"] == "All " + t]
    check("broadcast delivered", len(bc) == 1, bc)
    for x in bc:                                   # every real player would see it: remove at once
        act("/admin/mail/%d/purge" % x, follow=False)
    mid = mine[0]["id"] if mine else 0
    check("claim", gcall(a, "user.claimMail", {"keys": "mailId", "mailId": str(mid)}).get("code") == 0)
    page("/admin/mail/%d" % mid, contains="Подарок")
    act("/admin/mail/%d/claims/delete" % mid, {"user_id": str(ua)})
    check("claim again after reset", gcall(a, "user.claimMail", {"keys": "mailId", "mailId": str(mid)}).get("code") == 0)
    act("/admin/mail/%d/claims/delete" % mid)
    act("/admin/mail/%d/edit" % mid, {"title": "Edited", "content": "c", "rewards": rw, "re_order": "charge_1",
                                       "title_ru": "Изменено"})
    n = [x for x in gcall(a, "user.getNews", {"lang": "ru"})["data"]["news"] if x["id"] == mid]
    check("mail edit + reOrder", n and n[0]["title"] == "Изменено" and n[0]["reOrder"] == "charge_1", n)
    act("/admin/mail/%d/delete" % mid)
    check("mail hidden", not any(x["id"] == mid for x in gcall(a, "user.getNews", {"lang": "ru"})["data"]["news"]))
    act("/admin/mail/%d/restore" % mid)
    act("/admin/mail/%d/purge" % mid)
    page("/admin/mail/%d" % mid, expect=404)

    # ---------------------------------------------------------------- grants / orders
    act("/admin/grants/give", {"user_ids": "%d,%d" % (ua, ub), "root_key": "card", "point": "250"})
    act("/admin/grants/give", {"user_id": str(ua), "root_key": "charge_16"})
    act("/admin/grants/give", {"user_id": str(ua), "root_key": "card", "point": "0"}, ok=False)
    act("/admin/grants/give", {"user_id": str(ua), "root_key": "charge_99"}, ok=False)
    wl = gcall(a, "user.pullWebChargeResult")["data"]["list"]
    check("grants delivered", sorted((x["rootkey"], x["point"]) for x in wl) == [("card", "250"), ("charge_16", "0")], wl)
    gcall(a, "user.confirmWebChargeResult", {"success": ",".join(x["orderno"] for x in wl)})
    gid = re.search(r"/admin/grants/(\d+)/redeliver", web.get("/admin/grants?user=%d" % ua).text)
    if check("delivered grant listed", gid is not None):
        act("/admin/grants/%s/redeliver" % gid.group(1))
        check("redeliver", len(gcall(a, "user.pullWebChargeResult")["data"]["list"]) == 1)
        act("/admin/grants/%s/delete" % gid.group(1))
    no = "ADMTEST" + t
    check("order pending (deny)", gcall(a, "user.pullChargeResult", {"orderNo": no})["data"]["ok"] is False)
    act("/admin/orders/status", {"order_no": no, "status": "1"})
    check("order approved -> ok once", gcall(a, "user.pullChargeResult", {"orderNo": no})["data"]["ok"] is True
          and gcall(a, "user.pullChargeResult", {"orderNo": no})["data"]["ok"] is False)
    act("/admin/orders/status", {"order_no": no, "status": "3"})
    act("/admin/orders/status", {"order_no": "nope", "status": "1"}, ok=False)
    act("/admin/orders/status", {"order_no": no, "status": "77"}, ok=False)
    gcall(a, "user.pay", {"orderNo": "ADMTEST2" + t, "status": "0", "root_key": "charge_2"})
    others = sql_scalar("SELECT COUNT(*) FROM orders WHERE status=0 AND order_no<>'ADMTEST2%s'" % t)
    if others == "0":
        act("/admin/orders/approve_all")
    else:                                          # never approve real players' pending orders
        print("SKIP approve_all: %s other pending order(s) on this server" % others)
    act("/admin/orders/charge_mode", {"mode": "grant"})
    act("/admin/orders/charge_mode", {"mode": "deny"})
    act("/admin/orders/charge_mode", {"mode": "x"}, ok=False)
    act("/admin/settings/reset", {"key": "charge_mode"})
    act("/admin/orders/delete", {"order_no": "ADMTEST2" + t})

    # ---------------------------------------------------------------- codes
    act("/admin/codes/create", {"mode": "single", "code": "ADM" + t, "type": "admtest", "max_uses": "0",
                                "rewards": '[{"name":"other2","count":50}]', "enabled": "1"})
    act("/admin/codes/create", {"mode": "single", "code": "ADM" + t, "rewards": '[{"name":"other2","count":50}]'},
        ok=False)
    act("/admin/codes/create", {"mode": "single", "code": "NOREW" + t, "rewards": "[]"}, ok=False)
    cr = gcall(a, "user.useVerifyCode", {"keys": "code", "code": "ADM" + t})["data"]
    check("code works", cr.get("ok") is True and cr["rewards"] == [{"name": "other2", "count": 50}], cr)
    page("/admin/codes/view?code=ADM" + t, contains=str(ua))
    page("/admin/codes/view?code=nope", expect=404)
    act("/admin/players/%d/code_uses/delete" % ua, {"code": "ADM" + t})
    check("code usable again", gcall(a, "user.useVerifyCode", {"keys": "code", "code": "ADM" + t})["data"]["ok"] is True)
    act("/admin/codes/edit", {"code": "ADM" + t, "type": "", "max_uses": "5", "rewards": '[{"name":"other56","count":3}]',
                              "start": "", "end": "2000-01-01T00:00"})
    check("disabled-by-window code invalid",
          gcall(b, "user.useVerifyCode", {"keys": "code", "code": "ADM" + t})["data"].get("msg") == "invalid")
    act("/admin/codes/create", {"mode": "bulk", "count": "5", "length": "8", "prefix": "B" + t[-4:], "note": "bulk" + t,
                                "rewards": '[{"name":"other2","count":1}]', "max_uses": "1", "enabled": "1"})
    r = web.get("/admin/codes/export?q=bulk" + t)
    codes = r.text.split()
    check("bulk export 5 codes", r.status_code == 200 and len(codes) == 5 and all(c.startswith("B" + t[-4:]) for c in codes), codes)
    if codes:
        check("bulk code works", gcall(b, "user.useVerifyCode", {"keys": "code", "code": codes[0]})["data"]["ok"] is True)
    act("/admin/codes/bulk", {"code": codes[:2], "op": "disable"})
    act("/admin/codes/bulk", {"code": codes[:2], "op": "enable"})
    act("/admin/codes/bulk", {"code": codes[:1], "op": "reset"})
    act("/admin/codes/bulk", {"code": codes + ["ADM" + t], "op": "delete"})
    act("/admin/codes/bulk", {"op": "delete"}, ok=False)

    # ---------------------------------------------------------------- events
    now = int(time.time())
    payload = ('{"gifts":[{"key":"g1","date":"12.6","rewards":[{"name":"other56","count":"50"}]}],'
               '"recharges":[{"key":"r1","charge":"charge_1","amount":"1","rewards":[{"name":"other57","count":"5"}]}],'
               '"tasks":{"tasks":"1,2,99"}}')
    r = web.post("/admin/events/preview", data={"_csrf": CSRF, "kind": "festival", "title": "Prev", "startat": str(now - 60),
                                                 "endat": str(now + 3600), "payload": payload, "enabled": "1"})
    check("event preview 200 + warning", r.status_code == 200 and "99" in r.text and "only 1..20" in r.text, r.text[-300:])
    counts["post"] += 1
    r = act("/admin/events/save", {"kind": "festival", "title": "AdmFest" + t, "startat": str(now - 60),
                                   "endat": str(now + 3600), "payload": payload, "enabled": "1"})
    eid = re.search(r"/admin/events/(\d+)", r.headers.get("location", ""))
    fe = gcall(a, "game.getFestival")["data"]
    check("festival served", fe.get("title") == "AdmFest" + t and fe["tasks"] == {"tasks": "1,2"}, fe)
    act("/admin/events/save", {"kind": "festival", "title": "", "startat": str(now), "endat": str(now + 10),
                               "payload": "{}"}, ok=False)
    act("/admin/events/save", {"kind": "festival", "title": "x", "startat": str(now), "endat": str(now + 10),
                               "payload": "{bad"}, ok=False)
    act("/admin/events/save", {"kind": "festival", "title": "x", "startat": str(now + 10), "endat": str(now)}, ok=False)
    act("/admin/events/save", {"kind": "nope", "title": "x"}, ok=False)
    if eid:
        eid = eid.group(1)
        page("/admin/events/" + eid, contains="AdmFest" + t)
        act("/admin/events/%s/toggle" % eid)
        check("disabled festival hidden", gcall(a, "game.getFestival")["data"].get("title") != "AdmFest" + t)
        act("/admin/events/%s/toggle" % eid)
        r = act("/admin/events/%s/duplicate" % eid)
        dup = re.search(r"/admin/events/(\d+)", r.headers.get("location", ""))
        if dup:
            act("/admin/events/%s/delete" % dup.group(1))
        act("/admin/events/save", {"id": eid, "kind": "festival", "title": "AdmFest2" + t, "startat": "",
                                   "endat": ""}, ok=False)
        act("/admin/events/%s/delete" % eid)
    page("/admin/events/999999", expect=404)
    lot = ('{"equipmentes":[{"key":"d1","rewards":[{"name":"other32","count":"1"}]}],'
           '"rebates":[{"key":"f1","amount":"10","rewards":[{"name":"other2","count":"50"}]}]}')
    r = act("/admin/events/save", {"kind": "lottery", "title": "AdmLot" + t, "lottery_id": "L" + t,
                                   "startat": str(now - 30), "endat": str(now + 3600), "payload": lot,
                                   "enabled": "1"})
    lo = gcall(a, "game.getLottery")["data"]
    check("lottery served", lo.get("id") == "L" + t and lo["rebates"][0]["amount"] == "10", lo)
    lid = re.search(r"/admin/events/(\d+)", r.headers.get("location", ""))
    if lid:
        act("/admin/events/%s/delete" % lid.group(1))

    # ---------------------------------------------------------------- calendar / seasons
    act("/admin/calendar/festive", {"christmas_start": "2026-12-23T00:00", "christmas_end": "2026-12-28T00:00"})
    fc = login("adm_a_" + t)[1]["data"].get("festive_calendar")
    check("festive calendar in login", fc and fc["christmas"][0] == 1797984000 and fc["halloween"] == [0, 0], fc)
    act("/admin/calendar/festive", {"christmas_start": "2026-12-23T00:00", "christmas_end": ""}, ok=False)
    act("/admin/calendar/festive", {"use_defaults": "1"})
    check("festive defaults -> absent", "festive_calendar" not in login("adm_a_" + t)[1]["data"])
    act("/admin/calendar/warehouse", {"id": "20261206", "start": "2026-12-06T00:00", "end": "2026-12-13T00:00"})
    lg = login("adm_a_" + t)[1]["data"]
    check("warehouse in login", lg["material_warehouse_id"] == 20261206 and lg["material_warehouse_start_time"] == 1796515200, lg)
    act("/admin/calendar/warehouse", {"id": "", "start": "", "end": ""}, ok=False)
    act("/admin/settings/reset", {"key": "material_warehouse"})
    act("/admin/calendar/season", {"anchor_no": "56", "anchor_st": "1795564800", "length_days": "50", "override_on": "1",
                                   "ov_no": "99", "ov_week": "2", "ov_st": "2026-12-01T00:00", "ov_et": "2027-01-20T00:00"})
    a, lg = login("adm_a_" + t)
    check("season override", lg["data"]["event"]["seasonNo"] == "99" and lg["data"]["nextEvent"]["seasonNo"] == "100", lg["data"]["event"])
    act("/admin/calendar/season", {"anchor_no": "56", "anchor_st": "1795564800", "length_days": "50"})
    act("/admin/calendar/season", {"anchor_no": "56", "anchor_st": "", "length_days": "50"}, ok=False)
    act("/admin/settings/reset", {"key": "season"})
    page("/admin/calendar")

    # ---------------------------------------------------------------- ranks
    a, _ = login("adm_a_" + t)
    act("/admin/ranks/entry", {"board": "base_city_level", "user_id": str(ub), "value": "2000000000", "likes": "7"})
    rk = gcall(a, "user.getRank", {"rankName": "base_city_level", "length": "20"})["data"]
    top = rk["rank"][0] if rk["rank"] else {}
    check("rank edit -> top", top.get("userid") == str(ub) and top.get("like") == "7", rk["rank"][:2])
    act("/admin/ranks/entry", {"board": "admtest_" + t, "user_id": str(ua), "value": "5"})
    act("/admin/ranks/entry", {"board": "admtest_" + t, "user_id": "999999999", "value": "5"}, ok=False)
    page("/admin/ranks/board?b=admtest_" + t, contains=str(ua))
    act("/admin/ranks/entry/delete", {"board": "base_city_level", "user_id": str(ub)})
    act("/admin/ranks/direction", {"prefix": "admtest_", "dir": "asc"})
    act("/admin/ranks/direction", {"prefix": "admtest_", "dir": "remove"})
    act("/admin/ranks/direction", {"prefix": "x", "dir": "sideways"}, ok=False)
    act("/admin/ranks/daily", {"board": "admtest_" + t, "on": "1"})
    act("/admin/ranks/daily", {"board": "admtest_" + t, "on": ""})
    act("/admin/ranks/board/delete", {"board": "admtest_" + t, "with_likes": "1"})

    # ---------------------------------------------------------------- hot update
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hi")
    zname = "admtest_%s.zip" % t
    act("/admin/hotupdate/upload", {"name": zname}, files={"file": ("x.zip", buf.getvalue(), "application/zip")})
    act("/admin/hotupdate/upload", {"name": "bad.zip"}, files={"file": ("x.zip", b"notazip", "application/zip")}, ok=False)
    check("hot update file served", httpx.get(BASE + "hotupdate/" + zname).content == buf.getvalue())
    act("/admin/hotupdate/use", {"name": zname, "base": "http://example.test:8092"})
    v = gcall(HeroClient(base=BASE), "game.getVersion", {"version": "1", "platform": "2", "server": "0"}, with_token=False)["data"]
    check("getVersion update", v["update"] == 1 and v["url"] == "http://example.test:8092/hotupdate/" + zname, v)
    act("/admin/hotupdate/config", {"id": "0", "url": ""})
    act("/admin/hotupdate/config", {"enabled": "1", "id": "1", "url": ""}, ok=False)
    check("getVersion no update", gcall(HeroClient(base=BASE), "game.getVersion", {"version": "1"}, with_token=False)["data"]["update"] == 0)
    act("/admin/hotupdate/delete", {"name": zname})
    act("/admin/hotupdate/delete", {"name": zname}, ok=False)

    # ---------------------------------------------------------------- journal actions
    act("/admin/requests/dismiss", {"cat": "unknown_method", "method": "game.adminTestUnknown" + t[-3:]})
    check("dismissed", "game.adminTestUnknown" + t[-3:] not in web.get("/admin/requests/attention").text)
    act("/admin/requests/dismiss", {"cat": "ok", "method": "x"}, ok=False)
    act("/admin/requests/%s/delete" % rid)
    act("/admin/requests/prune", {"days": "3650", "cat": "non_api"})
    act("/admin/requests/prune", {"days": "-1"}, ok=False)

    # ---------------------------------------------------------------- DB browser
    page("/admin/db/settings/new")
    act("/admin/db/settings/insert", {"c_key": "adm_test_" + t, "c_value": '"x"', "c_updated": "1"})
    row = re.search(r'/admin/db/settings/row/(\d+)"', web.get("/admin/db/settings?col=key&op=eq&val=adm_test_" + t).text)
    if check("db insert visible", row is not None):
        rr = row.group(1)
        page("/admin/db/settings/row/" + rr, contains="adm_test_" + t)
        act("/admin/db/settings/row/%s/update" % rr, {"c_key": "adm_test_" + t, "c_value": '"y"', "__null__updated": "1"})
        page("/admin/db/settings/row/" + rr, contains="&#34;y&#34;")
        act("/admin/db/settings/row/%s/delete" % rr)
    page("/admin/db/settings/row/999999", expect=404)
    act("/admin/db/nope/insert", {"c_x": "1"}, ok=False)
    act("/admin/db/oplog/delete_where", {"col": "", "op": "eq", "val": ""}, ok=False)
    act("/admin/db/oplog/delete_where", {"col": "key", "op": "eq", "val": "adm_none_" + t, "expect": "0"})
    act("/admin/logs/adm_nope_%s.jsonl/truncate" % t, ok=False)
    if "--destructive" in sys.argv:
        act("/admin/logs/unknown_params.jsonl/truncate")

    # ---------------------------------------------------------------- other modules' tables (guild) via the generic browser
    if 'href="/admin/db/guilds"' in web.get("/admin/db").text:
        act("/admin/db/guilds/insert", {"c_name": "AdmG" + t, "c_leader_id": str(ua)})
        page("/admin/players/%d" % ua, contains="guilds (1)")
        act("/admin/players/%d/delete" % ua, {"confirm": str(ua)}, ok=False)      # guild leader -> refused
        g = re.search(r'/admin/db/guilds/row/(\d+)"', web.get("/admin/db/guilds?col=leader_id&op=eq&val=%d" % ua).text)
        if check("guild row visible", g is not None):
            act("/admin/db/guilds/row/%s/delete" % g.group(1))

    # ---------------------------------------------------------------- delete players
    act("/admin/players/%d/delete" % ub, {"confirm": "wrong"}, ok=False)
    act("/admin/players/%d/delete" % ub, {"confirm": str(ub)})
    page("/admin/players/%d" % ub, expect=404)
    act("/admin/players/%d/delete" % ua, {"confirm": str(ua)})

    # ---------------------------------------------------------------- audit
    au = web.get("/admin/audit").text
    check("audit records actions", all(s in au for s in ("player.ban", "mail.send", "code.create", "event.save",
                                                         "settings.set", "db.update", "player.delete")), au[:200])
    page("/admin/audit?action=player.&target=%d" % ua)


if __name__ == "__main__":
    rc = main()
    testlib.purge_local(LOCAL[0])         # delete the journal entries of the accounts this test created (local DB)
    sys.exit(rc)

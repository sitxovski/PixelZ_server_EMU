"""End-to-end smoke test against a running server, speaking the real wire protocol (tools/hero_client.py).

Usage: python -I server/tests/smoke.py [base_url] [--keep]   (default http://127.0.0.1:8080/)
The code / mail / web-grant checks insert rows directly into the local DB ($PIXELZ_DATA or server/data); they are
skipped when that DB is not the tested server's. Test accounts are purged from it at the end unless --keep.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hero_client import HeroClient  # noqa: E402
import testlib  # noqa: E402

BASE = testlib.base_url()
fails = []
LOCAL = [False]          # local DB == tested server's DB (set in main)


def check(name, cond, info=""):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(info)[:300]))
    if not cond:
        fails.append(name)


def call(c, m, p=None, with_token=True):
    r = c.call(m, p or {}, with_token=with_token)
    return r.get("response") if isinstance(r.get("response"), dict) else {"_raw": r}


def login(sdk):
    c = HeroClient(base=BASE, lang="ru")
    r = call(c, "account.login", {"channel": "leiting", "lang": "ru", "sdkId": sdk, "platform": "android",
                                  "sdkToken": "x", "channelNo": "310001"}, with_token=False)
    c.token = r["data"]["access_token"]
    return c, r


def main():
    t = str(int(time.time()))
    c0 = HeroClient(base=BASE)
    v = call(c0, "game.getVersion", {"version": "1.907", "platform": "2", "server": "0"}, with_token=False)
    check("getVersion", v.get("code") == 0 and v["data"]["update"] == 0, v)

    a, la = login("smoke_a_" + t)
    b, lb = login("smoke_b_" + t)
    d = la["data"]
    check("free iap/ads flags", d.get("pixelz_free_iap") is True and d.get("pixelz_free_ads") is True and d["open_ad"] == "open", d)
    check("login fields", isinstance(d["user"]["id"], int) and d["versionState"] == "open"
          and isinstance(d["event"]["seasonNo"], str) and isinstance(d["event"]["seasonST"], int), d)
    uid_a, uid_b = d["user"]["id"], lb["data"]["user"]["id"]
    LOCAL[0] = testlib.local_db_has("smoke_a_" + t)

    check("bad token -> -994", call(HeroClient(base=BASE, token="00" * 20), "user.getNotice").get("code") == -994)
    check("serverTime", isinstance(call(a, "game.getServerTime")["data"]["time"], int))
    check("getEvent", call(a, "user.getEvent")["data"]["nextEvent"]["curWeek"] == -1)

    # profile + names
    check("set name", call(a, "user.savePlayerData", {"keys": "displayName", "displayName": "Alpha" + t[-4:]})["data"]["ok"] is True)
    check("dup name -> ok false", call(b, "user.savePlayerData", {"keys": "displayName", "displayName": "alpha" + t[-4:]})["data"]["ok"] is False)
    call(a, "user.savePlayerData", {"keys": "base_info|level", "base_info": "Alpha|1|5|100|1,2|0|4|1|0", "level": "5"})
    o = call(b, "game.getOtherPlayerData", {"keys": "userid|base_info|item_about_list_1|prop_info", "userid": str(uid_a)})["data"]
    check("other profile", o["base_info"].startswith("Alpha") and "item_about_list_2" in o, o)

    # saves
    blob = "%d@Time_For_Reg###06.12.2026 10:56:12@@@%d@Player_cur_exp###7810" % (uid_a, uid_a)
    call(a, "user.savePlayerBigData", {"keys": "playerAllDataByHand|level", "playerAllDataByHand": blob, "level": "5"})
    lst = call(a, "user.getPlayerBigDataList")["data"]["list"]
    check("save list", len(lst) == 1 and lst[0]["byhand"] == 1 and isinstance(lst[0]["level"], str), lst)
    g = call(a, "user.getPlayerBigData", {"keys": "playerAllDataByHand"})["data"]
    check("save roundtrip byte-exact", g["bigdata"] == blob and "bigdataUpdatedat" in g, g)
    check("no auto save -> error", call(a, "user.getPlayerBigData", {"keys": "playerAllData"}).get("code") != 0)

    # ranks
    call(a, "user.updateRank", {"rankName": "base_city_level", "rankValue": "7"})
    call(b, "user.updateRank", {"rankName": "base_city_level", "rankValue": "3"})
    call(a, "user.updateRank", {"rankName": "ji_xian_time", "rankValue": "500", "revert": "1"})
    call(b, "user.updateRank", {"rankName": "ji_xian_time", "rankValue": "300", "revert": "1"})
    call(a, "user.like", {"keys": "userid|rankName", "userid": str(uid_b), "itemName": "ji_xian_time"})
    r = call(b, "user.getRank", {"rankName": "ji_xian_time", "length": "20"})["data"]
    mine = [x for x in r["rank"] if x["userid"] in (str(uid_a), str(uid_b))]
    check("asc board order", mine and mine[0]["userid"] == str(uid_b), mine)
    check("like string", any(x["userid"] == str(uid_b) and x["like"] == "1" for x in r["rank"]), r["rank"][:3])
    check("myRankNo int", isinstance(r["myRankNo"], int), r)
    call(b, "user.visitPlayer", {"keys": "userid|displayName", "userid": str(uid_a), "displayName": "Bee"})
    r = call(a, "user.getRank", {"rankName": "base_city_level", "length": "20"})["data"]
    vis = [v for v in r.get("visitors", []) if v["userid"] == str(uid_b)]     # bot players may visit too
    check("visitors delivered", vis == [{"userid": str(uid_b), "displayName": "Bee"}], r.get("visitors"))
    r = call(a, "user.getRank", {"rankName": "base_city_level", "length": "20"})["data"]
    check("visitors once", "visitors" not in r, r.get("visitors"))

    # friends
    call(a, "user.sendFriendRequest", {"userid": str(uid_b)})
    req = call(b, "user.getFriendRequestList", {"rankCount": "50"})["data"]["list"]
    check("friend request", [x["userid"] for x in req] == [str(uid_a)] and all(isinstance(v, str) for v in req[0].values()), req)
    call(b, "user.acceptFriendRequest", {"userid": str(uid_a)})
    fl = call(a, "user.getFriendList", {"rankCount": "50", "random": "False"})["data"]["list"]
    check("friend list", [x["userid"] for x in fl] == [str(uid_b)], fl)
    call(a, "user.likeFriend", {"userid": str(uid_b)})
    n = call(b, "user.getNotice")["data"]
    check("friendLike delivered", len(n["friendLike"]) == 1 and n["friendLike"][0]["userid"] == str(uid_a), n)
    check("friendLike once", call(b, "user.getNotice")["data"]["friendLike"] == [])

    # charge
    call(a, "user.pay", {"orderNo": "SMOKEORDER" + t, "status": "0", "root_key": "charge_1", "productId": "com.mrxw.p3"})
    check("charge granted by default (once)", call(a, "user.pullChargeResult", {"orderNo": "SMOKEORDER" + t})["data"]["ok"] is True)
    check("charge not granted twice", call(a, "user.pullChargeResult", {"orderNo": "SMOKEORDER" + t})["data"]["ok"] is False)

    # codes / mail / web grants via direct DB (admin features)
    if LOCAL[0]:
        local_db_checks(a, uid_a, t)
    else:
        print("SKIP code / mail / web grant checks: %s is not the tested server's DB" % testlib.local_db_path())

    # events: none by default
    fest = call(a, "game.getFestival")["data"]       # a festival may be configured on a live server
    check("festival answers", isinstance(fest, dict) and "time" in fest, fest)
    check("unknown method logged & answered", call(a, "game.somethingNew").get("code") == 0)
    # single session: re-login invalidates old token
    a2, _ = login("smoke_a_" + t)
    check("old token -> -996", call(a, "user.getNotice").get("code") == -996)
    print("\n%d failures" % len(fails) if fails else "\nALL OK")
    return 1 if fails else 0


def local_db_checks(a, uid_a, t):
    """Codes / mail / web grants inserted straight into the server DB (no admin password needed)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from pixelz import db
    db.init()
    code = "SMOKE" + t
    db.x("INSERT INTO codes(code,type,rewards,created) VALUES(?,?,?,?)", (code, "smoke", '[{"name":"other2","count":100}]', int(t)))
    cr = call(a, "user.useVerifyCode", {"keys": "code", "code": code})["data"]
    check("code ok", cr["ok"] is True and cr["rewards"] == [{"name": "other2", "count": 100}], cr)
    check("code used", call(a, "user.useVerifyCode", {"keys": "code", "code": code})["data"]["msg"] == "used")
    check("code invalid", call(a, "user.useVerifyCode", {"keys": "code", "code": "nope"})["data"]["msg"] == "invalid")
    mid = db.x("INSERT INTO mails(user_id,title,content,rewards,created) VALUES(?,?,?,?,?)",
               (uid_a, "Hi", "Body", '[{"name":"other2","count":5}]', int(t)))
    check("notice mail flag", call(a, "user.getNotice")["data"]["mail"] == 1)
    news = call(a, "user.getNews", {"lang": "ru"})["data"]["news"]
    check("mail listed", any(m["id"] == mid and m["claimed"] is False for m in news), news)
    check("claim ok", call(a, "user.claimMail", {"keys": "mailId", "mailId": str(mid)}).get("code") == 0)
    check("claim twice rejected", call(a, "user.claimMail", {"keys": "mailId", "mailId": str(mid)}).get("code") != 0)
    db.x("INSERT INTO web_grants(user_id,order_no,root_key,point,created) VALUES(?,?,?,?,?)", (uid_a, "W" + t, "card", "500", int(t)))
    wl = call(a, "user.pullWebChargeResult")["data"]["list"]
    check("web grant", wl == [{"rootkey": "card", "orderno": "W" + t, "point": "500"}], wl)
    call(a, "user.confirmWebChargeResult", {"success": "W" + t})
    check("web grant once", call(a, "user.pullWebChargeResult")["data"]["list"] == [])


if __name__ == "__main__":
    rc = main()
    testlib.purge_local(LOCAL[0])         # delete the accounts this test created (local DB)
    sys.exit(rc)

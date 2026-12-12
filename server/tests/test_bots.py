"""Bot players over the real wire protocol: helper list, profiles, auto-accepted friends, gifts, guilds, visits.

Usage: python -I server/tests/test_bots.py [base]   (creates smoke_* accounts; purged at the end unless --keep)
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


def check(name, cond, info=None):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)
        print("     ", str(info)[:600])


def call(c, m, p=None, with_token=True):
    r = c.call(m, p or {}, with_token=with_token)
    return r.get("response") if isinstance(r.get("response"), dict) else {"_raw": r}


def login(sdk):
    c = HeroClient(base=BASE, lang="ru")
    r = call(c, "account.login", {"channel": "leiting", "lang": "ru", "sdkId": sdk, "platform": "android",
                                  "sdkToken": "x", "channelNo": "310001"}, with_token=False)
    c.token = r["data"]["access_token"]
    return c, r["data"]


PROFILE_KEYS = ("userid|base_info|equip_list|weapon_list|item_about_list_1|item_about_list_2|item_about_list_3|"
                "item_about_list|prop_info|pet_info|pet_info_2|follower_info|bodyTool_info|player_skin|kit_info|"
                "ji_jia_list|wing_info|eq_break_info")


def main():
    t = str(int(time.time()))
    a, la = login("smoke_bots_" + t)
    LOCAL[0] = testlib.local_db_has("smoke_bots_" + t)
    now = int(call(a, "game.getServerTime")["data"]["time"])

    cp = call(a, "user.getClosePlayers")["data"]
    rank = cp.get("rank", [])
    check("helper list has bots", len(rank) >= 10, cp)
    bots = [r for r in rank if r["userid"].startswith("70000")]
    check("helper rows typed (bots named)", bots and all(isinstance(r["rankValue"], int) and isinstance(r["userid"], str)
                                                        and r["displayName"] for r in bots), rank[:3])
    bot = bots[0]["userid"]

    od = call(a, "game.getOtherPlayerData", {"userid": bot, "keys": PROFILE_KEYS})["data"]
    check("bot profile complete", all(k in od for k in PROFILE_KEYS.split("|")), list(od))
    name = od["base_info"].split("|")[0]
    check("bot base_info has name + level", name and name != "NULL" and od["base_info"].split("|")[2].isdigit(),
          od["base_info"])
    sk = call(a, "game.getOtherPlayerData", {"userid": bot, "keys": "pet_info|displayName|skin_info|s_s_info"})["data"]
    check("bot skin variant", sk.get("displayName") and len(sk["skin_info"].split(",")) >= 12, sk)

    check("friend request ok", call(a, "user.sendFriendRequest", {"userid": bot})["data"].get("ok") is True)
    fl = call(a, "user.getFriendList", {"rankCount": "50", "random": "false"})["data"]["list"]
    fb = [f for f in fl if f["userid"] == bot]
    check("bot accepted at once", len(fb) == 1, fl)
    check("bot online (lastLoginTime ~ now)", fb and abs(int(fb[0]["lastLoginTime"]) - now) < 300, fb)
    for r in bots[1:4]:
        call(a, "user.sendFriendRequest", {"userid": r["userid"]})
    call(a, "user.likeFriend", {"userid": bot})
    n1 = call(a, "user.getNotice")["data"]
    check("bot friends send gifts", len(n1.get("friendLike", [])) >= 4, n1)
    n2 = call(a, "user.getNotice")["data"]
    check("gifts once per day", n2.get("friendLike") == [], n2)

    gl = call(a, "guild.getGuildList")["data"]["ranks"]
    check("bot guilds listed", len(gl) >= 5, gl)
    r = call(a, "guild.applyGuild", {"guildid": gl[0]["guildid"]})
    check("apply to bot guild -> joined", r.get("data", {}).get("type") == 2, r)
    mem = call(a, "guild.getGuildMembers", {"guildid": gl[0]["guildid"]})["data"]["members"]
    check("bot guild has members, leader online", len(mem) >= 3 and abs(int(mem[0]["updatedat"]) - now) < 300, mem[:2])
    logs = call(a, "guild.getGuildSignLog")["data"]["logs"]
    check("bots signed today", len(logs) >= 1, logs)
    # the guild check at server start (handlers/bots.py guild_turn): both sign-ins, donations and a chapter
    check("bots sign with coins and gold", {"1", "2"} <= {x["type"] for x in logs}, logs[:3])
    don = call(a, "guild.getGuildDonateLog")["data"]["logs"]
    check("bots donate several items", len({x["goodkey"] for x in don}) >= 5, don[:3])
    check("bots fight guild chapters", len(call(a, "guild.getGuildChapterLog")["data"]["logs"]) >= 1)
    check("bots found / fight a guild boss", len(call(a, "guild.getGuildBossList", {"status": "0"})["data"]["boss"]) >= 1)
    call(a, "guild.quitGuild")

    r = call(a, "guild.createGuild", {"guild_name": "Smk" + t[-5:]})
    check("create own guild", r.get("data", {}).get("ok") is True, r)
    call(a, "guild.setAutoReview", {"review": "1"})
    # daily applicants are produced on the first guild call of the day for that guild
    info = call(a, "guild.getUserGuildInfo")["data"]["guild"]
    ap = call(a, "guild.getGuildApply", {"guildid": info["guildid"]})["data"]["users"]
    check("bots apply to my guild", len(ap) >= 1, ap)
    if ap:
        ok = call(a, "guild.approveGuildApply", {"userid": ap[0]["userid"]})
        check("approve bot", ok.get("data", {}).get("ok") is True, ok)
    rk = call(a, "user.getRank", {"rankName": "base_city_level", "length": "50"})["data"]
    check("leaderboard has bots", len(rk.get("rank", [])) >= 20, list(rk))
    # the strongest bot is called "sitxovski" (handlers/bots.py STAR_NAME): unique, top of the shelter board among
    # bots, highest level of the bots shown there
    rows = rk.get("rank", [])
    star = [i for i, r in enumerate(rows) if r["displayName"].lower() == "sitxovski"]
    check("bot sitxovski exists (once)", len(star) == 1, [r["displayName"] for r in rows[:10]])
    if len(star) == 1:
        bot_rows = [r for r in rows if 7000001 <= int(r["userid"]) < 7100000]     # bots_first_id .. first_user_id
        check("sitxovski tops the bots on base_city_level", bot_rows and bot_rows[0]["displayName"] == "sitxovski",
              bot_rows[:3])

        def lvl(uid):
            bi = call(a, "game.getOtherPlayerData", {"userid": uid, "keys": "base_info|displayName"})["data"]
            return int(bi["base_info"].split("|")[2]), bi
        s_lvl, s_bi = lvl(rows[star[0]]["userid"])
        check("sitxovski profile carries the name", s_bi.get("displayName") == "sitxovski"
              and s_bi["base_info"].startswith("sitxovski|"), s_bi)
        others = [lvl(r["userid"])[0] for r in bot_rows[1:10]]
        check("sitxovski is among the strongest (level >= other top bots)", all(s_lvl >= x for x in others),
              (s_lvl, others))
    print("\n%d failures" % len(fails) if fails else "\nALL OK")
    return 1 if fails else 0


if __name__ == "__main__":
    rc = main()
    testlib.purge_local(LOCAL[0])
    sys.exit(rc)

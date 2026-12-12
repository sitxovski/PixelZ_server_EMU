"""End-to-end test of guild.* and mine.* against a running server (real wire protocol via tools/hero_client.py).

Usage: set PIXELZ_DATA to the server's data dir (the test tweaks settings / clocks directly in its DB), then
    python -I server/tests/test_guild.py [base_url] [--keep]        (default http://127.0.0.1:8080/)
Use a scratch server instance: the test changes guild_* / mine_* settings (restored at the end).
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hero_client import HeroClient  # noqa: E402
import testlib  # noqa: E402
from pixelz import db, settings  # noqa: E402

BASE = testlib.base_url()
fails = []
T = str(int(time.time()))[-6:]


def check(name, cond, info=""):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(info)[:400]))
    if not cond:
        fails.append(name)


def call(c, m, p=None, with_token=True):
    r = c.call(m, p or {}, with_token=with_token)
    return r.get("response") if isinstance(r.get("response"), dict) else {"_raw": r}


def data(c, m, p=None):
    r = call(c, m, p)
    if r.get("code") != 0:
        raise AssertionError("%s -> %s" % (m, r))
    return r["data"]


def code(c, m, p=None):
    return call(c, m, p).get("code")


def login(tag, name):
    c = HeroClient(base=BASE, lang="ru")
    r = call(c, "account.login", {"channel": "leiting", "lang": "ru", "sdkId": "gt_%s_%s" % (tag, T),
                                  "platform": "android", "sdkToken": "x", "channelNo": "310001"}, with_token=False)
    c.token = r["data"]["access_token"]
    c.uid = r["data"]["user"]["id"]
    call(c, "user.savePlayerData", {"keys": "displayName|level", "displayName": name + T, "level": "30"})
    return c


def main():
    # the test changes settings / clocks straight in the local DB: refuse to touch a DB that is not the server's
    login("a", "Ann")
    if not testlib.local_db_has("gt_a_%s" % T):
        print("ABORT: %s is not the DB of the server at %s — set PIXELZ_DATA to that server's data dir"
              % (testlib.local_db_path(), BASE))
        return 2
    db.init()
    saved = {k: db.q1("SELECT value FROM settings WHERE key=?", (k,)) for k in
             ("guild_level_exp", "guild_boss_hp", "guild_boss_times", "mine_fight_days")}
    settings.set("guild_level_exp", [500, 1000, 2000])
    settings.set("guild_boss_hp", {str(i): 10000 for i in range(1, 6)})
    settings.set("guild_boss_times", 2)
    settings.set("mine_fight_days", [1, 2, 3, 4, 5, 6, 7])
    try:
        run()
    finally:
        for k, v in saved.items():
            if v is None:
                db.x("DELETE FROM settings WHERE key=?", (k,))
            else:
                db.x("UPDATE settings SET value=? WHERE key=?", (v["value"], k))
    print("\n%d failures" % len(fails) if fails else "\nALL OK")
    return 1 if fails else 0


def run():
    a, b, c, d, e = (login(x, n) for x, n in (("a", "Ann"), ("b", "Bob"), ("c", "Cid"), ("d", "Dan"), ("e", "Eve")))

    # ---- no guild
    check("no guild -> {}", data(a, "guild.getUserGuildInfo")["guild"] == {})
    check("sign log without guild -> -10012", code(a, "guild.getGuildSignLog") == -10012)
    check("boss list without guild", data(a, "guild.getGuildBossList", {"status": "1"})["boss"] == [])
    check("mine info without guild", data(a, "mine.getGuildMineInfo")["mine"] == {})

    # ---- create
    gname = "Alp" + T
    check("name too short -> -10001", code(a, "guild.createGuild", {"guild_name": "ab"}) == -10001)
    check("bad chars -> -10003", code(a, "guild.createGuild", {"guild_name": "a<b>cd"}) == -10003)
    r = data(a, "guild.createGuild", {"guild_name": gname})
    check("create ok is bool true", r.get("ok") is True, r)
    check("dup name -> -10002", code(b, "guild.createGuild", {"guild_name": gname.lower()}) == -10002)
    check("create while member -> error", code(a, "guild.createGuild", {"guild_name": "Other" + T}) != 0)
    g = data(a, "guild.getUserGuildInfo")["guild"]
    keys = ["guildid", "guildname", "commandername", "level", "total", "membercount", "exp", "announcement",
            "next_level_exp", "guildapply", "rank", "commanderid", "iscommander", "jointime", "review", "chapter",
            "chapterschedule"]
    check("own guild keys in order", list(g.keys()) == keys, list(g.keys()))
    check("own guild values", g["iscommander"] == "1" and g["membercount"] == "1" and g["total"] == "20"
          and g["level"] == "1" and g["commanderid"] == str(a.uid) and g["rank"] != "0", g)
    gid = g["guildid"]
    data(e, "guild.createGuild", {"guild_name": "Bet" + T})
    gid2 = data(e, "guild.getUserGuildInfo")["guild"]["guildid"]

    # ---- apply / approve (review on)
    check("set review", data(a, "guild.setAutoReview", {"review": "1"})["ok"] is True)
    r = data(b, "guild.applyGuild", {"guildid": gid})
    check("apply pending type 1", r == {"ok": True, "type": 1, "time": r.get("time")}, r)
    lst = data(b, "guild.getGuildList")["ranks"]
    row = [x for x in lst if x["guildid"] == gid]
    check("list applystatus 1", row and row[0]["applystatus"] == 1 and isinstance(row[0]["membercount"], int), lst)
    check("bad guild -> -10005", code(b, "guild.applyGuild", {"guildid": "999999"}) == -10005)
    check("non-leader getGuildApply -> -10012/-10007", code(b, "guild.getGuildApply", {"guildid": gid}) in (-10012, -10007))
    check("leader sees guildapply 1", data(a, "guild.getUserGuildInfo")["guild"]["guildapply"] == "1")
    ap = data(a, "guild.getGuildApply", {"guildid": gid})["users"]
    check("applicant listed", [x["userid"] for x in ap] == [str(b.uid)] and ap[0]["displayname"] == "Bob" + T, ap)
    check("approve", data(a, "guild.approveGuildApply", {"userid": str(b.uid)})["ok"] is True)
    gb = data(b, "guild.getUserGuildInfo")["guild"]
    check("b joined", gb.get("guildid") == gid and gb["iscommander"] == "0" and gb["membercount"] == "2", gb)

    # ---- cancel / reject
    data(c, "guild.applyGuild", {"guildid": gid})
    check("cancel apply", data(c, "guild.cancelApplyGuild", {"guildid": gid})["ok"] is True)
    check("no applicants after cancel", data(a, "guild.getGuildApply", {"guildid": gid})["users"] == [])
    data(c, "guild.applyGuild", {"guildid": gid})
    data(a, "guild.rejectGuildApply", {"userid": str(c.uid)})
    check("rejected", data(a, "guild.getGuildApply", {"guildid": gid})["users"] == [])

    # ---- auto join (review off)
    data(a, "guild.setAutoReview", {"review": "0"})
    check("review flag", data(a, "guild.getUserGuildInfo")["guild"]["review"] == "0")
    r = data(c, "guild.applyGuild", {"guildid": gid})
    check("auto-join type 2", r["ok"] is True and r["type"] == 2, r)
    r = data(d, "guild.joinGuildQuick")
    check("quick join ok", r["ok"] is True and data(d, "guild.getUserGuildInfo")["guild"].get("guildid"), r)
    if data(d, "guild.getUserGuildInfo")["guild"].get("guildid") != gid:   # landed elsewhere (old guilds in DB)
        data(d, "guild.quitGuild")
        data(d, "guild.applyGuild", {"guildid": gid})

    # ---- announcement / permissions
    check("member cannot set announcement -> -10007",
          code(b, "guild.updateGuildAnnouncement", {"announcement": "x"}) == -10007)
    data(a, "guild.updateGuildAnnouncement", {"announcement": "Hello all"})
    check("announcement stored", data(b, "guild.getUserGuildInfo")["guild"]["announcement"] == "Hello all")

    # ---- sign / donate / chapter
    data(b, "guild.sign", {"type": "1", "exp": "100", "contribution": "50"})
    check("double coin sign -> -10014", code(b, "guild.sign", {"type": "1", "exp": "100", "contribution": "50"}) == -10014)
    data(a, "guild.sign", {"type": "2", "exp": "300", "contribution": "150"})
    check("double gold sign -> -10015", code(a, "guild.sign", {"type": "2", "exp": "300", "contribution": "150"}) == -10015)
    logs = data(c, "guild.getGuildSignLog")["logs"]
    check("sign log", len(logs) == 2 and {x["type"] for x in logs} == {"1", "2"}
          and set(logs[0]) == {"userid", "name", "type", "exp", "contribution"}, logs)
    data(b, "guild.donate", {"goodkey": "material12", "exp": "200", "contribution": "100"})
    check("double donate -> -10016", code(b, "guild.donate", {"goodkey": "material12", "exp": "1", "contribution": "1"}) == -10016)
    dl = data(a, "guild.getGuildDonateLog")["logs"]
    check("donate log", len(dl) == 1 and dl[0]["goodkey"] == "material12" and dl[0]["name"] == "Bob" + T, dl)
    data(c, "guild.commitGuildChapter", {"exp": "100", "contribution": "50"})
    data(c, "guild.commitGuildChapter", {"exp": "100", "contribution": "50"})
    cl = data(a, "guild.getGuildChapterLog")["logs"]
    check("chapter log", cl == [{"name": "Cid" + T}] * 2, cl)
    g = data(a, "guild.getUserGuildInfo")["guild"]
    # exp 100+300+200+200 = 800 >= 500 -> level 2, 300 left
    check("level up", g["level"] == "2" and g["exp"] == "300" and g["next_level_exp"] == "1000" and g["total"] == "21", g)
    check("chapter progress", g["chapter"] == "1" and g["chapterschedule"] == "10", g)
    mem = data(a, "guild.getGuildMembers", {"guildid": gid})["members"]
    check("members", len(mem) == 4 and mem[0]["userid"] == str(a.uid)
          and set(mem[0]) == {"userid", "name", "flag", "level", "updatedat", "contribution", "impeach"}, mem)
    cb = {x["userid"]: x["contribution"] for x in mem}
    check("contribution", cb[str(b.uid)] == "150" and cb[str(a.uid)] == "150" and cb[str(c.uid)] == "100", cb)

    # ---- ranks
    zr = data(a, "guild.getGuildZoneRank")["guilds"]
    ids = [x["guildid"] for x in zr]
    check("zone rank order", gid in ids and gid2 in ids and ids.index(gid) < ids.index(gid2), ids)
    row = zr[ids.index(gid)]
    check("rank row types", row["level"] == "2" and row["membercount"] == 4 and row["total"] == "21"
          and row["commandername"] == "Ann" + T and "zoneid" not in row, row)
    bz = data(a, "guild.getGuildBigZoneRank")["guilds"]
    check("big zone rank has zoneid", bz and all(isinstance(x["zoneid"], str) for x in bz), bz[:2])

    # ---- kick / transfer / impeach / quit
    check("leader quit -> -10011", code(a, "guild.quitGuild") == -10011)
    check("member kick -> -10007", code(b, "guild.kickGuildMember", {"userid": str(c.uid)}) == -10007)
    check("kick", data(a, "guild.kickGuildMember", {"userid": str(d.uid)})["ok"] is True)
    check("kicked has no guild", data(d, "guild.getUserGuildInfo")["guild"] == {})
    check("impeach active leader -> -10013", code(c, "guild.impeachGuildCommander", {"userid": str(a.uid)}) == -10013)
    db.x("UPDATE users SET last_seen=?, last_login=? WHERE id=?", (int(time.time()) - 6 * 86400,) * 2 + (a.uid,))
    mem = data(c, "guild.getGuildMembers", {"guildid": gid})["members"]
    check("impeach flag on leader", [x["impeach"] for x in mem if x["userid"] == str(a.uid)] == ["1"], mem)
    check("impeach", data(c, "guild.impeachGuildCommander", {"userid": str(a.uid)})["ok"] is True)
    check("c is leader", data(c, "guild.getUserGuildInfo")["guild"]["iscommander"] == "1")
    check("transfer", data(c, "guild.transferGuild", {"userid": str(a.uid)})["ok"] is True)
    check("a leader again", data(a, "guild.getUserGuildInfo")["guild"]["commanderid"] == str(a.uid))
    check("member quits", data(c, "guild.quitGuild")["ok"] is True and data(c, "guild.getUserGuildInfo")["guild"] == {})
    data(c, "guild.applyGuild", {"guildid": gid})

    # ---- bosses
    check("notice no boss", {k: data(b, "user.getNotice")[k] for k in ("boss", "boss_search")} == {"boss": 0, "boss_search": 0})
    bl = data(a, "guild.getGuildBossList", {"status": "1"})
    check("boss list time is number", isinstance(bl["time"], int))
    check("boss spawned", len(bl["boss"]) == 1 and bl["boss"][0]["boss_id"] in ("1", "2", "3", "4", "5"), bl)
    boss = bl["boss"][0]
    check("boss shape", boss["find_username"] == "Ann" + T and boss["remaining_hp"] == "10000" and boss["kill_time"] == "0"
          and boss["boss_times"] == "2" and all(isinstance(v, str) for v in boss.values()), boss)
    cid = boss["cache_id"]
    n = data(b, "user.getNotice")
    check("notice boss dots", n["boss"] == 1 and n["boss_search"] == 1, n)
    data(b, "guild.getGuildBossList", {"status": "0"})
    check("boss_search cleared after viewing", data(b, "user.getNotice")["boss_search"] == 0)
    bi = data(b, "guild.getGuildBossInfo", {"cache_id": cid})["boss"]
    check("boss info", bi == {"remaining_hp": "10000", "total_times": "5", "boss_times": "2"}, bi)
    check("invalid boss -> -10022", code(b, "guild.getGuildBossInfo", {"cache_id": "999999"}) == -10022)
    check("other guild boss -> -10022", code(e, "guild.checkGuildBossChallengeStatus", {"cache_id": cid}) == -10022)
    check("challenge ok", data(b, "guild.checkGuildBossChallengeStatus", {"cache_id": cid})["ok"] is True)
    data(b, "guild.commitGuildBossDamage", {"cache_id": cid, "damage": "2500,5"})
    bi = data(b, "guild.getGuildBossInfo", {"cache_id": cid})["boss"]
    check("hp reduced (comma float)", bi["remaining_hp"] == "7500" and bi["boss_times"] == "1" and bi["total_times"] == "4", bi)
    data(b, "guild.checkGuildBossChallengeStatus", {"cache_id": cid})
    check("boss times used up -> -10021", code(b, "guild.checkGuildBossChallengeStatus", {"cache_id": cid}) == -10021)
    check("b has no boss dot", data(b, "user.getNotice")["boss"] == 0)
    data(a, "guild.checkGuildBossChallengeStatus", {"cache_id": cid})
    data(a, "guild.commitGuildBossDamage", {"cache_id": cid, "damage": "999999"})
    bl = data(a, "guild.getGuildBossList", {"status": "0"})["boss"]
    kb = [x for x in bl if x["cache_id"] == cid][0]
    check("boss killed", kb["remaining_hp"] == "0" and kb["kill_username"] == "Ann" + T and int(kb["kill_time"]) > 0, kb)
    check("killed -> -10019", code(a, "guild.checkGuildBossChallengeStatus", {"cache_id": cid}) == -10019)
    lg = data(b, "guild.getGuildBossLog", {"cache_id": cid})["logs"]
    check("boss log", [x["type"] for x in lg] == ["2", "3", "3", "1"] and lg[2]["percent"] == "25"
          and lg[1]["percent"] == "75", lg)
    db.x("UPDATE guild_bosses SET expire_time=? WHERE guild_id=? AND kill_time=0", (int(time.time()) - 1, int(gid)))
    cid2 = [x for x in data(a, "guild.getGuildBossList", {"status": "1"})["boss"] if x["kill_time"] == "0"
            and int(x["expire_time"]) > time.time()][0]["cache_id"]
    db.x("UPDATE guild_bosses SET expire_time=? WHERE id=?", (int(time.time()) - 1, int(cid2)))
    check("escaped -> -10023", code(a, "guild.getGuildBossInfo", {"cache_id": cid2}) == -10023)
    check("search boss", data(a, "guild.searchGuildBoss")["ok"] is True)

    # ---- mine
    data(b, "mine.commitActivity")
    data(b, "mine.commitMineral", {"mineral": "100"})
    data(a, "mine.commitMineral", {"mineral": "50"})
    data(e, "mine.commitMineral", {"mineral": "30"})
    mi = data(a, "mine.getGuildMineInfo")["mine"]
    check("mine info", mi["rank"] >= 1 and mi["mineral"] == 150 and mi["buff"] == [], mi)
    re_ = data(e, "mine.getGuildMineInfo")["mine"]["rank"]
    check("mine info e", re_ >= 2 and data(e, "mine.getGuildMineRank")["rank"][re_ - 1]["guildid"] == gid2, re_)
    data(b, "mine.commitBuff", {"buff": "21", "level": "0,06"})
    check("debuff own guild -> -11004", code(e, "mine.commitDebuff", {"guildid": gid2, "buff": "1", "level": "-0.04"}) == -11004)
    data(e, "mine.commitDebuff", {"guildid": gid, "buff": "1", "level": "-0,04"})
    mi = data(a, "mine.getGuildMineInfo")["mine"]
    check("buff + debuff on target", mi["buff"] == [{"name": "21", "level": "0.06"}, {"name": "1", "level": "-0.04"}], mi)
    check("attacker unaffected", data(e, "mine.getGuildMineInfo")["mine"]["buff"] == [])
    ml = data(a, "mine.getGuildMineLog")["logs"]
    check("mine log types", [x["type"] for x in ml] == ["2", "1", "0", "0"] and ml[0]["guildname"] == "Bet" + T
          and ml[2]["mineral"] == "50" and all(isinstance(v, str) for v in ml[0].values()), ml)
    check("attacker log has debuff", [x["type"] for x in data(e, "mine.getGuildMineLog")["logs"]][0] == "2")
    mr = data(e, "mine.getGuildMineRank")["rank"]
    ids = [x["guildid"] for x in mr]
    own = mr[ids.index(gid)]                       # bot guilds mine too: only the relative order is ours
    check("mine rank order", ids.index(gid2) > ids.index(gid) and own["mineral"] == 150
          and isinstance(own["membercount"], int) and own["level"] == "2", own)
    # closed day: commits ignored
    today = time.gmtime(settings.now()).tm_wday + 1          # game clock (admin time_offset)
    settings.set("mine_fight_days", [today % 7 + 1])
    data(a, "mine.commitMineral", {"mineral": "70"})
    settings.set("mine_fight_days", [1, 2, 3, 4, 5, 6, 7])
    check("closed day ignored", data(a, "mine.getGuildMineInfo")["mine"]["mineral"] == 150)

    # ---- disband
    for x in (b, c, e):
        data(x, "guild.quitGuild")
    data(a, "guild.quitGuild")
    check("last leader quit disbands", data(a, "guild.getUserGuildInfo")["guild"] == {}
          and gid not in [x["guildid"] for x in data(e, "guild.getGuildBigZoneRank")["guilds"]])


if __name__ == "__main__":
    rc = main()
    testlib.purge_local(testlib.local_db_has("gt_a_%s" % T))    # delete the accounts this test created
    sys.exit(rc)

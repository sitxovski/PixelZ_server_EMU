"""Read-only probe of the live game API with the user's own session token (asked for by the user, 2026-12-06).

Only calls that read data. Never: user.pay / updateOrder / rollback / ban / claimMail / friend or guild changes /
save uploads. Results -> captures/live_probe/<n>_<method>.json (git-ignored; contain other players' ids/names).

Usage: python tools/probe_live.py [--delay 3] [--only m1,m2] [--token T]
"""
import argparse
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from hero_client import HeroClient  # noqa: E402

ME = "7074451"
SEASON = "56"
PROBES = [
    ("game.getServerTime", {}),
    ("game.getVersion", {"version": "1.907", "platform": "2", "server": "0"}),
    ("game.getNewsPublic", {"lang": "ru"}),
    ("game.getNewsPublic", {"lang": "en"}),
    ("game.getFestival", {}),
    ("game.getLottery", {}),
    ("user.getNews", {"lang": "ru"}),
    ("user.getNews", {"lang": "en"}),
    ("user.getNotice", {}),
    ("user.getEvent", {}),
    ("user.getClosePlayers", {}),
    ("user.getFriendList", {"rankCount": "50", "random": "False"}),
    ("user.getFriendList", {"rankCount": "50", "random": "True"}),
    ("user.getFriendRequestList", {"rankCount": "50"}),
    ("user.getPlayerBigDataList", {}),
    ("user.getPlayerBigData", {"keys": "playerAllData"}),
    ("user.getPlayerBigData", {"keys": "playerAllDataByHand"}),
    ("user.getUnbilledOrderList", {"timerange": "2592000"}),
    ("user.pullWebChargeResult", {}),
    ("game.getOtherPlayerData", {"keys": "userid|base_info|equip_list|weapon_list|item_about_list_1|item_about_list_2|"
                                         "item_about_list_3|item_about_list|prop_info|pet_info|pet_info_2|follower_info|"
                                         "bodyTool_info|player_skin|kit_info|ji_jia_list|wing_info|eq_break_info",
                                 "userid": ME}),
    ("game.getOtherPlayerData", {"keys": "pet_info|displayName|skin_info|s_s_info", "userid": ME}),
    ("guild.getUserGuildInfo", {}),
    ("guild.getGuildList", {}),
    ("guild.getGuildZoneRank", {}),
    ("guild.getGuildBigZoneRank", {}),
    ("guild.getGuildBossList", {"status": "1"}),
    ("guild.getGuildChapterLog", {}),
    ("guild.getGuildDonateLog", {}),
    ("guild.getGuildSignLog", {}),
    ("mine.getGuildMineInfo", {}),
    ("mine.getGuildMineLog", {}),
    ("mine.getGuildMineRank", {}),
] + [("user.getRank", {"rankName": r, "length": "20"}) for r in (
    "base_city_level", "instance_time_1_1", "instance_time_400", "ji_xian_time", "speed_battle_floor",
    "ying_jiu_time", "game_jewel_score", "boss_damage", "kuang_dong_floor", "season_level_" + SEASON)]


STOP_CODES = {-994, -995, -996, -899, "-994", "-995", "-996", "-899"}   # expired / restricted / elsewhere / closed


def latest_token():
    """access_token from the most recent account.login in captures/*.flows.jsonl."""
    best = (0, None)
    for f in glob.glob(os.path.join("captures", "*.flows.jsonl")):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            if r.get("method") == "account.login" and isinstance(r.get("response"), dict):
                t = (r["response"].get("data") or {}).get("access_token")
                if t and r.get("time", 0) > best[0]:
                    best = (r["time"], t)
    return best[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", help="session token (default: newest account.login in captures/*.flows.jsonl)")
    ap.add_argument("--delay", type=float, default=3.0, help="seconds between requests (default 3)")
    ap.add_argument("--only", help="comma-separated method names to probe (default: all)")
    a = ap.parse_args()
    token = a.token or latest_token()
    if not token:
        sys.exit("no token: run the game once with the net logger and decode the session first")
    c = HeroClient(token=token, lang="ru")
    out_dir = os.path.join("captures", "live_probe")
    os.makedirs(out_dir, exist_ok=True)
    probes = [p for p in PROBES if not a.only or p[0] in a.only.split(",")]
    for i, (m, p) in enumerate(probes):
        try:
            r = c.call(m, p)
        except Exception as e:  # noqa: BLE001
            r = {"method": m, "error": str(e)}
        r["params"] = p
        json.dump(r, open(os.path.join(out_dir, "%02d_%s.json" % (i, m)), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        resp = r.get("response")
        code = resp.get("code") if isinstance(resp, dict) else None
        print("%-32s %-40s code=%s %s" % (m, json.dumps(p, ensure_ascii=False)[:40], code,
                                         json.dumps(resp, ensure_ascii=False)[:150] if resp else r.get("error") or r.get("response_raw", "")[:150]))
        if code in STOP_CODES or r.get("status") == 404:
            print("STOP: server answered %s (HTTP %s) — not sending anything more." % (code, r.get("status")))
            return 1
        time.sleep(a.delay)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Move an account to its ORIGINAL user id and import its last cloud saves/profile from our captures.

Why: the client keys its local save as "<userId>@Key"; a new id on our server = empty local save (tutorial again).
Usage: python -I tools/import_original_account.py <sdkId> <original user id> [--must-back-db]
"""
import glob
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "server"))
from pixelz import db  # noqa: E402
import pixelz.handlers  # noqa: E402,F401
from pixelz.admin.base import table_exists  # noqa: E402

PROFILE_SKIP = {"token", "keys", "playerAllData", "playerAllDataByHand"}


def captured(orig_uid):
    saves, profile = {}, {}
    for f in sorted(glob.glob(os.path.join(ROOT, "captures", "*.flows.jsonl"))):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            p = r.get("params") or {}
            t = int(r.get("time", 0) // 1000)
            if r["method"] == "user.savePlayerBigData":
                for slot in ("playerAllData", "playerAllDataByHand"):
                    if p.get(slot, "").startswith("%s@" % orig_uid) and t >= saves.get(slot, (0,))[0]:
                        saves[slot] = (t, p[slot], p.get("level", "1"))
            elif r["method"] == "user.savePlayerData":
                for k in [k for k in p.get("keys", "").split("|") if k and k not in PROFILE_SKIP]:
                    if k in p:
                        profile[k] = p[k]
    return saves, profile


def main():
    sdk, orig = sys.argv[1], int(sys.argv[2])
    must = "--must-back-db" in sys.argv
    saves, profile = captured(orig)
    if not saves:
        sys.exit("no captured saves for uid %d" % orig)
    with db.tx():
        u = db.q1("SELECT * FROM users WHERE sdk_id=?", (sdk,))
        if u is None:
            sys.exit("no account with sdk_id %s (log in once first)" % sdk)
        old = u["id"]
        if old != orig:
            if db.q1("SELECT 1 FROM users WHERE id=?", (orig,)):
                sys.exit("id %d already taken" % orig)
            # children with FK to users(id) (no ON UPDATE CASCADE): drop the fresh account's transient rows
            for t in ("sessions", "marks", "profile", "saves", "save_history"):
                db.x("DELETE FROM %s WHERE user_id=?" % t, (old,))
            db.x("UPDATE users SET id=? WHERE id=?", (orig, old))
            for t, col in (("oplog", "user_id"), ("ranks", "user_id"), ("rank_likes", "user_id"), ("rank_last", "user_id")):
                if table_exists(t):
                    db.x("DELETE FROM %s WHERE %s=?" % (t, col), (old,))
        for slot, (t, blob, lvl) in saves.items():
            db.x("INSERT INTO saves(user_id,slot,data,level,display_name,updatedat) VALUES(?,?,?,?,?,?) "
                 "ON CONFLICT(user_id,slot) DO UPDATE SET data=excluded.data, level=excluded.level, updatedat=excluded.updatedat",
                 (orig, slot, blob, str(lvl), profile.get("displayName", ""), t))
            db.x("INSERT INTO save_history(user_id,slot,data,level,updatedat,source) VALUES(?,?,?,?,?,?)",
                 (orig, slot, blob, str(lvl), t, "import_original_server"))
        for k, v in profile.items():
            db.x("INSERT INTO profile(user_id,key,value,updated) VALUES(?,?,?,?) "
                 "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value", (orig, k, v, max(s[0] for s in saves.values())))
        lvl = max(int(s[2]) for s in saves.values() if str(s[2]).isdigit())
        db.x("UPDATE users SET level=?, base_city_level=?, display_name=?, name_flag=?, server_command=? WHERE id=?",
             (lvl, int(profile.get("BaseCityLevel", "0") or 0), profile.get("displayName", ""), profile.get("nameFlag", ""),
              "mustBackDb" if must else "", orig))
    print("account %s: id %d -> %d; saves %s; profile keys %d; level %d; server_command %s" % (
        sdk, old, orig, {k: (v[0], len(v[1])) for k, v in saves.items()}, len(profile), lvl, "mustBackDb" if must else "-"))


if __name__ == "__main__":
    main()

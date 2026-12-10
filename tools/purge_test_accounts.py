"""Delete accounts created by the server tests (sdk_id smoke_*, gt_*, adm_*, shape_cmp), their data and their
request-journal entries (DB `requests` + data/logs/*.jsonl), so the journal only shows real clients.

Works on the local DB directly (same logic as the admin "delete player"). The tests call it at the end;
run by hand: python -I tools/purge_test_accounts.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
from pixelz import config, db  # noqa: E402
import pixelz.handlers  # noqa: E402,F401  (register schemas)
from pixelz.admin.p_players import other_tables  # noqa: E402
from pixelz.admin.base import table_exists  # noqa: E402

TEST_SDK = "substr(sdk_id,1,6)='smoke_' OR substr(sdk_id,1,3)='gt_' OR substr(sdk_id,1,4)='adm_' OR sdk_id='shape_cmp'"
LINKS = (("ranks", "user_id"), ("rank_last", "user_id"), ("rank_likes", "user_id"), ("visits", "target"),
         ("visits", "from_user"), ("friends", "user_id"), ("friends", "friend_id"), ("friend_requests", "from_id"),
         ("friend_requests", "to_id"), ("friend_gifts", "to_id"), ("friend_gifts", "from_id"), ("mails", "user_id"),
         ("mail_claims", "user_id"), ("orders", "user_id"), ("web_grants", "user_id"), ("code_uses", "user_id"),
         ("oplog", "user_id"))


TEST_LOGIN = ("sdkId=smoke_", "sdkId=gt_", "sdkId=adm_", "sdkId=shape_cmp")


def journal_rows(ids):
    """Journal row ids that belong to the given test accounts (by user id, session token or login sdkId)."""
    if not ids:
        rows = set()
    else:
        marks = ",".join("?" * len(ids))
        rows = {r["id"] for r in db.q("SELECT id FROM requests WHERE user_id IN (%s)" % marks, ids)}
        tokens = [r["token"] for r in db.q("SELECT token FROM sessions WHERE user_id IN (%s)" % marks, ids)]
        for i in range(0, len(tokens), 200):
            chunk = tokens[i:i + 200]
            rows |= {r["id"] for r in db.q("SELECT id FROM requests WHERE " + " OR ".join(
                ["instr(coalesce(req_plain,''), ?) > 0"] * len(chunk)), ["token=" + t for t in chunk])}
    rows |= {r["id"] for r in db.q("SELECT id FROM requests WHERE " + " OR ".join(
        ["instr(coalesce(req_plain,''), ?) > 0"] * len(TEST_LOGIN)), TEST_LOGIN)}
    return rows


def drop_journal(rows):
    rows = set(rows)
    if not rows:
        return
    rl = sorted(rows)
    with db.tx():
        for i in range(0, len(rl), 500):
            db.x("DELETE FROM requests WHERE id IN (%s)" % ",".join("?" * len(rl[i:i + 500])), rl[i:i + 500])
    for fn in os.listdir(config.LOG_DIR):
        if not fn.endswith(".jsonl"):
            continue
        path = os.path.join(config.LOG_DIR, fn)
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        keep = []
        for ln in lines:
            try:
                if json.loads(ln).get("id") in rows:
                    continue
            except ValueError:
                pass
            keep.append(ln)
        if len(keep) != len(lines):
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(keep)


def purge(verbose=True):
    db.init()
    ids = [r["id"] for r in db.q("SELECT id FROM users WHERE " + TEST_SDK)]
    rows = journal_rows(ids)
    if table_exists("guilds"):
        with db.tx():
            for uid in ids:
                db.x("DELETE FROM guilds WHERE leader_id=?", (uid,))
    for uid in ids:
        with db.tx():
            for t, c, _n in other_tables(uid):
                db.x('DELETE FROM "%s" WHERE "%s"=?' % (t, c), (uid,))
            for t, col in LINKS:
                if table_exists(t):
                    db.x("DELETE FROM %s WHERE %s=?" % (t, col), (uid,))
            db.x("DELETE FROM users WHERE id=?", (uid,))
    if table_exists("codes"):
        # test codes are SMOKE/ADM + a 10-digit unix time (smoke.py, test_admin.py); real codes like ADMIN2027 stay
        db.x("DELETE FROM codes WHERE code GLOB 'SMOKE[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' OR code GLOB 'ADM[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'")
    drop_journal(rows)
    if verbose:
        print("purged %d test accounts, %d journal entries" % (len(ids), len(rows)))
    return len(ids)


if __name__ == "__main__":
    purge()

"""Cloud-save blob helpers: '<uid>@Key###value' records joined by '@@@' (see handlers/user_data.py)."""
import time

from .. import db, game

SLOTS = ("playerAllData", "playerAllDataByHand")
SLOT_LABEL = {"playerAllData": "auto (playerAllData)", "playerAllDataByHand": "manual (playerAllDataByHand)"}
HISTORY_KEEP = 30


def parse(blob: str):
    """-> list of dicts {i, uid, key, value, raw}; records that do not match keep key=None."""
    out = []
    if not blob:
        return out
    for i, rec in enumerate(blob.split("@@@")):
        uid, key, value = None, None, None
        if "@" in rec and "###" in rec:
            u, rest = rec.split("@", 1)
            if "###" in rest:
                key, value = rest.split("###", 1)
                uid = u
        out.append({"i": i, "uid": uid, "key": key, "value": value, "raw": rec})
    return out


def build(records) -> str:
    parts = []
    for r in records:
        if r.get("key") is None:
            parts.append(r["raw"])
        else:
            parts.append("%s@%s###%s" % (r["uid"], r["key"], r["value"]))
    return "@@@".join(parts)


def rewrite_uid(blob: str, uid: int) -> str:
    recs = parse(blob)
    for r in recs:
        if r["key"] is not None:
            r["uid"] = str(uid)
    return build(recs)


def write(uid: int, slot: str, blob: str, source: str, level=None):
    if slot not in SLOTS:
        raise ValueError("unknown slot %r" % slot)
    now = int(time.time())
    u = game.user(uid)
    cur = db.q1("SELECT level FROM saves WHERE user_id=? AND slot=?", (uid, slot))
    if level is None:
        level = cur["level"] if cur else str(game.level_of(u))
    with db.tx():
        db.x("INSERT INTO saves(user_id,slot,data,level,display_name,updatedat) VALUES(?,?,?,?,?,?) "
             "ON CONFLICT(user_id,slot) DO UPDATE SET data=excluded.data, level=excluded.level, "
             "display_name=excluded.display_name, updatedat=excluded.updatedat",
             (uid, slot, blob, str(level), game.display_name(u), now))
        db.x("INSERT INTO save_history(user_id,slot,data,level,updatedat,source) VALUES(?,?,?,?,?,?)",
             (uid, slot, blob, str(level), now, source))
        db.x("DELETE FROM save_history WHERE user_id=? AND slot=? AND id NOT IN (SELECT id FROM save_history "
             "WHERE user_id=? AND slot=? ORDER BY id DESC LIMIT ?)", (uid, slot, uid, slot, HISTORY_KEEP))

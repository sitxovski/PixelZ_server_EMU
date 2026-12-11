"""Festival (game.getFestival) and lottery/auto-sell (game.getLottery) schedules.

Spec: docs/api_db/notes/festival_mine.md. The client shows the event iff `title` is present (no date check!), so the
server only sends the instance whose [startat, endat) contains now. All list DTO values must be JSON strings.
Festival: new instance needs startat > previous endat (client wipes progress). Lottery: new `id` wipes progress.
Everything per-player (claims, draws, purchases) is client-side; the server only serves the config.
"""
import datetime as _dt
import re

from .. import db
from ..registry import api

db.register_schema("""
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL,           -- festival | lottery
  title TEXT NOT NULL, startat INTEGER NOT NULL, endat INTEGER NOT NULL,
  lottery_id TEXT,                                     -- lottery instance id (progress key)
  payload TEXT NOT NULL DEFAULT '{}',                  -- lists: gifts, recharges, tasks, shop, exchange, equipmentes, rebates
  enabled INTEGER NOT NULL DEFAULT 1, created INTEGER, note TEXT
);
""")

LIST_KEYS = {
    "festival": ("gifts", "recharges", "tasks", "shop", "exchange"),
    "lottery": ("gifts", "recharges", "tasks", "shop", "exchange", "equipmentes", "rebates"),
}
_KEY_BAD = re.compile(r"[^A-Za-z0-9]")   # see normalize(): client save format is key_state|key_state

ITEM_FIELDS = {
    "gifts": ("key", "date", "rewards"),
    "recharges": ("key", "charge", "amount", "rewards"),
    "shop": ("key", "price", "discount", "amount", "reset", "price_type", "level", "rewards"),
    "exchange": ("key", "price", "discount", "amount", "reset", "price_type", "level", "rewards"),
    "equipmentes": ("key", "rewards"),
    "rebates": ("key", "amount", "rewards"),
}


def _s(v):
    return "" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))


def normalize(kind: str, payload: dict):
    """Return (clean_payload, warnings). Enforces the client's parsing rules."""
    warn, out = [], {}
    for lk in LIST_KEYS[kind]:
        if lk not in payload or payload[lk] in (None, "", []):
            continue
        v = payload[lk]
        if lk == "tasks":
            ids = v.get("tasks") if isinstance(v, dict) else v
            if isinstance(ids, list):
                ids = ",".join(_s(i) for i in ids)
            ids = _s(ids).strip(", ")
            bad = [i for i in ids.split(",") if not (i.isdigit() and 1 <= int(i) <= 20)]
            if bad:
                warn.append("tasks: unknown holiday_quest ids %s (only 1..20 exist) — removed" % bad)
                ids = ",".join(i for i in ids.split(",") if i.isdigit() and 1 <= int(i) <= 20)
            if ids:
                out["tasks"] = {"tasks": ids}
            continue
        items, seen = [], set()
        for it in v:
            clean = {}
            for f in ITEM_FIELDS[lk]:
                if f == "rewards":
                    clean["rewards"] = [{"name": _s(r.get("name")), "count": _s(r.get("count", 1))}
                                        for r in (it.get("rewards") or [])]
                elif f in it:
                    clean[f] = _s(it[f])
            if clean.get("key"):
                # The client stores claim/purchase state locally as "key_state|key_state" and parses it with
                # Split('|') then Split('_')[0] / [1] (AutoSellActivityObj.initAutoSellFeedbackListObj @0x29286DC,
                # same pattern for gifts/recharges/shop/exchange). A key containing '_' or '|' never matches its
                # saved state, so every reload shows the reward as unclaimed again (infinite rewards, found
                # 2026-12-11). Keys are therefore reduced to [A-Za-z0-9].
                safe = _KEY_BAD.sub("", clean["key"])
                if safe != clean["key"]:
                    warn.append("%s: key %r -> %r (only letters and digits survive the client's save format)"
                                % (lk, clean["key"], safe))
                    clean["key"] = safe
            for f in ("key",):
                if not clean.get(f):
                    warn.append("%s: item without key skipped" % lk)
                    break
            else:
                if clean["key"] in seen:
                    warn.append("%s: duplicate key %s skipped" % (lk, clean["key"]))
                    continue
                if lk == "gifts":
                    try:
                        m, d = clean.get("date", "").split(".")
                        _dt.date(2024, int(m), int(d))            # leap year accepts 2.29
                    except Exception:  # noqa: BLE001
                        warn.append("gifts %s: bad date %r (must be 'M.D')" % (clean["key"], clean.get("date")))
                        continue
                if lk in ("shop", "exchange") and "reset" not in clean:
                    clean["reset"] = "0"
                seen.add(clean["key"])
                items.append(clean)
        if items:
            out[lk] = items
    if kind == "festival":
        for a, b in (("gifts", "recharges"), ("shop", "exchange")):
            if (a in out) != (b in out):
                warn.append("festival: '%s' and '%s' are only read together — adding an empty partner" % (a, b))
                out.setdefault(a, [])
                out.setdefault(b, [])
    elif ("gifts" in out) != ("recharges" in out):
        warn.append("lottery: 'gifts' and 'recharges' are only read together — adding an empty partner")
        out.setdefault("gifts", [])
        out.setdefault("recharges", [])
    return out, warn


def active(kind: str, now: int):
    return db.q1("SELECT * FROM events WHERE kind=? AND enabled=1 AND startat<=? AND endat>? ORDER BY startat DESC LIMIT 1",
                 (kind, now, now))


def build(kind: str, ev):
    payload, _ = normalize(kind, db.jload(ev["payload"], {}) or {})
    data = {"title": ev["title"], "startat": int(ev["startat"]), "endat": int(ev["endat"])}
    if kind == "lottery":
        data["id"] = str(ev["lottery_id"] or ev["id"])
    data.update(payload)
    return data


@api("game.getFestival")
def get_festival(ctx):
    """Active festival config or just {time} (= no festival)."""
    ev = active("festival", ctx.now)
    return build("festival", ev) if ev else {}


@api("game.getLottery")
def get_lottery(ctx):
    """Active lottery/auto-sell config or just {time}."""
    ev = active("lottery", ctx.now)
    return build("lottery", ev) if ev else {}

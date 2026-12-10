"""Festival / lottery schedule (events table), festive calendar, version-update bonus, season calendar."""
import json

from fastapi import Depends, Request
from starlette.responses import Response

from .. import db, settings
from ..handlers import core as h_core
from ..handlers import events as h_events
from . import gde
from .base import Bad, Form, audit, form, get, post, redirect, render

# samples from docs/api_db/notes/festival_mine.md (payload lists only; title/startat/endat/id are form fields)
SAMPLES = {
    "festival": {
        "gifts": [{"key": "g1", "date": "12.6", "rewards": [{"name": "other56", "count": "50"}]},
                  {"key": "g2", "date": "12.7", "rewards": [{"name": "other2", "count": "100"}]}],
        "recharges": [{"key": "r1", "charge": "charge_1", "amount": "1", "rewards": [{"name": "other57", "count": "5"}]}],
        "tasks": {"tasks": "1,2,3"},
        "shop": [{"key": "s1", "price": "100", "discount": "", "amount": "5", "reset": "1", "price_type": "2", "level": "",
                  "rewards": [{"name": "other32", "count": "1"}]}],
        "exchange": [{"key": "e1", "price": "30", "discount": "0", "amount": "10", "reset": "0", "price_type": "3",
                      "level": "10", "rewards": [{"name": "material12", "count": "5"}]}],
    },
    "lottery": {
        "gifts": [{"key": "g1", "date": "12.6", "rewards": [{"name": "other56", "count": "20"}]}],
        "recharges": [{"key": "r1", "charge": "charge_2", "amount": "1", "rewards": [{"name": "other57", "count": "3"}]}],
        "equipmentes": [{"key": "d1", "rewards": [{"name": "other32", "count": "1"}]}],
        "rebates": [{"key": "f1", "amount": "10", "rewards": [{"name": "other2", "count": "50"}]}],
        "tasks": {"tasks": "1,2"},
        "exchange": [{"key": "e1", "price": "30", "amount": "5", "reset": "0", "price_type": "3",
                      "rewards": [{"name": "material12", "count": "5"}]}],
        "shop": [{"key": "s1", "price": "100", "amount": "3", "reset": "1", "price_type": "2",
                  "rewards": [{"name": "other32", "count": "1"}]}],
    },
}
KINDS = ("festival", "lottery")
FESTIVE = ("christmas", "newyear", "decor", "halloween")


def _state(e, now):
    if not e["enabled"]:
        return "disabled"
    if e["startat"] <= now < e["endat"]:
        return "active"
    return "upcoming" if e["startat"] > now else "past"


def _check(kind, ev, now, own_id=None):
    """-> (normalized payload, warnings, preview data)."""
    warn = []
    payload = ev.get("payload")
    if not isinstance(payload, dict):
        warn.append("payload must be a JSON object")
        payload = {}
    unknown = [k for k in payload if k not in h_events.LIST_KEYS[kind]]
    if unknown:
        warn.append("ignored keys (not read by the client for %s): %s" % (kind, ", ".join(unknown)))
    try:
        clean, w = h_events.normalize(kind, payload)
        warn += w
    except Exception as e:  # noqa: BLE001 — show any normalize crash as a warning
        clean = {}
        warn.append("normalize failed: %s: %s" % (type(e).__name__, e))
    # reward / charge keys known to the client?
    cat = gde.catalog()
    if cat["loaded"]:
        for lk, items in clean.items():
            if not isinstance(items, list):
                continue
            for it in items:
                for r in it.get("rewards", []):
                    if r["name"] not in cat["by_key"]:
                        warn.append("%s %s: reward %r is not a GDE ItemRoot key" % (lk, it.get("key"), r["name"]))
                    if not str(r["count"]).isdigit():
                        warn.append("%s %s: reward count %r is not an integer" % (lk, it.get("key"), r["count"]))
                if lk == "recharges" and it.get("charge") not in gde.charge_keys():
                    warn.append("recharges %s: charge %r is not a ChargeRoot key" % (it.get("key"), it.get("charge")))
    st, en = ev.get("startat"), ev.get("endat")
    if st is None or en is None:
        warn.append("start and end are required")
    elif en <= st:
        warn.append("end must be after start")
    else:
        others = db.q("SELECT * FROM events WHERE kind=? AND enabled=1 AND id<>? AND startat<? AND endat>?",
                      (kind, own_id or 0, en, st))
        for o in others:
            warn.append("overlaps %s #%d '%s' (%s) — the one with the later start wins while both are active"
                        % (kind, o["id"], o["title"], _state(o, now)))
        if kind == "festival":
            prev = db.q1("SELECT * FROM events WHERE kind='festival' AND id<>? AND endat<=? ORDER BY endat DESC LIMIT 1",
                         (own_id or 0, en))
            if prev and st <= prev["endat"]:
                warn.append("start must be AFTER the previous festival's end (#%d ends %d) or clients keep old progress"
                            % (prev["id"], prev["endat"]))
        if "gifts" in clean:
            warn += _gift_dates(clean["gifts"], st, en)
    if kind == "lottery" and "equipmentes" in clean and len(clean["equipmentes"]) != 12:
        # V_Activity_AutoSell_UI$$OnTicketOne_Click: index = Random.Range(0,12) (slots 0 and 6 = jackpot slots)
        warn.append("equipmentes: the draw machine has exactly 12 slots (client picks Random.Range(0,12)); "
                    "got %d — use 12 entries, entries #1 and #7 are the jackpot slots" % len(clean["equipmentes"]))
    if kind == "lottery":
        lid = str(ev.get("lottery_id") or "")
        if not lid:
            warn.append("lottery id empty — the event row id will be used")
        else:
            dup = db.q1("SELECT id FROM events WHERE kind='lottery' AND lottery_id=? AND id<>?", (lid, own_id or 0))
            if dup:
                warn.append("lottery id %s is also used by event #%d — clients will NOT reset progress" % (lid, dup["id"]))
    data = {"time": now, "title": ev.get("title") or "", "startat": int(st or 0), "endat": int(en or 0)}
    if kind == "lottery":
        data["id"] = str(ev.get("lottery_id") or own_id or "?")
    data.update(clean)
    return clean, warn, {"code": 0, "data": data}


def _gift_dates(gifts, st, en):
    import datetime as dt
    out = []
    y0 = dt.datetime.fromtimestamp(st, dt.timezone.utc).year
    y1 = dt.datetime.fromtimestamp(en - 1, dt.timezone.utc).year
    if y0 != y1:
        out.append("event crosses New Year — the client builds gift dates with the CURRENT year, so January dates "
                   "look like the future in December (docs: festival_mine.md)")
    for g in gifts:
        try:
            m, d = (int(x) for x in g["date"].split("."))
            t = int(dt.datetime(y0, m, d, tzinfo=dt.timezone.utc).timestamp())
            if y0 == y1 and not (st - 86400 < t < en):
                out.append("gift %s date %s is outside the event window" % (g["key"], g["date"]))
        except (ValueError, KeyError):
            pass
    return out


@get("/events")
def events(request: Request):
    now = settings.now()
    rows = db.q("SELECT * FROM events ORDER BY startat DESC")
    groups = {"active": [], "upcoming": [], "past": [], "disabled": []}
    for e in rows:
        groups[_state(e, now)].append(e)
    groups["upcoming"].sort(key=lambda e: e["startat"])
    current = {k: h_events.active(k, now) for k in KINDS}
    return render(request, "events.html", "Festival / lottery", groups=groups, current=current, now=now)


def _form_values(f: Form):
    kind = f.s("kind")
    if kind not in KINDS:
        raise Bad("kind must be festival or lottery")
    try:
        payload = json.loads(f.get("payload") or "{}")
    except ValueError as e:
        raise Bad("payload: invalid JSON (%s)" % e) from None
    return {"id": f.opt_int("id"), "kind": kind, "title": f.get("title").strip(), "startat": f.ts("startat"),
            "endat": f.ts("endat"), "lottery_id": f.s("lottery_id") or None, "payload": payload,
            "enabled": 1 if f.bool("enabled") else 0, "note": f.s("note") or None}


def _editor(request, ev, kind, now, saved_id=None, extra_warn=None):
    clean, warn, preview = _check(kind, ev, now, saved_id)
    if extra_warn:
        warn = extra_warn + warn
    quests = gde.catalog()["quests"]
    return render(request, "event_edit.html", "%s %s" % (kind, ev.get("title") or "new"), ev=ev, kind=kind,
                  warnings=warn, preview=preview, samples=SAMPLES, payload_text=json.dumps(ev.get("payload") or {},
                  ensure_ascii=False, indent=2), quests=quests, charge_keys=gde.charge_keys(), saved_id=saved_id,
                  item_keys=h_events.ITEM_FIELDS, list_keys=h_events.LIST_KEYS[kind])


@get("/events/new")
def event_new(request: Request, kind: str = "festival"):
    if kind not in KINDS:
        kind = "festival"
    now = settings.now()
    last = db.q1("SELECT MAX(endat) m FROM events WHERE kind=?", (kind,))["m"] or 0
    st = max(now - now % 86400, last + 1) if kind == "festival" else now - now % 86400
    nid = db.q1("SELECT COUNT(*)+1 n FROM events WHERE kind='lottery'")["n"]
    ev = {"id": None, "kind": kind, "title": "", "startat": st, "endat": st + 7 * 86400,
          "lottery_id": str(nid) if kind == "lottery" else None, "payload": {}, "enabled": 1, "note": None}
    return _editor(request, ev, kind, now)


@get("/events/{eid}")
def event_edit(request: Request, eid: int):
    e = db.q1("SELECT * FROM events WHERE id=?", (eid,))
    if e is None:
        return Response("no such event", status_code=404)
    ev = dict(e)
    ev["payload"] = db.jload(e["payload"], {})
    return _editor(request, ev, e["kind"], settings.now(), saved_id=eid)


@post("/events/preview")
def event_preview(request: Request, f: Form = Depends(form)):
    ev = _form_values(f)
    return _editor(request, ev, ev["kind"], settings.now(), saved_id=ev["id"],
                   extra_warn=None)


@post("/events/save")
def event_save(request: Request, f: Form = Depends(form)):
    ev = _form_values(f)
    if not ev["title"]:
        raise Bad("title is required (the client shows the event only when title is present)")
    if ev["startat"] is None or ev["endat"] is None or ev["endat"] <= ev["startat"]:
        raise Bad("start/end required and end must be after start")
    if not isinstance(ev["payload"], dict):
        raise Bad("payload must be a JSON object")
    vals = (ev["kind"], ev["title"], ev["startat"], ev["endat"], ev["lottery_id"], db.jdump(ev["payload"]),
            ev["enabled"], ev["note"])
    if ev["id"] and db.q1("SELECT 1 FROM events WHERE id=?", (ev["id"],)) is None:
        raise Bad("event #%d no longer exists" % ev["id"])
    if ev["id"]:
        db.x("UPDATE events SET kind=?, title=?, startat=?, endat=?, lottery_id=?, payload=?, enabled=?, note=? WHERE id=?",
             vals + (ev["id"],))
        eid = ev["id"]
    else:
        eid = db.x("INSERT INTO events(kind,title,startat,endat,lottery_id,payload,enabled,note,created) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", vals + (settings.now(),))
    _, warn, _ = _check(ev["kind"], ev, settings.now(), eid)
    audit(request, "event.save", eid, {"kind": ev["kind"], "title": ev["title"], "startat": ev["startat"],
                                       "endat": ev["endat"], "enabled": ev["enabled"], "warnings": len(warn)})
    return redirect("/admin/events/%d" % eid, msg="saved%s" % (" with %d warning(s)" % len(warn) if warn else ""))


@post("/events/{eid}/toggle")
def event_toggle(request: Request, eid: int, f: Form = Depends(form)):
    db.x("UPDATE events SET enabled=1-enabled WHERE id=?", (eid,))
    audit(request, "event.toggle", eid)
    return redirect("/admin/events", msg="event #%d toggled" % eid)


@post("/events/{eid}/delete")
def event_delete(request: Request, eid: int, f: Form = Depends(form)):
    e = db.q1("SELECT * FROM events WHERE id=?", (eid,))
    db.x("DELETE FROM events WHERE id=?", (eid,))
    audit(request, "event.delete", eid, dict(e) if e else None)
    return redirect("/admin/events", msg="event #%d deleted" % eid)


@post("/events/{eid}/duplicate")
def event_duplicate(request: Request, eid: int, f: Form = Depends(form)):
    e = db.q1("SELECT * FROM events WHERE id=?", (eid,))
    if e is None:
        raise Bad("no such event")
    length = e["endat"] - e["startat"]
    last = db.q1("SELECT MAX(endat) m FROM events WHERE kind=?", (e["kind"],))["m"] or e["endat"]
    st = max(last + 1, settings.now())
    st = st - st % 86400 + (86400 if st % 86400 else 0)
    lid = None
    if e["kind"] == "lottery":
        lid = str(db.q1("SELECT COUNT(*)+1 n FROM events WHERE kind='lottery'")["n"])
        while db.q1("SELECT 1 FROM events WHERE kind='lottery' AND lottery_id=?", (lid,)):
            lid = str(int(lid) + 1)
    nid = db.x("INSERT INTO events(kind,title,startat,endat,lottery_id,payload,enabled,note,created) "
               "VALUES(?,?,?,?,?,?,0,?,?)", (e["kind"], e["title"], st, st + length, lid, e["payload"],
                                             "copy of #%d" % eid, settings.now()))
    audit(request, "event.duplicate", nid, {"from": eid})
    return redirect("/admin/events/%d" % nid, msg="copied as #%d (disabled, placed after the last %s) — review and enable"
                    % (nid, e["kind"]))


# ------------------------------------------------------------------ calendar & seasons

def _season_list(cfg, now, before=2, after=8):
    L = int(cfg.get("length_days", 50)) * 86400
    n0, st0 = int(cfg.get("anchor_no", 56)), int(cfg.get("anchor_st", 1795564800))
    n = n0 + (now - st0) // L
    out = []
    for k in range(n - before, n + after + 1):
        st = st0 + (k - n0) * L
        out.append({"no": k, "st": st, "et": st + L, "et_t": st + L - 86400, "current": k == n})
    return out


@get("/calendar")
def calendar(request: Request):
    now = settings.now()
    cfg = settings.get("season") or {}
    ev, nxt = h_core.season_pair(now)
    return render(request, "calendar.html", "Calendar & seasons", festive=settings.get("festive_calendar"),
                  festive_names=FESTIVE, mw=settings.get("material_warehouse") or {}, season_cfg=cfg,
                  ov=cfg.get("override") or {}, season=ev, next_season=nxt, seasons=_season_list(cfg, now), now=now)


@post("/calendar/festive")
def calendar_festive(request: Request, f: Form = Depends(form)):
    if f.bool("use_defaults"):
        settings.set("festive_calendar", None)
        audit(request, "settings.set", "festive_calendar", None)
        return redirect("/admin/calendar", msg="festive calendar: client built-in yearly defaults")
    cal = {}
    for name in FESTIVE:
        st, en = f.ts(name + "_start"), f.ts(name + "_end")
        if st is None and en is None:
            cal[name] = [0, 0]
            continue
        if st is None or en is None or en <= st:
            raise Bad("%s: need both start and end, end after start" % name)
        cal[name] = [st, en]
    settings.set("festive_calendar", cal)
    audit(request, "settings.set", "festive_calendar", cal)
    return redirect("/admin/calendar", msg="festive calendar saved (server windows override client defaults)")


@post("/calendar/warehouse")
def calendar_warehouse(request: Request, f: Form = Depends(form)):
    mid = f.s("id")
    if not mid:
        raise Bad("id required")
    st, en = f.ts("start"), f.ts("end")
    if st is None or en is None or en <= st:
        raise Bad("start/end required, end after start")
    val = {"id": mid, "start": st, "end": en}
    settings.set("material_warehouse", val)
    audit(request, "settings.set", "material_warehouse", val)
    return redirect("/admin/calendar", msg="version-update bonus saved")


@post("/calendar/season")
def calendar_season(request: Request, f: Form = Depends(form)):
    cfg = dict(settings.get("season") or {})
    cfg["anchor_no"] = f.int("anchor_no")
    cfg["anchor_st"] = f.ts("anchor_st")
    if cfg["anchor_st"] is None:
        raise Bad("anchor start required")
    cfg["length_days"] = f.int("length_days", 50)
    if cfg["length_days"] <= 0:
        raise Bad("length must be > 0")
    if f.bool("override_on"):
        st, et = f.ts("ov_st"), f.ts("ov_et")
        if st is None or et is None or et <= st:
            raise Bad("override: start/end required, end after start")
        ett = f.ts("ov_et_t")
        cfg["override"] = {"seasonNo": f.int("ov_no"), "seasonST": st, "seasonET": et,
                           "seasonET_T": ett if ett is not None else et - 86400, "curWeek": f.int("ov_week", 1)}
    else:
        cfg["override"] = None
    settings.set("season", cfg)
    audit(request, "settings.set", "season", cfg)
    return redirect("/admin/calendar", msg="season calendar saved")

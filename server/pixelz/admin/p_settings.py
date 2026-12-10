"""Settings (all settings.DEFS, typed editors), quick server state, login news, hot update zips."""
import json
import os
import re
import time

from fastapi import Depends, Request

from .. import config, db, settings
from .base import Bad, Form, audit, form, get, post, redirect, render

CHOICES = {
    "version_state": ["open", "sleep1", "sleep2", "sleep3", "close"],
    "open_ad": ["open", "close"], "test_ad": ["false", "true"], "charge_mode": ["deny", "grant"],
}
GROUPS = [
    ("Server / login gate", ["version_state", "maintenance", "time_offset", "strict_signature", "single_session",
                             "first_user_id", "zone"]),
    ("Login flags", ["is_open_rank", "open_level", "open_b_level", "auto_save_sec", "download_per_day", "open_ad",
                     "test_ad", "free_ads", "open_mine_status", "open_mecha_status", "operate", "open_christmas_status",
                     "android_ad_code", "ios_ad_code"]),
    ("Calendar", ["material_warehouse", "season", "festive_calendar"]),
    ("Content", ["login_news", "hot_update"]),
    ("Social / ranks / payments", ["friend_cap", "rank_length_max", "rank_boards", "daily_rank_boards", "free_iap", "charge_mode"]),
]
SPECIAL_PAGES = {"login_news": "/admin/news", "hot_update": "/admin/hotupdate", "season": "/admin/calendar",
                 "festive_calendar": "/admin/calendar", "material_warehouse": "/admin/calendar",
                 "rank_boards": "/admin/ranks", "daily_rank_boards": "/admin/ranks", "charge_mode": "/admin/orders"}


def _groups():
    seen = set()
    out = []
    for title, keys in GROUPS:
        ks = [k for k in keys if k in settings.DEFS]
        seen.update(ks)
        out.append((title, ks))
    rest = [k for k in settings.DEFS if k not in seen]
    for prefix, title in (("guild_", "Guild"), ("mine_", "Mine war")):
        ks = [k for k in rest if k.startswith(prefix)]
        if ks:
            out.append((title, ks))
            rest = [k for k in rest if k not in ks]
    if rest:
        out.append(("Other", rest))
    return out


def parse_value(key, raw):
    kind = settings.DEFS[key][2] if key in settings.DEFS else "json"
    raw = raw if raw is not None else ""
    if kind == "bool":
        return raw.strip().lower() in ("1", "true", "on", "yes")
    if kind == "int":
        try:
            return int(raw.strip())
        except ValueError:
            raise Bad("%s must be an integer" % key) from None
    if kind == "json":
        try:
            return json.loads(raw) if raw.strip() else None
        except ValueError as e:
            raise Bad("%s: invalid JSON (%s)" % (key, e)) from None
    return raw.strip() if kind == "str" else raw


@get("/settings")
def settings_page(request: Request):
    stored = {r["key"]: r for r in db.q("SELECT * FROM settings")}
    allv = settings.all_settings()
    extra = [r for k, r in stored.items() if k not in settings.DEFS]
    return render(request, "settings.html", "Settings", groups=_groups(), allv=allv, stored=stored, choices=CHOICES,
                  extra=extra, special=SPECIAL_PAGES, jdumps=_jdumps,
                  jrows=lambda v: max(2, min(14, _jdumps(v).count(chr(10)) + 1)))


def _jdumps(v):
    return json.dumps(v, ensure_ascii=False, indent=2)


@post("/settings/set")
def settings_set(request: Request, f: Form = Depends(form)):
    key = f.s("key")
    if key not in settings.DEFS:
        raise Bad("unknown setting %r" % key)
    old = settings.get(key)
    val = parse_value(key, f.get("value"))
    settings.set(key, val)
    audit(request, "settings.set", key, {"old": old, "new": val})
    return redirect("/admin/settings#s-" + key, msg="%s saved" % key)


@post("/settings/reset")
def settings_reset(request: Request, f: Form = Depends(form)):
    key = f.s("key")
    old = settings.get(key)
    db.x("DELETE FROM settings WHERE key=?", (key,))
    audit(request, "settings.reset", key, {"old": old})
    return redirect("/admin/settings#s-" + key, msg="%s reset to default" % key)


@post("/settings/time")
def settings_time(request: Request, f: Form = Depends(form)):
    mode = f.s("mode")
    old = int(settings.get("time_offset") or 0)
    if mode == "target":
        t = f.ts("target")
        if t is None:
            raise Bad("target time required")
        new = t - int(time.time())
    elif mode == "shift":
        new = old + f.int("shift")
    elif mode == "reset":
        new = 0
    else:
        new = f.int("offset", 0)
    settings.set("time_offset", int(new))
    audit(request, "settings.set", "time_offset", {"old": old, "new": new})
    return redirect("/admin/settings#quick", msg="time_offset = %d s" % new)


@post("/settings/state")
def settings_state(request: Request, f: Form = Depends(form)):
    vs = f.s("version_state") or "open"
    mt = f.bool("maintenance")
    old = {"version_state": settings.get("version_state"), "maintenance": settings.get("maintenance")}
    settings.set("version_state", vs)
    settings.set("maintenance", mt)
    audit(request, "settings.state", "", {"old": old, "new": {"version_state": vs, "maintenance": mt}})
    return redirect("/admin/settings#quick", msg="versionState=%s, maintenance=%s" % (vs, mt))


# ------------------------------------------------------------------ login news

def _news():
    v = settings.get("login_news") or []
    return v if isinstance(v, list) else []


@get("/news")
def news(request: Request):
    now = settings.now()
    items = []
    for i, it in enumerate(_news()):
        it = it if isinstance(it, dict) else {"title": str(it)}
        st, en = it.get("start"), it.get("end")
        vis = not (st and now < int(st)) and not (en and now >= int(en))
        items.append({"i": i, "it": it, "visible": vis})
    return render(request, "news.html", "Login news", items=items)


@post("/news/save")
def news_save(request: Request, f: Form = Depends(form)):
    lst = _news()
    item = {"title": f.get("title").strip(), "content": f.get("content")}
    if f.s("lang"):
        item["lang"] = f.s("lang")
    st, en = f.ts("start"), f.ts("end")
    if st:
        item["start"] = st
    if en:
        item["end"] = en
    if not item["title"] and not item["content"].strip():
        raise Bad("title or content required")
    idx = f.opt_int("i")
    if idx is not None and 0 <= idx < len(lst):
        lst[idx] = item
    else:
        lst.append(item)
    settings.set("login_news", lst)
    audit(request, "news.save", idx if idx is not None else "new", item)
    return redirect("/admin/news", msg="news saved")


@post("/news/delete")
def news_delete(request: Request, f: Form = Depends(form)):
    lst = _news()
    idx = f.int("i")
    if not 0 <= idx < len(lst):
        raise Bad("no such item")
    gone = lst.pop(idx)
    settings.set("login_news", lst)
    audit(request, "news.delete", idx, gone)
    return redirect("/admin/news", msg="news item deleted")


@post("/news/move")
def news_move(request: Request, f: Form = Depends(form)):
    lst = _news()
    idx, d = f.int("i"), f.int("d")
    j = idx + d
    if 0 <= idx < len(lst) and 0 <= j < len(lst):
        lst[idx], lst[j] = lst[j], lst[idx]
        settings.set("login_news", lst)
        audit(request, "news.move", idx, {"to": j})
    return redirect("/admin/news")


# ------------------------------------------------------------------ hot update

NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.zip$")


def _zips():
    out = []
    for n in sorted(os.listdir(config.HOTUPDATE_DIR)):
        p = os.path.join(config.HOTUPDATE_DIR, n)
        if os.path.isfile(p):
            st = os.stat(p)
            out.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime)})
    return out


@get("/hotupdate")
def hotupdate(request: Request):
    base = str(request.base_url).rstrip("/")
    return render(request, "hotupdate.html", "Hot update", hu=settings.get("hot_update") or {}, files=_zips(), base=base,
                  hdir=config.HOTUPDATE_DIR)


@post("/hotupdate/upload")
def hotupdate_upload(request: Request, f: Form = Depends(form)):
    fl = f.file("file")
    if not fl:
        raise Bad("choose a file")
    name = os.path.basename(f.s("name") or fl[0]).replace(" ", "_")
    if not name.lower().endswith(".zip"):
        name += ".zip"
    if not NAME_RE.match(name):
        raise Bad("bad file name %r (letters, digits, . _ - only)" % name)
    if fl[1][:2] != b"PK":
        raise Bad("not a zip file")
    with open(os.path.join(config.HOTUPDATE_DIR, name), "wb") as out:
        out.write(fl[1])
    audit(request, "hotupdate.upload", name, {"size": len(fl[1])})
    return redirect("/admin/hotupdate", msg="uploaded %s (%d bytes)" % (name, len(fl[1])))


@post("/hotupdate/delete")
def hotupdate_delete(request: Request, f: Form = Depends(form)):
    name = os.path.basename(f.s("name"))
    p = os.path.join(config.HOTUPDATE_DIR, name)
    if not os.path.isfile(p):
        raise Bad("no such file")
    os.remove(p)
    audit(request, "hotupdate.delete", name)
    return redirect("/admin/hotupdate", msg="deleted %s" % name)


@post("/hotupdate/config")
def hotupdate_config(request: Request, f: Form = Depends(form)):
    old = settings.get("hot_update") or {}
    val = {"enabled": f.bool("enabled"), "id": f.int("id", 0), "url": f.s("url")}
    if val["enabled"] and not val["url"]:
        raise Bad("url required when enabled")
    settings.set("hot_update", val)
    audit(request, "settings.set", "hot_update", {"old": old, "new": val})
    return redirect("/admin/hotupdate", msg="hot update %s" % ("ENABLED" if val["enabled"] else "disabled"))


@post("/hotupdate/use")
def hotupdate_use(request: Request, f: Form = Depends(form)):
    name = os.path.basename(f.s("name"))
    if not os.path.isfile(os.path.join(config.HOTUPDATE_DIR, name)):
        raise Bad("no such file")
    base = (f.s("base") or str(request.base_url)).rstrip("/")
    old = settings.get("hot_update") or {}
    val = {"enabled": True, "id": int(old.get("id") or 0) + 1, "url": "%s/hotupdate/%s" % (base, name)}
    settings.set("hot_update", val)
    audit(request, "settings.set", "hot_update", {"old": old, "new": val})
    return redirect("/admin/hotupdate", msg="clients will download %s (id %d)" % (val["url"], val["id"]))

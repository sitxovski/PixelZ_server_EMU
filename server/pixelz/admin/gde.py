"""Read-only lookups into the decompiled client data: GDE item keys -> names (cn/en/ru), ChargeRoot packages,
holiday quests. Loaded lazily from decompiled/gde/gde_data.json + decompiled/lang/lang_{en,ru}.txt
(lines `chinese||translation`). Missing files -> empty catalog (the UI still accepts free-form keys).
"""
import json
import os
import threading

from .base import PROJECT_DIR

GDE_PATH = os.path.join(PROJECT_DIR, "decompiled", "gde", "gde_data.json")
LANG_DIR = os.path.join(PROJECT_DIR, "decompiled", "lang")
ITEM_TYPES = {1: "weapon?", 2: "armor?", 5: "material", 8: "box", 9: "currency/other"}

_lock = threading.Lock()
_cat = None


def _lang(code):
    out = {}
    path = os.path.join(LANG_DIR, "lang_%s.txt" % code)
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if "||" in line:
                cn, tr = line.split("||", 1)
                out.setdefault(cn, tr)
    return out


def catalog():
    global _cat
    if _cat is not None:
        return _cat
    with _lock:
        if _cat is not None:
            return _cat
        cat = {"items": [], "by_key": {}, "charges": [], "quests": [], "loaded": False, "error": ""}
        try:
            with open(GDE_PATH, encoding="utf-8") as f:
                d = json.load(f)
            en, ru = _lang("en"), _lang("ru")

            def tr(cn):
                return en.get(cn, ""), ru.get(cn, "")

            for k, v in d.items():
                if not isinstance(v, dict) or k.startswith("_gde"):
                    continue
                sch = v.get("_gdeSchema")
                if sch == "ItemRoot":
                    cn = str(v.get("name", ""))
                    e, r = tr(cn)
                    it = {"key": k, "cn": cn, "en": e, "ru": r, "type": v.get("type"), "sub": v.get("subType"),
                          "rarity": v.get("rarity")}
                    cat["items"].append(it)
                    cat["by_key"][k] = it
                elif sch == "ChargeRoot":
                    cn = str(v.get("title", ""))
                    e, r = tr(cn)
                    rewards = []
                    for i in range(1, 6):
                        rk, rc = v.get("reward_%d" % i), v.get("reward_count_%d" % i)
                        if rk and rk != "0":
                            rewards.append({"name": rk, "count": rc})
                    cat["charges"].append({"key": k, "cn": cn, "en": e, "ru": r, "price_en": v.get("price_en"),
                                           "price_cn": v.get("price_cn"), "rewards": rewards})
                elif sch == "HolidayQuestRoot":
                    cn = str(v.get("name", ""))
                    e, r = tr(cn)
                    val = v.get("value1")
                    cat["quests"].append({"key": k, "id": k.rsplit("_", 1)[-1], "cn": cn.replace("{0}", str(val)),
                                          "en": e.replace("{0}", str(val)), "ru": r.replace("{0}", str(val))})

            def nat(key):
                head = key.rstrip("0123456789")
                tail = key[len(head):]
                return head, int(tail) if tail else -1

            cat["items"].sort(key=lambda i: nat(i["key"]))
            cat["charges"].sort(key=lambda c: nat(c["key"]))
            cat["quests"].sort(key=lambda q: nat(q["key"]))
            cat["loaded"] = True
        except (OSError, ValueError) as e:
            cat["error"] = "%s: %s" % (type(e).__name__, e)
        _cat = cat
        return cat


def item_label(key):
    it = catalog()["by_key"].get(key)
    if it is None:
        if key == "card":
            return "web point card (gold)"
        ch = next((c for c in catalog()["charges"] if c["key"] == key), None)
        return (ch["en"] or ch["cn"]) if ch else ""
    return it["en"] or it["ru"] or it["cn"]


def rewards_label(rewards):
    out = []
    for r in rewards or []:
        name = str(r.get("name", ""))
        lab = item_label(name)
        out.append("%s×%s%s" % (name, r.get("count", ""), " (%s)" % lab if lab else ""))
    return ", ".join(out)


CHARGE_KEYS = ["charge_1", "charge_2", "charge_3", "charge_4", "charge_5", "charge_6", "charge_16"]


def charge_keys():
    ks = [c["key"] for c in catalog()["charges"]]
    return ks or CHARGE_KEYS

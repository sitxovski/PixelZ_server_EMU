"""Offline self-check of pixelz/bot_profiles.py (no server needed).

Usage: python -I server/tests/test_bot_profiles.py          (also collectable by pytest: test_bot_profiles)

Every generated string is validated with the parsing rules the client applies to other players' profiles
(docs/api_db/notes/user_core.md, "Public profile string formats"). The same validator is first run on real
profiles captured from the original server, so the rules are known to accept genuine data.
If decompiled/gde/gde_data.json exists, every item / affix / table key is also checked against the full GDE.
"""
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from pixelz import bot_profiles  # noqa: E402
from pixelz.bot_profiles import make_profile  # noqa: E402

GDE_PATH = os.path.join(HERE, "..", "..", "decompiled", "gde", "gde_data.json")
LEVELS = [1, 5, 10, 20, 30, 43, 60]
SEEDS = [1, 7, 20261206000, 20261206123, 424242]

REQUIRED = ["base_info", "equip_list", "weapon_list", "item_about_list_1", "item_about_list_2", "item_about_list_3",
            "item_about_list", "prop_info", "pet_info", "pet_info_2", "follower_info", "bodyTool_info",
            "player_skin", "kit_info", "ji_jia_list", "wing_info", "eq_break_info", "skin_info", "s_s_info",
            "displayName", "nameFlag"]
EQUIP_SLOTS = ["clothes", "shose", "pants", "hat", "armor"]
WEAPON_SLOTS = ["near", "usp", "ak"]
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^\d+(\.\d+)?$")            # Single.Parse: '.' decimals only (no ',' / exponent)
LOCAL_RE = re.compile(r"^(\d{8})\^(\d+)$")

# Real profiles from the original server (captures/net_session_2.flows.jsonl): a level-43 player (name replaced)
# and the project owner's own level-5 upload. Item strings verbatim.
REAL_SAMPLES = [
    {"base_info": "Sample|10|43|1450|3,1|48|12|22|19",
     "equip_list": "clothes_35_6*20261201^465|shose_42_6*20261205^505|pants_43_6*20261205^601|hat_38_6*20261204^672|"
                   "armor_37_6*20261204^958|null|null",
     "weapon_list": "near1_40_5*20261205^204|usp3_40_5*20261205^356|ak4_40_5*20261205^201|near1_40_5*20261205^204",
     "item_about_list_1": "pet5_0_5*1*20261204^330*0*0*0*epic_34_5*epic_21_7*0*0*0*p_s_1#0#0*1*0|bodyTool3_0_5*1*"
                          "20261204^126*10*0*1900*epic_32_4*epic_24_3*0*0*0*0|bodyTool4_0_5*1*20261202^720*12*0*2800*"
                          "epic_32_3*epic_22_4*0*0*0*0|near1_40_5*1*20261205^204*1*20261205^195*0*epic_52_3*epic_26_7*"
                          "epic_22_6*0*0*0*0*0*0*0#0#0#0*0|stone1_0_5*1*20261205^195*stone_4001_7*1*0|usp3_40_5*1*"
                          "20261205^356*0*20261205^187*0*epic_21_3*epic_24_7*0*epic_1002_5*0*0*0*0*0*0#0#0#0*0|"
                          "stone12_0_3*1*20261205^187*stone_4012_3*1*0|ak4_40_5*1*20261205^201*1*20261128^372*0*"
                          "epic_22_7*epic_26_4*0*0*0*0*0*0*0*0#0#0#0*0|stone12_0_4*1*20261128^372*stone_4012_4*1*0|end",
     "item_about_list_2": "clothes_35_6*1*20261201^465*0*20261204^235*0*epic_52_6*epic_29_5*epic_16_5*0*0*0*0*0*0*"
                          "0#0#0#0*2#2#1#3#3|stone14_0_4*1*20261204^235*stone_4014_4*1*0|shose_42_6*1*20261205^505*0*"
                          "20261203^355*0*epic_26_6*epic_29_6*epic_28_5*epic_1011_8*0*0*0*0*0*0#0#0#0*1#1#2#3#2|"
                          "stone12_0_2*1*20261203^355*stone_4012_2*1*0|pants_43_6*1*20261205^601*0*20261205^493*0*"
                          "epic_29_8*epic_30_8*epic_24_6*epic_1019_8*epic_1014_6*0*0*0*0*0#0#0#0*1#2#3#3#1|stone14_0_4*"
                          "1*20261205^493*stone_4014_4*1*0|hat_38_6*1*20261204^672*0*20261206^338*0*epic_27_5*"
                          "epic_33_5*epic_34_5*epic_1012_6*0*0*0*0*0*0#0#0#0*1#1#3#3#1|stone5_0_4*1*20261206^338*"
                          "stone_4005_4*1*0|armor_37_6*1*20261204^958*0*20261203^103*0*epic_17_8*epic_30_5*epic_34_6*"
                          "0*0*0*0*0*0*0#0#0#0*3#2#1#1#2|stone12_0_3*1*20261203^103*stone_4012_3*1*0|end",
     "item_about_list_3": "end", "prop_info": "43|4612|749|20178|0.1182|0.1785|0.125|0.6686",
     "pet_info": "pet5_0_5*20261204^330", "pet_info_2": "null", "follower_info": "Farmer*43",
     "bodyTool_info": "bodyTool3_0_5*20261204^126|bodyTool4_0_5*20261202^720", "player_skin": "0",
     "kit_info": "null", "ji_jia_list": "null|null|null|null|null|null|null|null", "wing_info": "null",
     "eq_break_info": "0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0",
     "skin_info": "0,0,0,0,0,0,0,0,0,0,0,0", "s_s_info": "", "displayName": "Sample", "nameFlag": "0,7,10,13"},
    {"base_info": "NULL|1|6|210|1,3|0|4|1|0",
     "equip_list": "clothes_1_2*20261206^361|shose_2_2*20261206^359|pants_3_1*20261206^360|hat_5_2*20261206^371|"
                   "armor_5_2*20261206^363|null|null",
     "weapon_list": "near1_1_1*20261206^308|usp1_1_4*20261206^311|ak1_1_2*20261206^362|ak1_1_2*20261206^362",
     "item_about_list_1": "pet5_0_4*1*20261206^413*0*0*0*epic_31_2*epic_29_1*0*0*0*0#0#0*0*0|near1_1_1*1*"
                          "20261206^308*0*0*0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|usp1_1_4*1*20261206^311*0*0*0*epic_52_2*0*0*"
                          "0*0*0*0*0*0*0#0#0#0*0|ak1_1_2*1*20261206^362*0*0*0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|end",
     "item_about_list_2": "clothes_1_2*1*20261206^361*0*0*0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|shose_2_2*1*20261206^359*0*0*"
                          "0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|pants_3_1*1*20261206^360*0*0*0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|"
                          "hat_5_2*1*20261206^371*0*0*0*0*0*0*0*0*0*0*0*0*0#0#0#0*0|armor_5_2*1*20261206^363*0*0*0*0*"
                          "0*0*0*0*0*0*0*0*0#0#0#0*0|end",
     "item_about_list_3": "end", "prop_info": "6|189|44|880|0.002|0.002|0.01|0.21",
     "pet_info": "pet5_0_4*20261206^413", "pet_info_2": "null", "follower_info": "null", "bodyTool_info": "null",
     "player_skin": "0", "kit_info": "null", "ji_jia_list": "null|null|null|null|null|null|null|null",
     "wing_info": "null", "eq_break_info": "0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0#0|0|0|0",
     "skin_info": "0,0,0,0,0,0,0,0,0,0,0,0", "s_s_info": "", "displayName": "", "nameFlag": "0"},
]

fails = []
n_checks = [0]


def check(name, cond, info=""):
    n_checks[0] += 1
    if not cond:
        fails.append(name)
        print("FAIL " + name + "  -> " + str(info)[:400])


# ------------------------------------------------------------------------------------------- reference tables
DATA = bot_profiles.data()
GDE = None
if os.path.exists(GDE_PATH):
    with open(GDE_PATH, encoding="utf-8") as f:
        GDE = json.load(f)


def gde_has(key, schema=None):
    if GDE is None:
        return True
    v = GDE.get(key)
    return isinstance(v, dict) and (schema is None or v.get("_gdeSchema") == schema)


def is_int(s):
    return bool(INT_RE.match(s)) and -2 ** 31 <= int(s) < 2 ** 31


def valid_local(s):
    m = LOCAL_RE.match(s)
    if not m:
        return False
    try:
        dt.datetime.strptime(m.group(1), "%Y%m%d")
    except ValueError:
        return False
    return is_int(m.group(2)) and int(m.group(2)) >= 1


def gear_key(key):
    """-> (slot, base, item_level, rarity) or None. Key '<base>_<itemLevel>_<rarity>', GDE '<base>_<lvl>_1'."""
    m = re.match(r"^([a-z]+\d*)_(\d+)_(\d+)$", key)
    if not m:
        return None
    base, il, r = m.group(1), int(m.group(2)), int(m.group(3))
    for slot, bases in DATA["gear"].items():
        if base in bases:
            ok = str(il) in bases[base] or (GDE is not None and gde_has("%s_%d_1" % (base, il), "ItemRoot"))
            if ok and 1 <= r <= 8 and gde_has("%s_%d_1" % (base, il), "ItemRoot") \
                    and gde_has("eq_%s_%d_1" % (base, il), "EquipRoot"):
                return slot, base, il, r
    return None


def valid_epic(s):
    if s == "0":
        return True
    m = re.match(r"^epic_(\d+)_(\d+)$", s)
    return bool(m) and int(m.group(1)) in DATA["epic_types"] and 1 <= int(m.group(2)) <= 10 \
        and gde_has(s, "EquipEpicRoot")


# ------------------------------------------------------------------------------------------- entry parsers
def parse_entry(tag, e):
    """Validate one item_about entry; returns (kind, key, local, stone_local) or None."""
    f = e.split("*")
    key = f[0]
    if re.match(r"^stone\d+_0_\d+$", key):
        n = int(key[5:].split("_")[0])
        check(tag + " stone fields", len(f) == 6, e)
        check(tag + " stone item", str(n) in DATA["stones"] and gde_has("stone%d_0_1" % n, "ItemRoot"), e)
        m = re.match(r"^stone_(\d+)_(\d+)$", f[3] if len(f) > 3 else "")
        check(tag + " stone affix", bool(m) and int(m.group(1)) == 4000 + n
              and 1 <= int(m.group(2)) <= DATA["stones"].get(str(n), 0) and gde_has(f[3], "StoneRoot"), e)
        check(tag + " stone flags", f[1] == "1" and f[4:6] == ["1", "0"], e)
        check(tag + " stone local", valid_local(f[2]), e)
        return "stone", key, f[2], None
    if re.match(r"^pet\d+_0_\d+$", key):
        n, r = int(key[3:].split("_")[0]), int(key.split("_")[-1])
        check(tag + " pet fields", len(f) == 14, e)
        check(tag + " pet item", n in DATA["pets"] and gde_has("pet%d_0_1" % n, "ItemRoot") and 1 <= r <= 7, e)
        check(tag + " pet local", valid_local(f[2]), e)
        check(tag + " pet ints", all(is_int(x) for x in f[3:6] + f[12:14]), e)
        check(tag + " pet epics", all(valid_epic(x) for x in f[6:11]), e)
        skills = f[11].split("#")
        check(tag + " pet skills", len(skills) == 3 and all(
            s == "0" or (s in DATA["pet_skills"].get(str(5 + i), []) and r >= 5 + i and gde_has(s, "PetSkillRoot"))
            for i, s in enumerate(skills)), e)
        return "pet", key, f[2], None
    if re.match(r"^bodyTool\d+_0_\d+$", key):
        n, r = key[8:].split("_")[0], int(key.split("_")[-1])
        check(tag + " bodyTool fields", len(f) == 12, e)
        check(tag + " bodyTool item", n in DATA["body_tools"] and r in DATA["body_tool_rarities"]
              and gde_has("bodyTool%s_0_1" % n, "ItemRoot"), e)
        check(tag + " bodyTool ints", all(is_int(x) for x in f[3:6] + f[11:12]), e)
        if all(is_int(x) for x in f[3:6]):
            lv, exp = int(f[3]), int(f[5])
            tab = DATA["body_tools"].get(n, [])
            check(tag + " bodyTool level", 1 <= lv <= len(tab) and gde_has("bodyTool%s_%d" % (n, lv),
                                                                            "BodyToolRoot"), e)
            if 1 <= lv <= len(tab):
                lo, hi = (tab[lv - 1][2], tab[lv - 1][3]) if r == 7 else (tab[lv - 1][0], tab[lv - 1][1])
                check(tag + " bodyTool exp in level range", lo <= exp < max(hi, lo + 1), (e, lo, hi))
        check(tag + " bodyTool epics", all(valid_epic(x) for x in f[6:11]), e)
        check(tag + " bodyTool local", valid_local(f[2]), e)
        return "bodyTool", key, f[2], None
    g = gear_key(key)
    check(tag + " gear key valid", g is not None, e)
    check(tag + " gear fields", len(f) == 17, e)
    if len(f) != 17:
        return None
    check(tag + " gear count/local", f[1] == "1" and valid_local(f[2]), e)
    check(tag + " gear flags", f[3] in ("0", "1") and f[5] == "0" and all(x == "0" for x in f[11:15]), e)
    check(tag + " gear stone ref", f[4] == "0" or valid_local(f[4]), e)
    check(tag + " gear epics", all(valid_epic(x) for x in f[6:11]), e)
    check(tag + " gear epic slots", all(x == "0" or int(x.split("_")[1]) < 1000 for x in f[6:9])
          and all(x == "0" or int(x.split("_")[1]) >= 1000 for x in f[9:11]), e)
    check(tag + " gear rocks", f[15].split("#") == ["0"] * 4, e)
    rk = f[16].split("#")
    check(tag + " gear rock epics", f[16] == "0" or (len(rk) == 5 and all(x in ("1", "2", "3") for x in rk)
                                                   and gde_has("rock_epic_1_%s" % rk[0], "RockEpicRoot")), e)
    return ("weapon" if g and g[0] in WEAPON_SLOTS else "equip"), key, f[2], (f[4] if f[4] != "0" else None)


def parse_about(tag, s):
    parts = s.split("|")
    check(tag + " ends with 'end'", parts[-1] == "end" and parts.count("end") == 1, s[-80:])
    out = []
    for e in parts[:-1]:
        r = parse_entry(tag, e)
        if r:
            out.append(r)
    return out


def parse_ref(tag, s):
    p = s.split("*")
    check(tag + " ref '<key>*<local>'", len(p) == 2 and valid_local(p[1]), s)
    return tuple(p) if len(p) == 2 else (s, "")


# ------------------------------------------------------------------------------------------- profile validator
def validate(tag, p, level=None, real=False):
    required = [k for k in REQUIRED if not (real and k == "item_about_list")]   # the server never sent it
    for k in required:
        check(tag + " has " + k, k in p and isinstance(p[k], str), k)
    if any(k not in p for k in required):
        return

    # base_info: name|shelterLv|level|achievements*10|difficulty,chapter|science|B floor|deep hole|survivors
    b = p["base_info"].split("|")
    check(tag + " base_info 9 fields", len(b) == 9, p["base_info"])
    if len(b) == 9:
        check(tag + " base_info name", b[0] != "" and not any(c in b[0] for c in "*#^,"), b[0])
        check(tag + " base_info ints", all(is_int(x) for x in b[1:4] + b[5:9]), p["base_info"])
        dc = b[4].split(",")
        check(tag + " base_info progress", len(dc) == 2 and all(is_int(x) for x in dc)
              and 1 <= int(dc[0]) <= 11 and 1 <= int(dc[1]) <= 21, b[4])
        if is_int(b[2]):
            check(tag + " base_info level in GDE", str(int(b[2])) in DATA["levels"] and gde_has("level" + b[2],
                                                                                                "PlayerRoot"), b[2])
            if level is not None:
                check(tag + " base_info level", int(b[2]) == level, b[2])
        check(tag + " shelter level <= 40", is_int(b[1]) and 1 <= int(b[1]) <= 40, b[1])
        check(tag + " achievements x10", is_int(b[3]) and int(b[3]) % 10 == 0, b[3])

    # prop_info: level|atk|def|maxHp|dodge|hit|crit|critDmg
    pr = p["prop_info"].split("|")
    check(tag + " prop_info 8 fields", len(pr) == 8, p["prop_info"])
    if len(pr) == 8:
        check(tag + " prop_info ints", all(is_int(x) for x in pr[:4]), p["prop_info"])
        check(tag + " prop_info floats", all(FLOAT_RE.match(x) for x in pr[4:]), p["prop_info"])
        if level is not None:
            check(tag + " prop_info level", pr[0] == str(level), pr[0])
            check(tag + " prop_info sane", 0 < int(pr[1]) and 0 < int(pr[3]) and float(pr[7]) >= 0.2, pr)

    about1 = parse_about(tag + " about1", p["item_about_list_1"])
    about2 = parse_about(tag + " about2", p["item_about_list_2"])
    check(tag + " about3", p["item_about_list_3"] == "end", p["item_about_list_3"])
    if not real:
        check(tag + " item_about_list joined", p["item_about_list"] == "|".join(
            (p["item_about_list_1"], p["item_about_list_2"], p["item_about_list_3"])))
    all_items = about1 + about2
    locals_seen = [(k, loc) for _, k, loc, _ in all_items]
    check(tag + " item local keys unique", len(set(loc for _, loc in locals_seen)) == len(locals_seen),
          locals_seen)
    by_ref = {(k, loc): (kind, st) for kind, k, loc, st in all_items}
    by_local = {loc: kind for kind, k, loc, st in all_items}
    for kind, k, loc, st in all_items:
        if st:
            check(tag + " stone ref resolves", by_local.get(st) == "stone", (k, st))
    check(tag + " about1 holds no equipment", all(kind != "equip" for kind, *_ in about1), about1)
    check(tag + " about2 holds equipment only", all(kind in ("equip", "stone") for kind, *_ in about2), about2)

    # weapon_list: 4 slots (near|usp|ak|in hand)
    w = p["weapon_list"].split("|")
    check(tag + " weapon_list 4 slots", len(w) == 4, p["weapon_list"])
    refs = []
    for i, s in enumerate(w[:4]):
        if s == "null":
            refs.append(None)
            continue
        k, loc = parse_ref(tag + " weapon", s)
        g = gear_key(k)
        if i < 3:
            check(tag + " weapon slot type", g is not None and g[0] == WEAPON_SLOTS[i], s)
        check(tag + " weapon has about entry", by_ref.get((k, loc), ("",))[0] == "weapon", s)
        refs.append(s)
    if len(w) == 4 and not real:
        check(tag + " weapon in hand is one of slots 1-3", (w[3] == "null" and all(r is None for r in refs[:3]))
              or w[3] in w[:3], p["weapon_list"])

    # equip_list: 7 slots clothes|shose|pants|hat|armor|null|null
    e = p["equip_list"].split("|")
    check(tag + " equip_list 7 slots", len(e) == 7 and e[5:] == ["null", "null"], p["equip_list"])
    for i, s in enumerate(e[:5]):
        if s == "null":
            continue
        k, loc = parse_ref(tag + " equip", s)
        g = gear_key(k)
        check(tag + " equip slot type", g is not None and g[0] == EQUIP_SLOTS[i], s)
        check(tag + " equip has about entry", by_ref.get((k, loc), ("",))[0] == "equip", s)
        if level is not None and g:
            check(tag + " equip item level <= player level", g[2] <= level, s)
    for s in w[:3]:
        g = gear_key(s.split("*")[0]) if s != "null" else None
        if level is not None and g:
            check(tag + " weapon item level <= player level", g[2] <= level, s)

    # pet / body tools / follower
    if p["pet_info"] != "null":
        k, loc = parse_ref(tag + " pet_info", p["pet_info"])
        check(tag + " pet has about entry", by_ref.get((k, loc), ("",))[0] == "pet", p["pet_info"])
    check(tag + " pet_info_2", p["pet_info_2"] == "null", p["pet_info_2"])
    if p["bodyTool_info"] != "null":
        for s in p["bodyTool_info"].split("|"):
            k, loc = parse_ref(tag + " bodyTool_info", s)
            check(tag + " bodyTool has about entry", by_ref.get((k, loc), ("",))[0] == "bodyTool", s)
    if p["follower_info"] != "null":
        fp = p["follower_info"].split("*")
        check(tag + " follower_info", len(fp) == 2 and fp[0] in DATA["followers"] and is_int(fp[1])
              and 1 <= int(fp[1]) <= 220 and gde_has("%s_level_%s" % (fp[0], fp[1]), "FollowerFightRoot"),
              p["follower_info"])
        if level is not None and len(fp) == 2 and is_int(fp[1]):
            check(tag + " follower level <= player level", int(fp[1]) <= level, p["follower_info"])

    # fixed-shape fields
    check(tag + " player_skin", is_int(p["player_skin"]), p["player_skin"])
    check(tag + " kit_info", p["kit_info"] == "null", p["kit_info"])
    check(tag + " ji_jia_list", p["ji_jia_list"].split("|") == ["null"] * 8, p["ji_jia_list"])
    check(tag + " wing_info", p["wing_info"] == "null", p["wing_info"])
    eb = p["eq_break_info"].split("#")
    check(tag + " eq_break_info", len(eb) == 6 and all(len(g.split("|")) == 4 and all(is_int(x) for x in g.split("|"))
                                                        for g in eb), p["eq_break_info"])
    sk = p["skin_info"].split(",")
    check(tag + " skin_info", len(sk) == 12 and all(is_int(x) for x in sk), p["skin_info"])
    nf = p["nameFlag"].split(",")
    check(tag + " nameFlag", nf[0] in ("0", "1") and all(is_int(x) and int(x) in DATA["titles"]
                                                          and gde_has("title_" + x, "TitleRoot") for x in nf[1:]),
          p["nameFlag"])


# ------------------------------------------------------------------------------------------- tests
def test_bot_profiles():
    for i, s in enumerate(REAL_SAMPLES):                  # the rules must accept genuine data
        validate("real#%d" % i, s, real=True)

    profiles = {}
    for seed in SEEDS:
        for lv in LEVELS:
            p = make_profile(seed, lv, "Bot_%d" % (seed % 1000))
            profiles[(seed, lv)] = p
            validate("seed=%d lv=%d" % (seed, lv), p, level=lv)
            check("deterministic seed=%d lv=%d" % (seed, lv), make_profile(seed, lv, "Bot_%d" % (seed % 1000)) == p)
            b = p["base_info"].split("|")
            if lv < bot_profiles.PET_OPEN:
                check("no pet below lv%d (lv=%d)" % (bot_profiles.PET_OPEN, lv), p["pet_info"] == "null")
            else:
                check("pet from lv%d (lv=%d)" % (bot_profiles.PET_OPEN, lv), p["pet_info"] != "null")
            n_tools = 0 if p["bodyTool_info"] == "null" else len(p["bodyTool_info"].split("|"))
            want = 2 if lv >= bot_profiles.BODY_TOOL_2_OPEN else (1 if lv >= bot_profiles.BODY_TOOL_OPEN else 0)
            check("body tools by level (lv=%d)" % lv, n_tools == want, p["bodyTool_info"])
            check("name in base_info", b[0] == "Bot_%d" % (seed % 1000), b[0])

    check("seeds differ", make_profile(1, 43, "A") != make_profile(2, 43, "A"))
    check("today shifts local keys", make_profile(1, 43, "A", today=dt.date(2027, 3, 1))["equip_list"]
          != make_profile(1, 43, "A")["equip_list"])
    check("base_city_level override", make_profile(1, 43, "A", base_city_level=17)["base_info"].split("|")[1] == "17")
    p = make_profile(3, 30, "Bad|Na*me,#^")
    check("name sanitised", p["base_info"].split("|")[0] == "BadName" and p["displayName"] == "BadName",
          p["base_info"])
    check("empty name -> NULL", make_profile(3, 30, "")["base_info"].startswith("NULL|"))
    check("level clamped", make_profile(3, 99, "A")["prop_info"].startswith("60|"))

    # scaling: average gear rarity / attack grow with level
    def avg_rarity(p):
        rs = [int(s.split("*")[0].rsplit("_", 1)[1]) for s in p["equip_list"].split("|") + p["weapon_list"].split("|")
              if s != "null"]
        return sum(rs) / len(rs)

    for lo, hi in zip(LEVELS, LEVELS[1:]):
        ra = sum(avg_rarity(profiles[(s, lo)]) for s in SEEDS) / len(SEEDS)
        rb = sum(avg_rarity(profiles[(s, hi)]) for s in SEEDS) / len(SEEDS)
        aa = sum(int(profiles[(s, lo)]["prop_info"].split("|")[1]) for s in SEEDS)
        ab = sum(int(profiles[(s, hi)]["prop_info"].split("|")[1]) for s in SEEDS)
        check("rarity grows lv%d->lv%d" % (lo, hi), rb >= ra - 0.6, (ra, rb))      # few seeds: allow noise
        check("attack grows lv%d->lv%d" % (lo, hi), ab > aa, (aa, ab))

    first = sum(avg_rarity(profiles[(s, LEVELS[0])]) for s in SEEDS) / len(SEEDS)
    last = sum(avg_rarity(profiles[(s, LEVELS[-1])]) for s in SEEDS) / len(SEEDS)
    check("rarity lv%d << lv%d" % (LEVELS[0], LEVELS[-1]), last >= first + 3, (first, last))

    print("%d checks, %d failed%s" % (n_checks[0], len(fails), "" if GDE else " (GDE file absent: table checks only)"))
    assert not fails, fails[:20]


if __name__ == "__main__":
    try:
        test_bot_profiles()
    except AssertionError:
        sys.exit(1)
    print("OK")

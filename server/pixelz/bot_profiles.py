"""Deterministic generator of realistic public profiles for bot players.

make_profile(seed, level, name) returns the exact strings that the client uploads with user.savePlayerData
(MyHttpUtil.updateMyData @0x1B8AB7C) and that game.getOtherPlayerData hands back to other players.
Formats, field meanings and sources: docs/api_db/notes/user_core.md, section "Public profile string formats".

Gear keys, stats and level tables come from the GDE subset in data/bot_items.json (tools/gen_bot_items.py).
Pure stdlib; same (seed, level, name, today, base_city_level) -> same dict.
"""
from __future__ import annotations

import datetime as _dt
import json as _json
import os as _os
import random as _random

VERSION = "2"                                   # bump when the output changes (bots.py regenerates bot profiles)
REFERENCE_DATE = _dt.date(2026, 12, 6)          # default "today" for item local keys (original server EOL capture)
MIN_LEVEL, MAX_LEVEL = 1, 60

_DATA_PATH = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "bot_items.json")
_DATA = None


def data() -> dict:
    global _DATA
    if _DATA is None:
        with open(_DATA_PATH, encoding="utf-8") as f:
            _DATA = _json.load(f)
    return _DATA


# ---------------------------------------------------------------------------------------------------- constants
# Unlock levels: Consts..cctor @0x1B36A64 (static readonly ints, values read from libil2cpp.so .rodata)
BODY_TOOL_OPEN = 20          # Consts.const_body_tool_open_level
BODY_TOOL_2_OPEN = 28        # Consts.const_body_tool_2_open_level
# Epic affix level range per item rarity: Consts.const_rarity_{4..7}_epic_level_{min,max}
EPIC_LEVELS = {4: (1, 2), 5: (3, 7), 6: (5, 8), 7: (8, 10)}
# GUESSES (no unlock constant found; tuned on live samples: first pet at player level 6, follower seen at 43)
PET_OPEN = 6
FOLLOWER_OPEN = 15
STONE_OPEN = 15

EQUIP_SLOTS = ["clothes", "shose", "pants", "hat", "armor"]  # equip_list slots 1..5 (6, 7 always "null")
WEAPON_SLOTS = ["near", "usp", "ak"]                         # weapon_list slots 1..3; slot 4 = weapon in hand

# Epic affix pools (types of epic_<type>_<level>); types < 1000 go to epic1..3, >= 1000 to s_epic1..2.
# Built from the types seen on real items in captures + EquipEpicRoot.use_in_part (GUESS for unseen ones).
EPIC_POOL = {
    "weapon": [21, 22, 24, 26, 52],
    "weapon_s": [1002, 1003, 1004, 1005, 1006, 1007, 1015, 1016],
    "equip": [16, 17, 18, 19, 24, 26, 27, 28, 29, 30, 31, 33, 34, 52],
    "equip_s": [1008, 1009, 1010, 1011, 1012, 1013, 1014, 1017, 1018, 1019, 1020],
    "pet": [21, 22, 24, 29, 31, 34],
    "body_tool": [22, 24, 32, 33],
}
WEAPON_STONES = [1, 2, 3, 4, 5, 6, 8, 10, 11, 12, 15, 16, 17]
EQUIP_STONES = [5, 12, 13, 14, 18, 19]

_BAD_NAME_CHARS = "|*#^,@\r\n\t"


# ---------------------------------------------------------------------------------------------------- helpers
def _fmt_float(x: float) -> str:
    """Like the client's ObscuredFloat.ToString() for small rates: '0.1182', '0.01', '0'. Always '.' decimals."""
    s = ("%.4f" % round(max(0.0, x), 4)).rstrip("0").rstrip(".")
    return s or "0"


def _weighted(rng, table: dict):
    keys = list(table)
    return rng.choices(keys, weights=[table[k] for k in keys])[0]


def _rarity(rng, level: int) -> int:
    """Item rarity distribution by player level (GUESS calibrated on: lv4-6 -> 1/2 (+one 4), lv43 -> 5/6)."""
    if level <= 5:
        t = {1: 45, 2: 45, 4: 10}
    elif level <= 10:
        t = {1: 20, 2: 50, 4: 30}
    elif level <= 20:
        t = {2: 35, 4: 50, 5: 15}
    elif level <= 30:
        t = {2: 10, 4: 50, 5: 40}
    elif level <= 40:
        t = {4: 30, 5: 60, 6: 10}
    elif level <= 50:
        t = {4: 10, 5: 50, 6: 40}
    else:
        t = {5: 35, 6: 55, 7: 10}
    return _weighted(rng, t)


def _pick_item_level(rng, levels: list, player_level: int):
    """Highest-ish item level of a base the player can wear (item level <= player level)."""
    ok = [lv for lv in levels if lv <= player_level]
    if not ok:
        return None
    window = [lv for lv in ok if lv >= player_level - 8] or [max(ok)]
    window.sort()
    weights = [i + 1 for i in range(len(window))]          # prefer the newest tier
    return rng.choices(window, weights=weights)[0]


class _LocalKeys:
    """Item local keys "<yyyyMMdd>^<n>": Util.genItemLocalKey @0x1B7EB44 = acquisition date + per-day item counter
    (SaveUtil 'item_local_key_idx', starts at 1 every day). Keys must be unique: the client finds an item's detail
    entry in item_about_list by key + local key (V_Gameing_UI_Root_3.getOtherPlayerItemSaveStr @0x2C165F4)."""

    def __init__(self, rng, today: _dt.date, level: int):
        self.rng, self.today, self.used = rng, today, set()
        self.span = min(30, level // 4)                       # active players own items from the last days/weeks
        self.lo, self.hi = (300, 420) if level <= 6 else (100, 990)

    def new(self, not_before: str | None = None) -> str:
        for _ in range(1000):
            day = self.today - _dt.timedelta(days=self.rng.randint(0, self.span))
            ds = day.strftime("%Y%m%d")
            if not_before and ds < not_before:
                ds = not_before
            key = "%s^%d" % (ds, self.rng.randint(self.lo, self.hi))
            if key not in self.used:
                self.used.add(key)
                return key
        raise RuntimeError("local key space exhausted")


def _epics(rng, rarity: int, pool: str, n_normal: int, n_super: int) -> list:
    """5 slots: epic1..3 (types < 1000) + s_epic1..2 (types >= 1000); empty slot = '0'."""
    lo, hi = EPIC_LEVELS.get(rarity, (1, 1))
    normal = rng.sample(EPIC_POOL[pool], min(n_normal, 3)) if n_normal else []
    sup = rng.sample(EPIC_POOL[pool + "_s"], min(n_super, 2)) if n_super and (pool + "_s") in EPIC_POOL else []
    out = ["epic_%d_%d" % (t, rng.randint(lo, hi)) for t in normal] + ["0"] * (3 - len(normal))
    out += ["epic_%d_%d" % (t, rng.randint(lo, hi)) for t in sup] + ["0"] * (2 - len(sup))
    return out


def _epic_counts(rng, rarity: int):
    """(normal, super) epic counts by rarity (live: r4 -> 1; r5 -> 2-3 (+0-1 super); r6 -> 3 (+0-2 super))."""
    if rarity <= 2:
        return 0, 0
    if rarity == 4:
        return 1, 0
    if rarity == 5:
        return rng.choice((2, 3)), (1 if rng.random() < 0.3 else 0)
    if rarity == 6:
        return 3, rng.choice((0, 1, 1, 2))
    return 3, rng.choice((1, 2))


# ---------------------------------------------------------------------------------------------------- items
class _Item:
    def __init__(self, key, local, about, stats=None, rarity=1, epics=(), stone=None):
        self.key, self.local, self.about, self.stats, self.rarity = key, local, about, stats, rarity
        self.epics, self.stone = list(epics), stone             # stone = item_about entry string of its stone

    @property
    def ref(self):                                           # "<key>*<local>" as in weapon_list / equip_list
        return "%s*%s" % (self.key, self.local)


def _stone(rng, keys: _LocalKeys, level: int, pool: list, host_rarity: int):
    """Stone entry "stone<N>_0_<r>*1*<local>*stone_<4000+N>_<lv>*1*0" (CollectObj..ctor: [3] = StoneRoot key,
    [4] == "1" in use (socketed), [5] flag, always 0 live)."""
    d = data()
    n = rng.choice([s for s in pool if str(s) in d["stones"]])
    r = max(2, min(5, host_rarity - rng.randint(0, 2)))
    lv = {2: (2, 3), 3: (3, 4), 4: (4, 5), 5: (5, 7)}[r] if r in (2, 3, 4, 5) else (2, 3)
    lv = min(d["stones"][str(n)], rng.randint(*lv) + (1 if level >= 50 and rng.random() < 0.4 else 0))
    local = keys.new()
    return local, "stone%d_0_%d*1*%s*stone_%d_%d*1*0" % (n, r, local, 4000 + n, lv)


def _gear_item(rng, keys, level, slot, base, item_level, kind):
    """Weapon / equipment entry, 17 '*' fields (CollectObj..ctor @0x2920398, built by the client from save_str):
    [0] key  [1] count=1  [2] local key  [3] 0/1 flag (GUESS: lock)  [4] socketed stone local key or 0
    [5] 0  [6..8] epic1..3  [9..10] s_epic1..2  [11..14] 0 (unused live)  [15] rock local keys '0#0#0#0'
    [16] rock-epic levels 'a#b#c#d#e' (1..3 each) for rarity >= 6, else '0'."""
    d = data()
    rarity = _rarity(rng, level)
    key = "%s_%d_%d" % (base, item_level, rarity)
    local = keys.new()
    n, s = _epic_counts(rng, rarity)
    pool = "weapon" if kind == "weapon" else "equip"
    ep = _epics(rng, rarity, pool, n, s)
    stone_local, stone_entry = "0", None
    if level >= STONE_OPEN and rng.random() < min(0.95, (level - STONE_OPEN + 3) / 25.0):
        stone_local, stone_entry = _stone(rng, keys, level, WEAPON_STONES if kind == "weapon" else EQUIP_STONES,
                                          rarity)
    flag = "1" if (kind == "weapon" and level >= 20 and rng.random() < 0.5) else "0"
    rock_epic = "#".join(str(rng.randint(1, 3)) for _ in range(5)) if rarity >= 6 else "0"
    fields = [key, "1", local, flag, stone_local, "0"] + ep + ["0", "0", "0", "0", "0#0#0#0", rock_epic]
    stats = d["gear"][slot][base][str(item_level)]
    return _Item(key, local, "*".join(fields), stats, rarity, [e for e in ep if e != "0"], stone_entry)


def _pet(rng, keys, level, pet_id):
    """Pet entry, 14 fields: [0] pet<N>_0_<r> [1] 1 [2] local [3..5] 0 [6..8] epic1..3 [9..10] s_epic (0)
    [11] pet skills 's1#s2#s3' (slot i needs rarity 5/6/7: PetSkillRoot.min_rarity) [12] isLevelUpPet 0/1
    [13] isRedPet2 0/1 (CollectObj..ctor: '#'-split of [11], [12] == "1", [13] == "1")."""
    d = data()
    if level < 16:
        r = 4
    elif level < 36:
        r = _weighted(rng, {4: 50, 5: 50})
    elif level < 50:
        r = _weighted(rng, {5: 80, 6: 20})
    else:
        r = _weighted(rng, {5: 40, 6: 50, 7: 10})
    key = "pet%d_0_%d" % (pet_id, r)
    local = keys.new()
    lo, hi = EPIC_LEVELS[r]
    types = rng.sample(EPIC_POOL["pet"], 2 if r <= 5 else 3)
    ep = ["epic_%d_%d" % (t, rng.randint(lo, hi)) for t in types] + ["0"] * (3 - len(types)) + ["0", "0"]
    skills = []
    for tier in ("5", "6", "7"):
        skills.append(rng.choice(d["pet_skills"][tier]) if r >= int(tier) else "0")
    lvl_up = "1" if r >= 5 and rng.random() < 0.6 else "0"
    fields = [key, "1", local, "0", "0", "0"] + ep + ["#".join(skills), lvl_up, "0"]
    return _Item(key, local, "*".join(fields), None, r, [e for e in ep if e != "0"])


def _body_tool(rng, keys, level, n):
    """Body tool entry, 12 fields: [0] bodyTool<N>_0_<r> [1] 1 [2] local [3] tool level (BodyToolRoot
    bodyTool<N>_<level>) [4] 0 [5] total exp within [exp, next_exp) of that level (exp_7 columns for r7)
    [6..8] epic1..3 [9..10] s_epic1..2 [11] 0."""
    d = data()
    r = _weighted(rng, {4: 40, 5: 50, 6: 10} if level < 50 else {5: 50, 6: 40, 7: 10})
    tl = max(1, min(len(d["body_tools"][str(n)]), (level - BODY_TOOL_OPEN) // 2 + rng.randint(1, 4)))
    row = d["body_tools"][str(n)][tl - 1]
    lo_e, hi_e = (row[2], row[3]) if r == 7 else (row[0], row[1])
    exp = rng.randint(lo_e, max(lo_e, hi_e - 1))
    exp -= exp % 25 if hi_e - lo_e > 50 else 0
    exp = max(exp, lo_e)
    key = "bodyTool%d_0_%d" % (n, r)
    local = keys.new()
    cnt = {4: 1, 5: 2, 6: 3, 7: 3}[r]
    lo, hi = EPIC_LEVELS[r]
    lo, hi = max(1, lo - 2), max(1, hi - 3)                  # live r5 tools carry epic levels 3-4
    types = rng.sample(EPIC_POOL["body_tool"], cnt)
    ep = ["epic_%d_%d" % (t, rng.randint(lo, hi)) for t in types] + ["0"] * (3 - cnt) + ["0", "0"]
    fields = [key, "1", local, str(tl), "0", str(exp)] + ep + ["0"]
    return _Item(key, local, "*".join(fields), None, r, [e for e in ep if e != "0"])


# ---------------------------------------------------------------------------------------------------- base_info
def _progress(rng, level):
    """getCurDifficultProcessId, getChapterProcessId: 21 chapters per difficulty (GDE chapter_<d>_<1..21>),
    ~1 chapter per level (live: lv5 -> 1,2; lv6 -> 1,3; lv43 -> 3,1)."""
    if level < 5:
        return 1, 1
    cleared = int((level - 4) * 1.08) + (rng.randint(-2, 2) if level > 10 else 0)
    cleared = max(1, cleared)
    return min(11, cleared // 21 + 1), cleared % 21 + 1


def _base_city(rng, level):
    """GUESS: shelter level (live: lv5 -> 1, lv43 -> 10); max 40 (Consts.const_cur_version_baseCity_lv_open_number)."""
    if level < 6:
        return 1
    return max(1, min(40, round(level / 4.3) + rng.randint(-1, 1)))


# ---------------------------------------------------------------------------------------------------- main
def make_profile(seed: int, level: int, name: str, today: _dt.date | None = None,
                 base_city_level: int | None = None) -> dict:
    """Public profile of a bot player.

    seed  - any int; equal seeds give equal "persona" (pet species, follower, weapon taste) at every level
    level - player level, clamped to 1..60
    name  - display name (characters that break the '|' / '*' / ',' formats are removed)
    today - date used for item local keys (default REFERENCE_DATE, keeps output deterministic)
    base_city_level - shelter level to show in base_info (default: estimated from level)
    Returns {profile key: string} for every key of user.savePlayerData's public profile plus displayName, nameFlag.
    """
    d = data()
    level = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    today = today or REFERENCE_DATE
    persona = _random.Random("pixelz-bot-persona:%d" % int(seed))
    rng = _random.Random("pixelz-bot:%d:%d" % (int(seed), level))
    keys = _LocalKeys(rng, today, level)

    clean = "".join(ch for ch in (name or "") if ch not in _BAD_NAME_CHARS).strip()

    # persona: stable across levels
    pet_id = persona.choice(d["pets"])
    follower = persona.choices(d["followers"], weights=[70, 15, 15][:len(d["followers"])])[0]
    pref = {s: persona.sample(sorted(d["gear"][s]), len(d["gear"][s])) for s in WEAPON_SLOTS}
    tool_ids = persona.sample(sorted(d["body_tools"], key=int), 2)
    has_follower = persona.random() < 0.8

    # ---- weapons (slots near / usp / ak; slot 4 = weapon in hand, duplicate of one of them)
    weapons = []
    for slot in WEAPON_SLOTS:
        avail = [b for b in pref[slot] if min(int(x) for x in d["gear"][slot][b]) <= level]
        if not avail or (slot == "ak" and level < 3):
            weapons.append(None)
            continue
        base = avail[0] if rng.random() < 0.7 else rng.choice(avail)
        il = _pick_item_level(rng, [int(x) for x in d["gear"][slot][base]], level)
        weapons.append(_gear_item(rng, keys, level, slot, base, il, "weapon"))
    held = [w for w in weapons if w]
    in_hand = rng.choice(held) if held else None

    # ---- equipment
    equips = []
    for slot in EQUIP_SLOTS:
        lv_list = [int(x) for x in d["gear"][slot][slot]]
        il = _pick_item_level(rng, lv_list, level)
        if il is None or (level < 10 and rng.random() < 0.2 and slot != "clothes"):
            equips.append(None)
            continue
        equips.append(_gear_item(rng, keys, level, slot, slot, il, "equip"))

    # ---- pet, body tools, follower
    pet = _pet(rng, keys, level, pet_id) if level >= PET_OPEN else None
    n_tools = 2 if level >= BODY_TOOL_2_OPEN else (1 if level >= BODY_TOOL_OPEN else 0)
    tools = [_body_tool(rng, keys, level, int(n)) for n in tool_ids[:n_tools]]
    follower_info = "null"
    if has_follower and level >= FOLLOWER_OPEN:
        follower_info = "%s*%d" % (follower, max(1, level - rng.randint(0, 4)))

    # ---- item_about lists (order as MyHttpUtil.updateMyData: pet, pet2, body tools, weapons(+stone) | equipment)
    about1 = []
    if pet:
        about1.append(pet.about)
    about1 += [t.about for t in tools]
    for w in held:
        about1.append(w.about)
        if w.stone:
            about1.append(w.stone)
    about1.append("end")
    about2 = []
    for e in equips:
        if e:
            about2.append(e.about)
            if e.stone:
                about2.append(e.stone)
    about2.append("end")
    item_about_1, item_about_2, item_about_3 = "|".join(about1), "|".join(about2), "end"

    # ---- stats (PlayerObj fields; GUESS model calibrated on live lv5 / lv43 profiles)
    hp0, atk0, crit0 = d["levels"][str(level)]
    mult = {1: 1.0, 2: 1.1, 4: 1.35, 5: 1.6, 6: 1.9, 7: 2.3}
    atk, df, hp = float(atk0), 0.0, float(hp0)
    hit, crit, cdmg, dodge = 0.0, float(crit0), 0.2, 0.0
    worn = [e for e in equips if e] + ([in_hand] if in_hand else [])
    for it in worn:
        m = mult.get(it.rarity, 1.0)
        a, de, h, mz, cr, cd, sb = it.stats
        atk += a * m
        df += de * (1 + (m - 1) * 0.55)
        hp += h * m
        hit, crit, cdmg, dodge = hit + mz, crit + cr, cdmg + cd, dodge + sb
    epic_lv = sum(int(e.rsplit("_", 1)[1]) for it in worn for e in it.epics)
    epic_lv += sum(int(e.rsplit("_", 1)[1]) for it in ([pet] if pet else []) + tools for e in it.epics) // 2
    atk *= 1 + epic_lv * 0.002
    hp *= 1 + epic_lv * 0.002
    bonus = [rng.random() for _ in range(4)]
    tot = sum(bonus) or 1.0
    pool = epic_lv * 0.0035
    dodge += pool * bonus[0] / tot
    hit += pool * bonus[1] / tot
    crit += pool * bonus[2] / tot
    cdmg += pool * bonus[3] / tot
    prop_info = "%d|%d|%d|%d|%s|%s|%s|%s" % (level, round(atk), round(df), round(hp), _fmt_float(dodge),
                                             _fmt_float(hit), _fmt_float(crit), _fmt_float(cdmg))

    # ---- base_info: name|shelter lv|level|achievements*10|difficulty,chapter|science points|B-floor|deep hole|survivors
    bcl = _base_city(rng, level)                             # always drawn: keeps the rng stream stable
    if base_city_level:
        bcl = max(1, int(base_city_level))
    diff, chap = _progress(rng, level)
    ach = max(1, round(level * 3.4 + rng.randint(-5, 5))) if level > 1 else rng.randint(1, 3)
    science = 0 if level < 10 else max(0, round((level - 9) * 1.4 + rng.randint(-4, 4)))
    b_floor = 4 if level < 8 else min(150, 4 + round((level - 5) * 0.21) + rng.randint(0, 2))
    deep = 1 if level < 8 else min(201, max(1, round(level * 0.5 + rng.randint(-3, 3))))
    survivors = 0 if level < 8 else max(0, round(level * 0.44 + rng.randint(-3, 3)))
    base_info = "%s|%d|%d|%d|%d,%d|%d|%d|%d|%d" % (clean or "NULL", bcl, level, ach * 10, diff, chap, science,
                                                   b_floor, deep, survivors)

    # ---- titles (nameFlag "<colour 0|1>,<title id>,...": only cheap, non-rank titles for veterans)
    flag = ["0"]
    if level >= 40 and rng.random() < 0.5:
        flag.append("1")                                     # title_1 cleared hard difficulty
    if bcl >= 20:
        flag.append("3")                                     # title_3 shelter level 20
    if level >= 50 and rng.random() < 0.3:
        flag.append("5")                                     # title_5 500k kills

    weapon_list = [w.ref if w else "null" for w in weapons] + [in_hand.ref if in_hand else "null"]
    equip_list = [e.ref if e else "null" for e in equips] + ["null", "null"]
    return {
        "base_info": base_info,
        "equip_list": "|".join(equip_list),
        "weapon_list": "|".join(weapon_list),
        "item_about_list_1": item_about_1,
        "item_about_list_2": item_about_2,
        "item_about_list_3": item_about_3,
        "item_about_list": "|".join((item_about_1, item_about_2, item_about_3)),   # what the client rebuilds
        "prop_info": prop_info,
        "pet_info": pet.ref if pet else "null",
        "pet_info_2": "null",
        "follower_info": follower_info,
        "bodyTool_info": "|".join(t.ref for t in tools) if tools else "null",
        "player_skin": "0",
        "kit_info": "null",
        "ji_jia_list": "|".join(["null"] * 8),
        "wing_info": "null",
        "eq_break_info": "#".join(["0|0|0|0"] * 6),
        "skin_info": ",".join(["0"] * 12),
        "s_s_info": "",
        "displayName": clean,
        "nameFlag": ",".join(flag),
    }


if __name__ == "__main__":                                  # quick look: python -I -m pixelz.bot_profiles 7 43 Bob
    import sys
    a = sys.argv[1:]
    p = make_profile(int(a[0]) if a else 1, int(a[1]) if len(a) > 1 else 43, a[2] if len(a) > 2 else "Bot")
    for k, v in p.items():
        print("%-18s %s" % (k, v))

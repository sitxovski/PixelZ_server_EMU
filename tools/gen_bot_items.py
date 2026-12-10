"""Extract the small GDE subset used by server/pixelz/bot_profiles.py into server/pixelz/data/bot_items.json.

Usage: .venv\\Scripts\\python -I tools/gen_bot_items.py [decompiled/gde/gde_data.json]

Only item/stat data needed to build realistic public profiles of bot players (levels 1..60) is kept:
player level stats, weapon/equipment bases with their item levels and base stats, pets, pet skills, epic affixes,
stones, body tools (+ level/exp table), followers, titles. Source: decrypted GameDataEditor database (tools/gde_crypto.py).
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "decompiled", "gde", "gde_data.json")
DST = os.path.join(ROOT, "server", "pixelz", "data", "bot_items.json")

MAX_PLAYER_LEVEL = 60          # bot levels the generator supports
MAX_ITEM_LEVEL = 70            # item levels kept (a level-60 player never wears higher ones)
MAX_BODY_TOOL_LEVEL = 40

d = json.load(open(SRC, encoding="utf-8"))


def schema(name):
    return {k: v for k, v in d.items() if isinstance(v, dict) and v.get("_gdeSchema") == name}


out = {"_source": "decompiled/gde/gde_data.json (GDE, client v1.070) via tools/gen_bot_items.py"}

# player level -> base stats (PlayerRoot level<N>)
out["levels"] = {str(n): [d["level%d" % n]["hp"], d["level%d" % n]["atk"], d["level%d" % n]["crtical"]]
                 for n in range(1, MAX_PLAYER_LEVEL + 1)}

# weapons / equipment: GDE ItemRoot key "<base>_<itemLevel>_1" + EquipRoot "eq_<base>_<itemLevel>_1".
# The public item key replaces the trailing _1 with the rarity (ClacUtil.ClacTrueEquipBaseData rebuilds "eq_.._1").
SLOT_OF_TYPE = {0: "near", 1: "usp", 2: "ak", 11: "clothes", 12: "shose", 13: "pants", 14: "hat", 15: "armor"}
STAT_FIELDS = ["atk", "def", "hp", "mingzhongRate", "crticalRate", "crticalDamageRate", "shanbiRate"]
gear = {}
for k, e in schema("EquipRoot").items():
    m = re.match(r"eq_([a-z]+\d*)_(\d+)_1$", k)
    if not m or e["type"] not in SLOT_OF_TYPE:
        continue
    base, lvl = m.group(1), int(m.group(2))
    if lvl > MAX_ITEM_LEVEL or "%s_%d_1" % (base, lvl) not in d:
        continue
    slot = SLOT_OF_TYPE[e["type"]]
    gear.setdefault(slot, {}).setdefault(base, {})[str(lvl)] = [round(e[f], 4) for f in STAT_FIELDS]
for slot in gear:
    for base in gear[slot]:
        gear[slot][base] = dict(sorted(gear[slot][base].items(), key=lambda kv: int(kv[0])))
out["gear_stat_fields"] = STAT_FIELDS
out["gear"] = gear

out["pets"] = sorted(int(m.group(1)) for k in d for m in [re.match(r"pet(\d+)_0_1$", k)] if m)
ps = {}
for k, v in schema("PetSkillRoot").items():
    ps.setdefault(str(v["min_rarity"]), []).append(k)
out["pet_skills"] = {r: sorted(v, key=lambda s: int(s.split("_")[-1])) for r, v in sorted(ps.items())}

# epic affixes epic_<type>_<level> (EquipEpicRoot); keep types that have every level 1..10
types = {}
for k, v in schema("EquipEpicRoot").items():
    if k == "epic_%d_%d" % (v["type"], v["level"]):
        types.setdefault(v["type"], set()).add(v["level"])
out["epic_types"] = sorted(t for t, lv in types.items() if set(range(1, 11)) <= lv)

# stones: item stone<N>_0_<rarity> (ItemRoot stone<N>_0_1) carrying affix stone_<4000+N>_<level> (StoneRoot)
stones = {}
for k, v in schema("StoneRoot").items():
    n = v["type"] - 4000
    if "stone%d_0_1" % n in d:
        stones[str(n)] = max(stones.get(str(n), 0), v["level"])
out["stones"] = dict(sorted(stones.items(), key=lambda kv: int(kv[0])))

# body tools: item bodyTool<N>_0_<rarity>; level table BodyToolRoot bodyTool<N>_<level>:
# [exp, next_exp, exp_7, next_exp_7] (the *_7 columns are used by rarity-7 tools)
bt = {}
for n in range(1, 5):
    if "bodyTool%d_0_1" % n not in d:
        continue
    rows = [d["bodyTool%d_%d" % (n, lv)] for lv in range(1, MAX_BODY_TOOL_LEVEL + 1)]   # key suffix == level
    bt[str(n)] = [[r["exp"], r["next_exp"], r["exp_7"], r["next_exp_7"]] for r in rows]       # index = level - 1
out["body_tools"] = bt
out["body_tool_rarities"] = sorted({int(k.rsplit("_", 1)[1]) for k in d if re.match(r"bodyTool1_0_\d+$", k)})

# followers: FollowerFight_All_Pb enum names (dump.cs) that have ItemRoot + FollowerFightRoot <name>_level_<n>
out["followers"] = [f for f in ("Farmer", "Girl_Hunter", "Cowboy") if f in d and "%s_level_1" % f in d]
out["titles"] = sorted(int(k.split("_")[1]) for k in schema("TitleRoot"))

os.makedirs(os.path.dirname(DST), exist_ok=True)
with open(DST, "w", encoding="utf-8", newline="\n") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    f.write("\n")
print("wrote", DST, os.path.getsize(DST), "bytes")

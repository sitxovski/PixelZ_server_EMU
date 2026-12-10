"""How does the game client read each JSON key? (static, from libil2cpp.so v1.070)

For every `JsonData[<"key">]` in game code (QianYi.*, global-namespace game classes, MyHttpUtil lambdas, UI),
look at what happens to the result in the next few instructions:
  - LitJson explicit cast: (int) (long) (double) (bool) (string)  — these THROW if the JSON type differs,
  - .ToString() and then Int32/Int64/Single/Double/Boolean/DateTime.Parse / Convert.To*,
  - nested access  key -> ["sub"] / [i] (array) / .Count,
  - type probes IsInt/IsString/IsArray/…, ContainsKey,
  - string comparisons against literals (allowed values).
Output: docs/api_db/code_reads.json  {key: {"reads": {kind: [functions]}, "compared_to": [...], "functions": n}}

Usage: python tools/api_fieldtypes.py <libil2cpp.so> <script.json>
"""
import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import il2dis  # noqa: E402

GET_ITEM_STR, GET_ITEM_INT = 0x36B0948, 0x36B09F8
CONV = {
    0x36B1060: "(bool)", 0x36B10CC: "(double)", 0x36B1138: "(int)", 0x36B11B4: "(long)", 0x36B1230: "(string)",
    0x36B4088: "ToString()", 0x36AEAAC: "Count(array)", 0x36AEFF0: "Count(array)",
    0x36AEC2C: "IsArray?", 0x36AEC3C: "IsBoolean?", 0x36AEC4C: "IsDouble?", 0x36AEC5C: "IsInt?",
    0x36AEC6C: "IsLong?", 0x36AEC7C: "IsObject?", 0x36AEC8C: "IsString?", 0x36B3EA4: "GetJsonType?",
    0x36AEC9C: "Keys(object)", 0x36B1D1C: "ToJson()",
}
PARSE_RE = re.compile(r"^(System\.(Int32|Int64|Single|Double|Boolean|DateTime|Decimal|Convert)\$\$(Parse|TryParse|To\w+))"
                      r"|^(CodeStage.AntiCheat.ObscuredTypes.Obscured\w+\$\$op_Implicit)"
                      r"|^(System\.String\$\$(op_Equality|op_Inequality|Equals|Split|Contains|StartsWith))")
SKIP_NS = ("System.", "UnityEngine.", "BestHTTP.", "Org.", "Mono.", "LitJson.", "DG.", "XLua", "Newtonsoft.",
           "BehaviorDesigner.", "ICSharpCode.", "TMPro.", "UnityFx.", "GameDataEditor.", "Spine.", "Com.", "Google.",
           "Firebase.", "AppsFlyer", "Facebook.", "IronSource", "AppLovin", "MiniJSON", "Microsoft.", "Internal.")


def analyse(ctx, va, name, db):
    rows = list(il2dis.annotate(ctx, va))
    methods = ctx[2]
    last_str = None
    for i, (_a, mn, ops, note) in enumerate(rows):
        if note.startswith(('&str "', 'str "')):
            last_str = note.split('"', 1)[1][:-1]
            continue
        if mn not in ("bl", "b") or not ops.startswith("#"):
            continue
        tgt = int(ops[1:], 16)
        if tgt != GET_ITEM_STR or last_str is None:
            continue
        key, entry = last_str, db[last_str]
        entry["functions"].add(name)
        # look ahead for what is done with the value
        seen_conv = False
        for _a2, mn2, ops2, note2 in rows[i + 1:i + 28]:
            if note2.startswith(('&str "', 'str "')):
                lit = note2.split('"', 1)[1][:-1]
                if seen_conv:
                    entry["_cand_lit"] = lit
                else:
                    break       # next key load: stop
                continue
            if mn2 not in ("bl", "b") or not ops2.startswith("#"):
                continue
            t2 = int(ops2[1:], 16)
            if t2 == GET_ITEM_STR:
                entry["reads"]["object (has sub-keys)"].add(name)
                break
            if t2 == GET_ITEM_INT:
                entry["reads"]["array (indexed)"].add(name)
                break
            if t2 in CONV:
                entry["reads"][CONV[t2]].add(name)
                seen_conv = True
                continue
            tn = methods.get(t2, "")
            m = PARSE_RE.match(tn)
            if m and seen_conv:
                op = tn.split("$$", 1)[1]
                cls = tn.split("$$")[0].replace("System.", "").replace("CodeStage.AntiCheat.ObscuredTypes.", "")
                if cls == "String" and op in ("op_Equality", "op_Inequality", "Equals"):
                    lit = entry.pop("_cand_lit", None)
                    if lit is not None:
                        entry["compared_to"].add(lit)
                else:
                    entry["reads"]["→ %s.%s" % (cls, op)].add(name)
                continue
            if seen_conv and tn and not tn.startswith(("System.", "LitJson.")) and "sub_" not in tn:
                entry["passed_to"].add(tn.split("(")[0])
                break
        entry.pop("_cand_lit", None)
        last_str = None


def main():
    so, script = sys.argv[1:3]
    ctx = il2dis.load(so, script)
    methods = ctx[2]
    db = collections.defaultdict(lambda: {"reads": collections.defaultdict(set), "compared_to": set(),
                                          "functions": set(), "passed_to": set()})
    todo = sorted((a, n) for a, n in methods.items() if not n.startswith(SKIP_NS))
    print("scanning", len(todo), "game methods", file=sys.stderr)
    for k, (va, name) in enumerate(todo):
        try:
            analyse(ctx, va, name, db)
        except Exception as e:  # noqa: BLE001
            print("skip", name, e, file=sys.stderr)
        if k % 5000 == 0:
            print(" ..", k, file=sys.stderr)
    out = {}
    for key, e in sorted(db.items()):
        out[key] = {"functions": len(e["functions"]),
                    "reads": {k: sorted(v)[:6] for k, v in e["reads"].items()},
                    "compared_to": sorted(e["compared_to"]),
                    "passed_to": sorted(e["passed_to"])[:6],
                    "example_functions": sorted(e["functions"])[:6]}
    path = os.path.join(os.path.dirname(__file__), "..", "docs", "api_db", "code_reads.json")
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(out), "JSON keys read by the client")


if __name__ == "__main__":
    main()

"""Recover the game API from the client code (no traffic needed).

For every function that calls ServerService.request (or the guild wrapper MyHttpUtil.baseGuildRequest):
  - the API method name(s) it uses (string literals like "user.getRank"),
  - the other string literals it uses (request parameter keys, in order of appearance),
  - string literals used by its callback lambdas (<Func>b__N) — mostly JSON keys read from the response,
    plus UI text.
Writes docs/api_static.json and docs/api_static.md; marks methods seen in captures/*.flows.jsonl.

Usage: python tools/api_static.py <libil2cpp.so> <script.json>
"""
import bisect
import glob
import json
import os
import re
import sys

import numpy as np
from elftools.elf.elffile import ELFFile

sys.path.insert(0, os.path.dirname(__file__))
import il2dis  # noqa: E402

REQUEST = 0x209C4C0          # ServerService.request
GUILD_WRAPPER = "QianYi.Game.Hero.MyHttpUtil$$baseGuildRequest"
METHOD_RE = re.compile(r"^(account|user|game|guild|mine)\.[A-Za-z]+$")
CJK = re.compile(r"[　-鿿]")


def bl_callers(so_path, starts, names, targets):
    data = open(so_path, "rb").read()
    with open(so_path, "rb") as f:
        seg = next(s for s in ELFFile(f).iter_segments() if s["p_type"] == "PT_LOAD" and s["p_flags"] & 1)
    w = np.frombuffer(data, dtype="<u4", count=seg["p_filesz"] // 4, offset=seg["p_offset"])
    op = w >> 26
    imm = (w & 0x3FFFFFF).astype(np.int64)
    imm = np.where(imm & 0x2000000, imm - 0x4000000, imm)
    pcs = seg["p_vaddr"] + np.arange(len(w), dtype=np.int64) * 4
    dest = pcs + imm * 4
    out = set()
    for t in targets:
        for h in np.nonzero(((op == 0b100101) | (op == 0b000101)) & (dest == t))[0]:
            i = bisect.bisect_right(starts, int(pcs[h])) - 1
            out.add(starts[i])
    return out


def strings_of(ctx, va):
    seen, out = set(), []
    for _a, _m, _o, note in il2dis.annotate(ctx, va):
        for pre in ('&str "', 'str "'):
            if note.startswith(pre):
                s = note[len(pre):-1]
                if s not in seen:
                    seen.add(s)
                    out.append(s)
    return out


JSON_KEY_CALLS = {0x36B0948, 0x36AEEC4}   # LitJson.JsonData get_Item(string), ContainsKey(string)


def json_keys(ctx, va):
    """String literals passed as the key to JsonData[...] / ContainsKey(...) — i.e. JSON fields read."""
    keys, last = [], None
    for _a, mn, ops, note in il2dis.annotate(ctx, va):
        if note.startswith(('&str "', 'str "')):
            last = note.split('"', 1)[1][:-1]
        elif mn in ("bl", "b") and ops.startswith("#") and int(ops[1:], 16) in JSON_KEY_CALLS and last is not None:
            if last not in keys:
                keys.append(last)
    return keys


def lambdas(methods, func_name):
    cls, short = func_name.split("$$")[0], func_name.split("$$")[-1]
    root = cls.split(".<")[0]
    return sorted(a for a, n in methods.items() if n.startswith(root) and ("<%s>b__" % short) in n)


def main():
    so, script = sys.argv[1:3]
    ctx = il2dis.load(so, script)
    methods = ctx[2]
    starts = sorted(set(ctx[4]) | set(methods))
    by_name = {}
    for a, n in methods.items():
        by_name.setdefault(n, a)
    callers = bl_callers(so, starts, methods, [REQUEST, by_name[GUILD_WRAPPER]])

    captured = set()
    for f in glob.glob(os.path.join(os.path.dirname(__file__), "..", "captures", "*.flows.jsonl")):
        for line in open(f, encoding="utf-8"):
            captured.add(json.loads(line)["method"])

    entries = []
    for va in sorted(callers):
        name = methods.get(va, "sub_%X" % va)
        if "XLua" in name or name == GUILD_WRAPPER:
            continue
        strs = strings_of(ctx, va)
        api = [s for s in strs if METHOD_RE.match(s)]
        params = [s for s in strs if not METHOD_RE.match(s) and not CJK.search(s)]
        # callback lambdas: <Func>b__N in the same class family
        short = name.split("$$")[-1]
        cls = name.split("$$")[0]
        lam_va = [a for a, n in methods.items()
                  if n.startswith(cls) and ("<%s>b__" % short) in n]
        resp, ui = [], []
        for la in sorted(lam_va):
            for s in strings_of(ctx, la):
                (ui if CJK.search(s) else resp).append(s)
        # JSON keys read: in this function's lambdas and in lambdas of the functions that call it (UI code)
        jk = []
        for la in sorted(lam_va):
            jk += json_keys(ctx, la)
        users = []
        for c in sorted(bl_callers(so, starts, methods, [va])):
            cname = methods.get(c, "sub_%X" % c)
            if "XLua" in cname:
                continue
            users.append(cname)
            for la in lambdas(methods, cname) + [c]:
                jk += json_keys(ctx, la)
        entries.append({
            "function": name, "va": "0x%X" % va, "api": api,
            "captured": [m for m in api if m in captured],
            "request_strings": params,
            "response_json_keys": list(dict.fromkeys(jk)),
            "response_strings": list(dict.fromkeys(resp)),
            "called_from": users[:10],
            "ui_strings": list(dict.fromkeys(ui))[:8],
        })

    out_dir = os.path.join(os.path.dirname(__file__), "..", "docs")
    json.dump(entries, open(os.path.join(out_dir, "api_static.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    all_api = sorted({m for e in entries for m in e["api"]})
    lines = ["# Game API recovered from client code",
             "",
             "Generated by `tools/api_static.py` from libil2cpp.so v1.070. For every caller of `ServerService.request`:",
             "API method, string literals in the caller (≈ request parameter keys, in order) and string literals in its",
             "callback lambdas (≈ JSON keys read from the response). Heuristic — literals can also be UI/log text.",
             "✅ = also seen in live captures (exact params/response there: `captures/*.flows.jsonl`).",
             "",
             "%d client functions, %d distinct API methods (%d captured live)." % (
                 len(entries), len(all_api), len([m for m in all_api if any(m in e["captured"] for e in entries)])),
             ""]
    for e in sorted(entries, key=lambda e: (e["api"][0] if e["api"] else "~", e["function"])):
        mark = "✅ " if e["captured"] else ""
        lines.append("### %s%s" % (mark, ", ".join("`%s`" % m for m in e["api"]) or "(method passed in)"))
        lines.append("- client: `%s` @ %s" % (e["function"].replace("QianYi.Game.Hero.", ""), e["va"]))
        if e["request_strings"]:
            lines.append("- request strings: " + ", ".join("`%s`" % s for s in e["request_strings"]))
        if e["response_json_keys"]:
            lines.append("- **response JSON keys read**: " + ", ".join("`%s`" % s for s in e["response_json_keys"]))
        if e["response_strings"]:
            lines.append("- strings in callbacks: " + ", ".join("`%s`" % s for s in e["response_strings"]))
        if e["called_from"]:
            lines.append("- called from: " + ", ".join("`%s`" % s.replace("QianYi.Game.Hero.", "") for s in e["called_from"]))
        if e["ui_strings"]:
            lines.append("- UI text: " + " / ".join(e["ui_strings"]))
        lines.append("")
    open(os.path.join(out_dir, "api_static.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("functions:", len(entries), "api methods:", len(all_api))
    print("methods without a caller found:",
          sorted(set(re.findall(r'"value": "((?:account|user|game|guild|mine)\.[A-Za-z]+)"',
                                open(script.replace("script.json", "stringliteral.json"), encoding="utf-8").read()))
                 - set(all_api)))


if __name__ == "__main__":
    main()

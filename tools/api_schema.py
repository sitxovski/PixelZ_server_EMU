"""Infer a field-level schema of every API response (and request) from all captured traffic.

Sources: captures/*.flows.jsonl (game traffic via frida) and captures/live_probe/*.json (tools/probe_live.py).
Output: docs/api_db/observed.json —
  {method: {"samples": n, "request": {param: FieldInfo}, "response": {json.path: FieldInfo}}}
  FieldInfo = {"types": {type: count}, "examples": [...up to 5 distinct], "empty_seen": bool, "min"/"max" for numbers}
Array elements are merged under "path[]".

Usage: python tools/api_schema.py
"""
import glob
import json
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")


def jtype(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        s = v.strip()
        if s.lstrip("-").isdigit():
            return "str(int)"
        try:
            float(s)
            return "str(float)"
        except ValueError:
            pass
        if s in ("True", "False", "true", "false"):
            return "str(bool)"
        return "str"
    if isinstance(v, list):
        return "array"
    return "object"


def note(fields, path, v):
    f = fields.setdefault(path, {"types": {}, "examples": [], "empty_seen": False})
    t = jtype(v)
    f["types"][t] = f["types"].get(t, 0) + 1
    if v in ("", [], {}, None):
        f["empty_seen"] = True
    if t in ("int", "float") or t in ("str(int)", "str(float)"):
        x = float(v)
        f["min"] = min(f.get("min", x), x)
        f["max"] = max(f.get("max", x), x)
    if t not in ("array", "object"):
        ex = v if not isinstance(v, str) or len(v) <= 120 else v[:117] + "..."
        if ex not in f["examples"] and len(f["examples"]) < 5:
            f["examples"].append(ex)


def walk(fields, path, v):
    note(fields, path, v)
    if isinstance(v, dict):
        for k, x in v.items():
            walk(fields, "%s.%s" % (path, k) if path else k, x)
    elif isinstance(v, list):
        for x in v:
            walk(fields, path + "[]", x)


def samples():
    for f in glob.glob(os.path.join(ROOT, "captures", "*.flows.jsonl")):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            yield r.get("method"), r.get("params") or {}, r.get("response"), os.path.basename(f)
    for f in glob.glob(os.path.join(ROOT, "captures", "live_probe", "*.json")):
        r = json.load(open(f, encoding="utf-8"))
        yield r.get("method"), r.get("params") or {}, r.get("response"), "live_probe"


def main():
    db = {}
    for method, params, resp, src in samples():
        if not method or not isinstance(resp, dict):
            continue
        m = db.setdefault(method, {"samples": 0, "sources": [], "request": {}, "response": {}})
        m["samples"] += 1
        if src not in m["sources"]:
            m["sources"].append(src)
        for k, v in params.items():
            if k == "token":
                v = "<token>"
            walk(m["request"], k, v)
        walk(m["response"], "", resp)
        m["response"].pop("", None)
    out = os.path.join(ROOT, "docs", "api_db")
    os.makedirs(out, exist_ok=True)
    json.dump(db, open(os.path.join(out, "observed.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(db), "methods,", sum(len(m["response"]) for m in db.values()), "response fields")


if __name__ == "__main__":
    main()

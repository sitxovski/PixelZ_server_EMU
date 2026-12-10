"""Compare our server's response shapes with the original server's (docs/api_db/observed.json).

For each captured method: call our server with the params of a real captured request (token replaced), walk both
JSON trees and report keys missing on our side and JSON-type mismatches (int vs str(int) matters: LitJson is strict).
Paths that only exist inside list items are compared only if our list is non-empty.

Usage: python -I server/tests/compare_shapes.py [base_url] [--keep]
"""
import glob
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "server"))
from hero_client import HeroClient  # noqa: E402
from tests.smoke import login  # noqa: E402
from tests import testlib  # noqa: E402

BASE = testlib.base_url()
SKIP_WRITE = {"account.login", "user.rollback", "user.ban"}


def jtype(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str(int)" if v.lstrip("-").isdigit() else "str"
    return "array" if isinstance(v, list) else ("object" if isinstance(v, dict) else "null")


def walk(v, path="", out=None):
    out = {} if out is None else out
    out.setdefault(path, set()).add(jtype(v))
    if isinstance(v, dict):
        for k, x in v.items():
            walk(x, f"{path}.{k}" if path else k, out)
    elif isinstance(v, list):
        for x in v:
            walk(x, path + "[]", out)
    return out


def sample_params():
    s = {}
    for f in glob.glob(os.path.join(ROOT, "captures", "*.flows.jsonl")):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            s.setdefault(r["method"], r.get("params") or {})
    for f in glob.glob(os.path.join(ROOT, "captures", "live_probe", "*.json")):
        r = json.load(open(f, encoding="utf-8"))
        s.setdefault(r["method"], r.get("params") or {})
    return s


def main():
    observed = json.load(open(os.path.join(ROOT, "docs", "api_db", "observed.json"), encoding="utf-8"))
    params = sample_params()
    c, lr = login("shape_cmp")
    uid = lr["data"]["user"]["id"]
    problems = 0
    for m in sorted(observed):
        p = dict(params.get(m, {}))
        p.pop("token", None)
        if m in SKIP_WRITE:
            ours = lr if m == "account.login" else None
        else:
            if m == "game.getOtherPlayerData":
                p["userid"] = str(uid)
            r = c.call(m, p, with_token=m not in ("game.getVersion", "game.getNewsPublic"))
            ours = r.get("response")
        if not isinstance(ours, dict):
            print("??", m, "no JSON response")
            problems += 1
            continue
        if ours.get("code") != 0:
            print("--", m, "code", ours.get("code"), "(ok if expected: e.g. no save)")
            continue
        theirs = {k: set(v["types"]) for k, v in observed[m]["response"].items()}
        mine = walk(ours)
        issues = []
        for path, ttypes in theirs.items():
            if path in ("code", "data", "data.time"):
                continue
            parent_list = "[]" in path
            if path not in mine:
                if parent_list and not any(k.startswith(path.split("[]")[0] + "[]") for k in mine):
                    continue          # our list is empty: cannot compare items
                issues.append("missing %s %s" % (path, sorted(ttypes)))
            elif not (mine[path] & ttypes) and not ({"array", "object"} & ttypes and "null" in mine[path]):
                issues.append("type %s ours=%s theirs=%s" % (path, sorted(mine[path]), sorted(ttypes)))
        tag = "OK" if not issues else "!!"
        print(tag, m, "; ".join(issues))
        problems += bool(issues)
    print("\n%d methods with differences" % problems)


if __name__ == "__main__":
    main()
    testlib.purge_local(testlib.local_db_has("shape_cmp"))     # delete the shape_cmp account (local DB)

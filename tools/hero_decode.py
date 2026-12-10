"""Turn a net_logger.js capture (JSONL from frida_trace.py) into decrypted API flows.

Output: one JSON object per API call:
  {"method": "account.login", "url": ..., "time": ..., "req_key": k, "params": {...}, "req_headers": {...},
   "status": 200, "resp_key": k, "response": <parsed JSON or text>}
Decryption is done offline from the wire bodies with tools/hero_crypto.py (independent of the in-game hooks).

Usage: python tools/hero_decode.py <capture.jsonl> [out.jsonl] [--summary]
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import hero_crypto as hc  # noqa: E402


def flows(path):
    # BestHTTP reuses HTTPRequest object addresses, so a pointer only identifies a request until its response.
    reqs = {}       # req ptr -> current (unfinished) flow
    every = []      # all flows in creation order
    pending_resp = {}   # aes_decrypt follows http_response on the same thread

    def current(ptr):
        f = reqs.get(ptr)
        if f is None or "status" in f:
            f = {"req_headers": {}}
            reqs[ptr] = f
            every.append(f)
        return f

    for line in open(path, encoding="utf-8"):
        e = json.loads(line)
        k, d = e.get("kind"), e.get("data", {})
        if k == "header":
            f = current(d["req"])
            f["req_headers"][d["name"]] = d["value"]
        elif k == "http_send":
            f = current(d["req"])
            f.update(url=d["url"], method=d["url"].rsplit("/", 1)[-1], time=e["t"])
            if e.get("body_b64"):
                body = base64.b64decode(e["body_b64"]).decode()
                h5 = f["req_headers"].get("herot5")
                f["req_key"] = hc.key_from_herot5(h5) if h5 else None
                f["req_body"] = body
                try:
                    f["params"] = hc.parse_params(hc.decrypt(body, f["req_key"]))
                except Exception as ex:  # noqa: BLE001
                    f["params_error"] = str(ex)
        elif k == "http_response":
            f = reqs.get(d["req"])
            if f is None or "status" in f:
                continue
            f["status"] = d.get("status")
            f["resp_body"] = base64.b64decode(e["body_b64"]).decode() if e.get("body_b64") else None
            pending_resp[e.get("tid")] = f
        elif k == "aes_decrypt":
            f = pending_resp.pop(e.get("tid"), None)
            if f is not None and f.get("resp_body"):
                f["resp_key"] = d["keyIdx"]
                text = hc.decode_response(f["resp_body"], d["keyIdx"])
                try:
                    f["response"] = json.loads(text)
                except ValueError:
                    f["response"] = text
    return [f for f in every if "url" in f]


def main():
    src = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None
    rows = sorted(flows(src), key=lambda f: f.get("time", 0))
    if out:
        with open(out, "w", encoding="utf-8") as fo:
            for f in rows:
                fo.write(json.dumps({k: v for k, v in f.items() if k not in ("req_body", "resp_body")},
                                    ensure_ascii=False) + "\n")
    if "--summary" in sys.argv or not out:
        for f in rows:
            resp = f.get("response")
            code = resp.get("code") if isinstance(resp, dict) else None
            print("%-28s params=%s code=%s resp=%s" % (
                f.get("method"), json.dumps(f.get("params"), ensure_ascii=False)[:120], code,
                json.dumps(resp, ensure_ascii=False)[:160]))


if __name__ == "__main__":
    main()

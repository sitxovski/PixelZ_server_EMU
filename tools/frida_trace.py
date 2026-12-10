"""Spawn the game under Frida, load a script, write its messages to a log.

Backtrace entries like "il2cpp+0x29ae530" are resolved to IL2CPP method names via script.json.

Usage:
  python tools/frida_trace.py <script.js> <log file> [--script-json path] [--package name] [--attach [--pid N]]
"""
import argparse
import base64
import bisect
import json
import os
import sys
import threading
import time

import frida

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def load_symbols(path):
    s = json.load(open(path, encoding="utf-8"))
    names = {}
    for m in s["ScriptMethod"]:
        names.setdefault(m["Address"], m["Name"])
    starts = sorted(names)
    return names, starts


def symbolize(entry, names, starts):
    if not entry.startswith("il2cpp+0x"):
        return entry
    rva = int(entry[9:], 16)
    i = bisect.bisect_right(starts, rva) - 1
    if i < 0:
        return entry
    fn = starts[i]
    return "%s+0x%X (0x%X)" % (names[fn], rva - fn, rva)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("log")
    ap.add_argument("--script-json", default=os.path.join(ROOT, "decompiled", "il2cppdumper", "script.json"))
    ap.add_argument("--package", default="com.mrxw.android.ltgames")
    ap.add_argument("--attach", action="store_true", help="attach to the running game instead of spawning")
    ap.add_argument("--pid", type=int, help="pid to attach to (frida lists apps by label, not package)")
    a = ap.parse_args()

    names, starts = load_symbols(a.script_json)
    out = open(a.log, "a", encoding="utf-8", buffering=1)
    done = threading.Event()

    def on_message(msg, data):
        if msg["type"] == "send":
            p = msg["payload"]
            if data:
                p["body_b64"] = base64.b64encode(data).decode()
            d = p.get("data", {})
            if "bt" in d:
                d["bt"] = [symbolize(x, names, starts) for x in d["bt"]]
            line = json.dumps(p, ensure_ascii=False)
        else:
            line = json.dumps(msg, ensure_ascii=False)
        out.write(line + "\n")
        print(line, flush=True)

    dev = frida.get_usb_device(timeout=10)
    if a.attach:
        session = dev.attach(a.pid or dev.get_process(a.package).pid)
        pid = None
    else:
        pid = dev.spawn([a.package])
        session = dev.attach(pid)
    session.on("detached", lambda reason, *_: (out.write('{"kind":"detached","reason":"%s"}\n' % reason), done.set()))
    script = session.create_script(open(a.script, encoding="utf-8").read())
    script.on("message", on_message)
    script.load()
    if pid is not None:
        dev.resume(pid)
    out.write('{"kind":"started","t":%d}\n' % int(time.time() * 1000))
    try:
        done.wait()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

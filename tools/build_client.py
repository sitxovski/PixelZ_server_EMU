"""One-shot build of the patched client (all static patches) for a given server address.

  python tools/build_client.py --server http://<host>:8080/ [--out build/patched/apk] [--install]

Steps (see docs/client_patches.md):
  1. libil2cpp.so locale fix             tools/patch_culture.py
  2. lua/main bundle with Lua hotfixes   tools/build_lua_bundle.py  (all tools/hotfix/*.lua, festive first)
  3. BuildSet.txt -> our server          tools/make_buildset.py     (new asset in split_UnityStreamingAssetsPack.apk)
  3b. offline SDK login                  tools/patch_sdk_login.py   (classes5.dex in base.apk)
  4. re-signed split set                 tools/build_patched_apks.py (keys/pixelz-local.jks, keys/keystore.properties)
  5. optional: adb install-multiple -r
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = sys.executable
SPLIT_SA = "split_UnityStreamingAssetsPack.apk"
LUA_ENTRY = "assets/AssetBundles/Android/lua/main"


def run(*cmd, env=None):
    print(">", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if r.returncode:
        # no CalledProcessError traceback: keep the output short (the step's own error is printed above)
        step = cmd[2] if cmd[0] == PY and len(cmd) > 2 else cmd[0]
        sys.exit("step failed (exit code %d): %s" % (r.returncode, os.path.basename(step)))


def props(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True, help="game API base URL, e.g. http://desktop-xxx.tailnet.ts.net:8080/")
    ap.add_argument("--out", default="build/patched/apk")
    ap.add_argument("--install", action="store_true", help="adb install-multiple -r the result")
    a = ap.parse_args()

    p = lambda *x: os.path.join(ROOT, *x)
    os.makedirs(p("build", "patched"), exist_ok=True)
    run(PY, "-I", p("tools", "patch_culture.py"), p("decompiled", "il2cpp", "lib", "arm64-v8a", "libil2cpp.so"),
        p("build", "patched", "libil2cpp.so"))
    lua_out = p("build", "hotfix", *LUA_ENTRY.split("/")[1:])
    run(PY, "-I", p("tools", "build_lua_bundle.py"), lua_out)
    buildset = p("build", "patched", "BuildSet.txt")
    run(PY, "-I", p("tools", "make_buildset.py"), a.server, buildset)

    dex = p("build", "patched", "classes5.dex")
    run(PY, "-I", p("tools", "patch_sdk_login.py"), p("original", "apk", "base.apk"), dex)

    kp = props(p("keys", "keystore.properties"))
    if not kp.get("storepass"):
        sys.exit("keys/keystore.properties has no storepass")
    out_dir = os.path.abspath(os.path.join(ROOT, a.out))
    # the keystore password goes through the environment only (never argv, logs or tracebacks)
    run(PY, "-I", p("tools", "build_patched_apks.py"), p("original", "apk"), p("build", "patched", "libil2cpp.so"),
        out_dir, p("keys", "pixelz-local.jks"), "env:PIXELZ_STOREPASS",
        "--asset", "%s:%s=%s" % (SPLIT_SA, LUA_ENTRY, lua_out),
        "--asset", "base.apk:classes5.dex=%s" % dex,
        "--add-asset", "%s:assets/BuildSet.txt=%s" % (SPLIT_SA, buildset),
        env=dict(os.environ, PIXELZ_STOREPASS=kp["storepass"]))
    apks = [os.path.join(out_dir, n) for n in ("base.apk", "split_config.arm64_v8a.apk",
                                               "split_UnityDataAssetPack.apk", SPLIT_SA)]
    print("server:", a.server)
    if a.install:
        run("adb", "install-multiple", "-r", *apks)


if __name__ == "__main__":
    main()

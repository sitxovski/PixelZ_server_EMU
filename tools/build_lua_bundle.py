"""Build a patched `lua/main` AssetBundle (Main.lua) that carries our Lua hotfixes.

The client loads lua bundles from <persistentDataPath>/AssetBundles/Android/<name> first and falls back to the
copy in the APK (AssetBundleUtils.LoadAssetBundle), and the original server's hot update (game.getVersion
update/url -> zip unpacked into persistentDataPath) writes exactly there. So the same file works for:
  - local testing: adb push to /sdcard/Android/data/<pkg>/files/AssetBundles/Android/lua/main
  - our server:    zip with AssetBundles/Android/lua/main served via game.getVersion {update:1, url:...}

Usage: python tools/build_lua_bundle.py <out bundle> [hotfix.lua ...]   (default: all of tools/hotfix/*.lua, festive first)
Module convention: define a table with .install(), register it with
  PixelzModules = PixelzModules or {}; table.insert(PixelzModules, M)
and use PixelzLoginListeners (see festive.lua) instead of hot-fixing loginToServerSuccCallBack again.
"""
import os
import re
import sys
import zipfile

import UnityPy

ROOT = os.path.join(os.path.dirname(__file__), "..")
APK = os.path.join(ROOT, "original", "apk", "split_UnityStreamingAssetsPack.apk")
ENTRY = "assets/AssetBundles/Android/lua/main"
INSTALL_HOOK = (
    "\n    -- Pixelz: install every appended module (each registers itself in PixelzModules)\n"
    "    for _, m in ipairs(PixelzModules or {}) do\n"
    "        local ok, err = pcall(m.install)\n"
    "        if not ok then CS.UnityEngine.Debug.Log(\"[pixelz] install error: \" .. tostring(err)) end\n"
    "    end\n")


def compose(original: str, modules):
    if "PixelzModules" in original or "PixelzFestive" in original:
        raise SystemExit("bundle already patched")
    body = original.replace("\r\n", "\n")
    # call the installers at the end of Init(json) (runs in XLuaManager.StartLogin, before login)
    m = re.search(r"function Init\(json\)(.*?)\nend", body, re.S)
    if not m:
        raise SystemExit("Init(json) not found in Main.lua")
    body = body[:m.end() - 4] + INSTALL_HOOK + body[m.end() - 4:]
    parts = [body, "\n-- ===== Pixelz preservation hotfixes (appended) =====\n"]
    for path in modules:
        src = open(path, encoding="utf-8").read().replace("\r\n", "\n")
        src = re.sub(r"\nreturn [A-Za-z_]\w*\s*$", "\n", src)      # module form -> inline chunk
        parts.append("do\n%s\nend\n" % src)
    return "".join(parts)


def main():
    out = sys.argv[1]
    hdir = os.path.join(ROOT, "tools", "hotfix")
    modules = sys.argv[2:] or sorted((os.path.join(hdir, f) for f in os.listdir(hdir) if f.endswith(".lua")),
                                     key=lambda p: (not p.endswith("festive.lua"), p))
    raw = zipfile.ZipFile(APK).read(ENTRY)
    env = UnityPy.load(raw)
    done = False
    for obj in env.objects:
        if obj.type.name == "TextAsset":
            data = obj.read()
            text = data.m_Script if isinstance(data.m_Script, str) else bytes(data.m_Script).decode("utf-8")
            data.m_Script = compose(text, modules)
            data.save()
            done = True
            print("patched TextAsset", data.m_Name, "->", len(data.m_Script), "chars")
    if not done:
        raise SystemExit("no TextAsset in bundle")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "wb").write(env.file.save(packer="original"))
    # sanity: reload and print the head
    chk = UnityPy.load(open(out, "rb").read())
    for o in chk.objects:
        if o.type.name == "TextAsset":
            t = o.read().m_Script
            print("reloaded OK:", len(t), "chars; install hook present:", "PixelzModules or {}" in t)


if __name__ == "__main__":
    main()

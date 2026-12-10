"""Write the `BuildSet.txt` that points the game client at our server.

How the client uses it (v1.070, confirmed by disassembly — see docs/client_patches.md "Server redirect"):
  XLuaFramework.AssetsHotFixManager.CheckExtractResource (0x1B1A6B8) reads "BuildSet.txt" with
  FileUtils.ReadAllText (persistentDataPath first, then StreamingAssets via WWW) and, if it is not empty, calls
  QianYi.Game.Hero.Build_Set.Init(text) (0x1B31B24). This runs BEFORE the first API call (game.getVersion).
  The shipped APK has no BuildSet.txt, so the .cctor defaults (http://game-global-hero.leiting.com/) are used.
Format (Build_Set.Init): lines split on '\\n' (empty ones dropped), lines containing "/**" skipped, each line trimmed
and split on '=' into exactly 2 parts, first occurrence of a key wins. ALL 11 keys below must be present (the parsed
dictionary size is compared with the key list), otherwise nothing is applied.
Request.send builds the URL as Build_Set.http_server (or cn_http_server for the CN branch) + method name, so the
server URL must end with '/'.

Usage: python tools/make_buildset.py <server url, e.g. http://host:8080/> <out file>
"""
import sys

# Build_Set.cctor defaults for everything except the server addresses (client_version_float 0x3FF41893 = 1.907,
# is_open_charge = true, the other flags false).
TEMPLATE = [
    ("APP_CHANNEL", "leiting"),            # Build_Set.channel
    ("PLAY_SERVER_ADDRESS", None),         # http_server        (game API base URL)
    ("CHANGE_BACK_ADDRESS", None),         # sdk_about_server   (default http://sdk-global-hero.leiting.com/)
    ("PLAY_SERVER_ADDRESS_CN", None),      # cn_http_server
    ("CHANGE_BACK_ADDRESS_CN", None),      # cn_sdk_about_server
    ("CLIENT_VERSION", "1.907"),           # client_version_float (Single.Parse; invariant culture via locale patch)
    ("IS_OPEN_CHARGE", "true"),
    ("IS_CHINA_VERSION", "false"),
    ("IS_OPEN_HIGHBTN", "false"),
    ("IS_QATEST_VERSION", "false"),
    ("IS_OPEN_LOG", "false"),
]


def render(server: str) -> str:
    if not server.startswith(("http://", "https://")):
        raise SystemExit("server must be an http(s) URL")
    if not server.endswith("/"):
        server += "/"
    if "=" in server or "/**" in server:
        raise SystemExit("server URL must not contain '=' or '/**' (BuildSet.txt syntax)")
    lines = ["/** Pixelz preservation: game API redirect (tools/make_buildset.py) */"]
    lines += ["%s=%s" % (k, server if v is None else v) for k, v in TEMPLATE]
    return "\n".join(lines) + "\n"


def main():
    server, out = sys.argv[1:3]
    text = render(server)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()

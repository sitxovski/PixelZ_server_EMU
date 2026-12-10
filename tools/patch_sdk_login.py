"""Static patch: make the game's login independent of the (EOL) joybox publisher SDK servers.

Why: com.leiting.unity.AppActivity.Login() (base.apk, classes5.dex) is the only way Unity starts the SDK login
(C# JoyBoxSdk -> AndroidJavaObject "Login"). The SDK then talks to *.boltray.com / *.leiting.com over HTTPS; with
those servers unreachable it answers LoginCallBack {"status":"-3", ...} and the game retries forever, so it never
reaches our account.login (verified 2026-12-06 by blocking the app's non-Tailscale traffic with iptables).

Patch: Login() and ExecuteSDKFuncAsync(cb, "login", ...) -> com.pixelz.PixelzLogin.login(this) (tools/smali/com/pixelz/PixelzLogin.smali), which immediately
sends LoginCallBack with the SDK's cached user JSON (status forced to "1") or a stable device id. No SDK network.

Usage: python tools/patch_sdk_login.py <original base.apk> <out classes5.dex>
Needs apktool (tools/apktool.cmd). Works in build/sdk_login/ (scratch, rebuilt every time).
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APKTOOL = os.path.join(ROOT, "tools", "apktool.cmd")
DEX = "classes5.dex"
SMALI_DIR = "smali_classes5"
ACTIVITY = "com/leiting/unity/AppActivity.smali"
HELPER = os.path.join(ROOT, "tools", "smali", "com", "pixelz", "PixelzLogin.smali")

ORIG_LOGIN = re.compile(
    r"\.method public Login\(\)V\n(?:.*\n)*?\s*new-instance v0, Lcom/leiting/unity/AppActivity\$4;\n"
    r"(?:.*\n)*?\.end method\n")
NEW_LOGIN = (".method public Login()V\n"
             "    .locals 0\n\n"
             "    # Pixelz preservation: offline login, no joybox SDK network (tools/patch_sdk_login.py)\n"
             "    invoke-static {p0}, Lcom/pixelz/PixelzLogin;->login(Landroid/app/Activity;)V\n\n"
             "    return-void\n"
             ".end method\n")


ASYNC_HEAD = (".method public varargs ExecuteSDKFuncAsync(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;)V\n"
              "    .locals 2\n")
# C# SDK_CallBack.LoginCallBack retries a failed login via ExecuteSDKFuncAsync("LoginCallBack", "login"):
# route SDK function "login" to the offline login as well.
ASYNC_HOOK = ("\n    # Pixelz preservation: SDK func \"login\" -> offline login (tools/patch_sdk_login.py)\n"
              "    const-string v0, \"login\"\n\n"
              "    invoke-virtual {v0, p2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n\n"
              "    move-result v0\n\n"
              "    if-eqz v0, :pixelz_not_login\n\n"
              "    invoke-static {p0}, Lcom/pixelz/PixelzLogin;->login(Landroid/app/Activity;)V\n\n"
              "    return-void\n\n"
              "    :pixelz_not_login\n")


def run(*cmd):
    print(">", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    src_apk, out_dex = sys.argv[1:3]
    work = os.path.join(ROOT, "build", "sdk_login")
    shutil.rmtree(work, ignore_errors=True)
    dec = os.path.join(work, "dec")
    run("cmd", "/c", APKTOOL, "d", "-f", "--no-res", "-o", dec, os.path.abspath(src_apk))

    act = os.path.join(dec, SMALI_DIR, *ACTIVITY.split("/"))
    text = open(act, encoding="utf-8").read()
    text, n = ORIG_LOGIN.subn(NEW_LOGIN, text)
    if n != 1:
        raise SystemExit("AppActivity.Login() not found / unexpected shape (%d matches)" % n)
    if text.count(ASYNC_HEAD) != 1:
        raise SystemExit("AppActivity.ExecuteSDKFuncAsync not found / unexpected shape")
    text = text.replace(ASYNC_HEAD, ASYNC_HEAD + ASYNC_HOOK)
    open(act, "w", encoding="utf-8", newline="\n").write(text)
    dst = os.path.join(dec, SMALI_DIR, "com", "pixelz")
    os.makedirs(dst, exist_ok=True)
    shutil.copy(HELPER, dst)
    print("patched", ACTIVITY, "+ com/pixelz/PixelzLogin.smali in", SMALI_DIR)

    rebuilt = os.path.join(work, "rebuilt.apk")
    run("cmd", "/c", APKTOOL, "b", "-o", rebuilt, dec)
    data = zipfile.ZipFile(rebuilt).read(DEX)
    os.makedirs(os.path.dirname(os.path.abspath(out_dex)), exist_ok=True)
    open(out_dex, "wb").write(data)
    print("wrote", out_dex, len(data), "bytes")


if __name__ == "__main__":
    main()

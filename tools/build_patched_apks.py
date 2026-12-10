"""Build the re-signed split-APK set with all static client patches (see the "static patches only" rule).

Steps: copy every split without its old JAR signature, replace patched files, zipalign, sign all splits with the
same key (apksigner v1+v2+v3), verify.

Usage:
  python tools/build_patched_apks.py <original apk dir> <patched libil2cpp.so> <out dir> <keystore.jks> <storepass>
         [--asset <split.apk>:<path inside apk>=<local file>] ...
         [--add-asset <split.apk>:<path inside apk>=<local file>] ...   (new entry, stored uncompressed)
<storepass> may be "env:NAME" (read from environment variable NAME; build_client.py does this). The password is
handed to apksigner through an environment variable, never on its command line.
Example asset: --asset split_UnityStreamingAssetsPack.apk:assets/AssetBundles/Android/lua/main=build/hotfix/AssetBundles/Android/lua/main
Install: adb install-multiple -r <out dir>/*.apk  (first time: uninstall the Play-signed game, different signer)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

TK = r"C:\Indetectables Toolkit\toolkit\Other\APKToolGUI\Resources"
ZIPALIGN = os.path.join(TK, "zipalign.exe")
APKSIGNER = os.path.join(TK, "apksigner.jar")
LIB = "lib/arm64-v8a/libil2cpp.so"


def strip_and_swap(src, dst, replace, add=None):
    left = dict(replace)
    add = dict(add or {})
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            n = info.filename
            if n.startswith("META-INF/") and (n.endswith((".SF", ".RSA", ".DSA", ".EC")) or n == "META-INF/MANIFEST.MF"):
                continue
            data = left.pop(n) if n in left else zin.read(n)
            zi = zipfile.ZipInfo(n, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
        for n, data in add.items():
            if n in zin.namelist():
                raise SystemExit("--add-asset: %s already exists in %s (use --asset)" % (n, os.path.basename(src)))
            zi = zipfile.ZipInfo(n, date_time=(1981, 1, 1, 1, 1, 0))
            zi.compress_type = zipfile.ZIP_STORED
            zout.writestr(zi, data)
    if left:
        raise SystemExit("not found in %s: %s" % (os.path.basename(src), ", ".join(left)))


def main():
    args = sys.argv[1:]
    assets, added = {}, {}
    for flag, store in (("--asset", assets), ("--add-asset", added)):
        while flag in args:
            i = args.index(flag)
            spec = args[i + 1]
            del args[i:i + 2]
            apk, rest = spec.split(":", 1)
            inner, local = rest.split("=", 1)
            store.setdefault(apk, {})[inner] = open(local, "rb").read()
            print(flag[2:], apk, inner, "<-", local)
    if len(args) != 5:
        raise SystemExit(__doc__)
    src_dir, lib_path, out_dir, ks, storepass = args
    if storepass.startswith("env:"):
        storepass = os.environ.get(storepass[4:]) or sys.exit("environment variable %s is not set" % storepass[4:])
    # apksigner reads the password from this variable ("--ks-pass env:..."): it stays out of argv / tracebacks
    sign_env = dict(os.environ, PIXELZ_APKSIGNER_KS_PASS=storepass)
    os.makedirs(out_dir, exist_ok=True)
    lib = open(lib_path, "rb").read()
    apks = sorted(n for n in os.listdir(src_dir) if n.endswith(".apk"))
    for name in set(assets) | set(added):
        if name not in apks:
            raise SystemExit("--asset/--add-asset: no %s in %s" % (name, src_dir))
    if not any("arm64_v8a" in n for n in apks):
        raise SystemExit("no arm64_v8a split in %s for the patched libil2cpp.so" % src_dir)
    tmp = tempfile.mkdtemp(dir=out_dir)
    staged = os.path.join(tmp, "signed")
    os.makedirs(staged)
    try:
        # build + sign + verify everything in a staging dir first: a failure never leaves a mixed set in out_dir
        for name in apks:
            replace = dict(assets.get(name, {}))
            if "arm64_v8a" in name:
                replace[LIB] = lib
            stripped = os.path.join(tmp, name)
            strip_and_swap(os.path.join(src_dir, name), stripped, replace, added.get(name))
            aligned = os.path.join(staged, name)
            subprocess.run([ZIPALIGN, "-f", "-p", "4", stripped, aligned], check=True)
            os.remove(stripped)
            subprocess.run(["java", "-jar", APKSIGNER, "sign", "--ks", ks, "--ks-pass", "env:PIXELZ_APKSIGNER_KS_PASS",
                            "--v1-signing-enabled", "true", "--v2-signing-enabled", "true", aligned],
                           check=True, env=sign_env)
            subprocess.run(["java", "-jar", APKSIGNER, "verify", aligned], check=True)
            print("signed", name, "(%d replaced, %d added)" % (len(replace), len(added.get(name, {}))))
        for name in apks:
            os.replace(os.path.join(staged, name), os.path.join(out_dir, name))
            print("built", os.path.join(out_dir, name))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for f in os.listdir(out_dir):
            if f.endswith(".idsig"):
                os.remove(os.path.join(out_dir, f))


if __name__ == "__main__":
    main()

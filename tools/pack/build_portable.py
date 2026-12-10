"""Assemble the portable Windows pack: patched APK set + server + portable Python + tools + READMEs.

  .venv\\Scripts\\python -I tools\\pack\\build_portable.py [--out dist\\PixelzPortable] [--with-data] [--zip]

Inputs (all local, nothing is downloaded):
  build/patched/apk/*.apk           the current patched, re-signed split set (tools/build_client.py)
  keys/pixelz-local.jks + keys/keystore.properties   exported to PEM for the pack's set_server_address tool
  C:\\Program Files\\Python313 (the venv's base interpreter) + the server's dependency closure from .venv
  adb from the Indetectables Toolkit (optional, for install_apk.cmd)
--with-data copies server/data (the live database: accounts, saves, admin password). Without it the pack starts
with an empty database. The copy uses SQLite's online backup, so the running server can stay up.
"""
import argparse
import importlib.metadata as md
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PACK_SRC = os.path.join(ROOT, "tools", "pack")
TK = r"C:\Indetectables Toolkit\toolkit\Other\APKToolGUI\Resources"
APKS = ["base.apk", "split_config.arm64_v8a.apk", "split_UnityDataAssetPack.apk",
        "split_UnityStreamingAssetsPack.apk"]
SERVER_REQS = ["fastapi", "uvicorn", "jinja2", "pycryptodome", "python-multipart"]
# Parts of the CPython install the server never needs.
PY_SKIP_DIRS = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "__pycache__",
                "venv", "lib2to3", "pydoc_data"}
PY_SKIP_FILES = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "pythonw.exe", "turtle.py"}


def log(*a):
    print(*a, flush=True)


def ignore_pycache(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))]


def copy_python(dst):
    base = sys.base_prefix
    log("python runtime from", base)
    os.makedirs(dst)
    for n in os.listdir(base):
        s = os.path.join(base, n)
        if os.path.isfile(s) and (n.lower().endswith((".exe", ".dll")) or n == "LICENSE.txt") \
                and n not in PY_SKIP_FILES:
            shutil.copy2(s, dst)
    shutil.copytree(os.path.join(base, "DLLs"), os.path.join(dst, "DLLs"),
                    ignore=lambda d, names: [x for x in names if x in PY_SKIP_FILES or x.endswith(".ico")])

    def lib_ignore(d, names):
        top = os.path.normcase(d) == os.path.normcase(os.path.join(base, "Lib"))
        return [x for x in names if x in ("__pycache__",) or (top and x in PY_SKIP_DIRS)
                or x.endswith((".pyc", ".pyo"))]
    shutil.copytree(os.path.join(base, "Lib"), os.path.join(dst, "Lib"), ignore=lib_ignore)

    # Server dependency closure, copied file by file from the venv's site-packages.
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
    seen = {}

    def walk(name):
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            return
        dist = md.distribution(name)
        seen[key] = dist
        for r in dist.requires or []:
            q = Requirement(r)
            if q.marker and not q.marker.evaluate({"extra": ""}):
                continue
            walk(q.name)
    for n in SERVER_REQS:
        walk(n)
    sp = os.path.join(dst, "Lib", "site-packages")
    os.makedirs(sp)
    for key, dist in sorted(seen.items()):
        n = 0
        for f in dist.files or []:
            if "__pycache__" in f.parts or f.suffix in (".pyc", ".pyo") or str(f).startswith(".."):
                continue
            src = f.locate()
            if not os.path.isfile(src):
                continue
            out = os.path.join(sp, *f.parts)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            shutil.copy2(src, out)
            n += 1
        log("  %-20s %-10s %4d files" % (key, dist.version, n))


def export_keys(dst):
    props = {}
    for line in open(os.path.join(ROOT, "keys", "keystore.properties"), encoding="utf-8"):
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, pkcs12
    with tempfile.TemporaryDirectory() as td:
        p12 = os.path.join(td, "k.p12")
        subprocess.run(["keytool", "-importkeystore", "-noprompt", "-srckeystore",
                        os.path.join(ROOT, "keys", "pixelz-local.jks"), "-srcstorepass:env", "PZ_STOREPASS",
                        "-srcalias", props["alias"], "-destkeystore", p12, "-deststoretype", "PKCS12",
                        "-deststorepass:env", "PZ_STOREPASS"], check=True, stdout=subprocess.DEVNULL,
                       env=dict(os.environ, PZ_STOREPASS=props["storepass"]))
        key, cert, _ = pkcs12.load_key_and_certificates(open(p12, "rb").read(), props["storepass"].encode())
    os.makedirs(dst)
    with open(os.path.join(dst, "signing_key.pem"), "wb") as f:
        f.write(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    with open(os.path.join(dst, "signing_cert.pem"), "wb") as f:
        f.write(cert.public_bytes(Encoding.PEM))


def copy_db(src_dir, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    for n in os.listdir(src_dir):
        s = os.path.join(src_dir, n)
        if n.startswith("pixelz.db"):
            continue                       # handled by the online backup below (incl. -wal/-shm)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(dst_dir, n), ignore=ignore_pycache)
        else:
            shutil.copy2(s, dst_dir)
    src = sqlite3.connect(os.path.join(src_dir, "pixelz.db"))
    dst = sqlite3.connect(os.path.join(dst_dir, "pixelz.db"))
    src.backup(dst)
    dst.close()
    src.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "PixelzPortable"))
    ap.add_argument("--with-data", action="store_true", help="include the live server database (your accounts)")
    ap.add_argument("--zip", action="store_true", help="also write <out>.zip")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if os.path.exists(out):
        log("removing old", out)
        shutil.rmtree(out)
    os.makedirs(out)
    files = os.path.join(PACK_SRC, "files")

    # 1. pack-root scripts + READMEs
    shutil.copytree(files, out, dirs_exist_ok=True, ignore=ignore_pycache)

    # 2. APKs
    apk_dir = os.path.join(out, "apk")
    os.makedirs(apk_dir)
    for n in APKS:
        log("apk", n)
        shutil.copy2(os.path.join(ROOT, "build", "patched", "apk", n), apk_dir)

    # 3. signing key (PEM) for set_server_address
    export_keys(os.path.join(out, "keys"))

    # 4. tools
    tdir = os.path.join(out, "tools")
    os.makedirs(tdir, exist_ok=True)
    for n in ("apksign.py", "set_server_address.py"):
        shutil.copy2(os.path.join(PACK_SRC, n), tdir)
    shutil.copy2(os.path.join(ROOT, "tools", "make_buildset.py"), tdir)
    shutil.copy2(os.path.join(ROOT, "tools", "install_server_task.ps1"), tdir)
    if os.path.isdir(TK):
        adb = os.path.join(tdir, "adb")
        os.makedirs(adb)
        for n in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"):
            shutil.copy2(os.path.join(TK, n), adb)
        if os.path.exists(os.path.join(TK, "libwinpthread-1.dll")):
            shutil.copy2(os.path.join(TK, "libwinpthread-1.dll"), adb)
    else:
        log("WARNING: no adb found at", TK, "- install_apk.cmd will need adb on PATH")

    # 5. server code (+ optional data)
    sdir = os.path.join(out, "server")
    os.makedirs(sdir)
    shutil.copy2(os.path.join(ROOT, "server", "run.py"), sdir)
    shutil.copy2(os.path.join(ROOT, "server", "requirements.txt"), sdir)
    shutil.copytree(os.path.join(ROOT, "server", "pixelz"), os.path.join(sdir, "pixelz"), ignore=ignore_pycache)
    if a.with_data:
        log("copying live data (online backup)")
        copy_db(os.path.join(ROOT, "server", "data"), os.path.join(sdir, "data"))

    # 6. portable python
    copy_python(os.path.join(out, "python"))

    # 7. record the address the APKs point at
    sys.path.insert(0, os.path.join(out, "tools"))
    import set_server_address
    cur = set_server_address.current_address(os.path.join(apk_dir, "split_UnityStreamingAssetsPack.apk"))
    with open(os.path.join(apk_dir, "SERVER_ADDRESS.txt"), "w", encoding="utf-8") as f:
        f.write((cur or "") + "\n")
    log("APKs point at", cur)

    # 8. smoke-check the portable interpreter can import the server
    subprocess.run([os.path.join(out, "python", "python.exe"), "-I", "-c",
                    "import sys; sys.path.insert(0, r'%s'); import fastapi, uvicorn, jinja2, Crypto, multipart; "
                    "import pixelz.app; print('portable python OK', sys.version.split()[0])" % sdir],
                   check=True, cwd=out, env=dict(os.environ, PIXELZ_DATA=os.path.join(
                       tempfile.gettempdir(), "pixelz_pack_check")))

    if a.zip:
        z = out + ".zip"
        log("zipping", z)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for d, _, names in os.walk(out):
                for n in names:
                    p = os.path.join(d, n)
                    arc = os.path.join(os.path.basename(out), os.path.relpath(p, out))
                    # APKs are already compressed: store them
                    zf.write(p, arc, zipfile.ZIP_STORED if n.endswith(".apk") else zipfile.ZIP_DEFLATED)
    total = sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(out) for n in ns)
    log("pack ready: %s (%.1f MB)" % (out, total / 1e6))


if __name__ == "__main__":
    main()

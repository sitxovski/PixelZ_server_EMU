# Portable pack (Windows)

`tools/pack/build_portable.py` assembles `dist/PixelzPortable/` (git-ignored): the patched APK set, the server, a
portable Python and helper scripts, with READMEs in English and Russian. The user-facing documentation is
`tools/pack/files/README.md` / `README_RU.md` (copied to the pack root).

```
.venv\Scripts\python -I tools\pack\build_portable.py [--out DIR] [--with-data] [--zip]
```

- `--with-data` copies `server/data` (live DB via SQLite online backup, admin password, hot-update zips); default is
  an empty server that creates its DB on first start.
- `--zip` also writes `<out>.zip` (APKs stored, the rest deflated).
- Build the APKs first (`tools/build_client.py --server <default address>`); the pack takes
  `build/patched/apk/*.apk` as they are, so their address is the pack's default (`apk/SERVER_ADDRESS.txt`).

## Contents and sources

| Pack path | Source |
|---|---|
| `*.cmd`, `README*.md`, `tools/server_service.cmd` | `tools/pack/files/` |
| `apk/` | `build/patched/apk/` |
| `keys/signing_key.pem`, `signing_cert.pem` | exported from `keys/pixelz-local.jks` (keytool → PKCS12 → PEM) |
| `tools/apksign.py`, `set_server_address.py` | `tools/pack/` |
| `tools/make_buildset.py`, `install_server_task.ps1` | `tools/` |
| `tools/adb/` | adb from the Indetectables Toolkit (`Other\APKToolGUI\Resources`) |
| `server/` | `server/run.py`, `server/requirements.txt`, `server/pixelz/` (no `__pycache__`) |
| `python/` | the venv's base CPython 3.13 install (`sys.base_prefix`) minus tests/tkinter/idle/ensurepip, plus the dependency closure of `server/requirements.txt` copied file-by-file from `.venv` (by `importlib.metadata` RECORD) |

Nothing is downloaded. The build ends with a check that the portable interpreter imports `pixelz.app`.

## set_server_address (APK address tool)

The game reads `assets/BuildSet.txt` from `split_UnityStreamingAssetsPack.apk` (see `client_patches.md`, patch 4).
`tools/pack/set_server_address.py` renders a new BuildSet.txt (`make_buildset.render`) and rewrites only that split
with `tools/pack/apksign.py`:

- raw copy of every zip entry (no recompression), old JAR signature files (`META-INF/MANIFEST.MF`, `*.SF/RSA/…`)
  dropped, STORED entries aligned like `zipalign -p 4` (`.so` to 4096);
- **APK Signature Scheme v2** only (RSASSA-PKCS1-v1_5 + SHA-256, id 0x0103), pure Python + pycryptodome. Enough
  because the game's `minSdkVersion` is 25 (`decompiled/apktool_base/apktool.yml`); v1 is needed only below API 24.
- Verified 2026-12-11: `apksigner verify --min-sdk-version 25` → "Verified using v2 scheme: true", same certificate
  SHA-256 `9391c86f…c27c` as the other three splits (signed by `apksigner` v1+v2+v3); `zipalign -c -p 4` passes.
  Plain `apksigner verify` (no min SDK) fails with "Missing META-INF/MANIFEST.MF" because the split's own manifest
  has no minSdkVersion — expected.

Input: IP, `IP:port`, host name, or `http(s)://host:port/` (port 8080 by default; localhost/0.0.0.0 rejected).
Interactive mode lists the PC's IPv4 addresses. Writes `apk/SERVER_ADDRESS.txt`.

## Autostart in the pack

`autostart_on.cmd` → `tools/install_server_task.ps1` (same script as the repo's) registers the scheduled task
`PixelzServer` running `tools/server_service.cmd` (pack version: portable Python, `settings.cmd`) via
`conhost --headless`. Same task name as the dev machine's task — don't install both on one PC.

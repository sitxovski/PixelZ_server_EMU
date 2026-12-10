# Client inventory

Pulled 2026-12-06 from a rooted Samsung Galaxy Z Fold (SM-F956B, Android 16, arm64-v8a) via adb + Magisk su.

## Game
- Label: **Fury Survivor: Pixel Z** — package `com.mrxw.android.ltgames`
- versionName `1.070`, versionCode `70`, minSdk 24, targetSdk 35
- Installed on device 2026-12-06 13:55 (firstInstallTime == lastUpdateTime) — likely the EOL build; older builds still wanted.

## Files (`original/`, not in git; hashes in `original/SHA256SUMS.txt`, match the device)
| File | Size | Notes |
|---|---|---|
| `apk/base.apk` | 77 MB | Java/DEX, `assets/bin/Data/Managed/Metadata/global-metadata.dat` (13.8 MB) |
| `apk/split_config.arm64_v8a.apk` | 33 MB | native libs: `libil2cpp.so` (73 MB), `libunity.so`, `libxlua.so`, `libjoyboxencrypt.so`, … |
| `apk/split_UnityDataAssetPack.apk` | 1.67 GB | Unity data (Play Asset Delivery install-time pack) |
| `apk/split_UnityStreamingAssetsPack.apk` | 8 MB | StreamingAssets |
| `device/ltg_data.tgz` | 10 MB | tar of `/data/data/<pkg>`, `/data/user_de/0/<pkg>`, `/sdcard/Android/data/<pkg>`, `/sdcard/Android/obb/<pkg>` (OBB dir is empty) |
| `device/dumpsys_package.txt`, `device/getprop.txt` | | device/package info (getprop has device identifiers — keep private) |

Extracted copy of the data archive: `decompiled/device_data/`.

## First observations (confirmed from files)
- Engine: **Unity, IL2CPP**, arm64 only. `il2cpp/unity.ver` on sdcard holds a build GUID, not a version string.
- **xLua** present (`libxlua.so`) → some game logic may be Lua, possibly hot-updated from a server.
- Publisher SDK: **"joybox"** (Leiting / Boltray). Files: `shared_prefs/joybox_user_info.xml`, `joybox_guest_user_info.xml`,
  `databases/joybox`, `libjoyboxencrypt.so`.
- `files/config/common/common_config.json` and `files/config/game/7/game_config.json` are **base64 of encrypted data**
  (same 48-byte prefix in both) — probably decrypted by `libjoyboxencrypt.so`.
- `files/MLOG/2026-12-06` (4.6 MB SDK log) names these hosts:
  `myip.ltgamesglobal.com/.net`, `leitsdkosshushu.leiting.com`, `cfgsdkos.leiting.com`, `cfgsdkosslave1.boltraygames.com`,
  `cfgsdkosslave2.boltray.com`, `sdkoverseas.leiting.com`, `iphelperos.boltraygames.com`. Game-server host not identified yet.
- Third-party SDKs: AppLovin, IronSource/Supersonic, Vungle, Unity Ads, Pangle, AppsFlyer, Facebook, Firebase,
  NetEase Qiyu/NIM (customer support).

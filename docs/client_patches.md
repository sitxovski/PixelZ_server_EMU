# Client patches (static, baked into the re-signed APK set)

Rule: every client change ships inside `build/patched/apk/*.apk` (signed with `keys/pixelz-local.jks`) so it
installs on any device. **Build (one command, server address is a build-time parameter):**
```
.venv\Scripts\python -I tools/build_client.py --server http://<host>:8080/ [--install]
```
Current build: `--server http://desktop-63u2m72.tailb06b19.ts.net:8080/` (this PC's Tailscale MagicDNS name,
100.72.65.123; the phone reaches it over the Tailscale app). For another address just rerun with a different `--server`
(must be `http(s)://…/`, no `=`). `build_client.py` runs, in order:
```
python tools/patch_culture.py decompiled/il2cpp/lib/arm64-v8a/libil2cpp.so build/patched/libil2cpp.so
python tools/build_lua_bundle.py build/hotfix/AssetBundles/Android/lua/main          # all tools/hotfix/*.lua
python tools/make_buildset.py http://<host>:8080/ build/patched/BuildSet.txt
python tools/patch_sdk_login.py original/apk/base.apk build/patched/classes5.dex     # apktool d/b, build/sdk_login/
python tools/build_patched_apks.py original/apk build/patched/libil2cpp.so build/patched/apk keys/pixelz-local.jks env:PIXELZ_STOREPASS \
    --asset split_UnityStreamingAssetsPack.apk:assets/AssetBundles/Android/lua/main=build/hotfix/AssetBundles/Android/lua/main \
    --asset base.apk:classes5.dex=build/patched/classes5.dex \
    --add-asset split_UnityStreamingAssetsPack.apk:assets/BuildSet.txt=build/patched/BuildSet.txt
adb install-multiple -r build/patched/apk/base.apk build/patched/apk/split_config.arm64_v8a.apk \
    build/patched/apk/split_UnityDataAssetPack.apk build/patched/apk/split_UnityStreamingAssetsPack.apk
```
(storepass is read from `keys/keystore.properties` and passed only through environment variables — `env:NAME` for
`build_patched_apks.py`, `--ks-pass env:…` for apksigner — never on a command line or in logs. All splits are built,
signed and verified in a staging dir and moved into the output dir only when every split succeeded.)
(First install on a device with the Play version: uninstall it first — different signer.)

| # | Patch | Where | Status |
|---|---|---|---|
| 1 | **Locale fix** — `Thread/CultureInfo.get_CurrentCulture` → invariant (tutorial soft-lock, all GDE floats = 0 on comma locales) | `libil2cpp.so` in `split_config.arm64_v8a.apk` (`tools/patch_culture.py`) | verified in game |
| 3 | **Free IAP + ads** — every in-app purchase succeeds instantly (developers' QA path: `Build_Set.is_open_charge` + `is_qa_test_version` → `chargeSuccess`), every rewarded ad is rewarded instantly (`LeitingAdPlayer.Load/Play` → loaded/rewarded/closed, SDK never called). Default ON; server switches via login `pixelz_free_iap` / `pixelz_free_ads` (settings `free_iap`, `free_ads`) | Lua module `tools/hotfix/free_iap_ads.lua` in the same `lua/main` bundle | syntax-checked; in-game check pending (`docs/TODO.md`) |
| 2 | **Festive hotfix v2** — Christmas / New Year / decor / Halloween windows from server instead of hard-coded 2019–2021 dates | Lua appended to `Main.lua` in bundle `lua/main` inside `split_UnityStreamingAssetsPack.apk` (`tools/hotfix/festive.lua`, `tools/build_lua_bundle.py`) | loads from APK (`[pixelz] festive hotfix v2 installed`); in-game visuals → `docs/TODO.md` |
| 4 | **Server redirect** — game API base URL → our server (`BuildSet.txt` overrides `Build_Set.http_server`) | new file `assets/BuildSet.txt` in `split_UnityStreamingAssetsPack.apk` (`tools/make_buildset.py`) | verified 2026-12-06: phone → `game.getVersion`, `game.getNewsPublic`, `account.login`, `user.mark` in our server's `requests` table |
| 5 | **SDK login bypass** — login never touches the joybox SDK servers; Unity gets the SDK's cached guest user (or a stable device id) at once | `classes5.dex` in `base.apk`: `AppActivity.Login()` + `ExecuteSDKFuncAsync(_, "login")` → `com.pixelz.PixelzLogin` (`tools/patch_sdk_login.py`, `tools/smali/`) | verified 2026-12-06 with all non-Tailscale traffic of the app blocked: same `sdkId` (`wez2jf75`), login reaches our server |
| 6 | **120 FPS** — pause-menu frame-rate options 30/35/40 → **60/90/120** (`Application.targetFrameRate` immediates in `V_Gameing_UI_Root.resetFps` 0x2BA98A4, `changeFpsVal` 0x2BAEA20; startup default in `XLuaFramework.Main.Awake` 35 → 90). Saved setting `curFpsSet` 1/2/3 keeps its meaning. Unity 2022.3.62 picks the display refresh rate from targetFrameRate. Labels: scene `level3` objects `fps_val_1..3` are NGUI `UILabel`s ("30"/"35"/"40") with `V_UI_STATIC_LANG_SET` (rewrites text on Start/setLang); Lua hooks `V_UI_STATIC_LANG_SET.setLang` + `resetFps` and relabels only `fps_val_*` | `libil2cpp.so` (`tools/patch_culture.py`, `FPS_SITES`) + `tools/hotfix/fps120.lua` | verified in game 2026-12-06 (labels 60/90/120) |
| 7 | **Camera distance** — "Camera, %" cycle button in pause menu → advanced settings (top-left slot, cloned from `fps_set`): 100/125/150/200/250/300/400/500 %, PlayerPrefs `pixelz_camera_zoom_idx`. Scales `Consts.CameraSize_mobile` 2.3 / `CameraSize_computer` 2.6 and sets the live ProCamera2D size (private `SetScreenSize`); gameplay start (hook `V_Gameing_UI_Root.initPause`) scales the fresh camera. Skills/car/level code animate `MyGameGolbal.mainCamera` with DOTween tweens to absolute sizes (traced with `tools/frida/cam_trace.js`), so when zoom ≠ 100 % an **enforcer** on `XLuaManager.luaLateUpdate` (unused per-frame game hook, after DOTween Update; `Action<float,float>` luaUpdate has no xLua bridge) kills camera tweens and restores the size every frame — user rule: the camera is always as set; camera effect zooms are off then. 100 % = original behaviour | Lua module `tools/hotfix/camera_zoom.lua` (v7) | verified on device 2026-12-06 (button, levels, zoom at start, enforcer corrects skill tweens in the same frame) |

## Festive hotfix — how it works
- xLua hot-fix (`util.hotfix_ex`) installed from `Init(json)` in `Main.lua` (runs in `XLuaManager.StartLogin`, before login).
- Hooks: `MainGame_1.loginToServerSuccCallBack` (reads the calendar), `Map_998_Jie_Ri_Load.Start` (shelter decor/NPCs),
  `V_Gameing_UI_MAP.updateBigMapReward` (big-map gift label), `Map_99X_Load.Start` + `getNoticeTimeSucc` (Halloween).
- The original methods run unchanged with `MyGameGolbal.gb_server_time` temporarily moved into the original window
  (e.g. 2020-12-25 for Christmas); outside all windows the shelter decorations are switched off via the
  `open_christmas_status` flag (`MyGameGolbal` static +0x90, Il2CppDumper name `guild_wing_open_status`) for the
  duration of the call. Real time is always restored (pcall-protected).
- Our code inside each hook is pcall-protected, so a Lua error there falls back to the original behaviour; malformed
  calendar windows (non-numeric bounds) count as "off".

### Calendar sources (first match wins)
1. **Server**: field `festive_calendar` in the `account.login` response `data` (our extension; the client ignores unknown keys):
   ```json
   "festive_calendar": {
     "christmas": [1798070400, 1798502400],
     "newyear":   [1798502400, 1798934400],
     "decor":     [1796083200, 1799366400],
     "halloween": [1792800000, 1794441600]
   }
   ```
   unix seconds UTC, `[start, end)`. Missing key or `[0,0]` = off. When the field is present, ONLY the server windows apply.
2. **File** `<persistentDataPath>/pixelz_festive.json` (same JSON) — offline play / testing
   (`/sdcard/Android/data/com.mrxw.android.ltgames/files/pixelz_festive.json`).
3. **Built-in yearly defaults** (UTC): Halloween Oct 24–Nov 8, decor Dec 1–Jan 8, Christmas Dec 23–28, New Year Dec 28–Jan 3.

### Lua module convention (all modules in `tools/hotfix/*.lua`)
- Each module is a table with `install()`, registered via `PixelzModules = PixelzModules or {}; table.insert(PixelzModules, M)`,
  ending with `return M` (the builder strips it). `Init()` installs all registered modules under `pcall`.
- Only `festive.lua` hot-fixes `MainGame_1.loginToServerSuccCallBack`; other modules append `fn(loginData)` to
  `PixelzLoginListeners` (a second `xlua.hotfix` on the same method would replace the first).
- `tools/build_lua_bundle.py <out>` with no module args bundles every module (festive first). Syntax-check with lupa
  (installed in the venv) before building.

### Rewarded ads: the `isGetReward` latch (free_iap_ads v2, 2026-12-12)
`ADPlayer.OnBasedVideoClosed` delivers the reward through a delayed callback (`<OnBasedVideoClosed>b__8_0` @0x20AE204):
`reward = canGetReward (+0x20) && !isGetReward (+0x22)`, then sets `isGetReward`. Only the original `ADPlayer.Load`
(@0x20ADB14, `sturh` = `canPlayAd:1, isGetReward:0`) clears it. v1 of our hook replaced `Load` without clearing the latch,
so only the first ad after each game start paid out; every later ad button ended in `…ViewOver(false)` with no message.
Traced on the device with `tools/frida/ad_trace.js` (guild salary button). All ad buttons share this code.

### Future hotfixes
Add more Lua modules to `tools/build_lua_bundle.py` (each is appended inside `do … end` and installed from `Init`).
The same bundle can also be delivered by our server through the original hot-update path
(`game.getVersion` → `{update:1, url:<zip with AssetBundles/Android/lua/main>}`), but the shipped APK must contain it.

## Server redirect (patch 4) — how the client picks its server
Evidence: disassembly of `libil2cpp.so` (`tools/il2dis.py`), `decompiled/il2cppdumper/dump.cs`.
- `ServerService.request(method, dict)` (0x209C4C0) → `Request.send(method, dict)` (0x209A144), which builds the URL as
  `Build_Set.http_server + method` (or `Build_Set.cn_http_server` when a CN flag at static offset 0x88 of another class
  == 2). No other code uses the server literals: `http://game-global-hero.leiting.com/`,
  `http://game-global-hero-cn.leiting.com/`, `http://sdk-global-hero.leiting.com/` appear only in `Build_Set..cctor`
  (0x1B3237C). `Build_Set` defaults: `channel="leiting"`, `client_version_float=1.907`, `is_open_charge=true`, other flags false.
- `XLuaFramework.AssetsHotFixManager.CheckExtractResource` (0x1B1A6B8) runs before the first API call (`game.getVersion`
  in `OnCheckResource`): `FileUtils.ReadAllText("BuildSet.txt")` (persistentDataPath first, then StreamingAssets through
  `WWW`) and, if not empty, `Build_Set.Init(text)` (0x1B31B24). The shipped APK has **no** BuildSet.txt, so the
  defaults are used. Order on device (logcat): SDK login → `LoginCallBack` → `StartCheckFile` (BuildSet) → Lua `Init` → API.
  So a Lua hotfix would come too late for `game.getVersion`; the data file is the clean hook.
- `Build_Set.Init` format: lines split on `\n` (empty removed), lines containing `/**` ignored, each line trimmed and
  split on `=` (must give exactly 2 parts), first occurrence wins; **all 11 keys are required** (dictionary size is
  compared with the key list, otherwise nothing is applied): `APP_CHANNEL, PLAY_SERVER_ADDRESS (http_server),
  CHANGE_BACK_ADDRESS (sdk_about_server), PLAY_SERVER_ADDRESS_CN, CHANGE_BACK_ADDRESS_CN, CLIENT_VERSION (Single.Parse —
  needs the locale patch), IS_OPEN_CHARGE, IS_CHINA_VERSION, IS_OPEN_HIGHBTN, IS_QATEST_VERSION, IS_OPEN_LOG` (bools via
  `ToLower` + `Boolean.Parse`). `make_buildset.py` writes the .cctor defaults plus our URL in all four address keys.
- `CHANGE_BACK_ADDRESS` (`sdk_about_server`) also points to our server; its users were not traced (guess: payment
  callback / SDK helper) — unknown paths simply get a 404 from our server (`non_api` log).
- A file `<persistentDataPath>/BuildSet.txt` would override the APK one (e.g. pushed by a future hot update).
- Cleartext HTTP: allowed — `res/xml/network_security_config.xml` has `<base-config cleartextTrafficPermitted="true"/>`
  and the manifest `usesCleartextTraffic="true"` (base.apk, apktool decode in `decompiled/base_apk_res/`).
- Other hosts in the client: `http://herodlcn.leiting.com/package/obb/` (`V_CheckResourceUpdate`, OBB/resource
  download — only used if `game.getVersion` says `update≠0`; our server answers `update:0`), `game.getVersion`'s `url`
  (comes from our server). Third-party SDKs (AppsFlyer, Unity Ads, Facebook, Google, Tencent SCF…) may fail offline;
  none of them blocks start-up (checked with all non-Tailscale traffic blocked).

## SDK login bypass (patch 5)
- Unity starts the publisher login with `JoyBoxSdkAndroid.Login` → `AndroidJavaObject.Call("Login")` on
  `com.leiting.unity.AppActivity` (runOnUiThread); failed logins are retried by `SDK_CallBack.LoginCallBack` via
  `AppActivity.ExecuteSDKFuncAsync("LoginCallBack", "login")`. The SDK answers through
  `UnityPlayer.UnitySendMessage("JoyBoxSdk", "LoginCallBack", json)`; C# needs `status == "1"`, `userId`, `token`
  and sends `sdkId = <channel>_<userId>`, `sdkToken = token` to `account.login`.
- Without the SDK servers (tested 2026-12-06 by REJECTing the app uid's traffic except 100.64.0.0/10 with iptables,
  test-only) the SDK returns `{"status":"-3","memo":"…ConnectException… sdkoverseasslave3.boltray.com…"}` and the game
  retries endlessly (≈300 callbacks / 45 s) — it never reaches `account.login`. So the SDK was a hard blocker.
- Patch (smali, `tools/patch_sdk_login.py`): `AppActivity.Login()` and `ExecuteSDKFuncAsync(cb, "login", …)` call
  `com.pixelz.PixelzLogin.login(activity)` (`tools/smali/com/pixelz/PixelzLogin.smali`), which immediately sends
  `LoginCallBack` with:
  1. the SDK's cached last login (SharedPreferences `joybox_user_info` / key `user_info`, the exact JSON the SDK sent;
     `status` forced to `"1"`) → existing installs keep their `sdkId` (e.g. `leiting_wez2jf75`) and server account;
  2. otherwise a new guest `{"userId":"px<ANDROID_ID>", "userName":"px<ANDROID_ID>", "isGuest":"1", "channelNo":"310001",
     "game":"7", "status":"1", "token":"offline"}`
     (random UUID if ANDROID_ID is missing), remembered in SharedPreferences `pixelz_offline_login` / `uid`.
  Our server accepts any `sdkToken`. Log line: `I/pixelz: joybox SDK login bypassed (offline login)`.
- Path 2 (fresh install, no SDK cache) is not tested on the device yet (would need wiping the user's app data) — see `docs/TODO.md`.
- The SDK is still initialised (policy dialog on first start, analytics); only the login no longer waits for it.
  `ANDROID_ID` is per signing key + device on Android 8+, so a reinstall with our key keeps the same id.

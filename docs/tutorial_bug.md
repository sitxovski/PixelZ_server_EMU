# Tutorial bug: first monsters disappear after the subtitles

Player reports (Google Play, 2026): after the EOL update the game starts as a guest, the prologue replays,
and "the first NPCs you must kill disappear after the subtitles, nothing can be done".

Static analysis of v1.070 (`libil2cpp.so` + Il2CppDumper output in `decompiled/il2cppdumper/`,
disassembly via `tools/il2dis.py`, callers via `tools/il2xref.py`). RVAs below are for v1.070.

## Tutorial flow — `QianYi.Game.Hero.GuideFirst` (MonoBehaviour)
Fields: `firstMonsterArr` (+0x78), `secondMonsterArr` (+0x80), `isBattleOver` (+0x100) …
Every method has an xLua hotfix slot (`__Hotfix0_<name>`), i.e. Lua can replace it at runtime.

1. `step1` (0x2A3D1AC) — scripted intro: `Timeline.Plan` of lambdas that call
   `V_Gameing_UI_Root.showStroyTxt` with lines ("我的头好痛…", "那是什么声音!？…", "这里有根木棒…").
2. `OnTriggerEnter2D` (0x2A3D980) — player (tag `player_tag`) enters the trigger after picking up the stick:
   `MyHttpUtil.savePoint("tut#3","1")`, subtitle "啊!鲍……鲍勃……你们这是怎么了？", sound `monster_eat`, then plans:
   - `<>c.<OnTriggerEnter2D>b__39_0` — subtitle "快...快跑!"
   - `<OnTriggerEnter2D>b__39_1` (0x2A3F98C) — **activates the first monsters**: `SetActive(true)`, `set_localPosition`,
     enables `BehaviorTree` (`EnableBehavior`) and `PolyNavAgent`.
   - `<OnTriggerEnter2D>b__39_2` — attack hint "点击屏幕右侧攻击键进行攻击", `savePoint("tut#4","1")`.
3. `checkMonsterAllDead` (0x2A3D824) — counts `firstMonsterArr[i]` that are destroyed (`== null`) or have
   `V_Monster.isDead` (+0x9C) set; returns true when all are. Looks correct.

## Where monsters get removed — callers of `V_Monster.destroyMy(bool isDestroy, string come_from)` (0x29AE530)
`Util.checkClearMonster`, **`MonsterSeek.OnUpdate`**, `V_Monster.enter_over`, `V_Monster.<deadNow>b__168_5`,
`V_Player.deadOrChangeMapReset3`, `playerDriveCarCleanMonster.OnTriggerEnter2D`, `Map_999_monster_wave.checkNextTimeSucc`,
`M_bigPit_floor_fly_2_monster.clearMonster`, `ChangeRoomLevel.OnTriggerEnter2D`, `LeaveRoom.OnTriggerEnter2D`, xLua wrapper.

### Prime suspect: the "lag 13s clear" in `BehaviorDesigner…PolyNav.MonsterSeek.OnUpdate` (0x1DFC374)
Monster AI chase task. Each frame, if the monster moved less than a threshold since `lastPos` (+0x88):
`lagTime` (+0x94) += deltaTime; at ≥3 s → `PolyNavAgent.Restrict()`; at **≥13 s**, if not a boss →
`isDead = true` and `destroyMy(false, "lag 13s clear")`. Skipped on map 999 and for monster prefab types 72/74.
Hypothesis: in the tutorial the monsters can't path to the player (PolyNav map/obstacle issue, or they are held
during the subtitles), so they "lag" for 13 s and are silently removed.

**Not yet proven** — next step is dynamic: frida hooks on `V_Monster.destroyMy` (log `come_from` + caller),
`UltimatePool.despawn`, `GameObject.SetActive(false)` on monsters, while replaying the tutorial on the phone.

## Dynamic findings (frida on the user's phone, 2026-12-06)
- Trace 1 (`tools/frida/tutorial_trace.js`, log `captures/frida_tutorial_1.log`): after the "Bob" scene the
  spawn lambda ran (`firstMonsterArr` = peopleA, peopleA (1), peopleA (2), worker). **No** `destroyMy`,
  `despawn`, `Destroy`, `SetActive(false)` or `V_Monster.OnDisable` for them. `checkMonsterAllDead` stays 0.
  → the "lag 13s clear" hypothesis is wrong.
- Snapshot (`tools/frida/tutorial_snapshot.js`): all four monsters are active, sprites enabled, `isDead=0`,
  `isOpenAi=0`, `specialType=1` — but **`transform.position` is NaN** for every one of them. Player position is fine.
  They "disappear" because they are at NaN coordinates, can't be hit, so the tutorial never completes.
- The spawn lambda only sets constant `localPosition` for `worker` and enables `BehaviorTree` + `PolyNavAgent`,
  so the NaN must come from AI movement afterwards. Trace 3 (`tools/frida/tutorial_nan.js`) hunts the first NaN write.

## ROOT CAUSE (confirmed live)
1. Trace 3 (`captures/frida_tutorial_nan.log`): ~170 ms after spawn, `PolyNavAgent.LateUpdate+0x168`
   writes NaN via `Transform.set_position` for all 4 monsters.
2. `PolyNavAgent.LateUpdate`: `velocity += Seek(); LookAhead(); velocity = Truncate(velocity, maxSpeed);
   position += velocity*dt`. `LookAhead` (0x28D0B80) computes `|velocity| / maxSpeed` with no zero guard →
   0/0 = NaN when `maxSpeed == 0` (ARM `fmin(NaN,1)` = NaN, and `fcmp` unordered passes the `pl` check).
3. Live: every tutorial agent has `maxSpeed = 0`. `MonsterSeek.updateSpeed` sets it from
   `V_Monster.getMoveSpeed()` = `monsterSpRoot._moveSpeed + rndSpeed`, and `GDEMonsterSpRootData._moveSpeed == 0`
   at runtime although the GDE database says `peopleA.moveSpeed = 1.3`, `worker.moveSpeed = 1.3`.
4. All **int** GDE fields load (attack_type=1, isHighDef=1), all **float** fields are 0.
   `GameDataEditor.Json.Parser.ParseNumber` (0x2919350) = MiniJSON: number with '.' → `Double.TryParse(string, out)`
   — current-culture overload.
5. Live check (`tools/frida/culture_check.js`): `CurrentCulture = ru-RU`; `Double.TryParse("1.3")` → false/0;
   with InvariantCulture → true/1.3.

**So: on comma-decimal locales (ru, de, fr, es, pt, tr, …) every float in the game database is 0.**
Tutorial monsters get speed 0 → NaN position → invisible/unkillable → soft-lock. Other float stats
(attack ranges, multipliers, rates) are broken too. Probably surfaced with the EOL build's Unity 2022 runtime
honouring the device culture (to confirm against an older build).

## GDE database
- Data: bundle `resources/z_sand_floor_images_3_bytes` (StreamingAssets pack) → TextAsset `z_sand_floor_images_3`.
- Key: bundle `resources/z_water_floor_images_2_bytes` → base64 BinaryFormatter `GDECrypto{Salt, IV, Pass}`.
- AES-256-CBC/PKCS7, key = PBKDF2-HMAC-SHA1(Pass, Salt, 1000)[:32]. Tool: `tools/gde_crypto.py` (decrypt + encrypt).
- Decrypted: `decompiled/gde/gde_data.json` (10 701 entries; MonsterRoot 1500, ItemRoot 1411, MonsterSpRoot 123, …).

## Fix options
- **Workaround, no mods:** switch the phone to a dot-decimal locale (e.g. English (US)) before launching.
- **Runtime fix — VERIFIED in-game 2026-12-06:** `tools/frida/fix_culture.js` replaces **both**
  `CultureInfo.get_CurrentCulture` (0x384c328) and `Thread.get_CurrentCulture` (0x38fafd4) with
  `CultureInfo.get_InvariantCulture` (0x384c2c8). Patching only the first is not enough: `Double.TryParse` →
  `NumberFormatInfo.CurrentInfo` → `Thread.CurrentThread.CurrentCulture`. Result (`captures/frida_fix2.log`):
  tutorial monsters moveSpeed 1.3, attack_range 0.7, agent maxSpeed 1.3, finite velocities; tutorial completes.
- **Permanent (static) — done 2026-12-06:** `tools/patch_culture.py` writes `B 0x384C2C8` at the first instruction of
  `Thread.get_CurrentCulture` (VA 0x38FAFD4, file 0x38F6FD4: `fe4fbfa9` → `bd44fd17`) and
  `CultureInfo.get_CurrentCulture` (VA 0x384C328, file 0x3848328: `fe0f1ff8` → `e8ffff17`). xrefs show these are the only
  callers into the thread culture (`NumberFormatInfo.CurrentInfo`, `CultureInfo.get_CurrentCulture`).
  libil2cpp.so sha256 original `1f2b37b2…72b3` → patched `53733772…40db9`.
  - **On the user's phone:** the extracted `/data/app/…/lib/arm64/libil2cpp.so` was replaced in place via root
    (owner/mode/SELinux kept, original backed up to `/data/local/tmp/libil2cpp.so.orig`). Game launched normally
    without frida hooks → `CurrentCulture` = invariant, `Double.TryParse("1.3")` = 1.3 (`captures/frida_culture_static.log`).
    Lost on reinstall/update of the app.
  - **Distributable:** `tools/build_patched_apks.py` → `build/patched/apk/*.apk` (all 4 splits re-signed with our local
    key `keys/pixelz-local.jks`, apksigner verify OK; hashes in `build/patched/SHA256SUMS.txt`). Not yet install-tested:
    needs uninstalling the Play-signed game first (`adb install-multiple build/patched/apk/*.apk`).

## Lua
Only framework Lua ships in the client (`split_UnityStreamingAssetsPack.apk: assets/AssetBundles/Android/lua/*`
— class, json, util …). No hotfix scripts were found in the APKs or app data, so hotfix slots are probably empty.

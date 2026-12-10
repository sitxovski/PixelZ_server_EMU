# TODO / checklist

## Needs in-game verification (player progress required)
- [ ] **Festive hotfix — shelter (Map_998):** with a Christmas window active (`pixelz_festive.json` or server
      `festive_calendar`), enter the shelter/base: Christmas decor (`sheng_dan_show`, `jie_ri_show`), Christmas NPC
      (`sheng_dan_npc`) and the 4-second effect should appear. Log line: `[pixelz] shelter decorations: source=…`.
- [ ] **Festive hotfix — New Year:** same with a `newyear` window → New Year NPC (`new_year_npc`) + decor.
- [ ] **Festive hotfix — decor only:** `decor` window → only `jie_ri_show`; no window → no decorations.
- [ ] **Festive hotfix — big map gift:** open the big map → daily gift label "圣诞礼物" (Christmas gift) / "元旦礼物"
      (New Year gift) instead of "漂流物资" (drift supplies).
- [ ] **Festive hotfix — Halloween:** `halloween` window → graveyard (MuDi) open every day for base city type 1,
      Halloween decor `wan_sheng_jie_show` (needs login `operate:true`).
- [ ] Tutorial soft-lock fix on a clean install of the re-signed APK set (comma-locale device).

- [ ] **Free IAP:** press a purchase button (shop / gold packs / first charge) → instant rewards, log `[pixelz] free purchase: charge_N`.
- [ ] **Free ads:** press any "watch ad" button (gift ad, chapter ad, base-city ad, revive, guild salary, survivor quest speed-up) →
      instant reward, log `[pixelz] free ad watched`; game time not paused.
- [x] **120 FPS:** pause menu → frame-rate button cycles 60/90/120 (labels too; log `[pixelz] fps label …`); 120 really
      reached on a 120 Hz screen (Samsung Game Booster may cap it).

## Open questions (marked as guesses in docs)
- [ ] `MyGameGolbal.is_in_wan_sheng_jie` — who sets/reads it (Halloween drops?). Not touched by the hotfix yet.
- [ ] `Player_Week_Bonus_About` / `season_info` fields after index 4; daily pass-quest random range; guild salary cycle.
- [ ] Festival `price_type` values other than "4"; rank `total` meaning.

## Next big steps
- [x] Login without the real publisher SDK — `AppActivity.Login` smali patch (`tools/patch_sdk_login.py`), verified with
      the SDK servers blocked (2026-12-06). See `docs/client_patches.md` patch 5.
- [ ] SDK login bypass, fresh-install path (no `joybox_user_info` cache → `px<ANDROID_ID>` id): test on a clean
      device/emulator (don't wipe the user's phone).
- [ ] Existing players: our server created a NEW account (7100003, `new_account`) for the phone's `leiting_wez2jf75`
      and the game then sent `user.mark tut#1/tut#2` (tutorial). Guess: the original server's user id differs (a
      capture-based save uses `7074451@…` record prefixes) — server-side mapping/migration of the original id per sdkId
      may be needed (backups in `original/device/`). Tool: `tools/import_original_account.py <sdkId> <orig id>`
      (moves the account to its original id + imports captured saves/profile).
- [x] Local server implementation — `server/` (see `docs/server.md`; protocol in docs/protocol.md, API in
      docs/api_reference.md).
- [ ] Next client rebuild: `tools/hotfix/festive.lua` got a defensive guard after the 2026-12-06 release (malformed
      `festive_calendar` window → off instead of a Lua error in the shelter/big-map hooks); the installed APK set
      does not contain it yet.
- [x] Client redirect to our server — `assets/BuildSet.txt` (`tools/make_buildset.py`), server URL = `--server` of
      `tools/build_client.py`; verified on the phone over Tailscale (2026-12-06). See `docs/client_patches.md` patch 4.

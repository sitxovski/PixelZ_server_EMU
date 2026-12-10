# Time-limited mechanics (client v1.070)

Static analysis of `libil2cpp.so` (arm64, RVA = VA) and the decrypted GDE database (`decompiled/gde/gde_data.json`).
Live values come from `docs/api_db/api.json` (`response_observed`, captured 2026-12-06).
Function names below are IL2CPP names (`Class$$Method @ RVA`). **Guess** marks anything not proven by code.

General caveat: every method has an xLua `__Hotfix` bridge. A Lua patch shipped by the old hot-update channel
(`game.getVersion`) could override any of this. A preservation server answers `update:0`, so the C# logic below is
what runs (unless Lua files already in the APK patch it — not checked).

## Time base (applies to every mechanic)

- **Unix → DateTime:** `ClacUtil$$intToTime @0x1B35570` = `new DateTime(1970,1,1)` (`ClacUtil$$.cctor @0x1B3697C`) + seconds.
  There is no timezone conversion, so a "server" `DateTime` is a **UTC wall clock**. `ClacUtil$$timeToInt @0x1B35714` does the reverse.
- **Current server time** is the static `MyGameGolbal.gb_server_time` (+0x600). It is set from:
  - `user.getNotice` → `data.time` (`Map_99X_Load$$getNoticeTimeSucc @0x2A62650`, stored at 0x2A62938). This happens each time the base map loads;
  - `game.getServerTime` → `Util$$syncSeverTimeSucc @0x1B77AAC`. Many timers call `MyHttpUtil$$getServerTime @0x1B86900` right before they check (33 callers: shop, trip shop, monster wave, heal, piggy bank, base-city/drill/sawmill level-ups, science, rush cool-downs, week bonus, login/newbie reward claims).
  - `account.login` `time` is used only for the registration time (`Time_For_Reg`) and for season init.
- **Day boundary = 00:00 UTC.** `MyHttpUtil$$checkSkipOneDayUseTime @0x1B8D858`: an empty saved string → new day. Otherwise
  `strToTime(saved).Date != serverTime.Date`. `MyHttpUtil$$checkSkipOneDay @0x1B8D524` calls `game.getServerTime` first, then
  converts with `strToTime(intToTimeStr(time))`. The UI string "每日{0}重置" (resets daily at {0}) is built by
  `ClacUtil$$getResetTimeStr @0x1B35D08` = `(deviceUtcOffsetHours mod 24) + ":00"`, i.e. UTC midnight shown in local time.
  `ClacUtil$$getCurToNextDayZeroSec @0x1B35FA8` gives the seconds to the next UTC midnight. It is used for the "next claim" timers.
- **Weekday:** `ClacUtil$$getDayOfWeek(DateTime, bool isUseLocalTime=true) @0x1B36038` returns 1=Mon … 7=Sun.
  With `isUseLocalTime` it first adds `Util$$getTimeZoneOffset @0x1B7FCE8`, the **device** UTC offset in whole hours (clamped to ±12).
  Callers pass `false` (UTC weekday) for: the Sun/Mon gift bag and the graveyard (MuDi). They pass `true` (device-local weekday) for: active quests, the guild mine, and guild info.
- **Saved dates are culture strings.** `ClacUtil$$timeToStr @0x1B35660` = `DateTime.ToString()` and `strToTime @0x1B35AD4` = `Convert.ToDateTime(string)`.
  Both use the device culture (e.g. `06.12.2026 10:56:12` on ru-RU). A save moved between devices with different cultures can mis-parse.
  Timers save pairs `"<localDeviceTime>|<serverTime>"` (`save*(DateTime overTime, DateTime overTimeServer)`). The server half is the one compared after a `getServerTime` (anti-clock-cheat).
- `Consts` durations (`Consts$$.cctor @0x1B36A64`, read from the constant pool): `one_season_week_count = 7`, `season_one_week_quest_count = 12`,
  `const_shop_refresh_time_long = 10800` s (3 h), `const_survior_quest_refresh_time_long = 21600`, `const_rush_chapter_can_use_time_long = 21600`,
  `const_monster_wave_time_long = 21600`, `const_trip_shop_time_long = 7200`, `const_monster_wave_battle_long = 7200`,
  `const_player_heal_time_long = 1800`, `const_rush_deep_hole_1000_can_use_time_long = 43200`, `comp_grow_one_food_time = 3600`, `piggy_bag_grow_one_coin_time = 15`.

## Season pass ("幸存者竞赛 第{0}季", Survivor Contest season N)

Player-facing: a 100-level pass (free plus elite track), 3 daily quests, 12 quests per week for 7 weeks, and a point-exchange shop. Everything resets per season.

**Data source:** server `event` / `nextEvent` (`SeasonResultData{seasonNo:string, curWeek:int, seasonST, seasonET, seasonET_T:long}`).
These come in `account.login` (stored in `MyGameGolbal.curSeasonResultData` +0xF08 / `nextSeasonResultData` +0xF10, `MainGame_1$$loginToServerSuccCallBack @0x2C5B884`, 0x2C5C36C/0x2C5C3A0)
and again in `user.getEvent` (`MyHttpUtil$$getSeasonInfo @0x1B84CF0`, lambda `<getSeasonInfo>b__0 @0x1B964B8`). `getEvent` is requested each time the pass is opened (`passBtnClick`, `open_new_pass_alert`, `pass_open_get_btn_Click`).
- Login: if `event.seasonNo` is null or `""`, the client calls `loginToServerErrCallBack` (login fails, 0x2C5C3B0–0x2C5C3F4). So `event` must always carry a non-empty `seasonNo`.
- `SysObj$$updateSeasonInfo @0x298984C`: `curSeasonWeek = event.curWeek`; `curSeasonStartTime = intToTime(seasonST)`; `curSeasonEndTime = intToTime(seasonET)`; `curSeasonQuestEndTime = intToTime(seasonET_T)`.
  It runs at startup (`SysObj$$initSeason @0x2985DB4`, with the login data) and after every `getEvent`.
- **The client never computes the week from dates.** `curWeek` from the server is the only source:
  - `curWeek < 0` → toast "暂未开启" (not open yet) and the pass does not open (`b__0`, 0x1B9666C → 0x1B96AD8).
  - `curWeek == 1` → banner "最新赛季已开启!" (new season started) (`V_Gameing_UI_Pass_Sys$$openReward @0x2C31758`).
  - `curWeek > Consts.one_season_week_count (7)` = **off-season (休赛期)**. The reward tab shows "本赛季即将结束,相关内容将重置,随后开启下个赛季" (season is ending, content will reset, then the next season opens). The quest tab shows "下赛季开启时间:{0}" (next season starts at) = `timeToLocalStr(intToTime(nextEvent.seasonST))` (`openQuest @0x2C31F70`, 0x2C320D4–0x2C321B0).
    Buying a pass is refused with "休赛期无法购买通行证，请等待新赛季开启" (cannot buy a pass in the off-season, wait for the new season) (`buy_pass_btn_1_Click @0x2C34A80`).
  - The pass main view shows "结束时间:{0}" (end time) from `seasonET_T` (field +0xE8, `openPassMain`). Guess: week-N quests are shown when `N <= curWeek` (`checkPassQuestNewIconShow` reads `curSeasonWeek`).
- **Season reset** `SysObj$$checkSeasonReset @0x298A0B4`: if the saved `curSeasonNo` differs from `Int32.Parse(event.seasonNo)` (any difference, not only "greater"),
  it calls `SaveUtil.clearSeason` and reloads the defaults. `clearSeason` wipes `season_info`, `pass_reward_list`, `Season_daily_quest_about`,
  `Season_week_quest_about`, `pass_change_item_list` and `Season_daily_quest_or_change_Refresh_Time`. It does **not** wipe `pass_change_once_item_list`.
  After a reset the `getEvent` lambda stores the new `curSeasonNo`, sets `curSeasonResetNow`, rebuilds `PassRewardListObj`/`PassQuestListObj`, and sends
  `user.updateRank rankName="season_level_"+curSeasonNo` (`MyHttpUtil$$updateSeasonLevelForRank @0x1B87774`). It also halves the secret-realm-B floor:
  `curMiJingBFloorLevel = max(4, ceil(old*0.5))` and clears `curSeasonIsGetQuan`, then `updateMiJingBLevelForRank` and `saveMiJingInfo` (0x1B967B4–0x1B96960). Finally it opens the "new pass" alert.
- **Daily refresh:** the key `Season_daily_quest_or_change_Refresh_Time` is checked with `checkSkipOneDayUseTime` against the `getEvent` `time` (0x1B96980–0x1B96A44)
  and also in the daily hub (`getNoticeTimeSucc`, 0x2A63D28–0x2A63DFC). On a new UTC day:
  - `PassQuestListObj$$checkTimeToRefreshDaily @0x2972144` → `genNewDailyQuest @0x2971EC8`: daily quests = `pass_daily_quest_0` ("每日登陆", daily login, always first)
    + 2 random ids from `ClacUtil.GetRandomArray(2, 1, 10)` (guess: distinct values from 1..9 or 1..10; GDE has `pass_daily_quest_1..10`). Progress resets.
  - `PassRewardListObj$$checkRefreshChangeCountSkipDay @0x2973850`: shop items with `reset_type == 1` get `get_times = 0`.
- **Weekly quests** (`PassQuestListObj$$.ctor @0x29714B4`): weeks `1..7` × quests `1..12` = `pass_week_quest_<week>_<n>`. Progress is saved in `Season_week_quest_about`.
  They are not regenerated weekly; they last the whole season.
- **PassQuestRoot.type** = progress event id (shared with HolidayQuestRoot). From the GDE names: 0 daily login · 1 kill zombies · 2 kill humanoid zombies · 3 kill animal zombies ·
  4 kill invasion zombies in the shelter · 5 kills with weapon class `value3` · 6/7 water / de-bug crops · 8/9/10/11 harvest fruit / carrot / wood / rainwater ·
  12 priest tasks · 13 heal with medicine · 14 eat · 15 drink · 16 quick-explore chapter `value1` `value2` times · 17/18 open equipment / weapon box · 21 enter the endless abyss ·
  22 read zombie-wave report · 23 craft accessory · 24 craft accessory of rarity `value2` · 25 spend coins · 26 spend gold · 27 place mines · 30 EM shield ·
  31 black-market buy · 32 wandering-merchant buy · 33 special tasks · 35 craft items · 36 clear chapter `value1` `value2` times · 37 view other shelters ·
  38 donate · 39 coins from the piggy bank · 40 rest in the tent · 41/42/43 collect medicine / food / drinks · 44 rescue survivors · 45 store items ·
  46 science upgrades · 47 kick items · 48 search · 49 survivor dispatch rewards · 52 purple gear · 53 orange accessory · 56 collect weapons of class `value3` ·
  57 quick abyss · 101 reach player level · 102 reach shelter level. None of the types is time-based except 0 (auto-complete once per day).
- **Rewards** `PassRewardListObj$$refreshRewardAndChangeList @0x2972DDC`: levels 1..100 = `season_reward_<lvl>`, the same rows every season
  (`PassRewardObj$$.ctor @0x29734F0` gets the season number but only looks up `season_reward_N`). Claims are saved in `pass_reward_list` (`h1,h2,h3|…`).
- **Exchange shop (PassChangeRoot)** in the same function:
  - Rows `c_1..c_K`, with `K = season_change_set.change_count` (= 8). A row is shown when `season == 0 || season == curSeasonNo`.
  - Rows `s_c_1..s_c_200`: shown only when `season == curSeasonNo`.
  - `reset_type` (`PassChangeItemObj$$.ctor @0x2971254`):
    | value | meaning |
    |---|---|
    | 0 | only on the settings row `season_change_set` (its `change_count` = how many `c_` rows exist). `get_times` starts at 999 (no limit). |
    | 1 | **daily limit**: count from `pass_change_item_list`, reset to 0 on each new UTC day (`checkRefreshChangeCountSkipDay`) and at season reset |
    | 2 | **per-season limit**: count from `pass_change_item_list`, reset only by `clearSeason` |
    | 3 | **once per account**: `pass_change_once_item_list` (survives season resets) |
  - `change_count` = purchase limit, `price_point` = cost in season points, `level` = required pass level.
  - ⚠ GDE has season-specific rows only for seasons 1–19 (`s_c_*`, plus `c_7` for season 3). The live server was at **season 56**.
    With `seasonNo` > 19 only the generic `c_` rows appear (that matches the live game unless a Lua hotfix did something else — guess).
- **Save:** `season_info` = `level|exp|passType("1"/"2")|point|seasonNo|…` (default `1|0|0|0|1|0|0|0|0|0|0|0|0|0`, `SaveUtil$$LoadSeasonInfo`).
  Fields 0–4 are proven (`initSeason`). The meaning of the later fields is a guess.
- **Live schedule** (`api.json`): season 56 `seasonST=1795564800` (2026-11-25 00:00 UTC, Wed), `seasonET_T=1799798400` (+49 d = 7 weeks), `seasonET=1799884800` (+50 d);
  `curWeek=2` on 2026-12-06. `nextEvent` = season 57, `seasonST = previous seasonET`, `curWeek=-1`.
  ⇒ **season length 50 days = 7 quest weeks + 1 off-season day.** Each season starts one weekday later than the previous one.
  Extrapolated: season N starts at `1795564800 + (N-56)*4320000` (season 1 → 2019-05-16, plausible for the 2019 launch — guess).
- **Server must:** send `event` and `nextEvent` in both `account.login` and `user.getEvent`, plus `time`.
  `curWeek = floor((now - seasonST) / 604800) + 1`; values 1..7 are active weeks, 8 is the off-season day. `nextEvent.curWeek = -1`.
  `seasonET_T = seasonST + 49 d`, `seasonET = seasonST + 50 d`. At `now >= seasonET`, roll `event` to `seasonNo+1`. `seasonNo` must be a digit string (`Int32.Parse`).
  Keep `seasonNo` increasing and never reuse it: any change wipes the player's pass. Season ranks are keyed `season_level_<seasonNo>`.

## Daily reset hub (`user.getNotice`)

Player-facing: everything that says "today" refreshes when the player next enters the shelter after 00:00 UTC.

`Map_99X_Load$$Start @0x2A61F24` calls `MyHttpUtil$$getNotice` → `getNoticeTimeSucc @0x2A62650` (then `getFestival`, `getAutoSellData`, the friend list).
The response `time` becomes `gb_server_time`. Then:
1. `Player_Daily_Quest_And_Mail_Refresh_Time` (new UTC day) → `QuestListObj$$checkTimeToRefresh` (daily quests), save the new time, `checkEveryDayMailReward` (`Day_Mail_Reward_Info`).
2. `Player_Every_Day_Refresh_Time` (new UTC day; 0x2A62DC0) → save the new time, then reset: `saveChangeCoinCount`, **`clearPackSellCount`** (pack-sell tiers), **`clearGetSunMonAbout`** (Sun/Mon gift),
   998-NPC reward, big-map reward, mine shaft (KuangDong), forest (incl. `curForstOpenDay`, a 7-day cycle — guess), mecha battle count (`saveJiJiaBattleAbout`), graveyard (MuDi),
   friend gifts / friend mail count, world boss (`saveWorldBossInfo`, `day_boss_drop_coin_count=0`), core battle (monster/buff re-rolled), speed battle, rainbow (CaiHong),
   guild shop (`Guild_ShopService.genNewShopList` + `resetRefrehCount`), guild chapter, **`HolidayUpdateListObj$$skipDay`** (version-update event tries back to 3),
   game jewel, and `SysObj$$resetAdSpeedCount`.
3. `V_GIFTBAG_Sun_Mon$$checkBtnShow`, `V_Activity_Update_UI$$openEnterBtn`, daily skin item (`loadDailySkinMAbout`), trip-shop init, pass daily refresh (see above), friend-like mails.
4. Graveyard (MuDi, only when `base_City_Type == 1`): if server time is before 2019-11-07 (Halloween), it is open every day (`curMuDiInWSJ`).
   Otherwise `getDayOfWeek(server, UTC)`: **closed on Tue/Thu/Sat** (mask 0x54), open Mon/Wed/Fri/Sun (0x2A629B4–0x2A62A80).
   The Halloween branch is dead now (hardcoded date).

Other daily keys checked with `checkSkipOneDay` when their UI opens: `Player_G_Shop_Refresh_Time` (`V_G_Shop_UI`; also `Player_G_Shop_Refresh_Count`), `Player_Ji_Xian_Refresh_Time`
(extreme rescue), `Player_Active_Quest_Refresh_Time` (active quests; on a new day it stores the **device-local** weekday, `checkTimeToRefreshActiveQuest @~0x2BE2050`;
guess: `active_quest_1..7` are picked by weekday), `Player_Ying_Jiu_Refresh_Time` (rescue), `Player_Sleep_Time` (tent rest), `Player_Daily_Like_Count_Time` (likes and visits).
Guild: `guild_daily_refresh_time` (`GuildData$$setUserGuildInfo @0x2ABDF74`, 0x2ABE820) resets the donation and recycling lists of the day.
In the same function a weekday check (`getDayOfWeek(…, local) == 1`) calls `clearGuildMineDataToday` (guess: Monday clears the mine-war data).

**Server must:** answer `user.getNotice` with a correct `time` (UTC unix seconds). Nothing else here is per-player on the server.

## Pack sell ("每日补给", daily supply packs)

Player-facing: 8 themed supply packs (groups 1–8: supplies, materials, ammo, speed-ups, upgrade, kits, enhancement, devices). Each pack has 7 escalating tiers per day.
- `V_Pack_Sell_UI$$openPackSellMain` builds the key `"pack_sell_" + group + "_" + (boughtToday+1)`. The bought count comes from `SaveUtil.loadPackSellCount(group)` (`Player_Pack_Sell_Count`, default `0|0|0|0|0|0|0`).
  `checkShowBtn @0x2AA11F0` hides the pack when count > 6 (all 7 tiers bought). Groups also have unlock conditions (e.g. group 1 needs shelter level ≥ 5).
- **Group selection is not by weekday.** The group is the button/NPC the player clicked (`btn_for_type_1..8`).
- **Reset:** daily, `clearPackSellCount` in the hub (00:00 UTC). The label shows "每日{0}重置" (resets daily at {0}).
- **`price_type`** → `PlayerItemListObj$$useMoney(price, priceType)` @0x2976998: `0` (or price ≤ 0) = free, `1` = gold (premium, `other2`),
  `2` = coins (`other3`, "硬币不足" = not enough coins), `3` = guild contribution ("贡献点不足" = not enough contribution). Pack rows use only 1 and 2; `week_day_bonus_*` uses 0/1/2.
- Group 0 rows `week_day_bonus_*` are not pack-sell items. They belong to the Sun/Mon gift (next section).
- Server: nothing.

## Sunday / Monday gift bag (`week_day_bonus_*`, "周日补给"/"周一补给")

- `V_GIFTBAG_Sun_Mon$$checkBtnShow @0x2A994FC`: `getDayOfWeek(gb_server_time, isUseLocalTime=false)` → **UTC weekday**.
  The button shows only on Sunday (7) and Monday (1) ("周日可领取" = claimable on Sunday / "周一可领取" = claimable on Monday).
- Sunday: `week_day_bonus_7_1` (free). Monday: `week_day_bonus_1_1` (free) → `1_2` (4000 coins) → `1_3` (60 gold), in order.
- Progress `Player_Get_SUN_MON_Progress`, cleared daily by the hub (`clearGetSunMonAbout`).
- Server: correct `time` only.

## Week bonus card ("周卡", WeekBonusRoot)

Player-facing: 7 weekly cards (group 1 boosters/gems, 2 accessories, 3 pet, 4 crystals, 5 kits, 6 cores, 7 enhancement). One purchase (`gold_price` or `coin_price` on the day-1 row) unlocks 7 daily rewards (`reward_1` free, `reward_2` paid — guess from the row layout).
- `V_Week_Bonus_UI$$openWeekBonusMain` → `game.getServerTime` → `getTimeSucc @0x2AA456C` → `WeekBonusService$$setOneWeekBonusByGroup(group, serverTime) @0x29914E4`.
  On the first open of a group it creates `OneWeekBonus{startTime = timeToStr(getDayZeroTime(serverTime)), hasGold="0", hasCoin="0"}` with days 1..7.
- `OneWeekBonus$$clacCurDay @0x29917C8`: `curDay = (serverTime - strToTime(startTime)).Days + 1`. The day-N reward is claimable when `curDay >= N` (guess on the exact claim check).
- **Restart:** not by calendar. `UI_WeekBonusReward$$checkOver @0x2B5B52C`: when all 7 rewards are claimed → "全部奖励领取完成！周奖励重新开启！" (all rewards claimed, the week bonus restarts) → `SaveUtil.clearWeekBonusByGroup(group)`. The next open starts a new week from that day.
- Save: `Player_Week_Bonus_About` = `group#startTime#hasGold#hasCoin#day_status,…|…` (separators `#` `_` `,` `|`; exact order is a guess).
  `startTime` is a culture date string.
- Button gates: some groups need level 18 / 40 (`checkShowBtn`).
- Server: `game.getServerTime`.

## Login reward (30-day calendar, DayRewardRoot `day_reward_*`)

- State `SysObj.curLoginRewardGetDay` (1..30) and `curLoginRewardGetTotalDay` → `Login_Reward_About` = `"day|total"` (default `1|0`).
  Next claim time `Login_Reward_Next_Get_Time` = `"local|server"` (`cur_Login_RewardClaimTime_Local/Server`) (`SysObj$$initLoginRward @0x29878FC`).
- Claim (`UI_LoginRewardItem$$loginRewardClaimBtnClick` → `game.getServerTime` → `checkLoginRewardClaimByServerTime @0x2B3E5B8`):
  allowed if `serverTime >= claimTime_Server`, otherwise "时间验证错误,重试中" (time check failed, retrying).
  On a claim: `day++`, and when it reaches ≥ 31 it goes back to 1. `total++`. Then save.
- `SysObj$$genNextLoginRewardGetTime(serverTime, isFirst) @0x2988538`: first time → claimable now; otherwise next = `serverTime + secondsToNextUTCMidnight`
  (the local copy uses `DateTime.Now + same seconds`). ⇒ **one claim per UTC day, missed days do not break the streak.**
- Table: `V_Gameing_UI_Activity_About$$openLoginReward @0x2A96FB0` uses `day_reward_<day>` while `total < 30`, otherwise `day_reward_repeat_<day>`
  (0x2A971A8 `cmp w0,#0x1e` + `csel`). So the first 30 claims use the start table, and later cycles use the repeat table.
- `rule`/`rule_val` on `day_reward_*` (all `rule 2`, `rule_val = day`) are not used by the login logic (guess: display only).
- Server: `game.getServerTime`.

## Newbie reward (9 timed boxes, DayRewardRoot `time_reward_1..9`)

- State `curNewBieRewardIdx` (`NewBie_Reward_About`, default `"1"`). When the index is > 9 the feature is finished (`SysObj$$initNewBieRward @0x2987B24`).
  Next claim time `NewBie_Reward_Next_Get_Time` = `"local|server"` (`curNewBieRewardCanClaimTime_Local/Server`).
- `SysObj$$genNextNewBieRewardGetTime(serverTime) @0x29888D0`, using the current `time_reward_<idx>` row:
  - **`rule == 1`**: next = now + `rule_val` **seconds** (rows 1–3: 900 / 1200 / 1680 s = 15 / 20 / 28 min).
  - **`rule == 2`** (or any other value): next = the next **00:00 UTC** (rows 4–9, `rule_val` 2..7 = nominal day number).
- Claim: `V_Gameing_UI_Activity_About$$newBieRewardClaimBtnClick` → `game.getServerTime` → `checkNewBieRewardClaimByServer`. A "777" slot animation (`run777`/`end777`) shows 3 items.
  `true_reward_idx` = which of `reward_1..3` is actually given. UI: "{0}后可领取" (claimable after {0}).
- Server: `game.getServerTime`.

## Version-update bonus event ("版本更新福利活动"; login `material_warehouse_*`, `Active_Chapter_1..21`)

Player-facing: a limited event with 21 special chapters. Each first clear gives the `Active_Chapter_N` reward (NormalRewardRoot). 3 attempts per day.
- Login (`loginToServerSuccCallBack`, 0x2C5C1FC–0x2C5C2BC): only if `ContainsKey("material_warehouse_start_time")`:
  `material_warehouse_id` → `MyGameGolbal.activity_update_id` (+0xB8), `…_start_time` → `activity_update_start_time` (+0xC0),
  `…_end_time` → `activity_update_stop_time` (+0xC8), all as `ToString()`.
- `HolidayUpdateListObj$$.ctor @0x29540C0` (from `SysObj$$init`):
  - `activity_update_open_status = !IsNullOrEmpty(id)`.
  - Save `activity_update_time_data` = `"{id}_{triesLeft}_{personalEndUnix}"` (default `{id}_3_{stop_time}`).
    If the saved id differs from the server id, it clears the time data and `activity_update_data` (new event instance → fresh progress, 3 tries).
  - `end = min(savedPersonalEnd, Int64.Parse(stop_time))`, `start = Int64.Parse(start_time)`, both through `intToTime`. **Closed if `gb_server_time < start` or `gb_server_time > end`.**
  - `activity_update_data` = `"chapter,status|…"` for chapters 1..21 (`"Active_Chapter_" + n`).
  - Any parse exception (e.g. id present but times missing) → status false and data cleared.
- `UpdateStatus @0x29549B0`: after an active-chapter battle, `updateObjs[curBattleActiveChapter-1].challengeStatus = 1`.
  When chapter 21 is cleared, `saveActivityUpdateTimeData(tries, isChangeTime=true)` sets the personal end to **tomorrow 00:00 UTC** (`SaveUtil$$saveActivityUpdateTimeData @0x1B6A1BC`: `gb_server_time.Date.AddDays(1)`), so the event closes for that player the next day.
- `skipDay @0x2954900` (daily hub): tries left = 3. UI: "今日剩余次数:{0}" (tries left today), "结束时间:{0}" (end time) = local time of `stop_time`.
  Enter button needs level ≥ 20 and open status (`V_Activity_Update_UI$$openEnterBtn @0x2A94470`). The panel needs level ≥ 40 ("{0}级开启" = unlocks at level {0}).
- Live: `id=20200717`, `start=1594944000` (2020-07-17), `end=1595808000` (2020-07-27) → expired, hidden.
- **Server must:** to re-run it, send a new `material_warehouse_id` (any new string; yyyymmdd style), with `start_time ≤ now < end_time` (unix seconds, numbers or digit strings).
  Changing the id resets everyone's progress. To keep it off, send the live values (past window) or leave the three keys out.

## Christmas / New Year / Halloween decorations (login `open_christmas_status`)

- `open_christmas_status` (`ToLower()=="true"`) is stored in `MyGameGolbal` static +0x90. Il2CppDumper names this field **`guild_wing_open_status`**.
  It is read by `V_Gameing_UI_Root$$itemInfoWingListBtnClick` (wing list) **and** by the festive code below. Live value: **`true`** → keep sending `true`.
- With the flag on, the windows are **hardcoded dates** checked against `gb_server_time` (`twoTimeSkipSecond(a,b) = (a-b).TotalSeconds`):
  - `Map_998_Jie_Ri_Load$$Start @0x2A609C0`: festive shelter decorations (`jie_ri_show`, `sheng_dan_show`, `sheng_dan_npc`, `new_year_npc`). Window boundaries: 2020-09-01, 2020-12-23, 2020-12-28, 2021-01-02. Guess: decorations from Sep 2020, Christmas NPC Dec 23–28, New Year NPC until Jan 2 2021.
  - `V_Gameing_UI_MAP$$updateBigMapReward @0x2C2B754`: the big-map daily gift is labelled "圣诞礼物" (Christmas gift) before 2019-12-28, "元旦礼物" (New Year gift) before 2020-01-02, otherwise "漂流物资" (drift supplies). Christmas dice text "圣诞快乐！来玩欢乐骰子吧！" (Merry Christmas! Play the dice!) belongs to the same feature.
  - Halloween (万圣节): `curMuDiInWSJ` before 2019-11-07 (see the daily hub). `MyGameGolbal.is_in_wan_sheng_jie` / `Map_99X_Load.wan_sheng_jie_show` exist.
- All dates are in the past, so **no server value can bring these events back** (it would need a client patch or a fake server clock, which would break everything else).

## Festival (game.getFestival) and AutoSell (game.getLottery / getAutoSellData)

JSON layout is in `notes/festival_mine.md`. Time handling only:
- `startat` / `endat` / `time` are unix seconds → `intToTime` (UTC). The client does **not** compare `time` with `startat`/`endat`. The event is shown whenever `title` is present, and the countdown is `endat - time`.
- A new instance is detected when the new `startat` is later than the saved `Holiday_end_time_info` → `clearHolidayActivityData`. AutoSell uses `autoSell_activity_id_info` (the `id`).
- Daily item limits (`reset=="1"`): `holiday_shop_or_change_Refresh_Time` / `autoSell_shop_or_change_Refresh_Time` + `checkSkipOneDayUseTime` (UTC day).
  `autoSell_drawmachine_Time` is the draw-machine timer.
- Holiday login gifts use `"M.D"` dates checked against the current year (breaks across New Year).
- Server: only send the festival between `startat` and `endat`; give each instance a new `startat` (festival) or `id` (AutoSell).

## Gold quests ("目标", GoldQuestRoot) — login-day type

- `GoldQuestListObj$$checkLoginQuest @0x294C394`: `days = twoTimeSkipDays(now, getDayZeroTime(strToTime(Time_For_Reg)))`.
  This feeds quest type **22** ("登陆第{0}天获赠", gift on login day N). The day count is **days since registration** (calendar days, not days played).
  `Time_For_Reg` comes from the login `time` when the local value is empty.
- Other types are not time-based: 1–7 / 31–33 / 41 = activity counters, 20 = gift from a nearby shelter, 21 = "充值一次 X 档位" (one top-up of charge tier `rule_value_2`).
- Server: a correct login `time` for new accounts. Keep `Time_For_Reg` in the cloud save.

## Daily ad gift (`V_Gift_Ad`)

- `V_Gift_Ad$$checkGenNew @0x2A9B7B0` (from the daily hub and on level-up): only when ads are on (`gb_is_open_ad`, login `open_ad=="open"`).
  If `gb_server_time - lastGenTime ≥ 43200` s (12 h), it makes a new gift: `lastSec = 1800`, the reward tip cycles 1..4, `hasView/hasGet = false`.
- Save `gift_Ad_About` = `hasView|hasGet|lastGenTime|lastSec|rewardTip` (default `false|false||0|4`).
- Server: `open_ad="close"` disables it (ads cannot work offline anyway).

## First charge (`V_First_Charge_UI`)

- Not time-limited: a one-time reward after any top-up. Keys: `has_any_charge_no_6`, `has_over_first_charge` ("true" once claimed), `charge_all_count`, `Player_Charge_RMB_Count`.
- Server: nothing time-related. (Charging itself is documented elsewhere.)

## Guild timed features

- **Daily:** `guild_daily_refresh_time` (UTC day) → new donation and recycling lists of the day (`guild_donate_today`, `guild_donate_recycling_today`, `guild_already_donate_today`), sign-in `guild_signin`.
- **Salary:** `guild_salary_refresh_time` is set once from the server guild-info `jointime` (unix seconds → `intToTime(...).Date`).
  `GuildSalaryData$$CheckCanGet @0x2ABC2FC`: `dayIndex = (gb_server_time.Date - joinDate).Days + 1`. A salary entry can be taken when `dayIndex ≥ its day` and `guild_contribution_season ≥ its requirement`.
  `guild_contribution_season` only grows (`GuildData$$addContribution @0x2ABF52C`) and is cleared with the guild data (leaving a guild, `SaveUtil.clearGuildData`).
  Guess: "season" here means the current membership, not the pass season. `guild_nineday_itemkey` suggests a 9-day salary cycle — unverified.
- **Guild mine war:** fights Tue/Thu/Sat, rewards on the other days (device-local weekday) → see `notes/festival_mine.md`.
- Server: send a correct `jointime` in the guild info and the mine-war rank per fight day.

## Other timers (local, verified with server time)

All are "start → end time" timers saved as `"local|server"` and checked after a `game.getServerTime` (callers of `MyHttpUtil$$getServerTime`).
Durations come from `Consts`. Guess: the exact comparison may differ per timer.

| mechanic | save key | duration / reset |
|---|---|---|
| shelter shop refresh (`ShopService`) | `ShopService.saveRefreshTime` (key not traced) | 3 h (`const_shop_refresh_time_long`) |
| wandering trip shop (`Map_998_trip_shop`) | `trip_shop_info` | 2 h |
| zombie wave (`Map_999_monster_wave`) | `monster_wave_time_info` | 6 h between waves, 2 h battle |
| survivor dispatch quests (`SurviorQuestListObj`) | `Player_Survior_Quest_Refresh_Time` | 6 h list refresh, per-quest `overTime` |
| chapter rush cool-down | `rush_chapter_can_use_time` | 6 h |
| deep-hole-1000 rush cool-down | `rush_deep_hole_1000_can_use_time` | 12 h |
| player heal | `Player_heal_times` | 30 min |
| piggy bank | `Player_Get_Piggy_Time` | +1 coin / 15 s |
| sawmill / mine output collection | `Player_Get_Famu_Time`, `Player_Get_Kuang_Time` | guess: accumulates since the last collection |
| shelter food growth (`Map_998_food`) | (not traced) | 1 h per food (`comp_grow_one_food_time`) |
| shelter / drill / sawmill level-up | `baseCity_levelUp_endTime`, `zuanJingJi_levelUp_endTime`, `faMuJi_levelUp_endTime` | per-level GDE time |
| science research / NPC crafting | `science_work_ing_key`, … | per-item GDE time |
| mecha battle | `Player_Ji_Jia_Battle_Time_About`, daily count reset in the hub | login `open_mecha_status` turns it on |

Server: only `game.getServerTime` (correct UTC seconds).

## Server checklist

1. **Clock:** every `time` and `game.getServerTime.time` must be real UTC unix seconds (number or digit string). All day resets happen at **00:00 UTC**. Weekday features use the UTC weekday (Sun/Mon gift, graveyard) or the device-local weekday (active quests, guild mine).
2. **`account.login`** — always include:
   - `event` = `{seasonNo:"<N>", curWeek:<1..8>, seasonST, seasonET_T=ST+49d, seasonET=ST+50d}`, `nextEvent` = `{seasonNo:"<N+1>", curWeek:-1, seasonST=prev ET, seasonET_T=ST+49d, seasonET=ST+50d}`. A non-empty `seasonNo` is **required**: empty or null fails the login.
   - `open_christmas_status: true` (live value; it is also the wing-list switch). The festive windows are hardcoded to 2019/2020 and stay closed.
   - `open_mine_status`, `open_mecha_status`, `operate`: `true` as live.
   - `material_warehouse_id/start_time/end_time`: send the live past values (event off). To run the 21-chapter event again, use a new id and a window that contains now.
   - `time`: now (it seeds `Time_For_Reg` for new players → gold-quest login days).
3. **Season generator:** anchor `ST(56) = 1795564800`, `ST(N) = ST(56) + (N-56)*4320000`. The current season is the N with `ST(N) ≤ now < ST(N)+4320000`.
   `curWeek = floor((now-ST)/604800)+1` (1..7 active, 8 = off-season day). Never decrease `seasonNo` (any change wipes the pass progress).
   Rank table for season levels: `season_level_<N>`.
4. **`user.getEvent`:** the same `event` / `nextEvent` / `time` as login (the pass reset and the daily pass refresh run here).
5. **`user.getNotice`:** `time` = now, `mail` = int (plus the friend/boss fields documented elsewhere). This drives the whole daily reset hub.
6. **`game.getFestival` / `game.getLottery`:** `{"time":now}` with no `title` = off. If you run one, give every instance a new `startat` / `id` and send it only inside its window.
7. **Guild:** a correct `jointime` (salary days) and the mine-war data on the right weekdays.
8. **Nothing else is stored server-side for these mechanics.** Login/newbie rewards, week cards, pack sell, the Sun/Mon gift, pass quests and the shop are client-local and survive only through the cloud save (`user.savePlayerBigData`).
   Their date strings use the device culture; keep the culture patch consistent between devices.

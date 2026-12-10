## user.getPlayerBigDataList
- Client: `MyHttpUtil$$getPlayerAllDataList(bool isLoginPage, Action<JsonData>)` @0x1B84AE0. Request has no params (only `token`). `isLoginPage` only picks which loading spinner is shown.
- Success lambda `<>c__DisplayClass3_0$$<getPlayerAllDataList>b__0` @0x1B95CE0 hides the spinner and passes `data` straight to the callback.
- UI callbacks: `MainGame_1$$getDataArrCallback` @0x2C5F74C (login screen) and `V_Gameing_UI_Root$$getDataArrCallback` @0x2BAC2A0 (pause menu, "download save"). Both are reached via `uiPauseSaveBtnClick` / `uiPauseSaveDownBtnClick`.
- Reads `data.list` (array, required). `Count < 1` means no rows are shown, which is OK. Each element goes through `ToJson` → `JsonMapper.ToObject<BigDataObj>`, so the types are **strict**:

| key | JSON type | use |
|---|---|---|
| `level` | **string** (`"5"`) | label `角色等级:{0}` |
| `displayName` | string | appended after the slot title |
| `updatedat` | number (int/long, unix s) | `ClacUtil.intToTime` → `时间:{0}` |
| `byhand` | **int** 0/1 | 1 → "手动上传存档" (manual upload), 0 → "自动备份存档" (auto backup) |

- Rows are written into the fixed UI array `uiDataArr[i]` with a bounds check (`b.hs` → throw). Send **at most one row per `byhand` value (≤ 2 rows)**; live captures show exactly 2. The array size is set in the Unity scene and isn't visible statically, so ≤2 is a guess.
- The list is saved to `saveDataArr`. Picking a row (`MainGame_1$$twiceOkBtnClick`) calls `getAllPlayerData(isByHand = row.byhand != 0)`. The server has to keep two independent save slots: `playerAllData` (auto) and `playerAllDataByHand` (manual).

## user.getPlayerBigData
- Client: `MyHttpUtil$$getAllPlayerData(bool isByHand, cb)` @0x1B859FC. The request is `keys=playerAllDataByHand` if isByHand, else `keys=playerAllData`, and nothing else. The server returns the slot named in `keys`.
- Callers: `MainGame_1$$twiceOkBtnClick` (login save list; checks `MyGameGolbal.download_last_count > 0` first, else shows "今日下载次数不足…"), `V_Gameing_UI_Root$$chooseBtn2Click`, and `MainGame_1$$loginToServerSuccCallBack`. Login forces `getAllPlayerData(true)` when the login field `server_command == "mustBackDb"`, then re-uploads the manual slot.
- Success lambda `<>c__DisplayClass8_0$$<getAllPlayerData>b__0` @0x1B97AFC:
  1. `SaveUtil.clearAllLocalNow()`. The local save is wiped before parsing.
  2. If `ContainsKey("timerange")`, it does `data.timerange.ToString()` → `SaveUtil.saveReOrderByHandKey`. Any JSON type works. The value is later sent as `timerange` in `user.getUnbilledOrderList` (charge re-delivery window). Live value: `"2147483647"`.
  3. Calls the UI callback with `data`.
  4. `download_last_count--` (clamped ≥0), then `updatePlayerCol("download_last_count", n)` → `user.savePlayerData`.
  5. `user.rollback` with `timestamp = data.bigdataUpdatedat.ToString()` (**required**: no ContainsKey) and `timerange`.
  6. `user.operationlog key=gold value="-0_<gold>_下载存档"`.
- UI callbacks `MainGame_1$$downloadAllDataSucc` @0x2C5ED54 and `V_Gameing_UI_Root$$downloadAllDataSucc` @0x2BACAF4 read `data.bigdata.ToString()`. They split it on `"@@@"` (`StringSplitOptions.None`), then split each record on `"###"`. **Every record must contain `###`** (array length 0/1 → IndexOutOfRange). An empty `bigdata`, a trailing `@@@`, or a JSON `null` breaks the restore. Each record → `SaveUtil.saveLocalNow(parts[0], parts[1], true)`, where `parts[0]` is the full `"<userId>@<Key>"`.
- So the server has to return the blob byte-for-byte as uploaded. "No save" should be a `code != 0` error, which gives "下载失败,没有存档记录…" via the error lambda `b__8_1` @0x1B92F3C, not an empty string.
- Response: `bigdata` (string), `bigdataUpdatedat` (anything ToString-able; live: string unix s), `timerange` (optional).
- Guess: records are keyed by the *old* userId prefix, so restoring under a different account id may not map onto the current player.

## user.savePlayerBigData
- Client: `MyHttpUtil$$updateAllPlayerData(Action cb, bool isByHand)` @0x1B854A0. It builds `"<k>###<SaveUtil.getLocalNow(k)>"` joined by `"@@@"` over `SaveUtil.<list of keys>`, with no trailing separator.
- Params: `keys = "playerAllDataByHand|level"` or `"playerAllData|level"`, the blob under that key, and `level = PlayerObj.curLevel` (string int).
- **The auto slot (`playerAllData`) is uploaded only if `playerObj.curLevel >= 5`** (`cmp w0,#5` @0x1B857F8). The manual slot is always uploaded. This matches the captures (ByHand at level 2, auto only at 5).
- Callers: manual = `uiPauseSaveUpBtnClick`, `MainGame_1.initMainVer`, and `downloadAllDataSucc` (after `mustBackDb`). Auto = `checkReportRankInfo`, the charge-success paths, `SDK_CallBack.LoginCallBack`, and `initMainVer`. Period: login `auto_save_sec` (guess).
- Response is **not read**. The success lambda `b__0` @0x1B979B4 (0x1C bytes) just invokes the callback. The error lambda `b__7_1` only logs and hides spinners. `{"ok":true}` is enough.
- Server must store the slot: blob + `level` + `displayName` (from profile) + `updatedat` = server time + `byhand` flag. These feed getPlayerBigDataList and getPlayerBigData.
- Caveat: `MyHttpUtil` methods have xLua `__Hotfix0_*` bridges. A server-pushed Lua hotfix could change this behaviour; there's none in a private server.

## user.savePlayerData
- Generic "store profile columns" call. Request: `keys = "a|b|c"` plus one param per listed key, all strings. Senders:
  - `updatePlayerCol(col,val)` @0x1B87284: `keys=col, col=val`. Fire-and-forget (no Then). Columns seen: `level`, `BaseCityLevel`, `BFloorLevel`, `SeasonLevel`, `download_last_count`.
  - `updateMyData()` @0x1B8AB7C: the full public profile (`base_info|equip_list|weapon_list|item_about_list_1..3|item_about_list|prop_info|pet_info|pet_info_2|follower_info|bodyTool_info|skin_info|s_s_info|player_skin|kit_info|ji_jia_list|wing_info|eq_break_info`). Lambda `b__40_0` is empty, so the response is ignored. Also triggered after every base_city / season `updateRank`.
  - `updatePlayerTitle()` @0x1B8A86C: `keys=nameFlag`, value `"<0|1>,<titleId>,<titleId>…"`. The first element is 1 if `SkinService.getCurSysSkinTypeByGroup()==4`, else 0; the rest are ids of owned titles. Live: `0,7,10,13`.
  - `updateDisplayName(name)` @0x1B8A5C4 and `V_Change_Player_Name$$updateDisplayName` @0x2ACD51C: `keys=displayName`. **Only these read the response**: `Boolean.Parse(data.ok.ToString())`.
    - `true`: save the name, close the dialog, spend the rename cost (`useMoney "起名消耗"`, in V_Change_Player_Name), refresh the base-city label.
    - `false`: "名称重复或者含有特殊字符!请重新输入" (name taken / invalid).
    - Send `ok` as JSON bool (or the string "true"/"false"). The server should enforce unique names and return `ok:false` on a clash.
- Server must persist every column per user and echo it verbatim in `game.getOtherPlayerData`. `download_last_count` should feed `account.login.download_last_count` (guess: reset daily).

## user.rollback
- Sent only from `<>c__DisplayClass8_0$$<getAllPlayerData>b__0` @0x1B97DDC after a cloud save has been applied locally. Params: `timestamp` = the `bigdataUpdatedat` of the downloaded save, and `timerange` = the stored `re_order_by_hand_key` (string; live `2147483647`).
- Fire-and-forget: `ServerService.request` with no Then, so **the response is ignored**. Live: `{"ok":true}`.
- Meaning (guess): tells the server the client rolled back to the save from `timestamp`, for anti-dupe / order re-delivery bookkeeping. A private server can just log it and return `ok:true`.

## user.operationlog
- Client: `MyHttpUtil$$updateLog(key, val)` @0x1B86B88. Params `key`, `value`. About 30 callers. Keys seen: `gold` (value `"<delta>_<reason>"`, e.g. `-0_0_下载存档`, also from `useGold`), `silver`, `reward_by_charge`, `hacker` (anti-cheat text such as "免伤X作弊,实伤:…" from `NumberUtil.showPlayerDamage`).
- Client-side throttling: `hacker` is rate-limited by `Time.time` against `lastUpdateHackerTime`. Duplicate `gold` values are de-duplicated and queued in `MyHttpUtil.goldUpdateErrLog`. The success lambda `<>c__DisplayClass39_0$$<updateLog>b__0` @0x1B95C2C only checks `key == "gold"` (guess: drops the entry from the error queue). No JSON key is read.
- Server: append to an audit log and return `{"ok":true}`. Pure analytics/anti-cheat.

## user.mark
- Client: `MyHttpUtil$$savePoint(pointName, val="1")` @0x1B8CEF0. Params `key`, `value` (default `"1"`). Fire-and-forget; the response is never read.
- Keys seen: `tut#1…16` (tutorial, `GuideFirst`), `map#chapter#<ch>_<area>` (`PlayerObj.setChapterProcessId`), `map#chapter_dead#<ch>_<area>` (`V_Player.playDead`).
- Server: store or ignore, return `{"ok":true}`. Progress marks/analytics only. The client keeps its own tutorial state in the save.

## user.useVerifyCode
- Client: `MyHttpUtil$$getCodeReward(code)` @0x1B851E8. Params `keys=code`, `code=<user input>`. UI: `V_Gameing_UI_Root$$uiPauseCodeOkBtnClick`.
- Success lambda `<>c$$<getCodeReward>b__6_0` @0x1B92678: `Boolean.Parse(data.ok.ToString())`.
  - `ok == true`: iterate `data.rewards` (array, **required**). For each element it reads `name.ToString()` (GDE item key) and `Int32.Parse(count.ToString())` (count may be int or numeric string), then `new CollectObj(name, count)` → `PlayerItemListObj.pickItem(obj, showTxt=true, saveNow=true)`. After the loop it shows "激活成功，获得奖励!" and closes the code dialog.
  - `ok == false`: `data.msg.ToString()` (**required**) is compared with:

| `msg` | UI |
|---|---|
| `"used"` | 该激活码已被使用，领取失败 (code already used) |
| `"type_invalid"` | 已使用过该类型的激活码，领取失败 (already used a code of this type) |
| `"invalid"` / anything else | 该激活码不存在或者已失效，领取失败 (code unknown/expired) |

- Server: keep a code table (code → rewards, type, uses) and per-user used codes / used types. Example: `{"ok":true,"rewards":[{"name":"gold","count":100}]}`. The item key names must exist in the client GDE database (assumption).

## user.getRank
- Client: `MyHttpUtil$$getRank(cb, rank_key, rankCount=100)` @0x1B8918C. Params `rankName`, `length` (string int; UI passes 20, so return ≤ `length` rows).
- rankName values:
  - "My shelter" tabs → `V_Gameing_UI_Root$$getRankSucc` @0x2BA90B4: `base_city_level`, `season_level_<curSeasonNo>`, `b_floor_level_<curSeasonNo>`.
  - `openNormalRank` → `getNormalRankSucc` @0x2BA6AA4, rank type in brackets: `ji_xian_time`(3), `kuang_dong_floor`(4), `boss_damage`(5/6), `ying_jiu_time`(7), `instance_time_400_<x>`(8), `game_jewel_score`(9), `speed_battle_floor`(10), `instance_time_<dif>_<chapter>`.
  - `Map_World_Boss_Load` → its own `getNormalRankSucc` @0x2A6D460: `boss_damage`.
  - The mine maps request `kuang_dong_floor`.
- Common lambda `<>c__DisplayClass27_0$$<getRank>b__0` @0x1B94B6C first calls the UI callback. Then:
  - if `invitees` exists and `Count ≥ 1` → `ToObject<VisitorData>` per element → `SaveUtil.saveNewInviteList` + red dot;
  - same for `visitors` → `saveNewVisitList`.
  - `VisitorData` = `{userid:string, displayName:string}`. Both keys are optional.
- UI reads:
  - `time` (Int64.Parse) → `checkLikeAndVisitNumRefresh` (daily like/visit counters).
  - `myRankNo`: `ToString()=="False"` → empty label, else shows `我的排名:{myRankNo}`. Send JSON `false` or a 1-based int rank. A string "false" (lower case) would be displayed literally.
  - `rank` (array, **required**) → `ToObject<RankDataForOnePlayer>` (strict): `displayName:string`, `userid:string`, `rankValue:int` (must fit int32), `like:string`, `nameFlag:string`.
  - **`like` must be a numeric string** (`UI_RankItem.init` @0x2B4BB8C does `Int32.Parse(like)`; `""` throws).
  - Rows are shown in array order; indices ≤3 get medal textures (`Res_Texture/rank/rank_<i>`). **The server must sort.**
- `lastMyRankNo` (`getNormalRankSucc` only):
  - type 7 (`ying_jiu_time`) reads it **without ContainsKey**, so it is required there.
  - World boss (`Map_World_Boss_Load.getNormalRankSucc`) needs both `myRankNo` and `lastMyRankNo`.
  - types 9/10 check ContainsKey.
  - Value `false`, or an int whose ToString is parsed. `1` unlocks a title (`TitleListObj.check_one_title_progress`, "获得新称号!"). Otherwise it shows `上次排名：{0}`.
  - Guess: the previous day's final rank, for the daily-reset boards (`boss_damage`, `ying_jiu_time`, `game_jewel_score`, labelled 每日{0}重置).
- rankValue display per board (`UI_RankItem.updateInfo` @0x2B4BDCC): times are seconds (`getTimeStrBySecond`); floors/levels are plain ints; `boss_damage` is formatted with k/m.
- `displayName` `""` or `"NULL"` → fallback name. `userid == me` → "我". `nameFlag` is split on `,` → `title_<id>` GDE lookups.

## user.updateRank
- Request: `rankName`, `rankValue` (string int), optional `revert="1"`. Senders, all in `MyHttpUtil`:

| function @RVA | rankName | rankValue | revert |
|---|---|---|---|
| updateBaseCityLevelForRank @0x1B86F10 | `base_city_level` | base city level | – |
| updateMiJingBLevelForRank @0x1B873C0 | `b_floor_level_<sysObj.curSeasonNo>` | `curMiJingBFloorLevel` | – |
| updateSeasonLevelForRank @0x1B87774 | `season_level_<curSeasonNo>` | `curSeasonlevel` | – |
| updateJiXianTimeForRank @0x1B87B24 | `ji_xian_time` | seconds | 1 |
| updateYingJiuTimeForRank @0x1B88120 | `ying_jiu_time` | seconds | 1 |
| updateChapterTimeForRank(sec,dif,ch) @0x1B88B24 | `instance_time_<dif>_<chapter_id>` | seconds | 1 |
| updateGameJewelScoreForRank @0x1B8843C | `game_jewel_score` | score | 1 (!) |
| updateSpeedBattleForRank @0x1B87E40 | `speed_battle_floor` | floor | – |
| updateKuangDongFloorForRank @0x1B88EAC | `kuang_dong_floor` | floor | – |
| updateWorldBossDamage @0x1B88758 | `boss_damage` | `floor(sysObj.bossDamage / 10)` | – |

- `revert=1` = lower is better (ascending) for the time boards. Odd case: `game_jewel_score` also sends revert=1 although its UI header says "最高积分" (highest score). **Don't trust `revert`; give the server a per-board sort direction.** The jewel board's direction is unresolved (guess: descending).
- The base_city / b_floor / season senders also call `updatePlayerCol(BaseCityLevel|BFloorLevel|SeasonLevel)`.
- Responses: base_city and season (if `isUpdateInfo`) success lambdas call `updateMyData()`; others ignore `data`. Exception: world-boss lambda `b__24_0` @0x1B932FC reads `data.time` (Int64.Parse). If the server day differs from the fight start day, it kicks the player out ("世界BOSS已跨天重置").
- Server: keep the best value per (board, user). Guess: boss_damage, ying_jiu_time and game_jewel_score reset daily and keep yesterday's ranks for `lastMyRankNo`. Return `{"ok":true}`.

## user.getClosePlayers
- Client: `MyHttpUtil$$getNearPlayer(cb)` @0x1B8A380, no params. The lambda `<>c__DisplayClass33_0$$<getNearPlayer>b__0` @0x1B95728 just forwards `data`.
- UI 1: rank tab 4 "附近的避难所" (`uiRankTabBtn4Click` → `getRankSucc`, tab id 0x15). Reads `time` (Int64.Parse) and `rank[]` as `RankDataForOnePlayer` (same strict types as getRank). In this tab the `myRankNo` label is blanked (still send it; live shows int `549`).
- UI 2: `V_Gameing_UI_MAP$$openOtherPlayerList` → `getOtherPlayerListSucc` @0x2C2C950. Reads `rank[]` → `UI_OtherPlayerItem.init`, which shows `等级: rankValue` plus name/titles and `Int32.Parse`s one field (guess: `like`, so keep it numeric). Choosing a player → `game.getOtherPlayerData` → "fight" → `user.invitePlayer`.
- Guess (from labels and live `rankValue=6`): players near my `base_city_level`; `rankValue` = their base city level.

## user.like
- Client: `MyHttpUtil$$likePlayer(playerId, rankName, cb)` @0x1B8C54C, from `UI_RankItem$$clickLikeBtn`. Params: `keys="userid|rankName"` (sic), `userid`, **`itemName` = the board's rankName**. The keys list says `rankName` but the value is sent as `itemName`; the server should read `itemName`.
- The success lambda `<>c__DisplayClass43_0$$<likePlayer>b__0` @0x1B95F14 does not read `data`; it calls `UI_RankItem.likePlayerDataSucc` @0x2B4E040. That handler bumps the like counter locally, grants the item `other3` locally via `pickItem`, and decrements the daily like quota (`saveDailyLikeNumByOnce`; buttons hidden at 0).
- Server: increment that user's `like` on board `itemName` (returned later as the string `like`). Optionally enforce a daily limit. Return `{"ok":true}`.

## user.visitPlayer
- Client: `MyHttpUtil$$visitPlayer(playerId)` @0x1B8C1F4. Params `keys="userid|displayName"`, `userid=<target>`, `displayName=<my name>`. Fire-and-forget; the response is not read.
- Flow: `UI_RankItem$$clickVisitBtn` (needs base level ≥28, "{0}级开启探访他人避难所") → `game.getOtherPlayerData(keys="pet_info|displayName|skin_info|s_s_info")` → `getSkinInfoSucc` @0x2B4D8B4 → decrement the daily visit quota → `goToBaseCity` → `visitPlayer`.
- Server (guess): append `{userid: me, displayName: myName}` to the target's visitor list. Return it once in the target's next `user.getRank` as `visitors[]` (VisitorData, strings), then clear.

## user.invitePlayer
- Client: `MyHttpUtil$$invitePlayer(playerId)` @0x1B8C3A0. Same params as visitPlayer (`keys="userid|displayName"`, `userid`, `displayName` = my name). Fire-and-forget.
- Caller: `UI_OtherPlayerItem$$getPlayerDataSuccToFight` (from the map's other-player list, after `game.getOtherPlayerData`).
- Server (guess): record it on the target. Surface it as `invitees[]` (VisitorData) in the target's next `user.getRank`, then clear.

## user.getNotice
- Client: `MyHttpUtil$$getNotice(cb, errCb)` @0x1B863D8, no params. The lambda `<>c__DisplayClass12_0$$<getNotice>b__0` @0x1B94664 forwards `data`. On Exception, `errCb(GetResultError)`.
- UI: `Map_99X_Load$$getNoticeTimeSucc` @0x2A62650, the main **daily tick** run when entering the base map.
  - `time` (**required**, Int64.Parse of ToString) is the authoritative server clock. It drives every daily reset: quests, mail refresh, pass dailies, world boss, shops, jewel, mine and more, via `checkSkipOneDayUseTime`. It must be the real unix time in seconds.
  - `mail` (**required**, ToString → `GetNoticeResultData(DateTime, string mail)` → int field). `1` → mailbox "new mail" icon (`M_Can_Talk.showTalkIcon`); `0` → none.
  - `boss`, `boss_search` (optional; ToString `=="1"` → guild-boss red dots).
  - `friendLike` (optional array). Each element → `ToObject<FriendPlayer>` (strict, **all strings**: `displayName`, `userid`, `level`, `flag`, `lastLoginTime`) → a local gift mail "{0}的赠送" with random rewards. Capped by the remaining daily friend-mail count (default 20).
- Server: `mail` = 1 if unclaimed server mail exists. `friendLike` = pending `user.likeFriend` gifts to this user, returned once then cleared (guess; a repeat would duplicate gifts unless `Util.genMailLocalKey` de-duplicates).

## user.getNews
- Client: `MyHttpUtil$$getTitleNews(cb)` @0x1B85CC4. Param `lang` = the client language enum name (`en`, `ru`, …). The lambda `<>c__DisplayClass9_0$$<getTitleNews>b__0` @0x1B982D4 passes `data.news` (**required**) to the callback.
- UI: `V_Gameing_UI_Root_3$$openMailReady` → `openMail` @0x2C18B00 (mailbox). For each `news[i]`:
  - `ToObject<MailInfoData>` (strict): `id:int`, `title:string`, `content:string`, `claimed:bool`, `reOrder:string`.
  - `news[i].rewards` (array, required) with `name` (string) and `count` (Int32.Parse of ToString).
  - Unclaimed mails are inserted at the top. `reOrder` is used in `openMailInfo` (guess: a charge-order id for re-delivery; `""` for normal mail).
  - Don't send a `rewardList` key: DTO field type `List<CollectObj>` would need mapping.
- Claiming is `user.claimMail` (separate notes). An empty array is fine (live: `news: []`).

## user.getEvent
- Client: `MyHttpUtil$$getSeasonInfo(bool isTwice)` @0x1B84CF0, no params. Callers: the pass/season buttons (`passBtnClick`, `V_Gameing_UI_Pass_Sys.*`).
- Lambda `<>c__DisplayClass4_0$$<getSeasonInfo>b__0` @0x1B964B8:
  - `event` and `nextEvent` (both **required**) → `ToObject<SeasonResultData>` (strict): `seasonNo:string` (numeric, Int32.Parse'd), `curWeek:int`, `seasonST/seasonET/seasonET_T: long` (int JSON accepted).
  - `event.curWeek < 0` → "暂未开启" (season not open), stop.
  - Else `SysObj.checkSeasonReset` + `updateSeasonInfo`. On a new season it resets pass rewards/quests for `Int32.Parse(seasonNo)` and pushes `updateSeasonLevelForRank` (and mijing B-floor resets).
  - `data.time` is parsed with **Int32.Parse**, so it must be a plain integer (fine until 2038); it drives pass daily refresh.
  - Finally opens the pass UI / new-pass alert.
- The same `event`/`nextEvent` objects come in `account.login`. The server should compute them from a season calendar: `curWeek` = 1-based week inside the season (guess from live `2`), `seasonET_T` = end minus 1 day (live), `nextEvent.curWeek=-1`.

## user.ban
- Client: `MyHttpUtil$$banHacker()` @0x1B86588, no params (token only). Callers: `Util$$killHacker` @0x1B76F54 (client anti-cheat trip), and `MainGame_1$$loginToServerSuccCallBack` when the local flag `is_hacker=="yes"` (the flag is reset to "no" and ban re-sent).
- Both lambdas (`<>c$$<banHacker>b__13_0/1` @0x1B93230/0x1B93234) are empty, so the response is ignored.
- The original server presumably flagged the account so that later calls return `code=-995` ("您的账号已被限制登录"). For a preservation server, log it and return `{"ok":true}` without banning, since false positives are possible.

## game.getOtherPlayerData
- Client: `MyHttpUtil$$getPlayerData(id, cb, errCb)` @0x1B8C840 with `keys = "userid|base_info|equip_list|weapon_list|item_about_list_1|item_about_list_2|item_about_list_3|item_about_list|prop_info|pet_info|pet_info_2|follower_info|bodyTool_info|player_skin|kit_info|ji_jia_list|wing_info|eq_break_info"`, `userid=<target>`. Also `getPlayerSkinData(id, cb)` @0x1B8CB0C with `keys="pet_info|displayName|skin_info|s_s_info"`.
- Server: return each requested key with the **string** stored by `user.savePlayerData`, verbatim. Missing data needs defaults; live defaults for a fresh player are `"null"`, `"0,0,0,0,0,0,0,0,0,0,0,0"`, `"end"`, `"0|0|0|0#…"`, `player_skin "0"`, base_info `NULL|1|…`.
- `getPlayerData` lambda `<>c__DisplayClass44_0$$<getPlayerData>b__0` @0x1B96044: if `item_about_list_1` exists, it sets `item_about_list = item_about_list_1 + "|" + item_about_list_2` (then `+ "|" + item_about_list_3` if present). So the client rebuilds `item_about_list`, and `_2` is required whenever `_1` is sent. Values are `ToString()`'d, so JSON `null` crashes; use the string `"null"`.
- Consumers:
  - `UI_RankItem.getPlayerDataSucc` → `V_Gameing_UI_Root_3.openOtherPlayerBaseCityInfo` @0x2C0AF0C: `base_info` split on `|`; name `""`/`"NULL"` → default; optional `userid`.
  - `showOtherPlayerInfo`: `player_skin` (optional, Int32.Parse), `eq_break_info` (optional), `prop_info` (required, `|`-split, **Single.Parse**: culture-sensitive, keep `.` decimals), `item_about_list`, `weapon_list`, `equip_list` (required).
  - `OtherPlayerObj.readLocalData` (world boss ghosts): `base_info` (Int32.Parse of the level field).
  - `UI_OtherPlayerItem.getPlayerDataSuccToFight`, and guild/friend "view" buttons.
- Skin variant (`UI_RankItem.getSkinInfoSucc` @0x2B4D8B4):
  - `skin_info` (required; `""` → default 17 zeros; `,`-split, Int32.Parse each),
  - `s_s_info` (required, string),
  - `displayName` (optional).
- On transport failure: "通信失败,请确保网络通畅". A `code != 0` goes through generic Request handling. An unknown userid should still return defaults rather than an error (guess, safest).

## Public profile string formats
Exact formats of the public profile strings (`user.savePlayerData` upload = `game.getOtherPlayerData` reply).
Sources: producer `MyHttpUtil.updateMyData` @0x1B8AB7C; consumers `V_Gameing_UI_Root_3.showOtherPlayerInfo` @0x2C11374,
`openOtherPlayerBaseCityInfo` @0x2C0AF0C, `getOtherPlayerItemSaveStr` @0x2C165F4, `OtherPlayerObj.readLocalData` @0x295ACE4 /
`initEquip` @0x295BAA4, item parser `CollectObj..ctor(key,count,saveInfoArr)` @0x2920398; live samples in
`captures/net_session_2.flows.jsonl` (a level-43 player, the owner's level 4-6 uploads). Field offsets from `dump.cs`.
Bot generator implementing all of this: `server/pixelz/bot_profiles.py` (self-check `server/tests/test_bot_profiles.py`).

**General parsing.** Values are `ToString()`'d (JSON `null` crashes → use `"null"`). Item fields are read with
`Util.getValInArr(arr, idx)` @0x1B808C8, which returns `"0"` for a missing index — so short records are tolerated, but a
non-numeric value in an `Int32.Parse` / `Single.Parse` field throws. Floats are written with the device culture
(`ObscuredFloat.ToString`) and parsed with `Single.Parse` (culture-sensitive): always send `.` decimals.

**base_info** = `name|shelterLv|level|achievements×10|difficulty,chapter|science|bFloor|deepHole|survivors` (9 fields):
`MyGameGolbal.playerObj.playerName` (`NULL`/`""` = no name → client shows a default) | `sysObj.curBaseCityLevel` |
`playerObj.curLevel` | `MyGameGolbal.Achieve_get_count × 10` | `getCurDifficultProcessId`,`getChapterProcessId` |
`scienceListObj.getAllPointCount` | `sysObj.curMiJingBFloorLevel` (zombie HQ floor, live start value 4) |
`getCurDeepHole1000ProcessId` (endless abyss) | `sysObj.curBaseCitySurvivorCount`.
Live: `NULL|1|5|170|1,2|0|4|1|0` (lv5), `…|10|43|1450|3,1|48|12|22|19` (lv43). `openOtherPlayerBaseCityInfo` Int32-parses the
numbers and splits field 4 on `,`; `OtherPlayerObj.readLocalData` Int32-parses the level and loads GDE `level<N>`
(PlayerRoot level1..221 exist) — the level must exist in GDE. Limits: 11 difficulties × 21 chapters (GDE `chapter_<d>_<n>`,
`Consts.const_cur_version_dif_*_chapter_open_number` 17/19/21), shelter ≤ 40, max player level 220 (`Consts` @0x1B36A64).

**prop_info** = `level|atk|def|maxHp|dodge|hit|crit|critDmg` — PlayerObj `curLevel`(0x20) `curAtk`(0x2A8) `curDef`(0x2D0)
`maxHp`(0x160) | ObscuredFloat `curShanbiRate`(0x340) `curMingzhongRate`(0x2F8) `curCrticalRate`(0x310)
`curCrticalDamageRate`(0x328). showOtherPlayerInfo splits on `|` and `Single.Parse`s fields 4-7. Base values: crit = GDE
`level<N>.crtical` (0.01), critDmg starts at 0.2 (lv5 live `…|0.01|0.21`).

**weapon_list** = 4 slots `near|usp|ak|inHand`, **equip_list** = 7 slots `clothes|shose|pants|hat|armor|null|null`
(EquipRoot types 0/1/2 and 11..15; slots 6-7 always `null` live). Each slot `null` or `<itemKey>*<localKey>`.
Slot 4 of weapon_list is the weapon in hand — a copy of one of slots 1-3 (live `near1_1_1…|usp1_1_4…|null|usp1_1_4…`).
- `itemKey` = `<base>_<itemLevel>_<rarity>`; GDE has only `<base>_<itemLevel>_1` (ItemRoot) and `eq_<base>_<itemLevel>_1`
  (EquipRoot) — `ClacUtil.ClacTrueEquipBaseData` @0x1B34300 rebuilds `eq_…_1` and scales stats by rarity
  (`Consts.atkProRef/hpProRef/defProRef` float arrays, values not extracted). Rarities seen: 1, 2, 4, 5, 6 (7 exists: epic
  ranges below). Item level must be ≤ player level (live).
- `localKey` = `<yyyyMMdd>^<n>` from `Util.genItemLocalKey` @0x1B7EB44: acquisition date + per-day counter
  (`item_local_key_idx`, reset daily). Live counters 103..958. The pair `key*local` must be unique.

**item_about_list_1/_2/_3**: `|`-joined detail records ending with `end`. `_1` = pet, pet 2, kit, body tools, weapons
(each weapon followed by its socketed stone record), wing; `_2` = equipment (+ stones); `_3` = guess: mech (ji jia) parts (always `end`
live). The client rebuilds `item_about_list = _1|_2|_3` and finds each slot's record with `getOtherPlayerItemSaveStr`:
split on `*`, match `[0] == key` and `[2] == local` (stones: `[2] == stone local key`). A slot without a matching record
breaks the view. Record layouts (`*`-separated, `[i]` = `saveInfoArr` index in `CollectObj..ctor`):
- weapon / equipment (17): `[0]` key `[1]` 1 `[2]` local `[3]` 0/1 (guess: lock flag; 1 seen on weapons only) `[4]`
  socketed stone local key or 0 `[5]` 0 `[6..8]` epic1..3 `[9..10]` s_epic1..2 (`GDEItemRootData.set_epic1..s_epic2`)
  `[11..14]` 0 `[15]` rock local keys `0#0#0#0` (`#`-split, 4 sockets) `[16]` rock-epic levels `a#b#c#d#e` (Int32 1..3 →
  GDE `rock_epic_<1..5>_<lv>`, `genRockEpic` for rarity ≥ 6) or `0`.
- stone (6): `stone<N>_0_<r>*1*<local>*stone_<4000+N>_<lv>*1*0` — `[3]` StoneRoot affix key, `[4]` "1" = socketed.
- pet (14): `pet<N>_0_<r>*1*<local>*0*0*0*e1*e2*e3*s1*s2*<skills>*<isLevelUpPet>*<isRedPet2>`; skills `a#b#c`, slot i
  holds a `p_s_*` key with PetSkillRoot `min_rarity` 5/6/7 or `0`. Live: `p_s_1#0#0` (r5), `0#0#0` (r4).
- body tool (12): `bodyTool<N>_0_<r>*1*<local>*<toolLv>*0*<exp>*e1*e2*e3*s1*s2*0`; `[3]` → GDE BodyToolRoot
  `bodyTool<N>_<toolLv>`, `[5]` total exp within that level's `[exp, next_exp)` (`exp_7` columns for rarity 7).
  Live: `bodyTool3_0_5*…*10*0*1900*…` (lv10 range 1800..2125).
- Epic keys `epic_<type>_<lv>` (EquipEpicRoot); types < 1000 in `[6..8]`, ≥ 1000 ("super") in `[9..10]`. Epic level
  range by item rarity: r4 1-2, r5 3-7, r6 5-8, r7 8-10 (`Consts.const_rarity_N_epic_level_min/max`). Live counts: r4 1,
  r5 2-3 (+0-1 super), r6 3 (+0-2 super). Type-per-slot pools in bot_profiles.py are a guess from live items +
  `use_in_part`.

**pet_info / pet_info_2** = `null` or `<petKey>*<local>` (curPet 0x840 / curPet2 0x848 `data_key*local_key`).
**bodyTool_info** = `null` or `key*local|key*local` (`SaveUtil.loadBodyToolList`). **follower_info** = `null` or
`<FollowerFight_All_Pb name>*<follower level>` (`Farmer`/`Girl_Hunter`/`Cowboy`, `MyGameGolbal.curFollowerFightObj`, GDE
`<name>_level_<n>` 1..220). **kit_info**, **wing_info** = `null` (format with data not captured). **ji_jia_list** = 8 slots,
`null` each. **eq_break_info** = 6 groups `a|b|c|d` joined by `#` (`SaveUtil.loadEqBreakAbout`, parsed by
`EqBreakListObj..ctor` only if ≠ `"0"`). **player_skin** = int (Int32.Parse, texture `player_skin_<n>`). **skin_info** =
12 comma ints. **s_s_info** = string (`SaveUtil.loadSSurvivorAbout`, `""` live). **nameFlag** = `<0|1>,<title id>…`.

Unlock levels (`Consts..cctor` @0x1B36A64, `.rodata` values): body tool 20, 2nd body tool 28, eq-break 24, kit 55,
core 62, ji jia 70, game jewel 73, wing 80, rock socket 4 at 85, guild 18, world boss 35. Not found (guesses used by the bot
generator): first pet ~6 (live owner got a pet at 6), follower ~15, stones ~15.

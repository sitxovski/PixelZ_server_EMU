## game.getFestival

Holiday ("festival") activity config. Static analysis of client v1.070 (`libil2cpp.so`, RVAs = VAs). Live response (2026-12-06, EOL): `{"code":0,"data":{"time":1796561180}}` → no festival.

**Call path**
- `MyHttpUtil$$getFestival` @0x1B84648: shows loading anim, `ServerService.request("game.getFestival", null)` (**no params**, only `token`). Called unconditionally from `Map_99X_Load$$Start` @~0x2A6222C (right after `getNotice`, before `getAutoSellData`).
- Success lambda `MyHttpUtil.<>c$$<getFestival>b__1_0` @0x1B91DCC: hides loading; if `data == null` or `data.ToJson()` is empty → `Debug.LogError("no......")`, nothing else. Otherwise `MyGameGolbal.holidayActivityObj` (static +0x150) `.Init(data.ToJson())`.
- Any exception thrown inside `Init` is caught in the lambda: logs `"1 ... "+msg`, sets `curHolidayActivityOpenState = false` → festival hidden, game continues. Network error lambda `b__1_1` @0x1B92030: logs `"2 ... "`, sets it to false too.
- The object passed is the `data` object (same level as `time`). So all keys below are **top-level keys of `data`**.

**`HolidayActivityObj$$Init(string json)` @0x294DA4C**
1. Empty json → open = false, return. `JsonMapper.ToObject(json)`.
2. `ContainsKey("title")` false → **return without changes** (this is the "no festival" branch; live server output takes this).
3. Once `title` exists, these are read with the strict LitJson indexer (missing key = `KeyNotFoundException` → festival disabled via the lambda catch; JSON `null` value = NullReferenceException → same):

| key | type | how it is parsed |
|---|---|---|
| `title` | string (any JSON scalar) | `ToString()` → `curHolidayActivityName`. Display name (guess: shown in the activity panel) |
| `startat` | int or digit string | `Int64.Parse(ToString())` → unix **seconds** → `ClacUtil.intToTime` |
| `endat` | int or digit string | same → `curHolidayActivityEndTime` |
| `time` | int | `Int64.Parse` → `curServerTime` (server already adds it to every `data`) |

- `ClacUtil$$intToTime` @0x1B35570 = `new DateTime(1970,1,1)` (from `ClacUtil.cctor` @0x1B3697C, Kind unspecified, **no timezone conversion**) `+ seconds*10^7 ticks` → all festival times are UTC wall-clock. No `DateTime.Parse`, so no culture problem with these fields.
- **Open/closed check:** `Init` sets `curHolidayActivityOpenState = true` unconditionally once these fields parse. It does **not** compare `time` against `startat`/`endat`. The server must leave out `title` when no festival is running.
- Reset of local progress: `SaveUtil.loadHolidayEndTime()`. If nothing is saved, or the new `startat` is later than the saved end time (`DateTime.Compare(start, savedEnd) >= 1`), the client calls `SaveUtil.clearHolidayActivityData()` and saves the new `endat`. A new festival instance therefore needs a `startat` after the previous `endat`. Otherwise the old claimed/progress state is kept.
4. Lists. All are optional, but some come in pairs:
   - `gifts` **and** `recharges` must both be present, or neither list is read (`ContainsKey` on both, 0x294DF8C/0x294DFA8).
   - `tasks`: read on its own.
   - `shop` **and** `exchange` must both be present (0x294E03C/0x294E058).
5. Daily refresh: `SaveUtil.loadHolidayShopOrChangeRefreshTime` + `MyHttpUtil.checkSkipOneDayUseTime(saved, gb_server_time)`. On a new day it resets the counters of items with `reset=="1"` and saves `timeToStr(gb_server_time)` (culture `DateTime.ToString`, local only). Then `V_Activity_Holiday_UI$$openEnterBtn` @0x20A5A40 shows the event button.

**Item keys must be `[A-Za-z0-9]` only (confirmed 2026-12-11).** The client keeps per-item claim/purchase state in local prefs as `key_state|key_state…` (e.g. `autoSell_feedback_about` = `f1_1|f2_0`) and parses it with `Split('|')`, then `Split('_')` taking `[0]` as the key and `[1]` as the state (`AutoSellActivityObj$$initAutoSellFeedbackListObj` @0x29286DC: `Split(0x7c)` then `Split(0x5f)`; the gift/recharge/shop/exchange lists use the same SaveUtil pattern). A key such as `nyl_f1` is looked up as `nyl`, never matches, and the reward shows as unclaimed after every reload (`Map_99X_Load.Start` → `getLottery`/`getFestival` → `Init`) — observed live: lottery rebates re-claimed every ~10 min while the cloud save kept `nyl_f1_1|…`. The server strips everything except letters and digits from keys (`handlers/events.py normalize`).

**Nested shapes** (mapped with `JsonMapper.ToObject<T>` on each array element. **All DTO members are C# `string`**, so every value must be a JSON *string*: a JSON number put into a string member throws `JsonException` in LitJson and kills the whole festival. Duplicate `key` values in one list throw from `Dictionary.Add`.)

`gifts[]` → `HolidayLoginGiftData` (`initHolidayLoginGiftListObj` @0x294E1B8):

| key | meaning |
|---|---|
| `key` | unique id (used for local claim state `SaveUtil.saveHolidayLoginGiftAbout`) |
| `date` | **`"M.D"`** (month.day, e.g. `"12.24"`). `HolidayLoginGiftObj$$CheckCanReceive` @0x294FBEC splits on `'.'` and `Int32.Parse`s `[0]`→month and `[1]`→day. It builds `new DateTime(gb_server_time.Year, M, D)` and the gift becomes claimable when that date ≤ today. The year is always the *current* year, so a festival across New Year breaks (January dates look like the future in December). An invalid date such as `"2.30"` throws. |
| `rewards` | `[{"name":"<GDE item key>","count":"<int string>"}]` |

`recharges[]` → `HolidayRechargeGiftData` (@0x294E77C):

| key | meaning |
|---|---|
| `key` | unique id |
| `charge` | GDE charge key (`charge_1`…`charge_6`, `charge_16`). `V_Gameing_UI_Root$$chargeSuccess` calls `checkDoCharge(chargingItem.Key)` @0x2950E80, which does `String ==` against `charge` and increments `validRechargeTimes` while `CanCharge()` holds. |
| `amount` | `Int32.Parse` → `maxCount` (how many times this gift can be earned) |
| `rewards` | HolidayItem list |

`tasks` → **must be a JSON object containing a `"tasks"` string**: `{"tasks":"1,2,3"}`. `initHolidayQuestListObj` @0x294EC24 receives `data["tasks"]` and then reads `["tasks"]` from it again (0x294ED90). It splits on `','` and looks up GDE `"holiday_quest_"+id` (`GDEHolidayQuestRootData`; ids 1–20 exist, e.g. `holiday_quest_1` = "kill {0} zombies"). Quest progress and claims are local (`SaveUtil.saveHolidayQuestAbout`). Guess: an unknown id gives a null root and an NRE, which disables the festival. Leave `tasks` out if there are no quests (an empty string makes the id lookup `"holiday_quest_"`).

`shop[]` / `exchange[]` → `HolidayExchangeData` (`initHolidayChangeListObj` @0x294F08C; shop → `holidayShopChangeListObj`, exchange → `holidayExChangeListObj`):

| key | parse | meaning |
|---|---|---|
| `key` | — | unique id |
| `price` | `Single.Parse` (`get_originPrice` @0x295182C) | cost. **Culture-sensitive**: use integers |
| `discount` | `Single.Parse`; null/empty → `"0"` (@0x295189C) | if > 0 it is charged instead of `price` and the UI shows a strike-through price (`UI_HolidayExchangeItem$$clickBuyBtn`). Optional |
| `amount` | `Int32.Parse` (`get_maxCount`) | purchase limit. `CanChange` = `get_times < amount`. UI "剩余:{0}" (remaining) |
| `reset` | `Int32.Parse` (`get_resetType`) | `1` = counter resets daily (`ResetTimes`, UI shows a daily tag). Any other value = never resets. Required |
| `price_type` | string compare / `Int32.Parse` | Exchange-type items: `"4"` → pay with item `other56` (candy, img 9035_s, "糖果不足" = not enough candy); **any other value** → `other57` (horn, img 9036_s, "兽角不足"), via `delAnyItemByKey` (`UI_HolidayExchangeItem$$clickBuyBtn` @0x2B37720–0x2B37748: `csel other56` when `price_type=="4"`). Shop-type items: `Int32.Parse(price_type)` → `PlayerItemListObj.useMoney(price, type)` (`1` = gold `other2`, `2` = coins `other3`, see notes_time_mechanics.md); icon `ui_icon_silver` if `"2"`, else `ui_icon_gold` (`updateInfo` @0x2B370AC–0x2B370EC `csel silver` when `=="2"`) |
| `level` | `Int32.TryParse`, empty allowed (`get_limitLevel`) | min player level. Optional |
| `rewards` | HolidayItem list | the first reward is the shown icon/count |

Festival quest rewards (`UI_HolidayQuestItem$$clickGetBtn` @0x2B3AA94): `reward_1_count` × `other56` (candy) **and** `reward_2_count` × `other3` (coins). So candy is the festival currency: quests, gifts and recharges feed it, the exchange tab spends it (`price_type "4"`); horns (`other57`) are the rare second currency.

`HolidayItem` = `{"name": string, "count": string}` → `HolidayDataClass$$GetCollect` @0x2951C4C → `new CollectObj(name, Int32.Parse(count), …)`. `name` = **GDE item key** (`other2`, `other56`, `material12`, `other32` …).

**UI:** the event button becomes active. `V_Activity_Holiday_UI$$Update` @0x20A6E70 shows "节日活动剩余时间: {0}" (holiday time left) = `endat - curServerTime` (ticking locally) and `"00:00"` once negative. Tabs show login gifts, recharge gifts, quests, shop and exchange. Every claim and purchase is **client-side only**: no further API call exists for festivals. The server only serves the config.

**Server must:** keep a festival schedule, return `title/startat/endat` + lists only while `startat ≤ now < endat`, use a new `startat` for each new instance, and send all DTO values as strings. Nothing per-player is stored.

**Minimal safe response:** `{"code":0,"data":{"time":<now>}}` (= live behaviour, festival hidden).

**Sample active festival** (accepted by the parser; item keys taken from GDE):
```json
{"code":0,"data":{
 "time":1796561180,
 "title":"Winter Festival",
 "startat":1796515200, "endat":1797120000,
 "gifts":[{"key":"g1","date":"12.6","rewards":[{"name":"other56","count":"50"}]},
          {"key":"g2","date":"12.7","rewards":[{"name":"other2","count":"100"}]}],
 "recharges":[{"key":"r1","charge":"charge_1","amount":"1","rewards":[{"name":"other57","count":"5"}]}],
 "tasks":{"tasks":"1,2,3"},
 "shop":[{"key":"s1","price":"100","discount":"","amount":"5","reset":"1","price_type":"2","level":"","rewards":[{"name":"other32","count":"1"}]}],
 "exchange":[{"key":"e1","price":"30","discount":"0","amount":"10","reset":"0","price_type":"3","level":"10","rewards":[{"name":"material12","count":"5"}]}]
}}
```
- Guess: LitJson may reject unknown keys inside DTO objects (depends on `SkipNonMembers`). Send only the listed keys.

## game.getLottery

"AutoSell" activity (a second limited-time event with draws and rebates). Client method `MyHttpUtil$$getAutoSellData` @0x1B84894. Live response: `{"code":0,"data":{"time":…}}`.

**Call path**
- No params (token only). Called from `Map_99X_Load$$Start` right after `getFestival`.
- Success lambda `<getAutoSellData>b__2_0` @0x1B92160 works like the festival one. It calls `MyGameGolbal.autoSellActivityObj` (static +0x158) `.Init(data.ToJson())`. An exception gives the log `"1 ... "` and the activity closes. Error lambda `b__2_1` logs `"2 ... "`.

**`AutoSellActivityObj$$Init` @0x2926E64**
- No `title` → return (no event).
- Required once `title` exists: `title` (ToString) and `id` (ToString → `curAutoSellActivityId`). Also `startat`, `endat` and `time` (`Int64.Parse`, unix seconds, `intToTime` as above).
- Local progress reset is keyed by **`id`**, not by date: `SaveUtil.loadAutoSellIdInfo()`. If the saved id differs (`ObscuredString.Equals`), the client calls `clearAutoSellActivityData()` and saves the new id. Use a new `id` for every event instance.
- Open = true unconditionally (no date check). The server must omit `title` when the event is inactive.
- Lists (strict `ToObject<T>`, all string values, as for the festival):

| key | condition | element type | fields |
|---|---|---|---|
| `gifts` | only with `recharges` | `HolidayLoginGiftData` | `key`, `date` `"M.D"` (`AutoSellLoginGiftObj$$CheckCanReceive` @0x29536C4, same logic), `rewards` |
| `recharges` | only with `gifts` | `HolidayRechargeGiftData` | `key`, `charge` (GDE charge key, `AutoSellActivityObj$$checkDoCharge` @0x292A0B8), `amount`, `rewards` |
| `equipmentes` (sic) | optional | `AutoSellDrawData` (@0x2928118) | `key`, `rewards` (draw pool entries) |
| `tasks` | optional | object `{"tasks":"1,2"}` | ids → GDE `holiday_quest_<id>` (@0x29282AC, same double-`tasks` quirk) |
| `rebates` | optional | `AutoSellFeedBackData` (@0x29286DC) | `key`, `amount` (`Int32.Parse` → `maxCount`, threshold — guess: number of draws), `rewards` |
| `exchange` | optional, on its own | `HolidayExchangeData` | as in festival (@0x2928B00) |
| `shop` | optional, on its own | `HolidayExchangeData` | as in festival (@0x292904C) |

- After the lists: daily refresh (`loadAutoSellShopOrChangeRefreshTime` / `checkSkipOneDayUseTime`), then `V_Activity_AutoSell_UI$$openEnterBtn`.
- **Currencies** (`V_Activity_AutoSell_UI$$updateShopMoneyCount` @0x20A10AC): `other60` 抽奖券 "Raffle Ticket / Лотерейный билет" (draws), `other61` 普通兑换券 (normal exchange voucher, img 9038), `other62` 高级兑换券 (advanced voucher, img 9039).
  - `exchange` items: `price_type == "6"` → pay with `other61`, any other value → `other62` (`UI_AutoSellExchangeItem$$clickBuyBtn` @0x2B242B8–0x2B242F4 `csel other61` when `=="6"`).
  - `shop` items: `useMoney(price, Int32.Parse(price_type))` like the festival shop (1 = gold, 2 = coins).
  - Quest rewards (`UI_AutoSellQuestItem$$clickGetBtn` @0x2B264EC): `reward_1_count` × `other61`, plus `other3` ×1500 when the quest's `imgId == 101` or `other60` ×1 when `imgId == 102` (`reward_2_count` is not used here).
- **Draw machine** (`OnTicketOne_Click` @0x20A4068, `OnTicketFive_Click` @0x20A42D8, `endOneDrawMachine` @0x20A4694): the UI has **12 slots** and the client indexes `equipmentes[i]` directly, so send exactly 12 entries.
  - One draw (needs ≥1 `other60`, spends 1): `i = Random.Range(0,12)`; then with `Random.Range(0,100) <= 5` (6 %) it is replaced by `6` (if a second roll > 49) or `0` → slots **#1 and #7 (index 0 and 6) are the jackpot slots** with boosted odds.
  - Five draws (needs ≥5 tickets): 4 distinct normal slots from `ClacUtil.GetRandomArray(4, 1, 10)`, values ≥ 6 shifted by +1 (skip slot 6), plus one guaranteed jackpot slot (6 if `Random.Range(0,100) > 49`, else 0 — the else branch is read from the code layout, guess).
  - The prize is the slot's reward (`pickItem`); the draw count is saved locally (`saveAutoSellDrawMachineTime`) and drives `rebates` (`amount` = draws needed — guess from the UI tab "抽{0}次").
- Draws, rebates, claims and purchases are all local. The client has no other lottery API.

**Server must:** keep an event schedule with a unique `id` per instance and string-typed DTO values. Nothing per-player is stored.

**Minimal safe response:** `{"code":0,"data":{"time":<now>}}`.

**Sample active event:**
```json
{"code":0,"data":{"time":1796561180,"title":"Lucky Draw","id":"7","startat":1796515200,"endat":1797120000,
 "gifts":[{"key":"g1","date":"12.6","rewards":[{"name":"other56","count":"20"}]}],
 "recharges":[{"key":"r1","charge":"charge_2","amount":"1","rewards":[{"name":"other57","count":"3"}]}],
 "equipmentes":[{"key":"d1","rewards":[{"name":"other32","count":"1"}]}],
 "rebates":[{"key":"f1","amount":"10","rewards":[{"name":"other2","count":"50"}]}],
 "tasks":{"tasks":"1,2"},
 "exchange":[{"key":"e1","price":"30","amount":"5","reset":"0","price_type":"3","rewards":[{"name":"material12","count":"5"}]}],
 "shop":[{"key":"s1","price":"100","amount":"3","reset":"1","price_type":"2","rewards":[{"name":"other32","count":"1"}]}]}}
```

## mine.commitActivity

Records that the player started a guild-mine run.
- Client: `MyHttpUtil$$commitActivity` @0x1B91364 → `ServerService.request("mine.commitActivity", null)`. **No params** (token only). Fire-and-forget: no `Then` is attached and the **response is ignored**.
- Callers:
  - `V_Guild_MineFight_UI$$guild_mineFight_challenge_btn_click` @0x2ADC2F4: entering the mine map. Only allowed from shelter/camp (map 999/998); daily attempts are checked client-side ("次数不足" = not enough attempts). The client saves `saveGuildMineDataToday`, calls `commitActivity`, applies the guild buffs locally and opens the map.
  - `…rush_btn_click` @0x2ADBE28: quick "sweep". It also gives +30 guild contribution and +102 ore (`cur_my_get_kuang_count += 0x66`, then `commitMineral`).
- Server: optionally count participations per guild/member per fight day (guess: used for stats only). Daily limits are kept client-side.
- Response: `{"code":0,"data":{"time":<now>}}`. Keep `code` 0: a non-zero code goes through the global error handling in `ServerService` (see protocol.md).

## mine.commitBuff

Player buys a buff for **their own** guild in the mine war.
- Client: `MyHttpUtil$$commitBuff(int bufftype, float bufflevel)` @0x1B91030. Fire-and-forget, response ignored.
- Request params:

| param | source | example |
|---|---|---|
| `buff` | `Int32.ToString(GDEJiXianBuffRootData.type)` | `"10"` |
| `level` | `Single.ToString(GDEJiXianBuffRootData.value)`. **Device-culture dependent**: `"0.03"` on en-US, `"0,03"` on ru-RU unless the culture patch is applied | `"0.03"`, `"-0.04"` |
| `token` | session | |

- Values come from GDE `guild_buff_1..15`. Types: `10` move speed (+1/2/3%), `1` enemy damage (−2/4/7%), `2` enemy defense, `3` enemy HP (negative values), `21` mining speed (+3/6/10%). The buff costs `price`/`price_type` currency, paid locally (`PlayerItemListObj.useMoney`).
- Caller `V_Guild_Buff_UI$$buffChooseBtnClick` @0x2AD9700: checks the local daily count ("今日增益次数已用完" = no buff uses left today), pays, calls `commitBuff`, gives +10 contribution, **appends a `GuildMineBuff{type,value}` to the local `guildMineData.addBuffs`**, then `V_Guild_MineFight_UI.updateBuffLog` (re-requests `mine.getGuildMineLog`).
- Server must persist on the player's guild for the current fight day:
  - add `{type: buff, value: level}` to the guild's buff list, returned by `getGuildMineInfo` as `mine.buff[]`;
  - write a log entry `type=1` (`userid`, `username`, `guildname`, `buff`, `level`, `time`).
  - Parse `level` leniently (accept a comma decimal).
- Response: `{"code":0,"data":{"time":<now>}}`.

## mine.commitDebuff

Player applies a debuff to **another** guild.
- Client: `MyHttpUtil$$commitDebuff(string guildid, int bufftype, float bufflevel)` @0x1B911A4. Fire-and-forget, response ignored.
- Params:
  - `guildid`: target guild id, the `guildid` string from the `mine.getGuildMineRank` list.
  - `buff`: int string.
  - `level`: float string, same culture caveat.
  - `token`.
- Caller `V_Guild_Buff_UI$$selectGuildCallBack` @0x2ADA768:
  - The guild picker (`openGuildSelectPanel` @0x2AD9DE0) loads `mine.getGuildMineRank`.
  - `ShowGuildSelectData` compares ids (`String.Equals`, presumably to mark or skip the own guild).
  - The user picks a guild → `commitDebuff` → `saveGuildMineDataToday`. The daily limit is local ("今日减益次数已用完" = no debuff uses left today).
- Server must persist on the *target* guild:
  - add a debuff entry to its buff list. Guess: same `{name:type, level:value}` shape. The sign/semantics of debuffs are not verified; `GuildConst$$GetBuffInfo` @0x2AC04D4 prints `" +"`/`" -"` depending on a flag.
  - add a log entry `type=2` with the attacker's `username` and `guildname`, visible to the target guild (guess: also to the attacker's guild).
- Response: `{"code":0,"data":{"time":<now>}}`.

## mine.commitMineral

Adds collected ore to the player's guild total.
- Client: `MyHttpUtil$$commitMineral(int mineral)` @0x1B90EFC. Param `mineral` = `Int32.ToString`, a **delta** (not a total). Fire-and-forget, response ignored.
- Callers:
  - `Map_Guild_Kuang_Dong_Load$$Update`: the mine map. A timer flushes every 5 s (`0x40A00000` = 5.0f). It adds `MyGameGolbal.cur_my_get_kuang_count` (static +0x240) to local `guildMineData.mineral`, sends it, and resets the counter to 0. Only sent when > 0 (guess, from the `cmp w8,#0` before it).
  - Rush button: sends 102 (see commitActivity).
- Server must:
  - add `mineral` to the guild's total for the current fight day (and the member's share, for the log);
  - recompute the guild ranking used by `getGuildMineInfo.mine.rank` and `getGuildMineRank`;
  - optionally log `type=0` "{0}进入矿脉获得{1}颗矿石" ({0} entered the mine and got {1} ore), reading `username` + `mineral`;
  - sanity-cap values (cheat protection, guess).
- Response: `{"code":0,"data":{"time":<now>}}`.

## mine.getGuildMineInfo

The player's guild mine-war state. Live response: `{"mine":{},"time":…}` (empty).
- Client: `MyHttpUtil$$getGuildMineInfo` @0x1B90BA8 → `baseGuildRequest("mine.getGuildMineInfo", cb, null, null)` @0x1B8ED28. No params.
  - `baseGuildRequest` shows a loading anim and calls `cb(data)`.
  - On an exception or error it calls `GuildConst.showErrorCodeMessage`. The error lambda checks `serverCode == "-9999"` (@0x1B975A8).
- Caller: `V_Guild_MineFight_UI$$openGuildmineFight` @0x2ADC8D8. The player must have the required level ("{0}级开启" = unlocks at level {0}). It requests this method and `mine.getGuildMineLog` in parallel.
- Callback `getGuildMineInfoSucc` @0x2ADCB9C → `GuildMineData$$SetMineBuff(data)` @0x2ABC888. The whole body is in try/catch(Exception): on any error it sets `curTime = gb_server_time` and keeps the defaults (rank 0, mineral 0, no buffs). The empty live `{"mine":{}}` is therefore safe.

| path | parse | meaning |
|---|---|---|
| `mine` | object (required, else defaults) | |
| `mine.rank` | `Int32.TryParse(ToString())`, int or string | guild rank. `>0` → "联盟排名: {0}" (guild rank), `0` → "未上榜" (unranked). Also picks the reward tier: GDE `guild_mine_1..7` (`NormalRewardRoot` with a `rank` field) via `getRewardByRank` @0x2ADD698 |
| `mine.mineral` | `Int32.TryParse` | guild total ore, "收集总数: {0}" (total collected) |
| `mine.buff[]` | array | active guild buffs/debuffs |
| `mine.buff[].name` | `Int32.Parse` | buff type (1, 2, 3, 10, 21 — see commitBuff) |
| `mine.buff[].level` | `Single.Parse` (**culture!** use `.` only when patched; integer-safe values preferable) | value, e.g. `0.03` |
| `time` | `Int32.Parse` | → `intToTime` → `guildMineData.curTime` |

- Key order matters: an exception in `rank` skips `mineral`, `buff` and `time`.
- Buffs are listed under "联盟增益" (guild buffs) via `GuildConst.GetBuffInfo`: type 1 "敌人伤害" (enemy damage), 2 "敌人防御" (enemy defense), 3 "敌人生命" (enemy HP), 10 "移动速度" (move speed), 21 "挖矿速度" (mining speed), each as value+"%".
- When the player enters the mine, `PlayerObj.addOneGuildMineBuffRoot` is applied for each buff.
- Days (`ClacUtil$$getDayOfWeek` @0x1B36038 on `timeToLocal(gb_server_time)`, 1 = Monday):
  - fights run Tue/Thu/Sat ("每周2、4、6开启" = open on days 2, 4, 6 of the week);
  - `GuildMineData$$CanGetReward` @0x2ABD68C: on days 1/3/5/7, when not yet claimed locally today (`getRewardCount == 0`), it returns `day==1 || rank>0`.
  - The reward is claimed locally (`openNormalReward`). The server only has to report the **rank of the last fight day** on non-fight days (guess, from the UI flow).
- Server must: per guild per fight day, store total ore, buffs and debuffs, and the computed rank. If the player has no guild, return an empty `mine` (guess: the UI is only reachable from the guild hall anyway).
- **Minimal safe:** `{"code":0,"data":{"mine":{"rank":0,"mineral":0,"buff":[]},"time":<now>}}`
- **Sample:** `{"code":0,"data":{"mine":{"rank":"3","mineral":"861","buff":[{"name":"21","level":"0.06"},{"name":"1","level":"-0.04"}]},"time":1796561278}}`

## mine.getGuildMineLog

Buff, debuff and ore log of the player's guild.
- Client: `MyHttpUtil$$getGuildMineLog` @0x1B90C50. Direct `ServerService.request`, no params, no loading anim. Success lambda `<>c__DisplayClass85_0.<getGuildMineLog>b__0` @0x1B97A64 calls `cb(data)`. The error lambda `b__85_1` is empty.
- Callers: `openGuildmineFight`, `updateBuffLog` (after commitBuff).
- Callback `getGuildMineLogInfoSucc` @0x2ADDF4C → `GuildMineData$$SetMineLog(data)` @0x2ABCD4C (try/catch → `LogError`) → text via `getMineLogInfo`/`GuildConst$$GetLogInfo` @0x2AC094C.
- `data.logs` is an array (required, else an empty log). Each element: all keys optional (`ContainsKey`), parsed as below.

| key | parse | field |
|---|---|---|
| `userid` | ToString | `userid` |
| `username` | ToString | shown name |
| `guildname` | ToString | |
| `buff` | `Int32.Parse` | `bufftype` |
| `level` | `Single.Parse` (culture) | `buffvalue` |
| `mineral` | `Int32.Parse` | ore amount |
| `type` | `Int32.Parse` | `1` = "{0}获得增益,{1}" ({0} got buff {1}) · `2` = "{0}造成减益,{1}" ({0} applied debuff {1}), where {0} = username + "-" + guildname in red (guess for the concat) · other (0) = "{0}进入矿脉获得{1}颗矿石" ({0} entered the mine and got {1} ore) |
| `time` | ToString (kept as string, not shown) | guess: unix seconds or a date string, either is fine |

- Order: shown as given; the server should send newest first (guess). Keep the list short (guess: ~20–50).
- **Minimal safe:** `{"code":0,"data":{"logs":[],"time":<now>}}`
- **Sample:** `{"logs":[{"userid":"7074451","username":"Foutre22","guildname":"Appagnan","buff":"21","level":"0.06","mineral":"0","type":"1","time":"1796561000"},{"userid":"7072365","username":"Grando","guildname":"三和廟","buff":"0","level":"0","mineral":"102","type":"0","time":"1796560000"}],"time":1796561278}`

## mine.getGuildMineRank

Mine-war guild ranking; also the target list for debuffs.
- Client: `MyHttpUtil$$getGuildMineRank` @0x1B90E54 → `baseGuildRequest`. **No params**: the "server self" and "area" tabs (`guildRankServerSelfOnClick` @0x2ADE3D8 and `guildRankServerAreaOnClick` @0x2ADE614) send the identical request, so both tabs show the same list.
- Callbacks:
  - `V_Guild_MineFight_UI$$getGuildRankDataSucc` @0x2ADE740 → `ShowRankServerAreaData` (rank panel);
  - `V_Guild_Buff_UI$$getGuildSelectSucc` @0x2ADA1BC → `ShowGuildSelectData` (debuff target picker).
  - Both: `ContainsKey("rank")`, then for each element `new GuildRankData(i, elem)` @0x2ABB7E8. The ctor is in try/catch → `LogError`; a bad row keeps partial defaults.
- `data.rank[]` (order = displayed rank; the client uses the index as `rank`):

| key | parse | live example |
|---|---|---|
| `guildid` | ToString (required) → `id`, sent back as `commitDebuff.guildid` | `"5297"` |
| `guildname` | ToString | `"Appagnan"` |
| `commandername` | ToString → `owner` | `"Grando"` |
| `level` | `Int32.Parse` | `"4"` |
| `membercount` | `Int32.Parse` | `21` |
| `chapter` | ToString | `"9"` |
| `total` | `Int32.Parse` | `"23"` (guess: total guild power/member cap, as in guild ranks) |
| `zoneid` | optional, ToString | — |
| `mineral` | optional, `Int32.Parse` | `861` |

- Required-key order inside the ctor: `guildid`, `guildname`, `commandername`, `level`, `membercount`, `chapter`, `total`. A missing one aborts the rest of that row.
- Server: rank the guilds by mine `mineral` for the current or last fight day, descending (guess: the live data was not sorted by mineral, 861 before 138). Include the player's own guild.
- **Minimal safe:** `{"code":0,"data":{"rank":[],"time":<now>}}`. The live capture (`captures/live_probe/31_*.json`) is an accepted example.

---
**Report.**
- Methods covered: `game.getFestival`, `game.getLottery`, `mine.commitActivity`, `mine.commitBuff`, `mine.commitDebuff`, `mine.commitMineral`, `mine.getGuildMineInfo`, `mine.getGuildMineLog`, `mine.getGuildMineRank`.
- Festival and lottery:
  - They are pure config; all progress and rewards are client-side.
  - "No event" = no `title` key.
  - Once `title` is present the event shows regardless of dates, so the server gates by schedule.
  - Dates are unix seconds (`Int64.Parse`, epoch 1970 with no timezone conversion, so UTC). Login-gift dates are `"M.D"` in the current year.
  - DTO values must be JSON strings (strict LitJson).
  - `tasks` must be the object `{"tasks":"1,2"}` (quest ids → GDE `holiday_quest_N`).
  - The festival resets local progress when the new `startat` is after the saved end; the lottery resets when `id` changes.
  - Any parse error disables only that event.
- Mine:
  - The four commit calls are fire-and-forget (response ignored). The server aggregates ore deltas, buffs, debuffs and logs per guild per fight day (Tue/Thu/Sat) and serves the info, log and rank.
  - Info, log and rank parsing is wrapped in try/catch, so empty objects are safe.
  - `level` floats are sent and parsed with the device culture (`Single.ToString`/`Single.Parse`): accept a comma decimal on the server, and send plain integers or `.` decimals only with the culture patch.

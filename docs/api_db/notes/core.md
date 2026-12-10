## account.login
- Client: `MyHttpUtil$$loginToServer` (0x1B84204) → lambda stores `data.access_token` (→ `Request.AccessToken`, sent as `token` in every later call) → `MainGame_1$$loginToServerSuccCallBack` (0x2C5B87C…).
- Request: `channel=leiting`, `lang` (enum name: `ru`, `en`, …), `sdkId=<channel>_<sdk uid>` (e.g. `leiting_wez2jf75`), `platform=android|iOS`, `sdkToken` (joybox SDK session), `channelNo=310001`.
- How the client reads `data` (evidence: disasm of loginToServerSuccCallBack):
  | key | read as | variations / meaning |
  |---|---|---|
  | `user` | `ToJson()` → `JsonMapper.ToObject<UserResultData>` | `{"id": int}` — **must be a JSON int** (DTO field `int`). Used as the save-record prefix `<id>@Key###…`. |
  | `download_last_count` | `ToString()` → `Int32.Parse` | int or digit-string |
  | `server_command` | `ContainsKey` → `ToString()` | `""` normally; **`"mustBackDb"`** = force download of the cloud save (`getAllPlayerData` → `downloadAllDataSucc`) |
  | (whole `data`) | `ToJson()` → `ToObject<LoginResultData>` | `isOpenRank: bool`, `versionState: string`, `zone: int` — exact JSON types required |
  | `time` | `ToString()` → `Int64.Parse` → `ClacUtil.intToTime` | unix seconds; becomes registration time if the local one is empty |
  | `ios_ad_code`, `android_ad_code` | `get_Item` (arrays) | `[]` fine |
  | `open_ad` | `ContainsKey` → `ToString()` == `"open"` | ads on/off |
  | `auto_save_sec` | `ContainsKey` → `ToString()` → `Single.Parse` | float seconds (`180`). ⚠ `Single.Parse` is culture-dependent → send an integer |
  | `open_mine_status`, `open_mecha_status`, `operate`, `open_christmas_status` | `ContainsKey` → `ToString().ToLower()` == `"true"` | JSON bool or `"true"`/`"True"` string both work |
  | `material_warehouse_start_time`, `material_warehouse_end_time`, `material_warehouse_id` | `ContainsKey` → `ToString()` | unix seconds / yyyymmdd id |
  | `event`, `nextEvent` | `ToJson()` → `ToObject<SeasonResultData>` | `seasonNo: string`, `curWeek: int`, `seasonST/seasonET/seasonET_T: long` (JSON int ok). `nextEvent.curWeek = -1` (not started). The two `seasonNo` are compared (`String.op_Equality`). |
  | `versionState` (via DTO) | compared to literals | see below |
- `versionState` branches:
  | value | client behaviour |
  |---|---|
  | `open` | normal start (`openStartBtn`) |
  | `sleep1` | "游戏暂未开放,请稍后再试." (game not open yet) |
  | `sleep2` | "本次测试已结束，感谢您的支持." (test ended) |
  | `sleep3` | "服务器正在维护中，请稍后再试." (maintenance) |
  | `close` | "客户端已过期,请安装最新版本." (client outdated) |
  | other string containing `sleep` | `Split` → "游戏将于{0}日{1}:00开放" (opens on day {0} at {1}:00); exact separator still to check |
- Also: local flag `is_hacker == "yes"` → client calls `MyHttpUtil.banHacker` (→ `user.ban`) right after login.
- Server must: map `sdkId` → stable user id, issue a 40-hex `access_token`, keep season schedule, `zone` (observed 659).
- Minimal safe response: `{"code":0,"data":{"isOpenRank":true,"versionState":"open","user":{"id":<int>},"event":{…},"nextEvent":{…},"zone":1,"access_token":"<hex>","download_last_count":2,"open_level":200,"android_ad_code":[],"ios_ad_code":[],"open_ad":"close","test_ad":"false","auto_save_sec":180,"open_b_level":40,"server_command":"","open_mine_status":true,"open_mecha_status":true,"open_christmas_status":false,"material_warehouse_start_time":0,"material_warehouse_end_time":0,"material_warehouse_id":0,"operate":true,"time":<now>}}`.

## game.getVersion
- Sent by the resource hot-update check `XLuaFramework.AssetsHotFixManager.<OnCheckResource>d__9$$MoveNext` (0x1B1CFxx) before login, without `token`.
- Request: `version` = local resource version string (`1.907`), `platform` = `2` (Android) / `1` (iOS), `server` = `0`.
- Response handling `<OnCheckResource>b__0` (0x1B1CC88): `ContainsKey("update")` and `ContainsKey("url")`; `update` → `ToString()` → `Int32.Parse`; `url` → `ToString()`; then `V_CheckResourceUpdate.ShowLoadInfo`.
- Observed: `{"update":0,"id":0,"url":""}` = no update. Non-zero `update` with a `url` would start a resource/AssetBundle download (guess: `update=1` optional, `2` forced) — for a preservation server always answer `update:0`.

## game.getServerTime
- Request: `token`; one caller also passes `gold` (log/anti-cheat value).
- Response `data.time`: read via `ToString()` → `Int64.Parse` (int or digit string). Used for `Request.server_time_offset`, day-change checks (`checkSkipOneDay`) and anti-speed-hack. Must be real unix seconds (UTC).

## game.getNewsPublic
- Request: `lang`. Client `MyHttpUtil.<>c__DisplayClass5_0$$<getLoginNews>b__0` (0x1B9770C): reads `data["news"]`, `.Count`, then passes the whole JsonData to the caller callback (`MainGame_1.GameStart`). Empty array `[]` = no login news popup (observed now that the game is shutting down). News item shape not yet traced (no samples).
- **Our extension:** `data.festive_calendar` (object of `[start,end)` unix-second windows for `christmas`, `newyear`, `decor`,
  `halloween`) — consumed by the festive Lua hotfix baked into the patched APK; see `docs/client_patches.md`.
- (game.getNewsPublic, traced 2026-12-06) `MainGame_1$$uiOpenNews` @0x2C5DDCC iterates `news[i]` and reads `title` and
  `content` (`ToString()`) → `UI_News_Item.init(name, desc)` (two labels). Item shape: `{"title": string, "content": string}`.
  The popup only opens when `news.Count > 0`.

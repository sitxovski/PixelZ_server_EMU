## guild.*

Shared notes for every `guild.*` method. Source: static analysis of `libil2cpp.so` (client v1.070) with
`tools/il2dis.py` / `tools/il2xref.py`, plus live captures in `captures/live_probe/2[1-8]_guild.*.json`.
RVAs are VAs in `libil2cpp.so`. "Guess" = inferred, not proven by code.

**Transport path.** Most guild calls go `MyHttpUtil.<method>` -> `MyHttpUtil.baseGuildRequest(method, resultCb, dict, errorCb)`
(0x1B8ED28) -> `ServerService.request` (0x209C4C0). Exceptions (fire-and-forget or own lambdas, no `baseGuildRequest`):
`guild.sign`, `guild.donate`, `guild.commitGuildChapter` (no callback at all), `guild.getGuildSignLog`,
`guild.getGuildDonateLog`, `guild.getGuildChapterLog`, `guild.commitGuildBossDamage` (own Then/Catch, the Catch is empty).

**Envelope / errors.** `Request.<>c__DisplayClass4_0.<send>b__0` (0x209B1C4):
- `code` is compared as a string to `"0"` -> success: `data` is handed to the callback, `data.time` is `Int64.Parse`d (server clock).
- `-994/-995/-996/-997/-999/-899` are global (session expired / banned / logged in elsewhere / ... / server closed), see `docs/protocol.md`.
- Any other code: the promise is rejected with `Exception("serverCode", inner = Exception(<code string>))`.
- `baseGuildRequest` lambdas (`MyHttpUtil.<>c__DisplayClass59_0`):
  - `b__0` (0x1B97400): hides the loading spinner, calls `resultCb(data)` inside try/catch; if the callback throws
    (missing key, bad type) it shows `GuildConst.showErrorCodeMessage("-9999")` and calls `errorCb("-9999")`.
  - `b__1` (0x1B975A8): hides spinner, takes the server code from the inner exception (else `"-9999"`), shows
    `GuildConst.showErrorCodeMessage(code)` as a toast (`V_Gameing_UI_Root.showErrTxt`) and calls `errorCb(code)` if not null.
    Only `guild.getUserGuildInfo` passes an `errorCb` (`V_Gameing_UI_Guild_Sys.getUserGuildInfoFail`, which does nothing).
- The log methods (`getGuildSignLog/DonateLog/ChapterLog`) and `commitGuildBossDamage` swallow errors silently (empty Catch lambdas
  `MyHttpUtil.<>c.<getGuildSignLog>b__78_1` etc., 0x1B94264..0x1B94274). Fire-and-forget calls show nothing either.
- Error response shape seen live: `{"code":-10012,"msg":""}` (no `data`).

**Guild error codes** — `GuildConst.showErrorCodeMessage` (0x2AC0CE8), jump table at 0xB16340 (`code + 10023`, 24 entries):

| code | client message (zh) | meaning |
|---|---|---|
| -10000 | 未达到联盟创建等级 | player level too low to create |
| -10001 | 联盟名称长度无效 | invalid name length |
| -10002 | 联盟名称已存在 | name already exists |
| -10003 | 名称重复或者含有特殊字符!请重新输入 | duplicate name / special chars |
| -10004 | (falls to default) 通信失败,请确保网络通畅 | — |
| -10005 | 联盟信息无效 | guild invalid / not found |
| -10006 | 联盟已满员 | guild full |
| -10007 | 无权限操作 | no permission |
| -10008 | 未找到可以快速加入的联盟 | no guild for quick join |
| -10009 | 系统错误,请稍后再试 | system error |
| -10010 | 申请联盟已达到最大数 | too many pending applications |
| -10011 | 领袖不能直接退出,需要先转让领袖 | leader cannot quit, transfer first |
| -10012 | 没有加入任何联盟 | not in any guild (seen live for the log calls) |
| -10013 | 领袖弹劾错误 | impeach error |
| -10014 | 今日硬币已签到 | coin (silver) sign already done today |
| -10015 | 今日金币已签到 | gold sign already done today |
| -10016 | 今日已捐献该物资 | item already donated today |
| -10017, -10018 | 今日次数已用完 | daily count used up |
| -10019 | BOSS已被击杀 | boss already killed |
| -10020 | 今日挑战次数已用完 | daily boss challenges used up |
| -10021 | 该BOSS挑战次数已用完 | challenges for this boss used up |
| -10022 | BOSS信息无效 | invalid boss |
| -10023 | BOSS已逃离 | boss escaped |
| -11000 | 今日活动未开启 | event not open today (mine) |
| -11004 | 不能给所属联盟提交减益BUFF | cannot debuff own guild (mine) |
| other / -9999 | 通信失败,请确保网络通畅 | generic |

**JSON typing rules (LitJson).** Every field read is `json[key]` (`JsonData.get_Item`) then the virtual `ToString()`, then
`Int32.Parse` / `Int64.Parse` / `Single.Parse|TryParse` / `String.Equals`. Consequences:
- ints may be sent as JSON numbers **or** digit strings (live server mixes: `"level":"8"`, `"membercount":22`). Never bool/null/float-with-dot for ints.
- a missing key throws (`KeyNotFoundException`) -> generic "通信失败" toast, unless the code checks `ContainsKey` first (noted per field as *optional*).
- `"ok"` must be a real JSON boolean `true`: lambdas check `JsonData.IsBoolean` then `Boolean.Parse`; a string `"true"` is silently ignored
  (exception: `checkGuildBossChallengeStatus` uses `ToLower()`+`Boolean.TryParse`, so either works).
- floats (`remaining_hp`, `boss_hp`, `percent`) are parsed with the device culture -> send integers or no decimal point to be safe.
- `data.time` must be a JSON **number** for `guild.getGuildBossList` (`JsonData.ToJson` + `Int64.Parse`); the normal envelope already does that.
- Data classes have xLua hotfix hooks (`DelegateBridge __Hotfix*`); if the game ever loads Lua patches behaviour may differ (none known).

**Shared object shapes** (field -> C# field; type the client parses):

*Guild list object* — `Guild..ctor(JsonData)` (0x2ABAED8), used by `guild.getGuildList` `ranks[]`:

| key | parsed as | C# field | notes |
|---|---|---|---|
| `guildid` | string | `id` | sent back as `guildid` param |
| `guildname` | string | `name` | |
| `commandername` | string | `owner` | leader name |
| `level` | int | `level` | |
| `total` | int | `totalCount` | member capacity; live data: `total = 19 + level` (5/5 rows, guess for the formula) |
| `membercount` | int | `memberCount` | join button shows "已满" (full) when `membercount >= total` |
| `applystatus` | int | `alreadyApply` | 1 = this player has a pending application (shows Cancel button) |
| `full` | int | `fbProgress` | stored only; no reader found in the list UI (guess: unused / dungeon progress) |

*Own-guild object* — `GuildData.setUserGuildInfo(JsonData guild)` (0x2ABDF74), whole body in try/catch (`"setUserGuildInfo  error"`),
keys read in this order (a missing key aborts the rest):
`guildid`(str) `guildname`(str) `commandername`(str) `level`(int) `total`(int capacity) `membercount`(int) `exp`(int)
`announcement`(str) `next_level_exp`(int) `guildapply`(int, pending-application count -> red dot; stored in `alreadyApply`)
`rank`(int TryParse; zone rank of the guild, hall shows 排名/未上榜) `commanderid`(str) `iscommander`(`"1"` -> `isAdmin`, compared as string
so `1` or `"1"`; `true` would fail) then, only on first ever call when no salary refresh time is saved locally, `jointime`(long, unix s),
then `review` (*optional*, `"1"` -> `isReview` = applications need approval), `chapter`(int TryParse, current guild chapter 1..40),
`chapterschedule`(int TryParse, % progress of the current chapter; guess for unit).
`GuildData.managers` = one entry `{id: commanderid, name: commandername, job: "0"}`.

*Member object* — `GuildMemberData..ctor` (0x2ABB494):
`userid`(str -> id) `name`(str; empty -> client shows a random English name) `flag`(str, name flag: `""`, `"1"` = colored name,
or comma list of title ids looked up as GDE `title_<id>`) `level`(int) `updatedat`(int, last login unix seconds, Int32.Parse!) `contribution`(int)
`impeach`(int). `kickout` forced 0, `job` not read.
UI `UI_GuildMemberItem.updateInfo` (0x2AC3D1C): row whose `userid` == own user id -> Quit button; row whose `userid` == `commanderid`
-> leader label; transfer/kick buttons only when viewer `iscommander`; on the leader row, `impeach == 1` and viewer not leader ->
Impeach button; `impeach == 0` and leader offline >= 2 days -> hint "5天未上线可弹劾"; offline >= 3 days -> "超过{0}天未上线".

*Applicant object* — `GuildApplyData..ctor` (0x2ABB290): `userid`(str) `displayname`(str, lower-case n!) `flag`(str) `level`(int).

*Rank object* — `GuildRankData..ctor(int i, JsonData)` (0x2ABB7E8): `guildid`(str) `guildname`(str) `commandername`(str) `level`(int)
`membercount`(int) `chapter`(str, shown as 副本章节) `total`(int) `zoneid`(str, *optional*) `mineral`(int, *optional*, mine ranks).
Rank number = list index (server order is the ranking).

*Log objects*: sign `GuildSignInData` (0x2ABBC74) `userid` `name` `type`(int 1 coin/2 gold) `exp`(int) `contribution`(int);
donate `GuildDonateLog` (0x2ABBF40) `userid` `name` `goodkey`(item key, GDE root key) `exp`(int) `contribution`(int);
chapter log only `name`; boss log `GuildOperateLog` (0x2ABDD64) `username`(*opt*) `type`(*opt*, int: 1 found, 2 killed, 3 damage) `percent`(*opt*, float % of HP).

*Boss object* — `GuildOperateBoss..ctor` (0x2ABD8D4):

| key | parsed as | field | notes |
|---|---|---|---|
| `boss_id` | string | `bossId` | **must be a key of `GuildConst.dictOperateBossData`**: `"1"`..`"5"` = 终结者I..V型 (Terminator I-V; star/rarity/hp-mult 4/3/2, 5/4/3, 6/5/4, 7/6/5, 8/7/6). Unknown id -> `KeyNotFoundException` -> whole list fails |
| `cache_id` | string | `bossCacheId` | boss instance id, used by all later boss calls |
| `remaining_hp` | float TryParse | `bossHP` | |
| `boss_hp` | float TryParse | `bossMaxHP` | |
| `expire_time` | long TryParse | `escapeTime` | unix s; countdown "逃跑时间剩余" |
| `find_username` | string | `finderName` | |
| `kill_username` | string | `killerName` | |
| `kill_time` | long TryParse | `killTime` | 0 = alive |
| `boss_times` | int TryParse | `bossChallengeTimes` | remaining challenges of this player on this boss |

Status is computed client-side (`V_Guild_Operate_UI.showOperateBossData` 0x2AE0048): `kill_time < 1` and `expire_time` > server time ->
0 (challengeable, `boss_times >= 1`) or 1 (no challenges left); otherwise killed (2, shows killer) / escaped (3, "已逃跑", hidden by `Update`).

**What the server must persist** (whole feature): guilds (id, name, zone, leader, level, exp, announcement, review flag, chapter,
chapterschedule, created), membership (user -> guild, join time, contribution, last login), pending applications, daily sign/donate state
and logs, chapter participation log, guild bosses (cache_id, boss_id, hp/max, finder, killer, kill/expire time, per-user remaining challenges,
per-user daily challenge count), boss logs. Contribution/exp amounts are **client-chosen** (sent as request params) — the server just adds them.
Guild level-up from exp and `next_level_exp` / capacity (`total`) are server-computed (table unknown; capacity `19 + level` observed).

**Minimal offline strategy.** Simplest safe server: answer every guild call with `code 0`; `getUserGuildInfo` -> `{"guild":{}}` makes the
client show the (empty) guild list, and create/join paths can return `-10009` (or `ok:true` with a real single-player guild if you want the
feature). A one-player guild where the player is leader is fully supported by the shapes above.

## guild.getUserGuildInfo
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getUserGuildInfo(resultCb, errorCb)` 0x1B8FE18 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.openGuildWindow`
  (0x2ACF01C; gated by player level "{0}级开启"); also re-called after create/join/quick-join/transfer etc.
- Request: no params (only `token`).
- Response read by `getUserGuildInfoSucc` (0x2AD1190): if `data` has `guild` **and** `guild` has `guildid` -> `GuildData.setUserGuildInfo(data.guild)`
  then `OpenGuildHallPanel`; otherwise -> `OpenGuildListPanel` (calls `guild.getGuildList`).
- `guild` = own-guild object (see `## guild.*`): `guildid, guildname, commandername, level, total, membercount, exp, announcement,
  next_level_exp, guildapply, rank, commanderid, iscommander, jointime, review(opt), chapter, chapterschedule`.
- Live (no guild): `{"code":0,"data":{"guild":{},"time":...}}` (`captures/live_probe/21_guild.getUserGuildInfo.json`).
- Errors: shown as toast via `showErrorCodeMessage`; `getUserGuildInfoFail` (0x2AD12B0) does nothing else.
- Server: look up the player's membership; compute `membercount`, `total` (capacity), `next_level_exp`, `guildapply` (= number of pending
  applications, only meaningful for the leader), `rank` (position in zone rank, 0 if unranked — guess), `iscommander`.
- Minimal offline: `{"guild":{}}`. With a single-player guild:
  `{"guild":{"guildid":"1","guildname":"Me","commandername":"<name>","level":"1","total":"20","membercount":"1","exp":"0","announcement":"","next_level_exp":"1000","guildapply":"0","rank":"1","commanderid":"<uid>","iscommander":"1","jointime":"<unix>","review":"0","chapter":"1","chapterschedule":"0"}}`
  (`next_level_exp` value is a guess).

## guild.getGuildList
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildList` 0x1B8EF20 (and dead alias `MyHttpUtil.getGuildData` 0x1B8F424, no callers) -> `baseGuildRequest`.
  Caller `V_Gameing_UI_Guild_Sys.OpenGuildListPanel` (0x2ACF6A8), lambda `<OpenGuildListPanel>b__113_0` (0x2AD79FC).
- Request: no params.
- Response: `ranks` (**required**, array) of guild list objects (`guildid, guildname, commandername, level, total, membercount, applystatus, full`)
  -> `GuildData.canApplyGuildList` -> `ShowGuildListData`. Row index is shown as rank (top 3 get medal sprites).
- Live: `{"ranks":[]}` (zone without guilds).
- Server: list joinable guilds of the player's zone (ordering = rank; guess: by level/exp); `applystatus` = 1 if this player has a pending
  application to that guild.
- Minimal offline: `{"ranks":[]}`.

## guild.createGuild
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.createGuild(guildName, cb)` 0x1B8EFC8 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.useMoneyCreateGuild` (0x2AD0350),
  after confirm dialog "是否花费{0}金币创建联盟" (80 gold).
- Request: `guild_name` = UIInput text; client already checks gold >= 80 and name byte length (Encoding.Default) 4..16
  ("最少2个中文或4个英文字符" / "最长5个中文或16个英文字符").
- Response (lambda `<useMoneyCreateGuild>b__121_0` 0x2AD7C34): `ok` (JSON bool). If true: client deducts 80 gold locally
  (`PlayerItemListObj.useMoney(80,…,"创建联盟")`), shows "创建联盟成功", closes create/list panels, calls `openGuildWindow` -> `getUserGuildInfo`.
- Errors: -10000 (level), -10001 (length), -10002 (exists), -10003 (bad chars), -10009.
- Server: create guild (level 1, exp 0, review default guess 0), make the player leader/member, clear their applications; must be visible in
  the following `getUserGuildInfo`.
- Minimal offline: `{"ok":true}` + persist a one-member guild (or return code -10009 to disable the feature).

## guild.joinGuildQuick
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.quickJoinGuild` 0x1B8F104 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.btn_quick_join_onClick` (0x2ACFE0C),
  lambda `<btn_quick_join_onClick>b__117_0` (0x2AD7B58).
- Request: no params.
- Response: `ok` (bool). True -> close list, `openGuildWindow` (re-fetch `getUserGuildInfo`).
- Errors: -10008 no guild available, -10006 full.
- Server: pick a non-full guild with auto-accept (`review` 0) and add the player.
- Minimal offline: return `{"code":-10008,"msg":""}` (toast "未找到可以快速加入的联盟").

## guild.applyGuild
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.applyJoinGuild(guildid, cb)` 0x1B8F1AC -> `baseGuildRequest`. Caller `UI_GuildItem.clickJoinBtn`, lambda
  `UI_GuildItem.<clickJoinBtn>b__15_0` (0x2AC2798).
- Request: `guildid` (from the list object).
- Response: `ok` (bool) and `type` (int, TryParse). On ok: row's `alreadyApply` = 1 (shows Cancel), then `joinGuildCallBack(type)`
  (0x2ACFA18): `type == 2` -> joined immediately (close list, `openGuildWindow`); any other value -> stays (application pending; guess `1`).
- Errors: -10005 invalid guild, -10006 full, -10010 too many applications.
- Server: if guild `review` = 0 (no approval) add member and return `type 2`; else store application and return `type 1`.
- Minimal offline: `{"ok":true,"type":1}` (no guilds exist anyway).

## guild.cancelApplyGuild
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.cancelJoinGuild(guildid, cb)` 0x1B8F2E8 -> `baseGuildRequest`. Caller `UI_GuildItem.clickOutBtn`, lambda `<clickOutBtn>b__16_0` (0x2AC28D4).
- Request: `guildid`.
- Response: `ok` (bool). True -> `alreadyApply` = 0, button back to Apply.
- Server: delete the pending application.
- Minimal offline: `{"ok":true}`.

## guild.getGuildApply
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildApply(guildid, cb)` 0x1B8F4CC -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.openMemberApplyPanel` (0x2AD2A18),
  lambda `<openMemberApplyPanel>b__144_0` (0x2AD7DB8).
- Request: `guildid` = own guild id.
- Response: `users` (**required** array) of applicant objects `{userid, displayname, flag, level}` -> `ShowMemberApplyListData`.
- Errors: -10007 (not leader), -10012.
- Server: pending applications of the guild (leader only, guess).
- Minimal offline: `{"users":[]}`.

## guild.setAutoReview
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.setGuildAutoReview(review, cb)` 0x1B8F608 -> `baseGuildRequest`. Callers `memberApplySettingOnClick` (sends `"0"`,
  label "不需要审核") and `memberApplySettingOffClick` (sends `"1"`, label "需要审核"); lambdas b__146_0 / b__147_0 (0x2AD7F18 / 0x2AD80CC).
- Request: `review` = `"0"` no approval needed (auto-accept) / `"1"` approval needed.
- Response: `ok` (bool) -> toggles buttons/label.
- Errors: -10007.
- Server: store guild `review` flag; return it in `getUserGuildInfo.review`.
- Minimal offline: `{"ok":true}` (+ persist flag).

## guild.approveGuildApply
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.approveGuildApply(userid, cb)` 0x1B8F744 -> `baseGuildRequest`. Caller `UI_GuildMemberApplyItem.approveGuildApply`,
  lambda `<approveGuildApply>b__16_0` (0x2AC38B4).
- Request: `userid` of applicant.
- Response: `ok` (bool) -> item `isApply = 1`, callback `MemberAction.Agree (5)` -> `UpdateMemberApplyListData` (updates member count label).
- Errors: -10006 full, -10007, -10005.
- Server: move applicant into guild (remove their other applications), `membercount + 1`.
- Minimal offline: `{"ok":true}`.

## guild.rejectGuildApply
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.rejectGuildApply(userid, cb)` 0x1B8F880 -> `baseGuildRequest`. Caller `UI_GuildMemberApplyItem.rejectGuildApply`,
  lambda `<rejectGuildApply>b__17_0` (0x2AC39A4).
- Request: `userid`.
- Response: `ok` (bool) -> `isApply = -1`, callback `MemberAction.Refuse (4)`.
- Server: delete the application.
- Minimal offline: `{"ok":true}`.

## guild.getGuildMembers
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildMembers(guildid, cb)` 0x1B8FED4 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.openGuildMemberPanel` (0x2AD2018),
  result `getGuildMembersSucc` (0x2AD228C).
- Request: `guildid` = own guild id.
- Response: `members` (*optional* array; missing/empty -> empty list) of member objects
  `{userid, name, flag, level, updatedat, contribution, impeach}`.
- Server: all members; `updatedat` = last login unix seconds; `contribution` = sum of contributions sent by that player via sign/donate/chapter;
  `impeach` = 1 on the leader row when the leader can be impeached (guess: leader offline >= 5 days, per hint text), else 0.
- Minimal offline (one-player guild): `{"members":[{"userid":"<uid>","name":"<name>","flag":"","level":"<lvl>","updatedat":"<unix>","contribution":"0","impeach":"0"}]}`;
  with no guild: `{"members":[]}`.

## guild.quitGuild
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.quitGuild(cb)` 0x1B8F9BC -> `baseGuildRequest`. Caller `UI_GuildMemberItem.quitGuild` (own row), lambda `<quitGuild>b__25_0` (0x2AC5960).
- Request: no params.
- Response: `ok` (bool) -> toast "退出成功", callback `MemberAction.Quit (2)` -> `updateMemberListData` (closes member/hall panels).
- Errors: -10011 leader cannot quit (must transfer first; guess: unless last member), -10012.
- Server: remove membership; delete guild when empty (guess).
- Minimal offline: `{"ok":true}` and afterwards `getUserGuildInfo` -> `{"guild":{}}`.

## guild.kickGuildMember
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.kickGuildMember(userid, cb)` 0x1B8FA64 -> `baseGuildRequest`. Caller `UI_GuildMemberItem.kickGuildMember`, lambda
  `<kickGuildMember>b__23_0` (0x2AC5818).
- Request: `userid` of member.
- Response: `ok` (bool) -> member `kickout = 1`, toast "移除成功", callback `MemberAction.KickOut (1)` (refresh list/count).
- Errors: -10007 (not leader), -10005.
- Server: remove member, `membercount - 1`.
- Minimal offline: `{"ok":true}`.

## guild.transferGuild
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.transferGuild(userid, cb)` 0x1B8FBA0 -> `baseGuildRequest`. Caller `UI_GuildMemberItem.transferGuild`, lambda
  `<transferGuild>b__21_0` (0x2AC5738).
- Request: `userid` of new leader.
- Response: `ok` (bool) -> callback `MemberAction.Transfer (0)` -> member panel closed, guild window re-opened (re-fetch; inferred from
  `updateMemberListData` 0x2AD2820).
- Errors: -10007.
- Server: set `commanderid` / `commandername` to the target.
- Minimal offline: `{"ok":true}` (single player cannot use it).

## guild.impeachGuildCommander
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.impeachGuildCommander(userid, cb)` 0x1B8FCDC -> `baseGuildRequest`. Caller `UI_GuildMemberItem.impeachBtnOK`
  (after confirm), lambda `<impeachBtnOK>b__27_0` (0x2AC5A9C).
- Request: `userid` = current leader's id.
- Response: `ok` (bool) -> toast "弹劾成功", callback `MemberAction.Impeach (3)` (reopen guild window).
- Errors: -10013 impeach not allowed, -10007.
- Server: if leader inactive long enough (guess 5 days) make the caller leader.
- Minimal offline: `{"code":-10013,"msg":""}` or `{"ok":true}`.

## guild.updateGuildAnnouncement
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.updateGuildAnnouncement(text, cb)` 0x1B90010 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.changeAnnouncement`
  (0x2AD1DF4), lambda `<>c__DisplayClass136_0.<changeAnnouncement>b__0` (0x2AD8280).
- Request: `announcement` = UIInput text (URL-escaped by the transport).
- Response: `ok` (bool) -> toast "修改成功", label/input updated locally.
- Errors: -10007.
- Server: store; return in `getUserGuildInfo.announcement`.
- Minimal offline: `{"ok":true}` (+ persist).

## guild.sign
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.guildSignIn(type, exp, contribution)` 0x1B9014C -> `ServerService.request` directly, **no callback, response ignored**,
  errors never shown. Callers `V_Gameing_UI_Guild_Sys.useMoneyGuildSignSilver` (0x2AD4610, `type "1"` coin/硬币签到) and
  `useMoneyGuildSignGold` (0x2AD4C14, `type "2"` gold/金币签到).
- Request: `type` (`"1"`/`"2"`), `exp`, `contribution` (ints as strings, from `GuildConst.addExpSign*` / `addContributionSign*`; panel text
  shows coin: exp +100 / contribution +50, gold: exp +300 / contribution +150).
- Client does everything locally before/without the reply: spends money, `GuildData.addContribution`, adds a local log line,
  `addGuildExpLocal`, saves "signed today" in `SaveUtil.saveGuildSignInData`.
- Server: add `exp` to guild (level up when >= next_level_exp), add `contribution` to member, append sign log entry
  `{userid,name,type,exp,contribution}`; once per type per day (-10014 coin / -10015 gold, only useful for logs since the client ignores it).
- Minimal offline: `{"ok":true}` (anything with code 0; nothing is read).

## guild.getGuildSignLog
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildSignLog(cb)` 0x1B902CC (own Then/Catch; errors silently ignored). Caller `V_Gameing_UI_Guild_Sys.openGuildSignInPanel`
  (0x2AD3E88), result `getGuildSignLogData` (0x2AD4EF8).
- Request: no params.
- Response: `logs` (*optional* array) of `{userid, name, type, exp, contribution}` (all required inside an entry; `type`/`exp`/`contribution` int).
  Rendered as "[硬币签到|金币签到] name, exp+N".
- Live (no guild): `{"code":-10012,"msg":""}` -> panel just shows no log.
- Server: today's sign log of the guild (guess: today only).
- Minimal offline: `{"logs":[]}`.

## guild.donate
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.guildDonate(goodkey, exp, contribution)` 0x1B906D4 -> `ServerService.request`, **fire-and-forget**. Caller
  `UI_GuildDonateItem.clickSupply` (0x2AC1A08) after removing the items locally (`delAnyItemByKey`), toast "捐献成功".
- Request: `goodkey` (item key, e.g. a GDE material key), `exp`, `contribution` (from `GuildConst.listDonateData` / `GuildDonateItem`; client-chosen).
- Server: add exp to guild, contribution to member, append donate log `{userid,name,goodkey,exp,contribution}`; once per item per day (-10016, ignored by client).
- Minimal offline: `{"ok":true}`.

## guild.getGuildDonateLog
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildDonateLog(cb)` 0x1B90854 (errors ignored). Caller `V_Gameing_UI_Guild_Sys.openGuildDonatePanel`, result
  `getGuildDonateLogData` (0x2AD6C00) -> `initDonateLogInfo`.
- Request: no params.
- Response: `logs` (*optional* array) of `{userid, name, goodkey, exp, contribution}`. Text "{0}捐献一组{1},exp+{2}" with the item name/colour
  from GDE by `goodkey` (unknown key may break the line — guess).
- Live (no guild): `-10012`.
- Minimal offline: `{"logs":[]}`.

## guild.commitGuildChapter
- Daily limits in `GuildConst..cctor` (read from the binary, 2026-12-12): coin sign-in 2000 coins → 100 exp / 50 contribution, gold
  sign-in 15 gold → 300 / 150, mine 2 challenges + 3 buffs (+ 2 debuffs, third value) per day. Donations: 6 items of the day, 50 exp / 25 contribution
  each, once per item (captured). Chapter battles: 2 a day (observed: the owner did 2, `guild_chapter_info` then shows 0 left).
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.guildChapterOnce(exp, contribution)` 0x1B86790 -> `ServerService.request`, **fire-and-forget**. Callers
  `V_Guild_Chapter_UI.goGuildChapterBattle` (0x2ADADD0) and `UI_GuildChapterItem.rushBtnClick` (0x2B3241C, sweep), both with exp=100, contribution=50,
  after decrementing the local daily counter (`SaveUtil.saveGuildChapterInfo`) and `addContribution(50)`.
- Request: `exp` = `"100"`, `contribution` = `"50"`.
- Server: add exp to guild, contribution to member, append chapter log entry (`name`), advance guild `chapter`/`chapterschedule`
  (guess: each participation adds progress; chapter items 1..40: `idx < chapter` 已完成, `idx == chapter` shows `chapterschedule`%,
  `UI_GuildChapterItem.updateInfo` 0x2B31D80).
- Minimal offline: `{"ok":true}`.

## guild.getGuildChapterLog
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildBattleLog(cb)` 0x1B904D0 (errors ignored). Caller `V_Guild_Chapter_UI.openGuildChapter` (0x2ADB060), result
  `getGuildBattleLogSucc` (0x2ADB500).
- Request: no params.
- Response: `logs` (*optional* array) of `{name}`; each line "[name]参与战斗,exp+100" (exp constant in client).
- Live (no guild): `-10012`.
- Minimal offline: `{"logs":[]}`.

## guild.getGuildZoneRank
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildZoneRank(cb)` 0x1B90A58 -> `baseGuildRequest`. Caller `V_Gameing_UI_Guild_Sys.guildRankServerSelfOnClick`
  (0x2AD361C; also default tab of `openGuildRankPanel`), result `getGuildRankDataSucc` (0x2AD39C4).
- Request: no params.
- Response: `guilds` (*optional* array) of rank objects `{guildid, guildname, commandername, level, membercount, chapter, total, zoneid?}`.
  Item shows level, "人数: membercount/total", leader, "副本章节: chapter"; index = rank.
- Live: `{"guilds":[]}`.
- Server: guilds of the player's zone sorted by rank (guess: level desc, then exp/chapter).
- Minimal offline: `{"guilds":[]}` or the own guild only.

## guild.getGuildBigZoneRank
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildBigZoneRank(cb)` 0x1B90B00 -> `baseGuildRequest`. Caller `guildRankServerAreaOnClick`, same result handler
  `getGuildRankDataSucc` (0x2AD39C4) as zone rank.
- Request: no params.
- Response: `guilds` array, same rank objects (here with `zoneid`).
- Live sample (`24_guild.getGuildBigZoneRank.json`): `{"guildid":"5287","guildname":"…","zoneid":"656","level":"8","chapter":"9","total":"27",
  "membercount":22,"commandername":"…"}` — strings except `membercount` (int); ordered by level desc.
- Minimal offline: `{"guilds":[]}`.

## guild.getGuildBossList
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildBossList(isFindBoss, cb)` 0x1B91498 -> `baseGuildRequest`. Callers `V_Guild_Operate_UI.openGuildOperatePanel(isFindBoss)`
  (0x2ADFA00) — `false` from the guild hall (`V_Gameing_UI_Guild_Sys.openGuildOperate`), `true` from `V_Gameing_UI_Root.checkRushChapterResltTxt`
  with 30% chance (`Random.Range(0,100) <= 29`) after a chapter sweep; plus a debug key `g` in `V_Guild_Operate_UI.Update`.
  Result `getOperateBossData` (0x2ADFDE4).
- Request: `status` = `"1"` when a boss was just found (server should spawn a new boss with this player as finder), `"0"` = just list.
- Response: `time` (JSON number; `ToJson`+`Int64.Parse`) and `boss` (**required** array) of boss objects
  `{boss_id, cache_id, remaining_hp, boss_hp, expire_time, find_username, kill_username, kill_time, boss_times}`; `boss_id` must be `"1"`..`"5"`.
- Live: `{"boss":[],"time":…}` for `status=1` (player without guild).
- Server: on `status=1` create boss (random id 1..5, `boss_hp` = max HP, `expire_time` = now + lifetime, finder = player, per-user
  challenge counter), log `{username,type:1}`; return active + recent bosses of the guild with this player's remaining `boss_times`.
- Minimal offline: `{"boss":[]}` (feature disabled).

## guild.searchGuildBoss
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.searchGuildBoss(cb)` 0x1B913F0 -> `baseGuildRequest`. **No C# caller** (only the xLua wrapper
  `QianYiGameHeroMyHttpUtilWrap._m_searchGuildBoss_xlua_st_`); response keys unknown (only reachable from Lua).
- Request: no params.
- Minimal offline: `{"ok":true}` / `{"boss":[]}` (never called in practice).

## guild.getGuildBossInfo
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildBossInfo(cache_id, cb)` 0x1B91B5C -> `baseGuildRequest`. Caller `UI_GuildOperateItem.bossView` (0x2AC73CC), result
  `UI_GuildOperateItem.getBossInfoSucc` (0x2AC74C8).
- Request: `cache_id`.
- Response: `boss` (*optional* object; missing -> nothing happens) with `remaining_hp` (float Parse), `total_times` (int; player's remaining
  daily boss challenges -> `totalChallengeTimes`), `boss_times` (int; remaining challenges on this boss). Then opens the battle panel
  (`V_Guild_Operate_UI.openGuildOperateBattleUI` -> `guild.getGuildBossLog`).
- Errors: -10022 invalid boss, -10019 killed, -10023 escaped.
- Minimal offline: `{"boss":{"remaining_hp":"0","total_times":"0","boss_times":"0"}}`.

## guild.getGuildBossLog
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.getGuildBossLog(cache_id, cb)` 0x1B91614 -> `baseGuildRequest`. Caller `V_Guild_Operate_UI.openGuildOperateBattleUI` (0x2AE0954),
  result `showGuildOperateLogData` (0x2AE18BC).
- Request: `cache_id`.
- Response: `logs` (**required** array) of `{username, type, percent}` (each key optional): type 1 "{0}发现了BOSS", 2 "{0}击杀了BOSS",
  3 "{0}消耗掉敌人{percent}%血量".
- Server: per-boss event log (find, each damage commit as % of max HP, kill).
- Minimal offline: `{"logs":[]}`.

## guild.checkGuildBossChallengeStatus
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.checkGuildBossChallengeStatus(cache_id, cb)` 0x1B91750 -> `baseGuildRequest`. Caller
  `V_Guild_Operate_UI.operate_battle_enter_btn_click` (0x2AE1210; only from camp/shelter maps 998/999, and only if local hp > 0,
  `totalChallengeTimes >= 1`, `bossChallengeTimes >= 1`), lambda `<operate_battle_enter_btn_click>b__37_0` (0x2AE20D8).
- Request: `cache_id`.
- Response: `ok` — `ToString().ToLower()` + `Boolean.TryParse`, so `true` or `"true"`. True -> closes panels and `goToMap(3700)` (boss fight).
- Errors: -10019 killed, -10020 daily challenges used up, -10021 boss challenges used up, -10022 invalid, -10023 escaped.
- Server: validate boss alive/not expired and counters; consume one challenge (guess: here rather than at damage commit).
- Minimal offline: `{"code":-10022,"msg":""}` (no bosses exist) or `{"ok":true}`.

## guild.commitGuildBossDamage
- Shared shapes / error handling: see `## guild.*`.
- Client: `MyHttpUtil.commitGuildBossDamage(cache_id, damage, Action cb)` 0x1B9188C -> `ServerService.request` with own Then (calls `cb()`,
  `<>c__DisplayClass95_0.<commitGuildBossDamage>b__0` 0x1B9823C) and empty Catch (`<>c.<commitGuildBossDamage>b__95_1`). Caller
  `V_Gameing_UI_Root.checkSMapBattleCoolDown` (call at 0x2B661A8, then `goToMap(999)`).
- Request: `cache_id`, `damage` = `Single.ToString()` (current culture! may contain a decimal comma on ru-RU — parse leniently).
- Response: content not read; code 0 just triggers the callback.
- Server: `remaining_hp -= damage` (clamp 0); if 0 set `kill_time`, `kill_username`, log type 2; log type 3 with `percent = damage/boss_hp*100`.
- Minimal offline: `{"ok":true}`.

# Game API protocol (client v1.070, `hero-version: 1.907`)

Confirmed 2026-12-06 from live captures (`captures/net_session_*.jsonl`, frida `tools/frida/net_logger.js`)
plus static analysis of `Request.send` / `Request.<>c__DisplayClass4_0.<send>b__0`. The original server
**was still answering** on that date.

## Transport
- `POST http://game-global-hero.leiting.com/<method>` — **plain HTTP, no TLS**. Client lib: BestHTTP (`User-Agent: BestHTTP`).
- Call chain: `MyHttpUtil.*` → `ServerService.request(method, Dictionary<string,string>)` → `Request.send(url, dict)`.
  ~100 methods in `MyHttpUtil` (login, player data, ranks, guilds, friends, mail, charge, …).

## Request
- Plaintext: `k1=v1&k2=v2&…&token=<session token>` (values via `WWW.EscapeURL`; `token` added after login).
- Body: `base64(AES-256-CBC(KEYS[k], IV, plaintext, PKCS7))`, `k = Random.Range(0,10)`.
- Headers:
  | header | value |
  |---|---|
  | `Content-Type` | `application/json` (body is actually base64 text) |
  | `hero-version` | `1.907` |
  | `hero-lang` | `en` / `ru` / … |
  | `hero-device` | `android` |
  | `herots` | unix time (s) |
  | `herot1` | `MD5("1234asdf_" + herots + "_" + body[:100])`, upper-case hex — **only the first 100 chars of the body**; a bad signature gives HTTP 404 with an empty body |
  | `herot5` | 20 random `[a-z0-9]`, **char 13 = key index `k`** |

## Response
- Body: same encoding; key index in the **response** header `herot5`, char 13.
- Client: `AESDecrypt` (no unpadding) → UTF-8 → `TrimEnd` → `WWW.UnEscapeURL` → `LitJson`.
- JSON: `{"code": 0, "data": {…, "time": <unix>}, "msg": …}`. `code != 0` handling in the client:
  `-994` session expired, `-995` account banned, `-996` logged in elsewhere, `-899` server closed, `-997`, `-999`.

## Keys (`AESEncryption.keyArr`, read from memory — static order differs from the .cctor literal order)
See `tools/hero_crypto.py` (`KEYS`, `IV = "jkljsd543serw9ou"`). `tools/hero_decode.py` turns a capture into flows.

## Methods seen so far
| method | params | response `data` |
|---|---|---|
| `game.getVersion` | `version=1.907, platform=2, server=0` | `update, id, url, time` |
| `game.getNewsPublic` | `lang` | `news[]` |
| `account.login` | `channel=leiting, lang, sdkId, platform=android, sdkToken, channelNo=310001` | `user{id}`, `access_token` (→ `token` param of later calls), `zone`, `isOpenRank`, `versionState:"open"`, `event`/`nextEvent{curWeek, seasonNo, seasonST, seasonET, seasonET_T}`, `download_last_count`, `open_level`, `open_b_level`, `auto_save_sec:180`, `open_ad`, `test_ad`, `android_ad_code[]`, `server_command`, `open_mine_status`, `open_mecha_status`, `open_christmas_status`, `material_warehouse_*`, `operate` |
| `user.mark` | `key=tut#N` (tutorial steps 1–9…), `value=1`, `token` | `ok` |
| `game.getServerTime` | `token` | `time` |
| `user.useVerifyCode` | `keys=code, code, token` | `ok:false, msg:"invalid"` for a bad code |
| `user.savePlayerData` | `keys=level, level, token` (`keys` = `\|`-separated list of the fields that follow) | `ok` |
| `user.savePlayerBigData` | `keys=playerAllDataByHand\|level`, `playerAllDataByHand=<save>`, `level`, `token` | `ok` |

| `user.mark` (more keys) | `map#chapter#<ch>_<area>`, `map#chapter_dead#<ch>_<area>`, `tut#10…16` | `ok` — analytics/progress marks |
| `user.savePlayerData` (profile) | `keys=base_info\|equip_list\|weapon_list\|item_about_list_1\|item_about_list_2\|item_about_list_3\|item_about_list\|prop_info\|pet_info\|pet_info_2\|follower_info\|bodyTool_info\|skin_info\|s_s_info\|player_skin\|kit_info\|ji_jia_list\|wing_info\|eq_break_info` + those fields | `ok` — public profile (what others see); sent after level-ups/equip changes |
| `user.savePlayerData` | `keys=BaseCityLevel, BaseCityLevel` | `ok` |
| `user.updateRank` | `rankName` (e.g. `base_city_level`), `rankValue` | `ok` |
| `user.getRank` | `rankName` (e.g. `instance_time_1_1`), `length=20` | `myRankNo` (false if unranked), `rank[]{rankValue, userid, displayName, like, nameFlag}` |
| `game.getOtherPlayerData` | `keys=userid\|base_info\|…` (profile field list), `userid` | requested profile fields of that player |

Profile field formats (from captures): `base_info = name|?|level|?|chapter,area|…` (`NULL` = no name yet),
`equip_list = <itemKey>*<yyyymmdd>^<n>|…` (7 slots, `null` = empty), `weapon_list` likewise (4 slots),
`item_about_list_N` = detailed item rolls (`*`/`#`-separated, `end` terminator), `prop_info = level|atk?|…|crit rates`.
Note: rank/profile responses contain other real players' ids and names — keep captures private.

### Cloud save format (`playerAllDataByHand`)
Records separated by `@@@`; each record `<userId>@<Key>###<value>`, e.g. `Time_For_Reg`, `Player_cur_exp`,
`Player_Hp_Food_Water` (`120|73|66`), `Player_Day_Quest_Has_Get`, `guild_shop_item_list`, `season_info`,
`Login_Reward_Next_Get_Time`, `DDD_*` (boxes, skills, rewards) … ~40 records / 4.3 KB for a level-2 guest.
Dates inside use the device culture (e.g. `06.12.2026 10:56:12` on ru-RU) — keep that in mind with the culture patch.

## Other endpoints in the client (not the game API)
- Publisher SDK "joybox" (Java side, HTTPS): `*.leiting.com`, `*.boltray(games).com`, `myip.ltgamesglobal.*`.
- Tencent Cloud SCF invoke (`scf.tencentcloudapi.com`, `ap-guangzhou`) with credentials embedded in the client
  (`Request`-unrelated helper). Third-party credentials — do not use or redistribute.

## All API methods referenced by the client (76; ✅ = captured live)

- **account** (1): ✅ `account.login`
- **game** (6): `game.getFestival`, `game.getLottery`, ✅ `game.getNewsPublic`, ✅ `game.getOtherPlayerData`, ✅ `game.getServerTime`, ✅ `game.getVersion`
- **guild** (30): `guild.applyGuild`, `guild.approveGuildApply`, `guild.cancelApplyGuild`, `guild.checkGuildBossChallengeStatus`, `guild.commitGuildBossDamage`, `guild.commitGuildChapter`, `guild.createGuild`, `guild.donate`, `guild.getGuildApply`, `guild.getGuildBigZoneRank`, `guild.getGuildBossInfo`, `guild.getGuildBossList`, `guild.getGuildBossLog`, `guild.getGuildChapterLog`, `guild.getGuildDonateLog`, `guild.getGuildList`, `guild.getGuildMembers`, `guild.getGuildSignLog`, `guild.getGuildZoneRank`, `guild.getUserGuildInfo`, `guild.impeachGuildCommander`, `guild.joinGuildQuick`, `guild.kickGuildMember`, `guild.quitGuild`, `guild.rejectGuildApply`, `guild.searchGuildBoss`, `guild.setAutoReview`, `guild.sign`, `guild.transferGuild`, `guild.updateGuildAnnouncement`
- **mine** (7): `mine.commitActivity`, `mine.commitBuff`, `mine.commitDebuff`, `mine.commitMineral`, `mine.getGuildMineInfo`, `mine.getGuildMineLog`, `mine.getGuildMineRank`
- **user** (32): `user.acceptFriendRequest`, `user.ban`, `user.claimMail`, `user.confirmWebChargeResult`, `user.deleteFriend`, `user.getClosePlayers`, `user.getEvent`, `user.getFriendList`, `user.getFriendRequestList`, `user.getNews`, `user.getNotice`, `user.getPlayerBigData`, `user.getPlayerBigDataList`, ✅ `user.getRank`, `user.getUnbilledOrderList`, `user.invitePlayer`, `user.like`, `user.likeFriend`, ✅ `user.mark`, `user.operationlog`, `user.pay`, `user.pullChargeResult`, `user.pullWebChargeResult`, `user.refuseFriendRequest`, `user.rollback`, ✅ `user.savePlayerBigData`, ✅ `user.savePlayerData`, `user.sendFriendRequest`, `user.updateOrder`, ✅ `user.updateRank`, ✅ `user.useVerifyCode`, `user.visitPlayer`

Full per-method list recovered from the client code (request keys, response JSON keys read, callers): see `docs/api_static.md` (`tools/api_static.py`).
Save download flow (captured): `user.getPlayerBigDataList` → `list[]{level, updatedat, displayName, byhand}`; `user.getPlayerBigData keys=playerAllData` → `bigdata` (same `@@@` format); `user.rollback timestamp, timerange`; `user.operationlog key=gold value=-0_0_下载存档`.

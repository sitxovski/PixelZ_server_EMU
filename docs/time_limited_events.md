# Time-limited content: events, festivals, seasons, offers — overview

Client v1.070. One page that answers "what time-limited things exist, what variants they have, who decides when they
run, and what our server must send". Details and evidence (RVAs):
- content tables: `docs/events_catalog.md` (generated from the GDE database, EN/RU names)
- timing logic in the client: `docs/api_db/notes_time_mechanics.md`
- festival / lottery payloads: `docs/api_db/notes/festival_mine.md`; login/season fields: `docs/api_db/notes/core.md`
- every API method: `docs/api_reference.md`

## Time base (applies to everything)
- Server times are **unix seconds**; the client converts with `new DateTime(1970,1,1)+s` without a timezone → UTC wall clock.
- **Daily reset = 00:00 UTC** (`MyHttpUtil.checkSkipOneDayUseTime` compares `.Date`). The clock comes from
  `user.getNotice.time` / `game.getServerTime.time`, so the server must send real UTC time.
- Weekday logic: Sun/Mon gift and graveyard use the UTC weekday; active quests and guild mine use device-local weekday.
- Client-side saved dates are device-culture strings (e.g. `06.12.2026 10:56:12` on ru-RU) — local only, never sent as data.

## Catalogue of mechanics

| # | Mechanic | Who decides the window | Variants / types | Server must |
|---|---|---|---|---|
| 1 | **Season + season pass** (赛季) | **Server**: login `event`/`nextEvent` and `user.getEvent` (`SeasonResultData`) | `curWeek`: `<0` not open · `1` "new season" · `1..7` weekly quest sets · `>7` off-season. Pass: 100 levels, free + elite track. Quests: `week 0` daily (login + 2 random, reset 00:00 UTC), weeks 1–7 (12 each). Exchange shop `reset_type`: 0 settings row, 1 daily limit, 2 per-season limit, 3 once per account | send current/next season; a change of `seasonNo` wipes pass progress. Schedule: **50-day seasons**, `ST(N)=1795564800+(N−56)·4320000`, `seasonET=ST+50d`, `seasonET_T=ST+49d` (season 1 = 2019-05-16). Ranks `season_level_<N>`, `b_floor_level_<N>` |
| 2 | **Festival** (节日活动, `V_Activity_Holiday_UI`) | **Server**: `game.getFestival` | present `title` ⇒ shown (client does NOT check dates!). Parts: `gifts` (login gifts by `"M.D"` date), `recharges` (top-up gifts by `charge_N`), `tasks` (`holiday_quest_1..20`), `shop`/`exchange` (currency `other56`/`other57`, `price_type` "4" = other57, `reset` "1" = daily limit) | omit `title` when no festival; progress resets when new `startat` > saved end. All list values are strings |
| 3 | **Lottery / auto-sell** (`V_Activity_AutoSell_UI`) | **Server**: `game.getLottery` | same parts as festival + `equipmentes` (draw pool) + `rebates` (feedback); `id` identifies the campaign | omit `title` when off; new `id` ⇒ client wipes local progress |
| 4 | **Version-update bonus** (`activity_update_*`, `V_Activity_Update_UI`) | **Server**: login `material_warehouse_start_time/end_time/id` | 21 stages `Active_Chapter_1..21`, 3 tries/day; closes for a player after all 21 | send a window + new `id` to run it again (live one expired 2020) |
| 5 | **Christmas / New Year / Halloween** decorations & NPCs | **Client hard-coded dates (2019–2021)** + login `open_christmas_status` (actually gates the wing list button) | `new_year_npc`, pumpkin pet `pet18` (Halloween), candy `other56` | keep `open_christmas_status: true`; the dated windows can only be revived by patching the client |
| 6 | **Supply packs** (`V_Pack_Sell_UI`) | Client, daily reset 00:00 UTC | groups 1–8 (7 tiers/day), group 0 = Sun/Mon gift (Sunday: 1 free item; Monday: free → 4000 coins → 60 gold). `price_type` 0 free · 1 gold · 2 coins (· 3 guild contribution) | nothing (only correct time) |
| 7 | **Weekly bonus card** (`V_Week_Bonus_UI`) | Client: starts when first opened, 7 days, restarts after all claimed | 7 groups × 7 days, bought with gold/coins | nothing |
| 8 | **Login calendar** | Client, one claim per UTC day; missed days don't break the streak | `day_reward_1..30` first cycle, then `day_reward_repeat_1..30` | nothing |
| 9 | **Newbie online rewards** | Client timers | 9 boxes: rule 1 = next box after `rule_val` s (15/20/28 min), rule 2 = next 00:00 UTC | nothing |
| 10 | **Gold quests / goals** | Client | `type` 22 = days since registration (`Time_For_Reg`), 20/21 build/visit goals, 31–33/41 charge-linked gifts | nothing |
| 11 | **Ad gift** (`V_Gift_Ad`) | Client, every 12 h, only if ads on (`open_ad`) | `gift_ad_reward_*` | `open_ad:"close"` disables |
| 12 | **Guild mine war** | Client weekday (fight Tue/Thu/Sat) + server mine API | buffs `guild_buff_1..15` | `mine.*` storage & rank (see API reference) |
| 13 | **In-app purchases / first charge** | Client + payment flow | `charge_1..6`, `charge_16`; `tip_type` 0/2/3 badges; `has_over_first_charge` | answer `user.pullChargeResult` with `ok:false` (no real payments) |
| 14 | **Server maintenance / launch window** | **Server**: login `versionState` | `open`, `sleep1` not open yet, `sleep2` test ended, `sleep3` maintenance, `close` client outdated, `sleep…` with day/hour = "opens on day D at H:00" | `open` |
| 15 | **News / mail broadcasts** | **Server**: `game.getNewsPublic`, `user.getNews` | login news list; mail = `MailInfoData` (rewards `{name,count}`) | can be used to deliver event rewards |

## What can be revived from a private server
- Fully server-driven (can schedule any time): seasons (#1), festivals (#2), lottery (#3), version-update bonus (#4),
  maintenance messages (#14), news/mail (#15).
- Client-driven, just needs correct UTC time: #6–#11.
- Hard-coded in the client (needs a client patch to bring back): Christmas/New Year/Halloween dated windows (#5).

## Open questions (marked as guesses in the notes)
`Player_Week_Bonus_About` / `season_info` fields after index 4, daily pass-quest random range, guild salary cycle,
active-quest weekday selection, festival `price_type` values other than "4", exact meaning of rank `total`.

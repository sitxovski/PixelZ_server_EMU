# Pixelz server

Python 3.13 · FastAPI/uvicorn · SQLite (WAL). Code: `server/pixelz/`. Data: `server/data/` (`pixelz.db`, `logs/*.jsonl`,
`hotupdate/`). Implements the game API exactly as reverse-engineered in `docs/protocol.md` + `docs/api_reference.md`.

## Run
```
F:\pixelz\.venv\Scripts\python -I F:\pixelz\server\run.py
```
Runs from any working directory; a missing data dir / DB is created on first start. API bodies over 64 MiB are refused
(HTTP 413, journaled as `decode_error`).
Env: `PIXELZ_PORT` (8080), `PIXELZ_HOST` (0.0.0.0), `PIXELZ_DATA` (data dir, default `server/data`; relative = to the
current dir), `PIXELZ_SITE` (landing-site mirror), `PIXELZ_ADMIN_USER` / `PIXELZ_ADMIN_PASSWORD`
(empty → generated into `data/admin_password.txt`). Admin UI: `http://<host>:8080/admin/` (HTTP Basic, CSRF on every POST,
every action audited in `admin_audit`). Pages: dashboard, request journal + "needs attention", players (account, profile, saves
with history/restore, marks, oplog, ranks, friends, mail, payments), mail & gifts, web grants, orders, gift codes, festival/lottery
editor with validation + exact preview, festive calendar & seasons, leaderboards, settings (incl. game clock/maintenance),
login news, hot update, DB browser + read-only SQL, log files, item catalog. Test: `server/tests/test_admin.py <base> <password>`.
Access from other devices: Tailscale `http://desktop-63u2m72.tailb06b19.ts.net:8080/` (Windows firewall must allow TCP 8080).
The patched client must point at this server (see `docs/client_patches.md`, Tailscale address).

**Autostart (installed 2026-12-07):** scheduled task `PixelzServer` runs `tools/server_service.cmd` hidden
(`conhost --headless`) at user logon; the runner restarts the server 5 s after any exit and logs to
`server/data/logs/service.log` (rotated to `.log.1` past ~20 MB). Install/reinstall: `tools/install_server_task.ps1`
(`-AtBoot` = start at boot as SYSTEM, needs an elevated shell; `-Remove`; `-NoStart`). Stop/start:
`Stop-ScheduledTask PixelzServer` / `Start-ScheduledTask PixelzServer` — stop it before running the server by hand
(port 8080). Note: a PowerShell runner under Task Scheduler hung before starting Python, hence the `.cmd`.

## Layout
| file | role |
|---|---|
| `pixelz/gateway.py` | `POST /<method>`: decrypt → signature → handler → encrypt; maintenance (-899), tokens (-994 expired, -996 superseded, -995 banned) |
| `pixelz/registry.py` | `@api(method, params=[...], auth=True)`, `Ctx`, `ApiError` |
| `pixelz/reqlog.py` | request journal (`requests` table + per-category JSONL in `data/logs/`) |
| `pixelz/settings.py` | every server-controlled knob (DB `settings`, defaults + descriptions in `DEFS`), game clock `now()` with `time_offset` |
| `pixelz/db.py` | SQLite, schema registry, `tx()` |
| `pixelz/handlers/core.py` | account.login, game.getVersion/getServerTime/getNewsPublic, user.getEvent, season calendar |
| `pixelz/handlers/user_data.py` | cloud saves (2 slots + history), profile columns, otherPlayerData, marks, oplog, rollback, ban reports, gift codes |
| `pixelz/handlers/ranks.py` | leaderboards (per-board direction, daily boards + lastMyRankNo), likes, visits/invites, close players |
| `pixelz/handlers/social.py` | friends, requests, daily gifts |
| `pixelz/handlers/mail.py` | mail (per-user/broadcast, i18n, rewards, reOrder), user.getNotice (daily tick, `NOTICE_EXTRA` hook) |
| `pixelz/handlers/charge.py` | orders (grant/deny/admin approval), web grants (admin gifts of gold/packages) |
| `pixelz/handlers/events.py` | festival / lottery schedules + client-rule normalizer |
| `pixelz/handlers/guild.py`, `mine.py` | guilds, guild bosses, guild mine war |
| `pixelz/admin/` | admin UI |
| `pixelz/site.py` | landing website = archived furysurvivor.com mirror (`archive/furysurvivor.com`, env `PIXELZ_SITE`), served for GET requests that are not admin/hotupdate/API |

## Request journal — categories
`ok` · `unknown_method` (no handler; answered `{"code":0,"data":{"time"}}`) · `unknown_params` (client sent keys the handler
doesn't declare) · `error` (exception + traceback; answered code -1) · `api_error` (protocol error code) · `bad_signature`
(herot1 mismatch; rejected only with `strict_signature`) · `bad_token` · `decode_error` · `non_api` (any other HTTP request).
Everything except `ok` is also appended to `data/logs/<category>.jsonl`. Requests and responses are stored decrypted.

## Adding / changing a method
1. Reverse-engineer it first (notes in `docs/api_db/notes/*.md`, regenerate `docs/api_reference.md`).
2. Add/adjust the handler with `@api("x.y", params=[...])`; return the `data` dict with the exact JSON types from the notes.
3. Add a check to `server/tests/smoke.py` (or a module test) and run it against a server instance.

## Tests
- `server/tests/smoke.py [base]` — end-to-end over the real wire protocol (login, saves, ranks, friends, codes, mail, charge…).
- `server/tests/compare_shapes.py [base]` — compares our response shapes/types with the original server's captures.
- `server/tests/test_guild.py`, `server/tests/test_admin.py` — guild/mine and admin UI.
- `server/tests/test_bots.py`, `server/tests/test_bot_profiles.py` — bot players and their generated profiles.
- Shared helpers: `server/tests/testlib.py` (base-URL parsing, cleanup). Tests clean their accounts up at the end via
  `tools/purge_test_accounts.py` **only** when the local DB (`$PIXELZ_DATA`, default `server/data`) is the one the
  tested server uses; otherwise cleanup and the direct-DB checks are skipped (`test_guild.py` aborts with code 2).
  Run a throwaway server for tests: `PIXELZ_DATA=<tmp> PIXELZ_PORT=8091 python -I server/run.py`, and run the tests
  with the same `PIXELZ_DATA`. `--keep` keeps the test accounts; `test_admin.py --destructive` also exercises
  clearing log files. `test_admin.py` restores every setting it changes.

## Moving a player from the original server
The client stores its local save under `<userId>@Key` (from login `user.id`). An account must keep its **original id**,
otherwise the game sees an empty local save and starts the tutorial again.
`tools/import_original_account.py <sdkId> <original id> --must-back-db` (player logs in once first): renumbers the account
to the original id, imports both cloud-save slots + profile columns from `captures/*.flows.jsonl`, sets the one-shot
`server_command=mustBackDb` → on the next login the client downloads `playerAllDataByHand`.
Done 2026-12-06 for `leiting_wez2jf75` → 7074451 (level 5; verified: login → getPlayerBigData 6380 chars).
Test accounts (`smoke_*`, `gt_*`, `adm_*`, `shape_cmp`) are removed by `tools/purge_test_accounts.py`, which the tests call
at the end (`--keep` to skip); it also deletes their request-journal rows and JSONL lines, so the journal
shows only real clients. Negative test checks (guild errors, "no save", `game.somethingNew`) are expected there.
`GET /` without the archived site → built-in landing page; `/admin` → `/admin/`; `/favicon.ico` → 204 (not journaled).

## Live event setup (2026-12-06)

Admin settings as checked on 2026-12-06 (game clock = real UTC + `time_offset` 10790 s ≈ +3 h, set via the admin "target time"):
- `festive_calendar` = `newyear` [1796490466, 1799341669) = 2026-12-05 17:07 → 2027-01-07 17:07 UTC, other kinds off
  (`[0,0]`). The festive Lua hotfix (`tools/hotfix/festive.lua`) uses `server > file > defaults` and compares unix seconds
  against the game clock, so this is accepted as-is: shelter/camp get the 2020-12-30 New Year look; no Christmas.
- `season` = `{anchor_no: 1, anchor_st: 1795564800}` → **season "1"** runs 2026-11-25 → 2027-01-14 (curWeek 2 on
  2026-12-06), season "2" starts 2027-01-14. Same dates as the original live season 56, only the number differs.
  The client wipes the pass whenever `seasonNo` changes (`checkSeasonReset`), and seasons 1–19 have extra GDE shop rows
  (`s_c_*`, docs/events_catalog.md §1c). Account 7074451 already logged in with season "1" (its save has default
  `season_info` `1|0|0|0|1…`, so nothing was lost). Keep counting up from here; never go back to 56.

Events added through the admin editor (POST `/admin/events/save`, editable at `/admin/events`), payload sources
`tools/events/newyear_2026_festival.json` / `newyear_2026_lottery.json`. Window 2026-12-06 00:00 → 2027-01-01 00:00 UTC
(game clock): it ends on 31 Dec because login-gift dates use the *current* year (festival_mine.md), so every gift is a
December date. Content = only GDE `ItemRoot` / `ChargeRoot` / `HolidayQuestRoot` keys; currencies follow the client
code (festival_mine.md): festival → candy `other56` (quests give it) + horn `other57`; lottery → raffle ticket `other60`,
vouchers `other61` / `other62`.

| # | kind | title | id | lists |
|---|---|---|---|---|
| 1 | festival | Новогодний фестиваль | — | 8 login gifts (12.6…12.31), 3 recharge gifts (charge_6/1/2 → horns), quests 1,2,5,6,7,10,12,13,17,20, 5 shop rows (gold/coins), 10 exchange rows (5 for candy `"4"`, 5 for horns, top = Snow Fox `pet13_0_1`) |
| 2 | lottery | Новогодняя лотерея | `ny2027` | 5 gifts (tickets), 3 recharges, 12 draw slots (jackpots #1 red lightsaber box `other49`, #7 artifact appearance coupon `other54`), 4 rebates (10/30/60/100 draws), quests 3,4,8,9,11,14,15,16,18,19, 8 exchange rows (`"6"` = other61, `"7"` = other62), 4 shop rows |

Event titles are Russian: `Init` stores `title` raw (`curHolidayActivityName`), no `LangUtil.getStr` on it was found
(tab captions and timers do use it). Where the title is displayed is not verified (guess: nowhere prominent). Verified over the wire with a throwaway `smoke_` account (purged): `game.getFestival`
and `game.getLottery` return the lists above, every DTO value a string. The admin validator warns when a lottery has a
draw pool size other than 12 (active after the next server restart).

## Bot players (`pixelz/handlers/bots.py`)
User request 2026-12-06: 100 players, always online, always accepting friend / guild requests, sending gifts.
- Ordinary `users` rows, `sdk_id` `bot_<n>`, ids from `bots_first_id` = 7000001 (below real accounts, so new-account
  ids are unaffected), created/extended/trimmed at startup (`bots_count`, `bots_seed`). Public profile in `profile`
  (generator `pixelz/bot_profiles.py`; profiles are regenerated when the generator's `VERSION` changes), entry on the
  `base_city_level` leaderboard, `bots_guilds` guilds led by bots (auto-accept).
- They show up everywhere real players do: map helper list (`user.getClosePlayers`), `game.getOtherPlayerData`,
  leaderboards, friend lists, guild list/members.
- Behaviour (wrappers around the normal handlers): always online (`last_seen` = game clock, thread every 60 s);
  friend requests to a bot are accepted at once; every bot friend sends one gift a day (`getNotice.friendLike`);
  bots send 1 friend request to every real player per `bots_friend_invite_interval` (300 s) while friends + pending <
  `friend_cap` (each bot asks a player at most once a day); `bots_guild_applicants` (2) free bots apply to a real player's guild every
  `bots_guild_apply_interval` (120 s) until members + pending applications reach the capacity (joined directly when the
  guild has auto-accept); 0..`bots_daily_visits` shelter visits a day. `bots_enabled` off = they stop acting.
- **Guild check (user request 2026-12-12):** every `bots_guild_check_interval` (600 s) `guild_turn` lets every bot of
  every guild check what it can still do today and do it through the normal handlers (same daily limits as players):
  coin + gold sign-in; 6 donations and `bots_guild_chapters` (2, the client's daily count) battles in the current guild
  chapter, spread over the day (`_due`, missed ones are caught up); guild bosses: one challenge per boss on their own,
  the others are kept to assist - `boss_assist` runs every minute and lets `bots_boss_assist` (3) bots join while a real
  player is fighting a boss (avg hit `bots_boss_hit_permille` of max HP); on mine fight days one run per check (max
  `bots_mine_runs` 2) and up to `bots_mine_buffs` 3 speed buffs per guild. Bots find up to `bots_boss_finds` (2)
  bosses a day when none is alive. In a real player's guild they stop at 10% HP and finish the boss only in its last
  `bots_boss_finish_hours` (3) hours. Bots do not use mine debuffs on other guilds. Runs in the background thread, so
  no client call is needed; guilds without bots and test accounts' applicants are skipped.
- Strongest bot = **`sitxovski`** (user request 2026-12-11, `STAR_NAME` / `_ensure_star`): picked once at startup as the
  bot with the highest level (then shelter level, then lowest id), remembered in `bot_state.star_id` (a `bots_seed` change
  does not move it), raised to the top bot level + shelter level (first bot on the `base_city_level` board) and renamed
  everywhere (account, regenerated public profile/`base_info`, name snapshots in visits / guild + boss + mine logs). Any
  other bot holding the name is renamed `Survivor<n>`; if a real player owns the name, the bot keeps its own (log line).
  Applies on the next server start.
- Guesses: base city level ≈ level/4.3 (`base_city_of`). Test: `server/tests/test_bots.py`.

# Official website findings (furysurvivor.com / furysurvivor.com.tw)

Source: Wayback Machine mirror built 2026-12-06 — `archive/furysurvivor.com/` (git-ignored; see its
`REPORT.md`, `MANIFEST.json`, raw CDX in `cdx/`). Tool: `tools/wayback_mirror.py`.
The folder is also the landing website of our server (web root; EN at `/`, TW at `/tw/`, old versions at `/versions/`).
Every fact below cites the archived file (path relative to that root) and capture timestamp.

## Summary for the private server

The site was a **launch/marketing landing page only**. It never published patch notes, event or
festival announcements, season schedules, maintenance notices, gift/redeem codes or APK/OBB downloads.
Nothing on it helps schedule time-limited events — the only game-data facts are the
**pre-registration milestone rewards** and launch dates below. For events keep using the client data
(`docs/time_limited_events.md`, `docs/events_catalog.md`).

## Sites and operators

| Site | Language | Operator in footer | Status |
|---|---|---|---|
| `furysurvivor.com` (+`www.`) | English | "Copyright© 2018-2019 LEITING GAMES" | last good capture 2025-07-19; HTTP 522 from 2026-02-21 |
| `furysurvivor.com.tw` (+`www.`) | Traditional Chinese, title 《末日希望》 | "LEITING GAMES" (May 2019), then "Copyright©2018-2022 RIVER GAMES" | still 200 on 2026-07-21 |

- Same page template on both (author meta `wucj`, JS header `wuchangjiang … 2019-03-20`).
- Store links (all versions): App Store `id1440734361`, Google Play `com.mrxw.android.ltgames` (= our client package).
- Recharge → `https://pay.ltgamesglobal.com/?lang=en` / `?lang=zh` (generic Leiting payment portal).
- Publisher CDN: `static.leiting.com` (2019–2022) → `acts.ltgamesglobal.com` (2023+).
- Community: Facebook `FurysurvivorPixelZ` (EN) / `FurySurvivorTW` (TW), FB groups 460874884442936 (EN) and
  238079837127686 (TW), Discord `discord.gg/S5gnAgp` (news/1, 2019) / `discord.gg/rqBDvEK` (home, 2025),
  Reddit `r/furysurvivorpixelz`, YouTube channel `UCpJL0LpI78BgFxziWGEXJjA`, Bahamut forum `bsn=35753` (TW).
- In-game support path mentioned on `/support`: Account Center → Customer Service (pause button, top right).
- Business contacts on `/contact` are `@g-bits.com` addresses (G-bits = Leiting's parent).

## Launch timeline

| Date | Fact | Source |
|---|---|---|
| 2019-04-26 15:12 | "Fury Survivor Dev. Story" posted | `news/2/index.html` |
| 2019-04-29 20:07 | "Let's Party" intro post; invitation slogan "SEARCH, COLLECT, SLASH!" | `news/1/index.html` |
| 2019-05-04/05 | Pre-registration live: 44 671 (TW) / 49 888 (EN) "survivors gathered in refuge" | `versions/index/20190505065147.html`, `tw/versions/index/…` |
| 2019-05-25 | EN counter 273 566 | `versions/index/20190525235531.html` |
| 2019-05-28 16:35 | TW: pre-registration passed 100 000; announces new modes (see below) | `tw/news/4/index.html` |
| 2019-06-05 12:00 | Launch countdown target ("Zombie Hoard is Coming in …") | `data-time` in `versions/index/20190505065147.html` |
| by 2019-06-23 | Pre-registration UI gone; "Download now" | `versions/index/20191209200148.html` (first seen 20190623) |

## Pre-registration milestone rewards (game data)

From `static/client/pc/en/images/reach.png` (EN) and `tw/static/client/pc/tw/images/reach.png` (identical tiers),
under the header "SPECIAL GIFT — Prepared Survivor / Reward" (`award.png`):

| Pre-registered survivors | Rewards (EN) | Rewards (TW) |
|---|---|---|
| 50 000 | Bandage ×10, Wood ×30 | 簡易繃帶*10、木材*30 |
| 100 000 | Chips ×10, Soda ×10 | 洋芋片*10、可樂*10 |
| 150 000 | Rifle Ammo ×400, Cryo-unit ×1 | 步槍子彈*400、冰凍裝置*1 |
| 200 000 | 5-min Accelerator ×5, Stone ×30 | 加速器5分鐘*5、石塊*30 |
| 250 000 | Common Pet Box ×1, R&D Boost ×5 | 寵物箱*1、研發加速器*5 |
| 300 000 | Advanced Equipment Box ×1, Advanced Weapon Box ×1 | 高級裝備箱*1、高級武器箱*1 |

The page also had an "Earn X2" share mechanic ("Hop in" button, `car_award1/2.png` sprites) — its logic was in
`appointment.js`, which was never archived. **Guess:** these rewards were delivered by in-game mail at launch;
mapping item names to GDE keys is still to do if we want to offer a "pre-registration gift" on our server.

## Game content announced on the site

- TW news/4 (2019-05-28): story chapters "open up to chapter 19" at launch; new modes
  無盡深淵 (Endless Abyss — dungeon floors with traps, deeper = better rewards),
  討伐屍海 (Zombie-sea crusade — surrounded, fast respawns), 極限挑戰 (Extreme Challenge — run ahead of
  a closing poison fog to the end of the block).
- EN news/1 (2019-04-29): features "Find Family in Apocalypse", "Zombie Slaughter Party",
  "Scavenge Supplies & Weapons", "Build Viable System" (camp: food, water, wood, crafts, refuge).
- EN/TW news/2: developer story — solo dev "Kit", then "Evil Rabbit" studio (5 people, with Leo Xu);
  zombies mentioned: crab, wild boar, corpse-flower; a hidden maze in a cave.
- Home dialogue lines / weapons: "Electronic Knife" / "Electronic Bat" (data-role 1/2).

## Media worth reusing (all in the mirror)

- Trailers: `static/client/common/video/en/video.mp4` (47.5 MB), `tw/static/client/common/video/tw/video.mp4` (49.4 MB).
- Site BGM: `static/client/common/sequence/bgm.mp3` (1.5 MB).
- 5 promo screenshots: `static/upload/commonality/20190429/*.jpg`.
- Pixel sprites of characters, zombies, buildings: `static/client/common/sequence/*.png`; logo/icon `static/client/pc/en/images/`.

## Not found anywhere on the site

Gift/redeem codes, patch notes, event/festival/season announcements, maintenance or shutdown (EOL) notices,
APK/OBB files. `/features` was a placeholder ("2222") on every capture; the news list never had more than 3 posts.

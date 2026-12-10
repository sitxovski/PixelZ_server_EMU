<div align="center">

# 🧟 PixelZ Server EMU

**A private server and client patch kit that keeps _Pixelz: Fury Survivor_ playable after its official shutdown**

**English** · [Русский](README_RU.md)

![Game](https://img.shields.io/badge/game-Fury%20Survivor%3A%20Pixel%20Z%20v1.070-orange)
![Platform](https://img.shields.io/badge/client-Android%20arm64-3DDC84?logo=android&logoColor=white)
![Server](https://img.shields.io/badge/server-Python%203.13%20%C2%B7%20FastAPI%20%C2%B7%20SQLite-3776AB?logo=python&logoColor=white)
![Host](https://img.shields.io/badge/host-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![Status](https://img.shields.io/badge/status-playable-brightgreen)

</div>

<div align="center">

## 📥 [DOWNLOAD THE READY-TO-PLAY PACK — Yandex Disk](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g)

### [`PixelzPortable.zip`](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) · 1.8 GB · Windows 10/11 + Android arm64

**Game + server in one archive. Nothing to install on the PC — unpack, set the address, play.**

</div>

> [!IMPORTANT]
> **What the archive contains**
>
> | Folder / file | What it is |
> |---|---|
> | `apk\` | 🎮 **The game itself** — patched _Fury Survivor_ v1.070, 4 split APKs (install all 4 together) |
> | `server\` | 🖥️ The game server with admin panel and 100 bots (empty database — your account is created on first login) |
> | `python\` | 🐍 Portable Python 3.13 with all server libraries — no installation needed |
> | `set_server_address.cmd` | 📍 Writes your PC's address into the APK and re-signs it |
> | `start_server.cmd` · `autostart_on.cmd` / `autostart_off.cmd` | ▶️ Run the server in a window / as a hidden background task at logon |
> | `firewall_allow.cmd` | 🔓 Opens the server port in Windows Firewall |
> | `install_apk.cmd` + `tools\adb\` | 📱 Installs the game on a phone over USB (adb included) |
> | `settings.cmd` | ⚙️ Port and admin login |
> | `keys\` | 🔑 The APK signing key (needed to change the address and to update the installed game) |
> | `README.md` / `README_RU.md` | 📖 Step-by-step guide: PC setup, network, APK address, 3 ways to install, troubleshooting |
>
> SHA-256: `86ec81e1fa578573d858ddf96455a098d152d73101debcb84a8948bedef7f2ec`

---

## ✨ What it is

_Pixelz: Fury Survivor_ (Unity IL2CPP + xLua, publisher SDK "joybox") stopped working when its servers were shut
down. This project rebuilds the game server from the client's own code and traffic captures and patches the client
**statically** (re-signed APKs, no root, no runtime injection) so it talks to your own server.

| | |
|---|---|
| 🖥️ **Full game server** | All 76 API methods of the original protocol (AES-256-CBC over HTTP): accounts, cloud saves, leaderboards, friends, gifts, mail, guilds, guild boss & mine, shop/charge, events, gift codes |
| 🛠️ **Admin panel** | Players, saves with history & restore, mail & gifts, gift codes, festival / lottery editor, festive calendar & seasons, leaderboards, settings & game clock, login news, hot updates, request journal, DB browser |
| 🤖 **100 bot players** | Always online: helpers on the map, accept friend requests, send daily gifts, run guilds and apply to yours |
| 📱 **Patched client** | Server redirect, offline login (SDK bypass), tutorial soft-lock fix for comma-decimal locales, free IAP & instant ad rewards, 60/90/120 FPS, camera distance up to 500 %, seasonal events from the server calendar |
| 📦 **Portable pack** | One zip for Windows: APKs + server + portable Python + a tool that writes your server address into the APK and re-signs it (pure Python, no Java) |

## 🚀 Quick start (portable pack)

The pack contains a step-by-step guide in English and Russian. In short:

1. [Download `PixelzPortable.zip`](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) and unpack it anywhere on a Windows PC.
2. `set_server_address.cmd` → pick the PC's address the phone can reach (LAN or [Tailscale](https://tailscale.com/)).
3. `firewall_allow.cmd`, then `start_server.cmd` (or `autostart_on.cmd` for a background service).
4. Install the 4 APKs together: `install_apk.cmd` over USB, or the SAI app on the phone.
5. Play — the game logs in automatically, the server creates your account.

Full guide: [`tools/pack/files/README.md`](tools/pack/files/README.md).

> APKs, game assets and signing keys are **not** in this repository — get the ready pack from
> [Yandex Disk](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) or build it from your own copy of the game (see below).

## 🧩 Repository layout

```
server/            game server (FastAPI + SQLite), admin UI, bots, end-to-end tests
tools/             client patch pipeline, Lua hotfixes, RE helpers, frida test scripts
tools/pack/        portable pack builder, APK v2 signer, set_server_address tool, pack README (EN/RU)
docs/              protocol, API reference, client patches, server and pack notes
```

| Doc | Contents |
|---|---|
| [`docs/protocol.md`](docs/protocol.md) | Wire protocol and crypto |
| [`docs/api_reference.md`](docs/api_reference.md) | All 76 API methods |
| [`docs/client_patches.md`](docs/client_patches.md) | Every static client patch, how and where |
| [`docs/server.md`](docs/server.md) | Running the server, layout, journal, bots, tests |
| [`docs/portable_pack.md`](docs/portable_pack.md) | How the pack and the APK address tool work |
| [`docs/time_limited_events.md`](docs/time_limited_events.md) | Seasons, festivals, lottery, festive calendar |

## 🔧 Building from source

Requirements: Windows, Python 3.13, Java 21 (for apktool/apksigner), your own copy of the game's split APKs in
`original/apk/`, apktool/zipalign/apksigner (paths in `tools/build_patched_apks.py`).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r server\requirements.txt cryptography
# patched, re-signed APK set (needs a keystore in keys/)
.venv\Scripts\python -I tools\build_client.py --server http://<your-host>:8080/
# run the server
.venv\Scripts\python -I server\run.py
# portable pack -> dist\PixelzPortable(.zip)
.venv\Scripts\python -I tools\pack\build_portable.py --zip
```

Tests run against a throwaway server: see [`docs/server.md` → Tests](docs/server.md#tests).

## ⚖️ Legal

Non-commercial preservation project for a game whose official service has ended. _Pixelz: Fury Survivor_ and its
assets belong to their respective owners; this repository contains no game binaries or assets. Use it only with a
copy of the game you are entitled to.

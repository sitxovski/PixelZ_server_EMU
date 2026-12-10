# Pixelz: Fury Survivor — portable private server pack

Русская версия: [README_RU.md](README_RU.md)

This pack keeps **Pixelz: Fury Survivor** (Android, v1.070) playable after the official servers were shut down.
It contains a patched game client (APK) and a self-contained game server for Windows. Nothing has to be installed
on the PC: Python and every library the server needs are inside the pack.

**Contents of this guide**

1. [What is inside](#1-what-is-inside)
2. [Requirements](#2-requirements)
3. [Installing the server on the PC](#3-installing-the-server-on-the-pc)
4. [Setting the server address in the APK](#4-setting-the-server-address-in-the-apk)
5. [Installing the game on the phone](#5-installing-the-game-on-the-phone)
6. [First launch and checks](#6-first-launch-and-checks)
7. [Everyday use, updates, backups](#7-everyday-use-updates-backups)
8. [What the patched client changes](#8-what-the-patched-client-changes)
9. [Admin panel and server features](#9-admin-panel-and-server-features)
10. [Troubleshooting](#10-troubleshooting)
11. [About the signing key](#11-about-the-signing-key) · [Legal](#legal)

---

## 1. What is inside

| Path | What it is |
|---|---|
| `apk\` | The patched game: **4 split APKs that must be installed together**. `apk\SERVER_ADDRESS.txt` shows the server they connect to |
| `set_server_address.cmd` | Writes your server address into the APKs (section 4) |
| `start_server.cmd` | Starts the game server in a console window |
| `autostart_on.cmd` / `autostart_off.cmd` | Runs the server hidden in the background at every Windows logon / removes that |
| `firewall_allow.cmd` | Opens the server port in Windows Firewall (asks for administrator rights) |
| `install_apk.cmd` | Installs the APKs on a phone connected by USB (adb is included) |
| `settings.cmd` | Server port (default **8080**) and optional fixed admin login |
| `server\` | The server program. Its database, logs and admin password are created in `server\data\` on first start |
| `python\` | Portable Python 3.13 with the server's libraries (do not move files out of it) |
| `tools\` | Helper scripts used by the `.cmd` files, adb, the APK signer |
| `keys\` | The key the APKs are signed with (needed by `set_server_address.cmd`, see section 11) |

The 4 APK files:

| File | Contents |
|---|---|
| `base.apk` | The app itself (Java code, manifest) |
| `split_config.arm64_v8a.apk` | Native game code for 64-bit ARM phones |
| `split_UnityDataAssetPack.apk` | Game data (~1.7 GB) |
| `split_UnityStreamingAssetsPack.apk` | Scripts and the **server address** (the only file `set_server_address.cmd` changes) |

## 2. Requirements

**PC**
- Windows 10 or 11, 64-bit; about 2.5 GB free disk space (plus the zip, if you keep it).
- Must be switched on while you play — the game cannot work without the server.

**Phone**
- Android 7.1 or newer with a **64-bit ARM** processor (`arm64-v8a`; nearly every phone since 2017).
  To check: an app such as *CPU-Z* or *Droid Hardware Info* shows the "Instruction set"/"ABI".
- About 4 GB free space during installation (≈2 GB afterwards).

**Network** — the phone must be able to reach the PC:
- **Same Wi-Fi / home network** (simplest). Guest Wi-Fi networks often block devices from seeing each other — use the
  main network.
- **Anywhere (mobile data, other Wi-Fi):** install [Tailscale](https://tailscale.com/download) (free private VPN) on
  the PC and on the phone and sign in with the same account on both. The PC then gets an address `100.x.y.z` and a
  name like `my-pc.tailnet-name.ts.net` that the phone can reach from anywhere. Do **not** open the port to the
  internet through your router instead (see section 9).

## 3. Installing the server on the PC

1. **Unpack the zip.** Right-click `PixelzPortable.zip` → *Extract All…* and choose a folder you can write into,
   e.g. `C:\PixelzServer` or `D:\Games\PixelzServer`. Avoid `C:\Program Files` and similar protected folders: the
   server keeps its database next to itself. A path without exotic characters is safest.
   If Windows shows a *"Windows protected your PC"* (SmartScreen) window when you start a `.cmd` file, click
   *More info → Run anyway*; to avoid it for every file, before extracting right-click the zip → *Properties* → tick
   *Unblock* → OK.
2. **Find the PC's address** the phone will use:
   - Same Wi-Fi: open *Command Prompt*, run `ipconfig`, and look for *IPv4 Address* under your Wi-Fi or Ethernet
     adapter — usually `192.168.x.y` or `10.x.y.z`. (`set_server_address.cmd` also lists the addresses for you.)
   - Tailscale: the `100.x.y.z` address or the `….ts.net` name shown in the Tailscale app.
   - Recommended: make the address permanent — in your router's settings add a *DHCP reservation* (static lease)
     for the PC. Otherwise the router may give the PC another address some day and the game would stop connecting
     (fix: section 7). Tailscale addresses never change.
3. **Open the firewall:** double-click `firewall_allow.cmd` and click *Yes* in the administrator prompt. It adds an
   inbound rule "Pixelz server" for TCP port 8080 (or the port from `settings.cmd`). Without it other devices
   cannot connect even though the PC itself can.
4. **Start the server**, one of:
   - `start_server.cmd` — runs in a console window; the server works while the window is open. The first start
     takes up to a minute (it creates the database and 100 bot players). Ready when you see
     `Uvicorn running on http://0.0.0.0:8080`.
   - `autostart_on.cmd` — installs the background task "PixelzServer": starts now, hidden, and again at every logon;
     restarts the server automatically if it crashes. Log: `server\data\logs\service.log`. Remove with
     `autostart_off.cmd`. To start at boot (before anyone logs on), run `autostart_on.cmd -AtBoot` from an
     administrator Command Prompt. Use either this or `start_server.cmd`, not both at once (same port).
5. **Check it:** open <http://localhost:8080/> in a browser on the PC — a page should appear. The admin panel is at
   <http://localhost:8080/admin/>; user `admin`, password in `server\data\admin_password.txt` (created on first
   start).

## 4. Setting the server address in the APK

The game does not search for servers — the address is written inside the APK. **Do this before installing**, and
again whenever the PC's address changes.

1. Double-click `set_server_address.cmd`. It shows the current address and a numbered list of this PC's addresses,
   for example:
   ```
   Current address: http://old-address:8080/
     1) 100.101.102.103  Tailscale / VPN
     2) 192.168.1.20     LAN (may also be a virtual adapter: VirtualBox, Hyper-V, VPN...)
   > 2
   Done: the APK set now points at http://192.168.1.20:8080/
   ```
   Type the number of the address the phone can reach, or type an address yourself:

   | You type | Result |
   |---|---|
   | `192.168.1.20` | `http://192.168.1.20:8080/` (port 8080 is added) |
   | `192.168.1.20:9000` | `http://192.168.1.20:9000/` (for a changed port) |
   | `my-pc.tailnet-name.ts.net` | `http://my-pc.tailnet-name.ts.net:8080/` |
   | `http://host:8080/` | used as is |

   `localhost`/`127.0.0.1` are refused: on the phone they would mean the phone itself.
   Addresses of virtual adapters (VirtualBox `192.168.56.x`, Hyper-V/WSL `172.x`, VPN clients) appear in the list
   too — pick the one of your real Wi-Fi/Ethernet adapter (the one `ipconfig` shows under *Wireless LAN adapter
   Wi-Fi* or *Ethernet adapter*).
2. Command-line use (no questions): `set_server_address.cmd 192.168.1.20`. Show only: `set_server_address.cmd --show`.
3. What happens: the tool rewrites `apk\split_UnityStreamingAssetsPack.apk` with a new `BuildSet.txt` and re-signs
   it with the pack key (takes a few seconds), then updates `apk\SERVER_ADDRESS.txt`. The other three APKs stay
   untouched, so you can copy just this one file to the phone next time.
4. Before installing, test from the phone: open `http://<the address>:8080/` in the phone's browser. If the page
   opens, the game will connect. If not, fix the network first (section 10).

## 5. Installing the game on the phone

**Before you start**
- If the original game from Google Play (or another build) is installed, **uninstall it first** — the patched APKs
  are signed with a different key, so Android refuses to install them on top (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`).
  Progress of the original online game lived on the closed official server and cannot be carried over.
- Re-installing or updating a build **from this pack** (for example after changing the address) keeps the game's
  local data; your progress is stored on your server anyway.
- A single APK cannot be installed by tapping it — the 4 parts must be installed in one go by one of the methods
  below.

### Method A — USB cable and the PC (adb, included)

1. On the phone enable developer options: *Settings → About phone* → tap *Build number* 7 times (on Xiaomi:
   *MIUI version*; on Samsung: *Software information → Build number*) until it says "You are now a developer".
2. *Settings → System → Developer options* (Samsung/Xiaomi: at the end of the Settings list) → turn on
   **USB debugging**. On Xiaomi also turn on *Install via USB* (needs a Mi account and SIM).
3. Connect the phone with a USB data cable. If asked, choose "File transfer" mode.
4. Double-click `install_apk.cmd`. The phone shows *"Allow USB debugging?"* with the PC's key fingerprint — tick
   *Always allow from this computer* and tap *Allow*. If the window shows the device as `unauthorized`, close it,
   accept the prompt on the phone and run `install_apk.cmd` again.
5. Installation copies about 1.8 GB and takes 2–10 minutes. Success ends with `Success` / `Installed.`; some phones
   additionally ask on screen to confirm the installation.
6. If the device list is empty: try another cable/port (charge-only cables don't carry data), and on older Windows
   install your phone maker's USB driver (Samsung, Xiaomi…) or the
   [Google USB Driver](https://developer.android.com/studio/run/win-usb).
7. Wireless (Android 11+, no cable): *Developer options → Wireless debugging → Pair device with pairing code*, then
   in a Command Prompt in the pack folder: `tools\adb\adb pair <ip:pair-port>` (enter the code),
   `tools\adb\adb connect <ip:port>`, then run `install_apk.cmd`.

### Method B — on the phone only, with SAI (Split APKs Installer)

1. Install **SAI** (*Split APKs Installer*, by Aefyr) from Google Play or F-Droid.
2. Copy the whole `apk` folder (4 files) to the phone: USB file transfer to *Download*, a microSD card, or a cloud
   drive (download all 4 files to the phone).
3. Open SAI → *Install APKs* → choose *Internal file picker* (or the system picker) → navigate to the folder →
   select **all four** `.apk` files → *Select* → *Install*.
4. When Android asks, allow SAI to *Install unknown apps* (Settings opens: turn the switch on, go back) and confirm
   the installation.
5. Other split-APK installers work the same way (e.g. *APKMirror Installer*, *Split APKs Installer* forks,
   `pm install-create` via a root shell) — the key is selecting all four files together.

### Method C — another PC with Android tools
Any adb (Android SDK platform-tools) works:
`adb install-multiple -r base.apk split_config.arm64_v8a.apk split_UnityDataAssetPack.apk split_UnityStreamingAssetsPack.apk`

## 6. First launch and checks

1. Make sure the server is running (section 3) and the phone is on the right network (or Tailscale is connected on
   the phone).
2. Start *Fury Survivor*. The publisher's login screen is skipped: the game logs in automatically with an offline
   guest account and the server creates your player on the first connection. Android may ask about notifications or
   other permissions — any answer is fine.
3. In `start_server.cmd`'s window (or the admin panel → *Request journal*) you should see requests such as
   `account.login` and `user.mark` from the phone's address. In the admin panel → *Players* your new player appears.
4. If the game stays on the loading screen or shows a network error, see section 10.

## 7. Everyday use, updates, backups

- **Start order:** server first (or use autostart), then the game.
- **The PC's address changed** (game no longer connects, but `http://localhost:8080/` works on the PC): run
  `set_server_address.cmd` with the new address and install the APKs again (method A, or with SAI copy just the new
  `split_UnityStreamingAssetsPack.apk` plus the three old files). Progress is kept.
- **Backups:** stop the server (close the window or `autostart_off.cmd`) and copy the `server\data` folder. To
  restore, put it back while the server is stopped.
- **Moving to another PC:** copy the whole pack folder (including `server\data`), run `firewall_allow.cmd` there,
  start the server and, if the address differs, run `set_server_address.cmd` and reinstall.
- **Changing the port:** edit `settings.cmd` (`set PIXELZ_PORT=…`), run `firewall_allow.cmd` again, then
  `set_server_address.cmd <address>:<port>` and reinstall the APKs.
- **Several phones** can play on one server: install the same APKs on each; every phone gets its own account.

## 8. What the patched client changes

- Connects to your server instead of the closed official one; the publisher's login SDK is bypassed.
- Fixes the tutorial soft-lock on phones with a comma decimal separator (e.g. Russian/German locale).
- All in-app purchases are free and always succeed; every "watch an ad" reward is granted instantly (can be switched
  off in the admin panel → Settings: `free_iap`, `free_ads`).
- Frame-rate options in the pause menu are 60 / 90 / 120 FPS instead of 30 / 35 / 40.
- New "Camera, %" button in the pause menu (advanced settings): camera distance 100–500 %, kept during skills.
- Seasonal events (Christmas, New Year, Halloween…) follow the server's calendar instead of hard-coded old dates.

## 9. Admin panel and server features

- Admin panel: `http://localhost:8080/admin/` (from other devices: `http://<address>:8080/admin/`), user `admin`,
  password in `server\data\admin_password.txt`; set your own in `settings.cmd` (`PIXELZ_ADMIN_USER`,
  `PIXELZ_ADMIN_PASSWORD`, remove the `@rem`). It manages players, saves (history and restore), mail and gifts,
  gift codes, events (festival, lottery, seasons, festive calendar), leaderboards, settings (incl. the game clock),
  login news and hot updates, and has a request journal and a read-only database browser.
- 100 computer-controlled players ("bots") are always online: they appear as helpers, accept friend requests, send
  daily gifts, run their own guilds and apply to yours.
- **Security:** do not expose the port directly to the internet (router port forwarding): the game protocol has no
  real authentication and the admin panel uses plain HTTP. For remote play use a private VPN such as Tailscale.

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| Game stays on the loading/login screen | The phone cannot reach the server. Open `http://<address>:8080/` in the phone's browser. Check: the server runs; `firewall_allow.cmd` was run; both devices are on the same (non-guest) network or Tailscale is on; `apk\SERVER_ADDRESS.txt` matches the PC's current address (`ipconfig`); third-party antivirus firewalls also need port 8080 allowed |
| The page opens on the PC but not on the phone | Firewall or network isolation (see above). Also try the other addresses `set_server_address.cmd` lists |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | Another build of the game (e.g. the store version) is installed — uninstall it first |
| `INSTALL_FAILED_NO_MATCHING_ABIS` | The phone is not 64-bit ARM; this build only contains arm64 code |
| `INSTALL_FAILED_INSUFFICIENT_STORAGE` | Free at least 4 GB on the phone |
| `INSTALL_FAILED_USER_RESTRICTED` (Xiaomi) | Turn on *Install via USB* in Developer options |
| Tapping one APK: "App not installed" / "There was a problem parsing the package" | Install all four APKs together (method A or B) |
| `install_apk.cmd`: no devices / `unauthorized` | Accept the USB debugging prompt on the phone; use a data cable; install the USB driver (section 5A) |
| `start_server.cmd` says the port is in use (`error while attempting to bind`) | Another program or the autostart task already uses the port. Stop it (`autostart_off.cmd`) or change the port |
| Antivirus deletes/blocks `python.exe` or `adb.exe` | False positive for portable tools; add the pack folder to the antivirus exclusions |
| Need logs | Console window of `start_server.cmd`, or `server\data\logs\service.log` with autostart; admin panel → Request journal |

## 11. About the signing key

`keys\signing_key.pem` is the private key of this pack's APK signature. `set_server_address.cmd` needs it to
re-sign the APK. Keep it with the pack: APKs signed with another key cannot update an existing install (you would
have to uninstall the game first). Anyone who has it can sign APKs that update this build of the game — share the
pack only with people you trust with that.

## Legal

This is a non-commercial preservation project for a game whose official service has ended. The game and its
assets belong to their respective owners. Use it only with a copy of the game you are entitled to.

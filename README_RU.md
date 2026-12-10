<div align="center">

# 🧟 PixelZ Server EMU

**Частный сервер и набор патчей клиента, чтобы в _Pixelz: Fury Survivor_ можно было играть после закрытия**

[English](README.md) · **Русский**

![Игра](https://img.shields.io/badge/game-Fury%20Survivor%3A%20Pixel%20Z%20v1.070-orange)
![Платформа](https://img.shields.io/badge/client-Android%20arm64-3DDC84?logo=android&logoColor=white)
![Сервер](https://img.shields.io/badge/server-Python%203.13%20%C2%B7%20FastAPI%20%C2%B7%20SQLite-3776AB?logo=python&logoColor=white)
![ПК](https://img.shields.io/badge/host-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![Статус](https://img.shields.io/badge/status-playable-brightgreen)

</div>

<div align="center">

## 📥 [СКАЧАТЬ ГОТОВЫЙ ПАКЕТ — Яндекс Диск](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g)

### [`PixelzPortable.zip`](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) · 1,8 ГБ · Windows 10/11 + Android arm64

**Игра и сервер в одном архиве. На ПК ничего устанавливать не нужно — распакуйте, задайте адрес, играйте.**

</div>

> [!IMPORTANT]
> **Что внутри архива**
>
> | Папка / файл | Что это |
> |---|---|
> | `apk\` | 🎮 **Сама игра** — изменённая _Fury Survivor_ v1.070, 4 части APK (ставятся все 4 вместе) |
> | `server\` | 🖥️ Игровой сервер с админкой и 100 ботами (база пустая — аккаунт создаётся при первом входе) |
> | `python\` | 🐍 Портативный Python 3.13 со всеми библиотеками сервера — устанавливать ничего не нужно |
> | `set_server_address.cmd` | 📍 Записывает адрес вашего ПК в APK и заново его подписывает |
> | `start_server.cmd` · `autostart_on.cmd` / `autostart_off.cmd` | ▶️ Запуск сервера в окне / скрытой фоновой задачей при входе в Windows |
> | `firewall_allow.cmd` | 🔓 Открывает порт сервера в брандмауэре Windows |
> | `install_apk.cmd` + `tools\adb\` | 📱 Ставит игру на телефон по USB (adb в комплекте) |
> | `settings.cmd` | ⚙️ Порт и логин администратора |
> | `keys\` | 🔑 Ключ подписи APK (нужен для смены адреса и обновления установленной игры) |
> | `README.md` / `README_RU.md` | 📖 Пошаговая инструкция: настройка ПК и сети, адрес в APK, 3 способа установки, решение проблем |
>
> SHA-256: `86ec81e1fa578573d858ddf96455a098d152d73101debcb84a8948bedef7f2ec`

---

## ✨ Что это

_Pixelz: Fury Survivor_ (Unity IL2CPP + xLua, SDK издателя «joybox») перестала работать после отключения серверов.
Проект воссоздаёт игровой сервер по коду самого клиента и записям трафика и патчит клиент **статически**
(пересобранные и заново подписанные APK, без root и без внедрения во время работы), чтобы он подключался к вашему
серверу.

| | |
|---|---|
| 🖥️ **Полноценный сервер** | Все 76 методов API оригинального протокола (AES-256-CBC поверх HTTP): аккаунты, облачные сохранения, рейтинги, друзья, подарки, почта, гильдии, босс и шахта гильдии, магазин, события, подарочные коды |
| 🛠️ **Админка** | Игроки, сохранения с историей и восстановлением, почта и подарки, подарочные коды, редактор фестиваля и лотереи, праздничный календарь и сезоны, рейтинги, настройки и игровые часы, новости, hot update, журнал запросов, просмотр базы |
| 🤖 **100 ботов** | Всегда онлайн: помощники на карте, принимают заявки в друзья, шлют ежедневные подарки, ведут гильдии и подают заявки в вашу |
| 📱 **Изменённый клиент** | Перенаправление на ваш сервер, офлайн-вход (обход SDK), исправление зависания обучения при запятой в числах, бесплатные покупки и мгновенные награды за рекламу, 60/90/120 FPS, отдаление камеры до 500 %, сезонные события по календарю сервера |
| 📦 **Портативный пакет** | Один zip для Windows: APK + сервер + портативный Python + инструмент, который записывает адрес сервера в APK и заново подписывает его (чистый Python, без Java) |

## 🚀 Быстрый старт (портативный пакет)

В пакете есть подробная инструкция на русском и английском. Кратко:

1. [Скачайте `PixelzPortable.zip`](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) и распакуйте в любую папку на ПК с Windows.
2. `set_server_address.cmd` → выберите адрес ПК, доступный телефону (локальная сеть или [Tailscale](https://tailscale.com/)).
3. `firewall_allow.cmd`, затем `start_server.cmd` (или `autostart_on.cmd` — фоновая служба).
4. Установите 4 APK вместе: `install_apk.cmd` по USB или приложением SAI на телефоне.
5. Играйте — игра входит сама, сервер создаёт ваш аккаунт.

Полная инструкция: [`tools/pack/files/README_RU.md`](tools/pack/files/README_RU.md).

> APK, ресурсов игры и ключей подписи в репозитории **нет** — возьмите готовый пакет на
> [Яндекс Диске](https://disk.yandex.ru/d/lBZyWmJ0pl_c6g) или соберите его из своей копии игры (см. ниже).

## 🧩 Структура репозитория

```
server/            игровой сервер (FastAPI + SQLite), админка, боты, сквозные тесты
tools/             сборка патченного клиента, Lua-хотфиксы, инструменты реверса, тестовые скрипты frida
tools/pack/        сборщик пакета, подписчик APK v2, инструмент set_server_address, README пакета (EN/RU)
docs/              протокол, справочник API, патчи клиента, заметки о сервере и пакете (на английском)
```

| Документ | Содержание |
|---|---|
| [`docs/protocol.md`](docs/protocol.md) | Протокол и шифрование |
| [`docs/api_reference.md`](docs/api_reference.md) | Все 76 методов API |
| [`docs/client_patches.md`](docs/client_patches.md) | Все статические патчи клиента: что и где |
| [`docs/server.md`](docs/server.md) | Запуск сервера, устройство, журнал, боты, тесты |
| [`docs/portable_pack.md`](docs/portable_pack.md) | Как устроены пакет и инструмент смены адреса |
| [`docs/time_limited_events.md`](docs/time_limited_events.md) | Сезоны, фестивали, лотерея, праздничный календарь |

## 🔧 Сборка из исходников

Нужно: Windows, Python 3.13, Java 21 (для apktool/apksigner), ваша копия split-APK игры в `original/apk/`,
apktool/zipalign/apksigner (пути — в `tools/build_patched_apks.py`).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r server\requirements.txt cryptography
# пропатченный и подписанный набор APK (нужно хранилище ключей в keys/)
.venv\Scripts\python -I tools\build_client.py --server http://<ваш-хост>:8080/
# запуск сервера
.venv\Scripts\python -I server\run.py
# портативный пакет -> dist\PixelzPortable(.zip)
.venv\Scripts\python -I tools\pack\build_portable.py --zip
```

Тесты запускаются против отдельного сервера: см. [`docs/server.md` → Tests](docs/server.md#tests).

## ⚖️ Правовое

Некоммерческий проект сохранения игры, официальная поддержка которой прекращена. _Pixelz: Fury Survivor_ и её
ресурсы принадлежат правообладателям; в репозитории нет ни файлов, ни ресурсов игры. Используйте только с копией
игры, на которую у вас есть право.

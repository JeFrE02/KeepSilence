# KeepSilence

**English** · [Русский](#keepsilence-по-русски)

Voice dictation into any window on Linux. Hold **F9**, speak, release, and the text appears where your cursor is. Speech is recognized on your own computer, so your audio and text never leave it. It understands **Russian**.

![The recording window shows words while you speak](assets/overlay-recording.png)

![Filler sounds are crossed out before pasting](assets/overlay-done.png)

*The recording window with a sample phrase.*

- **Two ways to record.** Hold F9 while you speak, or tap it to start and tap again to stop.
- **Words appear while you speak** in a small window that follows your Omarchy theme.
- **Filler sounds are removed.** «Эээ» and «эм» are cut out. Real words stay.
- **Nothing gets lost.** The text is always copied to the clipboard. If there is no input field, or you switched windows, it is only copied. Every recording is saved on disk.
- **Light when idle.** After 5 minutes without dictation the speech model is unloaded from memory and loads again when you press F9.

> ⚠️ Early version. It works, but expect rough edges.

## Will it work for me?

| | |
|---|---|
| **Linux + Hyprland (Wayland)** | ✅ Yes. Tested on Arch / Omarchy |
| Other Linux desktops (GNOME, KDE, X11) | ❌ Not yet |
| macOS | ❌ No |
| Speech language | 🇷🇺 Russian only (GigaAM model) |
| Hardware | Any modern CPU, no GPU needed |

## Install

1. Install the packages (Arch):
   ```sh
   sudo pacman -S git uv npm socat libnotify pipewire wl-clipboard fcitx5
   ```
2. Download and install KeepSilence:
   ```sh
   git clone https://github.com/JeFrE02/KeepSilence.git
   cd KeepSilence
   ./install.sh
   ```
   This sets up two background services that start with your session: `keepsilence` (dictation) and `keepsilence-overlay` (the small recording window).
3. Bind the key in Hyprland. Replace `/path/to/KeepSilence` with your folder.

   Classic `~/.config/hypr/hyprland.conf`:
   ```ini
   bind  = , F9, exec, /path/to/KeepSilence/keepsilence-key press
   bindr = , F9, exec, /path/to/KeepSilence/keepsilence-key release
   ```
   Omarchy (`~/.config/hypr/bindings.lua`):
   ```lua
   local keepsilence = "/path/to/KeepSilence/keepsilence-key "
   o.bind_hold("F9", "Dictation", keepsilence .. "press", "Dictation: release", keepsilence .. "release")
   ```
   To use another key, replace `F9`.

**Update:** `cd KeepSilence && git pull && ./install.sh`

Pasting needs Hyprland with a Lua config and a running `fcitx5` (it tells whether there is an input field); Omarchy has both. Terminals get Ctrl+Shift+V if their window has the `terminal` tag.

## Settings (optional)

`~/.config/keepsilence/config.toml`, then `systemctl --user restart keepsilence`:

```toml
hold_threshold = 0.3              # seconds; shorter press = toggle mode
model = "gigaam-v4-e2e-rnnt"      # fallback: gigaam-v3-e2e-rnnt
quantization = "int8"             # fp32 for full precision
idle_unload_minutes = 5           # free the model from memory when idle; 0 = never
```

## Common problems

- **First dictation is slow or nothing happens.** On first run the speech model is downloaded (a few hundred MB). Wait a minute.
- **"Program is not running" notification.** Run `systemctl --user restart keepsilence`.
- **"Microphone is silent".** Check your default input device in PipeWire (e.g. `pavucontrol`).
- **Anything else.** Look at the logs: `journalctl --user -u keepsilence -f` and `journalctl --user -t keepsilence-overlay -f`.

Recordings and transcripts are kept in `~/.local/share/keepsilence/`.

---

# KeepSilence по-русски

[English](#keepsilence) · **Русский**

Голосовая диктовка в любое окно на Linux. Зажмите **F9**, скажите, отпустите, и текст появится там, где стоит курсор. Речь распознаётся на вашем компьютере, поэтому звук и текст никуда не уходят.

![Окошко записи показывает слова, пока вы говорите](assets/overlay-recording.png)

![Звуки-паразиты зачёркиваются перед вставкой](assets/overlay-done.png)

*Окошко записи на примере фразы.*

- **Два способа записи.** Держите F9, пока говорите, или коротко нажмите, чтобы начать, и ещё раз, чтобы закончить.
- **Слова видны, пока вы говорите,** в маленьком окошке в цветах вашей темы Omarchy.
- **Звуки-паразиты убираются.** «Эээ» и «эм» вырезаются, настоящие слова остаются.
- **Ничего не теряется.** Текст всегда копируется в буфер обмена. Если поля ввода нет или вы перешли в другое окно, он только копируется. Каждая запись сохраняется на диск.
- **Не занимает лишнего в простое.** Через 5 минут без диктовки модель распознавания выгружается из памяти и загружается снова по нажатию F9.

> ⚠️ Ранняя версия. Работает, но шероховатости будут.

## Заработает ли у меня?

| | |
|---|---|
| **Linux + Hyprland (Wayland)** | ✅ Да. Проверено на Arch / Omarchy |
| Другие окружения Linux (GNOME, KDE, X11) | ❌ Пока нет |
| macOS | ❌ Нет |
| Язык речи | 🇷🇺 Только русский (модель GigaAM) |
| Железо | Любой современный процессор, видеокарта не нужна |

## Установка

1. Поставьте пакеты (Arch):
   ```sh
   sudo pacman -S git uv npm socat libnotify pipewire wl-clipboard fcitx5
   ```
2. Скачайте и установите KeepSilence:
   ```sh
   git clone https://github.com/JeFrE02/KeepSilence.git
   cd KeepSilence
   ./install.sh
   ```
   Появятся две фоновые службы, которые запускаются вместе с сеансом: `keepsilence` (диктовка) и `keepsilence-overlay` (маленькое окошко записи).
3. Назначьте клавишу в Hyprland. Замените `/путь/к/KeepSilence` на свою папку.

   Обычный `~/.config/hypr/hyprland.conf`:
   ```ini
   bind  = , F9, exec, /путь/к/KeepSilence/keepsilence-key press
   bindr = , F9, exec, /путь/к/KeepSilence/keepsilence-key release
   ```
   Omarchy (`~/.config/hypr/bindings.lua`):
   ```lua
   local keepsilence = "/путь/к/KeepSilence/keepsilence-key "
   o.bind_hold("F9", "Диктовка", keepsilence .. "press", "Диктовка: отпускание", keepsilence .. "release")
   ```
   Чтобы сменить клавишу, замените `F9`.

**Обновление:** `cd KeepSilence && git pull && ./install.sh`

Для вставки нужны Hyprland с настройками на Lua и запущенный `fcitx5` (он сообщает, есть ли поле ввода); в Omarchy есть и то и другое. В терминалы вставка идёт через Ctrl+Shift+V, если у окна есть метка `terminal`.

## Настройки (необязательно)

`~/.config/keepsilence/config.toml`, после изменения `systemctl --user restart keepsilence`:

```toml
hold_threshold = 0.3              # секунды: короче — режим переключения
model = "gigaam-v4-e2e-rnnt"      # запасная: gigaam-v3-e2e-rnnt
quantization = "int8"             # fp32 для полных весов без сжатия
idle_unload_minutes = 5           # выгружать модель в простое; 0 — не выгружать
```

## Частые проблемы

- **Первая диктовка долгая или ничего не происходит.** При первом запуске скачивается модель (несколько сотен МБ). Подождите минуту.
- **Уведомление «Программа не запущена».** Выполните `systemctl --user restart keepsilence`.
- **«Микрофон молчит».** Проверьте микрофон по умолчанию в PipeWire (например, в `pavucontrol`).
- **Что-то другое.** Смотрите журналы: `journalctl --user -u keepsilence -f` и `journalctl --user -t keepsilence-overlay -f`.

Записи и расшифровки лежат в `~/.local/share/keepsilence/`.

## License / Лицензия

MIT

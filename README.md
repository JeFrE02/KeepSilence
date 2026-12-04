# KeepSilence

Локальная диктовка в любое окно. Держите F9 и говорите, либо коротко нажмите F9, говорите и нажмите ещё раз.

## Установка

`./install.sh` ставит зависимости и сервис, запускать можно повторно. Затем в `~/.config/hypr/bindings.lua` (путь замените на свой):

```lua
local keepsilence = "/путь/к/KeepSilence/keepsilence-key "
o.bind_hold("F9", "Диктовка", keepsilence .. "press", "Диктовка: отпускание", keepsilence .. "release")
```

Чтобы сменить клавишу, замените здесь `F9`.

## Настройки

Необязательный файл `~/.config/keepsilence/config.toml`, после изменения нужен `systemctl --user restart keepsilence`:

```toml
hold_threshold = 0.3              # секунды: короче — режим переключения
model = "gigaam-v4-e2e-rnnt"      # запасная: gigaam-v3-e2e-rnnt
```

## Где что лежит

- Записи и расшифровки: `~/.local/share/keepsilence/`
- Журнал и время распознавания: `journalctl --user -u keepsilence -f`
- Тесты: `uv run pytest`

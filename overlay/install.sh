#!/bin/bash
# Ставит Окошко для текущего пользователя: сборка и запуск вместе с системой. Можно запускать повторно.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

npm ci
npm run build

mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/keepsilence-overlay.service <<UNIT
[Unit]
Description=KeepSilence: окошко записи
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart="$PWD/node_modules/electron/dist/electron" "$PWD"
Restart=on-failure
RestartSec=2
# Chromium переносит главный процесс в свою группу app-keepsilence-overlay-<pid>.scope,
# а дочерние остаются здесь. Без mixed systemd убивает их раньше главного, и тот падает с дампом.
KillMode=mixed
# Из-за того же переноса строки главного процесса не видны в journalctl -u, поэтому общая метка.
SyslogIdentifier=keepsilence-overlay

[Install]
WantedBy=graphical-session.target
UNIT
systemctl --user daemon-reload
systemctl --user enable keepsilence-overlay
systemctl --user restart keepsilence-overlay

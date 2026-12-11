#!/bin/bash
# Ставит KeepSilence для текущего пользователя. Можно запускать повторно.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

uv sync --locked

mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/keepsilence.service <<UNIT
[Unit]
Description=KeepSilence: диктовка
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart="$PWD/.venv/bin/keepsilence"
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
UNIT
systemctl --user daemon-reload
systemctl --user enable keepsilence
systemctl --user restart keepsilence

# Окошко записи: отдельная служба keepsilence-overlay.
./overlay/install.sh

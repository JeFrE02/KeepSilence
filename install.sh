#!/bin/bash
# Ставит KeepSilence для текущего пользователя. Можно запускать повторно.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

uv sync --locked

# wtype 0.4 из пакета при печати нажимает F9, F5, Escape и другие клавиши.
# Исправление есть только в исходниках, поэтому собираем конкретный коммит.
WTYPE_COMMIT=4b9cc29664f178cf380ccfe7f98405d38dffda3c
LIB=~/.local/lib/keepsilence
if [ "$(cat "$LIB/wtype.commit" 2>/dev/null)" != "$WTYPE_COMMIT" ]; then
  build=$(mktemp -d)
  trap 'rm -rf "$build"' EXIT
  git clone -q https://github.com/atx/wtype "$build"
  git -C "$build" checkout -q "$WTYPE_COMMIT"
  xml="$build/protocol/virtual-keyboard-unstable-v1.xml"
  wayland-scanner client-header "$xml" "$build/virtual-keyboard-unstable-v1-client-protocol.h"
  wayland-scanner private-code "$xml" "$build/protocol.c"
  mkdir -p "$LIB"
  gcc -O2 -I"$build" "$build/main.c" "$build/protocol.c" -lwayland-client -lxkbcommon -o "$LIB/wtype"
  echo "$WTYPE_COMMIT" > "$LIB/wtype.commit"
fi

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

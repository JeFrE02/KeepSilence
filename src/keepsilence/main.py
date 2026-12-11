"""Фоновый процесс: слушает сокет, по которому Hyprland сообщает о клавише."""

import logging
import os
import signal
import socket
import sys
import tomllib
from pathlib import Path

from keepsilence.desktop import DesktopSignals, HyprlandInserter, PipewireMicrophone, SystemClock
from keepsilence.dictation import Dictation
from keepsilence.overlay import OverlaySocket
from keepsilence.recognizer import DEFAULT_MODEL, DEFAULT_QUANTIZATION, GigaamRecognizer

HOME = Path.home()
CONFIG = HOME / ".config/keepsilence/config.toml"
RECORDINGS = HOME / ".local/share/keepsilence"
SOCKET = Path(os.environ["XDG_RUNTIME_DIR"]) / "keepsilence.sock"
UI_SOCKET = Path(os.environ["XDG_RUNTIME_DIR"]) / "keepsilence-ui.sock"  # для Окошка


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    os.umask(0o077)
    config = tomllib.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())

    idle_minutes = config.get("idle_unload_minutes", 5)

    overlay = OverlaySocket(UI_SOCKET)
    dictation = Dictation(
        PipewireMicrophone(),
        GigaamRecognizer(
            config.get("model", DEFAULT_MODEL),
            quantization=config.get("quantization", DEFAULT_QUANTIZATION),
        ),
        HyprlandInserter(),
        DesktopSignals(),
        overlay,
        SystemClock(),
        RECORDINGS,
        hold_threshold=config.get("hold_threshold", 0.3),
        idle_unload=idle_minutes * 60 if idle_minutes > 0 else None,
    )
    SOCKET.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server:
        server.bind(str(SOCKET))
        try:
            while True:
                match server.recv(64):
                    case b"press":
                        dictation.press()
                    case b"release":
                        dictation.release()
        except KeyboardInterrupt:
            pass
        finally:
            dictation.close()
            overlay.close()
            SOCKET.unlink(missing_ok=True)

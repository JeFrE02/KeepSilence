"""Связь с рабочим столом: микрофон, вставка в окно, звуки и уведомления, часы."""

import json
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from keepsilence.storage import SAMPLE_RATE

SOUNDS = Path("/usr/share/sounds/freedesktop/stereo")
TAIL_SECONDS = 0.1  # чтобы не обрезать последний слог
CHUNK_BYTES = 4096
KEY_SECONDS = 0.05  # между нажатием и отпусканием, как в Omarchy
TOOL_SECONDS = 3


class PipewireMicrophone:
    """Пишет с микрофона, выбранного в системе."""

    def start(self, on_audio: Callable[[bytes], None]) -> None:
        self._process = subprocess.Popen(
            ["pw-record", "--raw", f"--rate={SAMPLE_RATE}", "--channels=1", "--format=s16", "--latency=20ms", "-"],
            stdout=subprocess.PIPE,
        )
        self._audio = bytearray()
        self._reader = threading.Thread(target=self._read, args=(self._process, on_audio), daemon=True)
        self._reader.start()

    def _read(self, process: subprocess.Popen, on_audio: Callable[[bytes], None]) -> None:
        while chunk := process.stdout.read1(CHUNK_BYTES):
            self._audio += chunk
            on_audio(chunk)

    def stop(self) -> bytes:
        time.sleep(TAIL_SECONDS)
        self._process.terminate()
        self._reader.join()
        self._process.wait()
        self._process.stdout.close()
        if not self._audio:
            raise RuntimeError("микрофон не дал звука")
        return bytes(self._audio[: len(self._audio) // 2 * 2])


class HyprlandInserter:
    """Кладёт текст в буфер обмена и вставляет его одним нажатием в активное поле."""

    def copy(self, text: str) -> None:
        # wl-copy остаётся в фоне и держит буфер: перехват его вывода повесил бы вызов.
        subprocess.run(
            ["wl-copy", "--type", "text/plain"],
            input=text.encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=TOOL_SECONDS,
        )

    def window(self) -> str | None:
        return self._active_window().get("address")

    def has_text_field(self) -> bool:
        reply = _output(
            "busctl", "--user", "--json=short", "call",
            "org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1", "DebugInfo",
        )
        return has_focused_input(json.loads(reply)["data"][0])

    def paste(self) -> None:
        mods = "CTRL SHIFT" if is_terminal(self._active_window()) else "CTRL"
        self._key(mods, "down")
        time.sleep(KEY_SECONDS)
        self._key(mods, "up")

    def _active_window(self) -> dict:
        return json.loads(_output("hyprctl", "activewindow", "-j"))

    def _key(self, mods: str, state: str) -> None:
        # Hyprland задаёт модификаторы сам: зажатые пользователем клавиши не подмешиваются.
        reply = _output(
            "hyprctl", "dispatch", f'hl.dsp.send_key_state({{ mods = "{mods}", key = "V", state = "{state}" }})'
        )
        if reply.strip() != "ok":
            raise RuntimeError(reply.strip() or "Hyprland не принял нажатие")


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=TOOL_SECONDS).stdout


def has_focused_input(debug_info: str) -> bool:
    """Есть ли в ответе DebugInfo от fcitx5 поле ввода с фокусом."""
    return any(line.lstrip().startswith("IC ") and line.endswith(" focus:1") for line in debug_info.splitlines())


def is_terminal(window: dict) -> bool:
    """Терминалы Omarchy помечает тегом terminal, у динамического тега на конце «*»."""
    return any(tag.rstrip("*") == "terminal" for tag in window.get("tags", []))


class DesktopSignals:
    def started(self) -> None:
        self._play("device-added.oga")

    def finished(self) -> None:
        self._play("device-removed.oga")

    def error(self, message: str) -> None:
        subprocess.Popen(["notify-send", "--app-name=KeepSilence", "--urgency=critical", "KeepSilence", message])

    def _play(self, name: str) -> None:
        subprocess.Popen(["pw-play", str(SOUNDS / name)])


class SystemClock:
    def now(self) -> datetime:
        return datetime.now().astimezone()

    def monotonic(self) -> float:
        return time.monotonic()

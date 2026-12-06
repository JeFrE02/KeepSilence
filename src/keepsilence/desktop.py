"""Связь с рабочим столом: микрофон, печать в окно, звуки и уведомления, часы."""

import os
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
WTYPE_KEYS = 48  # длина text_keycodes в исходниках wtype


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


class WtypeTyper:
    """Печатает текст имитацией клавиатуры, буфер обмена не трогает."""

    def __init__(self, program: str):
        self._program = program

    def type(self, text: str) -> None:
        for part in split_by_alphabet(text):
            result = subprocess.run(
                [self._program, "--", part],
                env={**os.environ, "LC_ALL": "C.UTF-8"},
                stderr=subprocess.PIPE,
            )
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace").strip() or "wtype завершился с ошибкой")


def split_by_alphabet(text: str) -> list[str]:
    """Делит текст на куски, в каждом не больше WTYPE_KEYS разных символов.

    Если символов больше, wtype меняет раскладку на ходу. fcitx5 этого не замечает,
    и буквы теряются или путаются. Новый запуск wtype он замечает.
    """
    parts, start, seen = [], 0, set()
    for i, char in enumerate(text):
        if char not in seen and len(seen) == WTYPE_KEYS:
            parts.append(text[start:i])
            start, seen = i, set()
        seen.add(char)
    return [*parts, text[start:]]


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

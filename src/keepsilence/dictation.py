"""Диктовка от нажатия клавиши до текста в активном окне."""

import logging
import queue
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Protocol

from keepsilence.storage import Entry

log = logging.getLogger(__name__)


class Microphone(Protocol):
    def start(self) -> None: ...
    def stop(self) -> bytes:
        """Звук с момента start(): моно, 16 кГц, 16 бит."""
        ...


class Recognizer(Protocol):
    def load(self) -> None:
        """Ждёт готовности модели. Повторный вызов ничего не стоит."""
        ...

    def recognize(self, audio: bytes) -> str: ...


class Typer(Protocol):
    def type(self, text: str) -> None: ...


class Signals(Protocol):
    def started(self) -> None: ...
    def finished(self) -> None: ...
    def error(self, message: str) -> None: ...


class Clock(Protocol):
    def now(self) -> datetime: ...
    def monotonic(self) -> float: ...


class Dictation:
    """press(), release() и close() вызываются из одного потока.

    Распознавание и печать идут по очереди в отдельном потоке.
    """

    def __init__(
        self,
        microphone: Microphone,
        recognizer: Recognizer,
        typer: Typer,
        signals: Signals,
        clock: Clock,
        folder: Path,
        hold_threshold: float = 0.3,
    ):
        self._microphone = microphone
        self._recognizer = recognizer
        self._typer = typer
        self._signals = signals
        self._clock = clock
        self._folder = folder
        self._hold_threshold = hold_threshold

        self._entry: Entry | None = None  # не None, пока идёт Запись
        self._toggle = False
        self._pressed_at = 0.0
        self._key_up = threading.Event()
        self._key_up.set()
        self._queue: queue.Queue[tuple[Entry, bytes]] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def press(self) -> None:
        self._key_up.clear()
        if self._entry:
            self._finish()
            return
        with self._report("Не удалось начать запись"):
            self._pressed_at = self._clock.monotonic()
            entry = Entry(self._folder, self._clock.now())
            self._microphone.start()
            self._entry, self._toggle = entry, False
            self._signals.started()

    def release(self) -> None:
        self._key_up.set()
        if not self._entry or self._toggle:
            return
        if self._clock.monotonic() - self._pressed_at < self._hold_threshold:
            self._toggle = True
        else:
            self._finish()

    def close(self) -> None:
        """Сохраняет незаконченную Запись. Распознавания не ждёт."""
        if self._entry:
            self._finish()

    def _finish(self) -> None:
        entry, self._entry = self._entry, None
        with self._report("Не удалось записать звук"):
            audio = self._microphone.stop()
            self._signals.finished()
            with self._report("Не удалось сохранить запись"):
                entry.save_recording(audio)
            self._queue.put((entry, audio))

    def _work(self) -> None:
        with self._report("Не удалось загрузить модель"):
            self._recognizer.load()
        while True:
            entry, audio = self._queue.get()
            with self._report("Не удалось распознать речь"):
                self._recognizer.load()
                started = self._clock.monotonic()
                text = self._recognizer.recognize(audio)
                seconds = round(self._clock.monotonic() - started, 3)
                log.info("Распознано за %.2f с, звук %.1f с", seconds, len(audio) / 32_000)
                self._deliver(entry, text, seconds)

    def _deliver(self, entry: Entry, text: str, seconds: float) -> None:
        # В терминале перенос строки сработал бы как Enter.
        text = " ".join(text.splitlines())
        with self._report("Не удалось сохранить расшифровку"):
            entry.save_text(text, seconds)
        if text.strip():
            self._key_up.wait()
            with self._report("Не удалось напечатать текст"):
                self._typer.type(text + " ")  # чтобы следующая Диктовка не слиплась с этой

    @contextmanager
    def _report(self, what: str):
        """Ошибка не останавливает программу: пишем в журнал и показываем уведомление."""
        try:
            yield
        except Exception as error:
            log.exception(what)
            self._signals.error(f"{what}: {error}")

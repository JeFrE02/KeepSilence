"""Диктовка от нажатия клавиши до текста в активном окне."""

import logging
import math
import queue
import threading
from array import array
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Protocol

from keepsilence.fillers import clean_words, split_words, text_of
from keepsilence.storage import SAMPLE_RATE, Entry

log = logging.getLogger(__name__)

LEVEL_GAIN = 9
SILENCE_LEVEL = 0.025
SILENCE_SECONDS = 2.5
FRAME_SAMPLES = SAMPLE_RATE // 30  # одно событие level на столько отсчётов


class Microphone(Protocol):
    def start(self, on_audio: Callable[[bytes], None]) -> None:
        """on_audio получает звук кусками по мере Записи, из другого потока."""
        ...

    def stop(self) -> bytes:
        """Весь звук с момента start(): моно, 16 кГц, 16 бит."""
        ...


class Recognizer(Protocol):
    def load(self) -> None:
        """Ждёт готовности модели. Повторный вызов ничего не стоит."""
        ...

    def unload(self) -> None:
        """Освобождает память модели до следующего load()."""
        ...

    def recognize(self, audio: bytes) -> str: ...

    def draft(self, audio: bytes) -> str:
        """Как recognize(), но для звука, который растёт: может помнить готовые куски."""
        ...


class Inserter(Protocol):
    def copy(self, text: str) -> None: ...

    def window(self) -> str | None:
        """Активное окно. None, если его нет."""
        ...

    def has_text_field(self) -> bool: ...

    def paste(self) -> None:
        """Вставляет буфер обмена в активное поле."""
        ...


class Signals(Protocol):
    def started(self) -> None: ...
    def finished(self) -> None: ...
    def error(self, message: str) -> None: ...


class Overlay(Protocol):
    def send(self, event: dict) -> None:
        """Не должен ждать Окошко."""
        ...


class Clock(Protocol):
    def now(self) -> datetime: ...
    def monotonic(self) -> float: ...


class Recording:
    """Одна идущая Запись: номер, файлы и звук, накопленный для Окошка."""

    def __init__(self, number: int, entry: Entry):
        self.number = number
        self.entry = entry
        self.window: str | None = None  # активное окно в конце Записи
        self.audio = bytearray()
        self.lock = threading.Lock()
        self.over = threading.Event()
        self.heard = 0  # байт, по которым уже посчитана громкость
        self.quiet_samples = 0
        self.silent = False


class Dictation:
    """press(), release() и close() вызываются из одного потока.

    Распознавание и вставка идут по очереди в отдельном потоке. Окошко узнаёт о ходе
    Диктовки событиями с номером Диктовки.
    """

    def __init__(
        self,
        microphone: Microphone,
        recognizer: Recognizer,
        inserter: Inserter,
        signals: Signals,
        overlay: Overlay,
        clock: Clock,
        folder: Path,
        hold_threshold: float = 0.3,
        draft_interval: float = 0.5,
        idle_unload: float | None = None,  # секунд простоя до выгрузки модели; None: не выгружать
    ):
        self._microphone = microphone
        self._recognizer = recognizer
        self._inserter = inserter
        self._signals = signals
        self._overlay = overlay
        self._clock = clock
        self._folder = folder
        self._hold_threshold = hold_threshold
        self._draft_interval = draft_interval
        self._idle_unload = idle_unload

        self._recording: Recording | None = None
        self._number = 0
        self._toggle = False
        self._pressed_at = 0.0
        self._key_up = threading.Event()
        self._key_up.set()
        self._loaded = threading.Event()
        self._waiting = 0  # Записей в очереди и в распознавании
        self._waiting_lock = threading.Lock()
        # None просит заранее загрузить модель. Загрузка и выгрузка идут только в потоке _work.
        self._queue: queue.Queue[tuple[Recording, bytes] | None] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def press(self) -> None:
        self._key_up.clear()
        if self._recording:
            self._finish()
            return
        self._number += 1
        number = self._number
        with self._report("Не удалось начать запись", number, "запись не началась"):
            self._pressed_at = self._clock.monotonic()
            recording = Recording(number, Entry(self._folder, self._clock.now()))
            self._send("started", number)
            self._microphone.start(lambda chunk: self._hear(recording, chunk))
            self._recording, self._toggle = recording, False
            self._queue.put(None)  # после старта микрофона, чтобы загрузка его не задержала
            self._signals.started()
            threading.Thread(target=self._draft, args=(recording,), daemon=True).start()

    def release(self) -> None:
        self._key_up.set()
        if not self._recording or self._toggle:
            return
        if self._clock.monotonic() - self._pressed_at < self._hold_threshold:
            self._toggle = True
        else:
            self._finish()

    def close(self) -> None:
        """Сохраняет незаконченную Запись. Распознавания не ждёт."""
        if self._recording:
            self._finish()

    def _finish(self) -> None:
        recording, self._recording = self._recording, None
        recording.over.set()
        try:
            recording.window = self._inserter.window()
        except Exception:
            log.exception("Не удалось узнать активное окно")
        with self._report("Не удалось записать звук", recording.number, "звук не записан"):
            audio = self._microphone.stop()
            self._signals.finished()
            self._send("recognizing", recording.number)
            with self._report("Не удалось сохранить запись"):
                recording.entry.save_recording(audio)
            with self._waiting_lock:
                self._waiting += 1
            self._queue.put((recording, audio))

    def _hear(self, recording: Recording, chunk: bytes) -> None:
        """Громкость и тишина для Окошка. Вызывается из потока микрофона."""
        frame_bytes = FRAME_SAMPLES * 2
        with recording.lock:
            recording.audio += chunk
            frames = []
            while len(recording.audio) - recording.heard >= frame_bytes:
                frames.append(array("h", recording.audio[recording.heard : recording.heard + frame_bytes]))
                recording.heard += frame_bytes
        for frame in frames:
            rms = math.sqrt(sum(x * x for x in frame) / len(frame)) / 32768
            level = min(1.0, rms * LEVEL_GAIN)
            self._send("level", recording.number, level=round(level, 3))
            if level >= SILENCE_LEVEL:
                recording.quiet_samples = 0
                if recording.silent:
                    recording.silent = False
                    self._send("silent", recording.number, silent=False)
            else:
                recording.quiet_samples += len(frame)
                if not recording.silent and recording.quiet_samples >= SILENCE_SECONDS * SAMPLE_RATE:
                    recording.silent = True
                    self._send("silent", recording.number, silent=True)

    def _draft(self, recording: Recording) -> None:
        """Черновик для Окошка, пока идёт Запись. Пропускается, пока распознаются прошлые Записи."""
        drafted = 0
        while not recording.over.wait(self._draft_interval):
            if not self._loaded.is_set() or self._waiting:
                continue
            with recording.lock:
                audio = bytes(recording.audio)
            if len(audio) == drafted:
                continue
            drafted = len(audio)
            try:
                text = self._recognizer.draft(audio)
            except Exception:
                log.exception("Не удалось распознать Черновик")
                continue
            if not recording.over.is_set():
                self._send("draft", recording.number, words=split_words(text))

    def _work(self) -> None:
        with self._report("Не удалось загрузить модель"):
            self._load()
        while True:
            try:
                job = self._queue.get(timeout=self._idle_unload if self._loaded.is_set() else None)
            except queue.Empty:
                if not self._recording:  # длинная Запись не простой: нужен Черновик
                    self._unload()
                continue
            if job is None:
                try:
                    self._load()
                except Exception:  # человеку сообщит распознавание, когда попробует снова
                    log.exception("Не удалось заранее загрузить модель")
                continue
            recording, audio = job
            text = None
            with self._report("Не удалось распознать речь", recording.number, "не распознано · запись сохранена"):
                try:
                    self._load()
                    started = self._clock.monotonic()
                    text = self._recognizer.recognize(audio)
                    seconds = round(self._clock.monotonic() - started, 3)
                finally:
                    with self._waiting_lock:
                        self._waiting -= 1
                log.info("Распознано за %.2f с, звук %.1f с", seconds, len(audio) / 32_000)
            if text is not None:
                self._deliver(recording, text, seconds)

    def _load(self) -> None:
        was_loaded = self._loaded.is_set()
        started = self._clock.monotonic()
        self._recognizer.load()
        self._loaded.set()
        if not was_loaded:
            log.info("Модель загружена за %.2f с", self._clock.monotonic() - started)

    def _unload(self) -> None:
        self._loaded.clear()
        with self._report("Не удалось выгрузить модель"):
            self._recognizer.unload()
            log.info("Модель выгружена после простоя")

    def _deliver(self, recording: Recording, raw_text: str, seconds: float) -> None:
        # В терминале перенос строки сработал бы как Enter.
        raw_text = " ".join(raw_text.split())
        words = clean_words(raw_text)
        text = text_of(words)
        if words:
            self._send("done", recording.number, words=words)
        else:
            self._send("empty", recording.number)
        with self._report("Не удалось сохранить расшифровку"):
            recording.entry.save_text(text, raw_text, seconds)
        if text:
            self._key_up.wait()
            self._insert(recording, text + " ")  # чтобы следующая Диктовка не слиплась с этой

    def _insert(self, recording: Recording, text: str) -> None:
        """Копирует всегда. Вставляет, только если окно то же и в нём есть поле ввода."""
        with self._report("Не удалось скопировать текст", recording.number, "не скопировано · текст сохранён"):
            self._inserter.copy(text)
            try:
                reason = self._why_not_paste(recording)
            except Exception:
                log.exception("Не удалось проверить поле ввода")
                reason = "поле не проверено"
            if reason:
                log.info("Только скопировано: %s", reason)
                self._send("copied", recording.number, message="скопировано")  # причина только в журнале
                return
            with self._report("Не удалось вставить текст", recording.number, "не вставлено · текст в буфере"):
                self._inserter.paste()

    def _why_not_paste(self, recording: Recording) -> str | None:
        if recording.window is None or (window := self._inserter.window()) is None:
            return "окно не определено"
        if window != recording.window:
            return "окно сменилось"
        if not self._inserter.has_text_field():
            return "нет поля ввода"
        return None

    def _send(self, kind: str, number: int, **fields) -> None:
        try:
            self._overlay.send({"type": kind, "id": number, **fields})
        except Exception:
            log.exception("Не удалось сообщить Окошку")

    @contextmanager
    def _report(self, what: str, number: int = 0, short: str = ""):
        """Ошибка не останавливает программу: пишем в журнал, показываем уведомление и Окошко."""
        try:
            yield
        except Exception as error:
            log.exception(what)
            self._signals.error(f"{what}: {error}")
            if short:
                self._send("error", number, message=short)

"""Единственная точка проверки: Dictation. Внешние части заменены, хранение настоящее."""

import json
import queue
import threading
import time
import wave
from datetime import datetime, timedelta

import pytest

from keepsilence.dictation import Dictation


class Clock:
    def __init__(self):
        self.seconds = 0.0

    def now(self):
        return datetime(2026, 12, 4, 10, 0).astimezone() + timedelta(seconds=self.seconds)

    def monotonic(self):
        return self.seconds


class Microphone:
    """Каждая Запись получает свой звук: b"\\1\\1...", b"\\2\\2..." и так далее."""

    def __init__(self):
        self.count = 0
        self.recording = False
        self.broken = False

    def start(self):
        if self.broken:
            raise RuntimeError("нет микрофона")
        self.recording = True
        self.count += 1

    def stop(self):
        self.recording = False
        return bytes([self.count]) * 3200


class Recognizer:
    """Возвращает заранее заданный текст для Записи с этим номером."""

    def __init__(self):
        self.texts = {}
        self.loaded = threading.Event()
        self.loaded.set()
        self.on_recognize = lambda: None

    def load(self):
        assert self.loaded.wait(5)

    def recognize(self, audio):
        self.on_recognize()
        text = self.texts[audio[0]]
        if isinstance(text, Exception):
            raise text
        return text


class Typer:
    def __init__(self):
        self.typed = queue.Queue()

    def type(self, text):
        self.typed.put(text)

    def next(self):
        """Следующий напечатанный текст без пробела, который идёт после каждой Диктовки."""
        return self.typed.get(timeout=5).removesuffix(" ")


class Signals:
    def __init__(self):
        self.heard = []
        self.errors = queue.Queue()

    def started(self):
        self.heard.append("начало")

    def finished(self):
        self.heard.append("конец")

    def error(self, message):
        self.errors.put(message)


class World:
    def __init__(self, folder):
        self.folder = folder / "keepsilence"
        self.clock, self.microphone, self.recognizer = Clock(), Microphone(), Recognizer()
        self.typer, self.signals = Typer(), Signals()
        self.dictation = self.new_dictation()

    def new_dictation(self):
        return Dictation(
            self.microphone, self.recognizer, self.typer, self.signals, self.clock, self.folder
        )

    def hold(self, seconds=2.0):
        self.dictation.press()
        self.clock.seconds += seconds
        self.dictation.release()
        self.clock.seconds += 1

    def tap(self):
        self.hold(0.1)

    def saved(self):
        return [json.loads(p.read_text()) for p in sorted(self.folder.glob("*.json"))]

    def recordings(self):
        return sorted(self.folder.glob("*.wav"))


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_hold_mode_types_text_after_release(world):
    world.recognizer.texts[1] = "Привет, мир."

    world.dictation.press()
    assert world.microphone.recording
    world.clock.seconds += 2
    world.dictation.release()

    assert not world.microphone.recording
    assert world.typer.next() == "Привет, мир."
    assert world.signals.heard == ["начало", "конец"]


def test_toggle_mode_records_until_next_press(world):
    world.recognizer.texts[1] = "Длинная речь."

    world.tap()
    assert world.microphone.recording
    world.clock.seconds += 60
    world.dictation.press()
    assert not world.microphone.recording
    world.dictation.release()

    assert world.typer.next() == "Длинная речь."
    assert world.signals.heard == ["начало", "конец"]


def test_space_separates_dictations(world):
    world.recognizer.texts = {1: "Первая.", 2: "Вторая."}

    world.hold()
    world.hold()

    assert world.typer.typed.get(timeout=5) + world.typer.typed.get(timeout=5) == "Первая. Вторая. "
    assert [e["text"] for e in world.saved()] == ["Первая.", "Вторая."]


def test_silence_types_nothing(world):
    world.recognizer.texts = {1: "", 2: "После тишины."}

    world.hold()
    world.hold()

    assert world.typer.next() == "После тишины."


def test_line_breaks_become_spaces(world):
    world.recognizer.texts[1] = "rm\nls\r\npwd\n"

    world.hold()

    assert world.typer.next() == "rm ls pwd"


def test_text_waits_until_key_is_released(world):
    world.recognizer.texts = {1: "Первая.", 2: "Вторая."}
    recognized = threading.Event()
    world.recognizer.on_recognize = recognized.set

    world.tap()
    world.dictation.press()  # заканчивает Запись, клавиша всё ещё зажата
    assert recognized.wait(5)
    time.sleep(0.05)
    assert world.typer.typed.empty()

    world.dictation.release()
    assert world.typer.next() == "Первая."


def test_everything_is_saved_for_the_user_only(world):
    world.recognizer.texts[1] = "Сохрани меня."

    def recognition_takes_time():
        world.clock.seconds += 0.5

    world.recognizer.on_recognize = recognition_takes_time
    world.dictation.press()
    world.clock.seconds += 2
    world.dictation.release()
    world.typer.next()

    [entry] = world.saved()
    assert entry["text"] == "Сохрани меня."
    assert datetime.fromisoformat(entry["started_at"]).replace(tzinfo=None) == datetime(2026, 12, 4, 10)
    assert entry["recognition_seconds"] == 0.5
    [recording] = world.recordings()
    with wave.open(str(recording)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        assert w.readframes(w.getnframes()) == b"\1" * 3200
    assert world.folder.stat().st_mode & 0o777 == 0o700


def test_recording_is_on_disk_before_recognition(world):
    world.recognizer.texts[1] = "Текст."
    found = []
    world.recognizer.on_recognize = lambda: found.extend(world.recordings())

    world.hold()
    world.typer.next()

    assert len(found) == 1


def test_recognition_error_keeps_recording_and_next_dictation_works(world):
    world.recognizer.texts = {1: RuntimeError("модель сломалась"), 2: "Снова работает."}

    world.hold()
    assert "модель сломалась" in world.signals.errors.get(timeout=5)
    world.hold()

    assert world.typer.next() == "Снова работает."
    assert len(world.recordings()) == 2
    assert [e["text"] for e in world.saved()] == [None, "Снова работает."]


def test_broken_microphone_is_reported(world):
    world.recognizer.texts[1] = "Микрофон вернулся."
    world.microphone.broken = True
    world.hold()
    assert "нет микрофона" in world.signals.errors.get(timeout=5)

    world.microphone.broken = False
    world.hold()
    assert world.typer.next() == "Микрофон вернулся."


def test_typing_error_is_reported_and_text_is_kept(world):
    world.recognizer.texts[1] = "Не напечатано."

    def fail(text):
        raise RuntimeError("окно недоступно")

    world.typer.type = fail
    world.hold()

    assert "окно недоступно" in world.signals.errors.get(timeout=5)
    assert world.saved()[0]["text"] == "Не напечатано."


def test_text_is_typed_even_if_disk_fails(world):
    world.recognizer.texts[1] = "Диск полон."
    world.folder.write_text("на месте папки лежит файл")

    world.hold()

    assert world.typer.next() == "Диск полон."
    assert not world.signals.errors.empty()


def test_dictations_during_model_loading_come_out_in_order(world):
    world.recognizer.texts = {1: "Один.", 2: "Два.", 3: "Три."}
    world.recognizer.loaded.clear()

    for _ in range(3):
        world.hold()
    assert world.typer.typed.empty()
    assert len(world.recordings()) == 3

    world.recognizer.loaded.set()
    assert [world.typer.next() for _ in range(3)] == ["Один.", "Два.", "Три."]


def test_unfinished_recording_is_saved_on_shutdown(world):
    world.recognizer.texts[1] = ""

    world.dictation.press()
    world.dictation.close()

    assert not world.microphone.recording
    assert len(world.recordings()) == 1

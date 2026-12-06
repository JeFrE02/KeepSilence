"""Единственная точка проверки: Dictation. Внешние части заменены, хранение настоящее."""

import json
import queue
import socket
import struct
import threading
import time
import wave
from datetime import datetime, timedelta

import pytest

from keepsilence.dictation import Dictation
from keepsilence.overlay import OverlaySocket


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
        self.on_audio = None

    def start(self, on_audio):
        if self.broken:
            raise RuntimeError("нет микрофона")
        self.recording = True
        self.count += 1
        self.on_audio = on_audio

    def speak(self, seconds, amplitude):
        """Отдаёт звук кусками по 20 мс, как pw-record."""
        samples = struct.pack("<h", amplitude) * int(seconds * 16000)
        for i in range(0, len(samples), 640):
            self.on_audio(samples[i : i + 640])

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
        self.draft_text = ""

    def draft(self, audio):
        return self.draft_text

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


class Overlay:
    def __init__(self):
        self.events = []
        self.changed = threading.Condition()

    def send(self, event):
        with self.changed:
            self.events.append(json.loads(json.dumps(event)))
            self.changed.notify_all()

    def wait(self, kind, number=None):
        """Ждёт событие этого типа и возвращает его."""
        with self.changed:
            assert self.changed.wait_for(lambda: self.find(kind, number), timeout=5), self.events
            return self.find(kind, number)

    def find(self, kind, number):
        return next((e for e in self.events if e["type"] == kind and number in (None, e["id"])), None)

    def kinds(self, without=("level",)):
        return [(e["type"], e["id"]) for e in self.events if e["type"] not in without]


class World:
    def __init__(self, folder):
        self.folder = folder / "keepsilence"
        self.clock, self.microphone, self.recognizer = Clock(), Microphone(), Recognizer()
        self.typer, self.signals, self.overlay = Typer(), Signals(), Overlay()
        self.dictation = self.new_dictation()

    def new_dictation(self):
        return Dictation(
            self.microphone, self.recognizer, self.typer, self.signals, self.overlay, self.clock, self.folder,
            draft_interval=0.01,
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
    assert entry["text"] == entry["raw_text"] == "Сохрани меня."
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


# Окошко


def test_overlay_hears_hold_dictation_in_order(world):
    world.recognizer.texts[1] = "Привет."

    world.hold()
    world.overlay.wait("done", 1)

    assert world.overlay.kinds(without=("level", "draft")) == [("started", 1), ("recognizing", 1), ("done", 1)]
    assert world.overlay.find("done", 1)["words"] == [{"text": "Привет.", "filler": False}]


def test_overlay_hears_toggle_dictation_in_order(world):
    world.recognizer.texts[1] = "Долго."

    world.tap()
    assert world.overlay.kinds() == [("started", 1)]
    world.clock.seconds += 30
    world.dictation.press()
    world.dictation.release()
    world.overlay.wait("done", 1)

    assert world.overlay.kinds(without=("level", "draft")) == [("started", 1), ("recognizing", 1), ("done", 1)]


def test_level_and_silence_come_from_sound(world):
    world.dictation.press()
    world.microphone.speak(1, 3000)
    loud = [e["level"] for e in world.overlay.events if e["type"] == "level"]
    assert len(loud) == 30
    assert all(0.8 < level < 0.85 for level in loud)  # 3000 / 32768 * 9

    world.microphone.speak(2, 0)
    assert world.overlay.find("silent", 1) is None
    world.microphone.speak(1, 0)
    assert world.overlay.find("silent", 1)["silent"] is True

    world.microphone.speak(0.1, 3000)
    silent = [e["silent"] for e in world.overlay.events if e["type"] == "silent"]
    assert silent == [True, False]
    assert all(0 <= e["level"] <= 1 for e in world.overlay.events if e["type"] == "level")


def test_full_volume_is_capped(world):
    world.dictation.press()
    world.microphone.speak(0.1, 32767)

    assert {e["level"] for e in world.overlay.events if e["type"] == "level"} == {1.0}


def test_draft_shows_words_while_recording(world):
    world.recognizer.draft_text = "эээ привет"

    world.dictation.press()
    world.microphone.speak(0.5, 3000)

    assert world.overlay.wait("draft", 1)["words"] == [
        {"text": "эээ", "filler": True},
        {"text": "привет", "filler": False},
    ]


def test_fillers_are_removed_with_punctuation_and_capital(world):
    world.recognizer.texts[1] = "Эээ, давай ну как бы начнём, эм. Да, ЭЭЭ."

    world.hold()

    assert world.typer.next() == "Давай ну как бы начнём. Да."
    words = world.overlay.wait("done", 1)["words"]
    assert [w["text"] for w in words if w["filler"]] == ["Эээ,", "эм.", "ЭЭЭ."]
    [entry] = world.saved()
    assert entry["text"] == "Давай ну как бы начнём. Да."
    assert entry["raw_text"] == "Эээ, давай ну как бы начнём, эм. Да, ЭЭЭ."


def test_similar_words_are_not_fillers(world):
    world.recognizer.texts[1] = "Э, эх, эмаль и эмоции."

    world.hold()

    assert world.typer.next() == "Э, эх, эмаль и эмоции."


def test_only_fillers_type_nothing(world):
    world.recognizer.texts = {1: "Эээ... Эммм.", 2: "Дальше."}

    world.hold()
    words = world.overlay.wait("done", 1)["words"]
    world.hold()

    assert world.typer.next() == "Дальше."
    assert all(w["filler"] for w in words)
    assert world.saved()[0]["text"] == ""
    assert world.saved()[0]["raw_text"] == "Эээ... Эммм."


def test_no_speech_is_empty(world):
    world.recognizer.texts[1] = ""

    world.hold()

    world.overlay.wait("empty", 1)
    assert world.overlay.find("done", 1) is None


@pytest.mark.parametrize(
    "breakage, message",
    [
        ("microphone", "запись не началась"),
        ("recognizer", "не распознано · запись сохранена"),
        ("typer", "не напечатано · текст сохранён"),
    ],
)
def test_errors_reach_overlay(world, breakage, message):
    world.recognizer.texts[1] = RuntimeError("сломалось") if breakage == "recognizer" else "Текст."
    world.microphone.broken = breakage == "microphone"
    if breakage == "typer":
        world.typer.type = lambda text: (_ for _ in ()).throw(RuntimeError("сломалось"))

    world.hold()

    assert world.overlay.wait("error", 1)["message"] == message


def test_new_dictation_gets_new_number_while_old_is_recognized(world):
    world.recognizer.texts = {1: "Первая.", 2: "Вторая."}
    world.recognizer.loaded.clear()

    world.hold()
    world.dictation.press()
    world.overlay.wait("started", 2)
    world.recognizer.loaded.set()
    world.overlay.wait("done", 1)
    world.clock.seconds += 2
    world.dictation.release()
    world.overlay.wait("done", 2)

    assert world.overlay.kinds(without=("level", "draft")) == [
        ("started", 1), ("recognizing", 1), ("started", 2), ("done", 1), ("recognizing", 2), ("done", 2),
    ]


def test_broken_overlay_does_not_stop_dictation(world):
    world.recognizer.texts[1] = "Без Окошка."

    def fail(event):
        raise ConnectionError("Окошко упало")

    world.overlay.send = fail
    world.dictation.press()
    world.microphone.speak(0.5, 3000)
    world.clock.seconds += 2
    world.dictation.release()

    assert world.typer.next() == "Без Окошка."
    assert world.signals.errors.empty()


def test_hung_overlay_does_not_stop_dictation(world, tmp_path):
    world.recognizer.texts[1] = "Окошко зависло."
    world.overlay = OverlaySocket(tmp_path / "ui.sock")
    world.dictation = world.new_dictation()
    hung = socket.socket(socket.AF_UNIX)
    hung.connect(str(tmp_path / "ui.sock"))  # подключилось и не читает

    world.dictation.press()
    started = time.monotonic()
    world.microphone.speak(300, 3000)  # 9000 событий, больше буфера сокета
    world.clock.seconds += 2
    world.dictation.release()

    assert world.typer.next() == "Окошко зависло."
    assert time.monotonic() - started < 10
    hung.close()
    world.overlay.close()


def test_overlay_socket_delivers_json_lines_to_user_only(tmp_path):
    path = tmp_path / "ui.sock"
    overlay = OverlaySocket(path)
    client = socket.socket(socket.AF_UNIX)
    client.connect(str(path))
    time.sleep(0.05)  # сервер принимает подключение в своём потоке

    overlay.send({"type": "started", "id": 1})
    overlay.send({"type": "draft", "id": 1, "words": [{"text": "эээ", "filler": True}]})
    client.settimeout(5)
    data = b""
    while data.count(b"\n") < 2:
        data += client.recv(4096)

    assert [json.loads(line) for line in data.splitlines()] == [
        {"type": "started", "id": 1},
        {"type": "draft", "id": 1, "words": [{"text": "эээ", "filler": True}]},
    ]
    assert path.stat().st_mode & 0o777 == 0o600
    client.close()
    overlay.close()

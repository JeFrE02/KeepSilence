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

from keepsilence.desktop import has_focused_input, is_terminal
from keepsilence.dictation import Dictation
from keepsilence.overlay import OverlaySocket
from keepsilence.recognizer import (
    DEFAULT_MODEL,
    DEFAULT_QUANTIZATION,
    DEFAULT_REVISION,
    GigaamRecognizer,
    normalize_quantization,
)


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
        self.in_memory = False
        self.loads = queue.Queue()
        self.unloads = queue.Queue()

    def draft(self, audio):
        return self.draft_text

    def load(self):
        assert self.loaded.wait(5)
        if not self.in_memory:
            self.in_memory = True
            self.loads.put(1)

    def unload(self):
        self.in_memory = False
        self.unloads.put(1)

    def recognize(self, audio):
        self.on_recognize()
        text = self.texts[audio[0]]
        if isinstance(text, Exception):
            raise text
        return text


class Inserter:
    def __init__(self):
        self.typed = queue.Queue()  # вставленное в поле
        self.clipboard = None
        self.active = "окно"
        self.field = True

    def copy(self, text):
        self.clipboard = text

    def window(self):
        return self.active

    def has_text_field(self):
        return self.field

    def paste(self):
        self.typed.put(self.clipboard)

    def next(self):
        """Следующий вставленный текст без пробела, который идёт после каждой Диктовки."""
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
        self.inserter, self.signals, self.overlay = Inserter(), Signals(), Overlay()
        self.dictation = self.new_dictation()

    def new_dictation(self, **options):
        return Dictation(
            self.microphone, self.recognizer, self.inserter, self.signals, self.overlay, self.clock, self.folder,
            draft_interval=0.01, **options,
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


def test_hold_mode_pastes_text_after_release(world):
    world.recognizer.texts[1] = "Привет, мир."

    world.dictation.press()
    assert world.microphone.recording
    world.clock.seconds += 2
    world.dictation.release()

    assert not world.microphone.recording
    assert world.inserter.next() == "Привет, мир."
    assert world.signals.heard == ["начало", "конец"]


def test_toggle_mode_records_until_next_press(world):
    world.recognizer.texts[1] = "Длинная речь."

    world.tap()
    assert world.microphone.recording
    world.clock.seconds += 60
    world.dictation.press()
    assert not world.microphone.recording
    world.dictation.release()

    assert world.inserter.next() == "Длинная речь."
    assert world.signals.heard == ["начало", "конец"]


def test_space_separates_dictations(world):
    world.recognizer.texts = {1: "Первая.", 2: "Вторая."}

    world.hold()
    world.hold()

    assert world.inserter.typed.get(timeout=5) + world.inserter.typed.get(timeout=5) == "Первая. Вторая. "
    assert [e["text"] for e in world.saved()] == ["Первая.", "Вторая."]


def test_silence_types_nothing(world):
    world.recognizer.texts = {1: "", 2: "После тишины."}

    world.hold()
    world.hold()

    assert world.inserter.next() == "После тишины."


def test_line_breaks_become_spaces(world):
    world.recognizer.texts[1] = "rm\nls\r\npwd\n"

    world.hold()

    assert world.inserter.next() == "rm ls pwd"


def test_text_waits_until_key_is_released(world):
    world.recognizer.texts = {1: "Первая.", 2: "Вторая."}
    recognized = threading.Event()
    world.recognizer.on_recognize = recognized.set

    world.tap()
    world.dictation.press()  # заканчивает Запись, клавиша всё ещё зажата
    assert recognized.wait(5)
    time.sleep(0.05)
    assert world.inserter.typed.empty()

    world.dictation.release()
    assert world.inserter.next() == "Первая."


def test_everything_is_saved_for_the_user_only(world):
    world.recognizer.texts[1] = "Сохрани меня."

    def recognition_takes_time():
        world.clock.seconds += 0.5

    world.recognizer.on_recognize = recognition_takes_time
    world.dictation.press()
    world.clock.seconds += 2
    world.dictation.release()
    world.inserter.next()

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
    world.inserter.next()

    assert len(found) == 1


def test_recognition_error_keeps_recording_and_next_dictation_works(world):
    world.recognizer.texts = {1: RuntimeError("модель сломалась"), 2: "Снова работает."}

    world.hold()
    assert "модель сломалась" in world.signals.errors.get(timeout=5)
    world.hold()

    assert world.inserter.next() == "Снова работает."
    assert len(world.recordings()) == 2
    assert [e["text"] for e in world.saved()] == [None, "Снова работает."]


def test_broken_microphone_is_reported(world):
    world.recognizer.texts[1] = "Микрофон вернулся."
    world.microphone.broken = True
    world.hold()
    assert "нет микрофона" in world.signals.errors.get(timeout=5)

    world.microphone.broken = False
    world.hold()
    assert world.inserter.next() == "Микрофон вернулся."


def test_paste_error_is_reported_and_text_is_kept(world):
    world.recognizer.texts[1] = "Не напечатано."

    def fail():
        raise RuntimeError("окно недоступно")

    world.inserter.paste = fail
    world.hold()

    assert "окно недоступно" in world.signals.errors.get(timeout=5)
    assert world.saved()[0]["text"] == "Не напечатано."
    assert world.inserter.clipboard == "Не напечатано. "


def test_text_is_typed_even_if_disk_fails(world):
    world.recognizer.texts[1] = "Диск полон."
    world.folder.write_text("на месте папки лежит файл")

    world.hold()

    assert world.inserter.next() == "Диск полон."
    assert not world.signals.errors.empty()


def test_dictations_during_model_loading_come_out_in_order(world):
    world.recognizer.texts = {1: "Один.", 2: "Два.", 3: "Три."}
    world.recognizer.loaded.clear()

    for _ in range(3):
        world.hold()
    assert world.inserter.typed.empty()
    assert len(world.recordings()) == 3

    world.recognizer.loaded.set()
    assert [world.inserter.next() for _ in range(3)] == ["Один.", "Два.", "Три."]


def test_unfinished_recording_is_saved_on_shutdown(world):
    world.recognizer.texts[1] = ""

    world.dictation.press()
    world.dictation.close()

    assert not world.microphone.recording
    assert len(world.recordings()) == 1


# Буфер обмена и поле ввода


def broken(*_):
    raise RuntimeError("сломалось")


@pytest.fixture
def info_log(caplog):
    caplog.set_level("INFO")
    return caplog


def only_copied(world, caplog, reason):
    assert world.overlay.wait("copied", 1)["message"] == "скопировано"
    assert f"Только скопировано: {reason}" in caplog.messages  # причина только в журнале
    assert world.inserter.clipboard == "Текст. "
    assert world.inserter.typed.empty()
    assert world.signals.errors.empty()


def test_no_text_field_only_copies(world, info_log):
    world.recognizer.texts[1] = "Текст."
    world.inserter.field = False

    world.hold()

    only_copied(world, info_log, "нет поля ввода")


def test_failed_field_check_only_copies(world, info_log):
    world.recognizer.texts[1] = "Текст."
    world.inserter.has_text_field = broken

    world.hold()

    only_copied(world, info_log, "поле не проверено")


def test_window_switched_during_recognition_only_copies(world, info_log):
    world.recognizer.texts[1] = "Текст."
    world.recognizer.on_recognize = lambda: setattr(world.inserter, "active", "другое окно")

    world.hold()

    only_copied(world, info_log, "окно сменилось")


@pytest.mark.parametrize("window", [lambda: None, broken])
def test_unknown_window_only_copies(world, info_log, window):
    world.recognizer.texts[1] = "Текст."
    world.inserter.window = window

    world.hold()

    only_copied(world, info_log, "окно не определено")


@pytest.mark.parametrize("focus, expected", [(0, False), (1, True)])
def test_focused_input_is_read_from_fcitx_reply(focus, expected):
    reply = (
        "Group [x11::0] has 0 InputContext(s)\nGroup [wayland:] has 2 InputContext(s)\n"
        "  IC [aa] program:zen frontend:wayland_v2 cap:72 focus:0\n"
        f"  IC [bb] program: frontend:wayland_v2 cap:72 focus:{focus}\nInput Context without group\n"
    )

    assert has_focused_input(reply) is expected


def test_terminal_is_found_by_window_tag():
    assert is_terminal({"tags": ["default-opacity*", "terminal*"]})
    assert not is_terminal({"tags": []})
    assert not is_terminal({})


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

    assert world.inserter.next() == "Давай ну как бы начнём. Да."
    words = world.overlay.wait("done", 1)["words"]
    assert [w["text"] for w in words if w["filler"]] == ["Эээ,", "эм.", "ЭЭЭ."]
    [entry] = world.saved()
    assert entry["text"] == "Давай ну как бы начнём. Да."
    assert entry["raw_text"] == "Эээ, давай ну как бы начнём, эм. Да, ЭЭЭ."


def test_similar_words_are_not_fillers(world):
    world.recognizer.texts[1] = "Э, эх, эмаль и эмоции."

    world.hold()

    assert world.inserter.next() == "Э, эх, эмаль и эмоции."


def test_only_fillers_type_nothing(world):
    world.recognizer.texts = {1: "Эээ... Эммм.", 2: "Дальше."}

    world.hold()
    words = world.overlay.wait("done", 1)["words"]
    world.hold()

    assert world.inserter.next() == "Дальше."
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
        ("copy", "не скопировано · текст сохранён"),
        ("paste", "не вставлено · текст в буфере"),
    ],
)
def test_errors_reach_overlay(world, breakage, message):
    world.recognizer.texts[1] = RuntimeError("сломалось") if breakage == "recognizer" else "Текст."
    world.microphone.broken = breakage == "microphone"
    if breakage == "copy":
        world.inserter.copy = broken
    if breakage == "paste":
        world.inserter.paste = broken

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

    assert world.inserter.next() == "Без Окошка."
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

    assert world.inserter.next() == "Окошко зависло."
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


# Выгрузка модели в простое


def idle_world(world, seconds=0.05):
    world.recognizer = Recognizer()
    world.dictation = world.new_dictation(idle_unload=seconds)
    world.recognizer.loads.get(timeout=5)
    return world


def test_idle_model_is_unloaded_and_press_loads_it_while_recording(world):
    idle_world(world)
    world.recognizer.texts[1] = "После простоя."
    world.recognizer.unloads.get(timeout=5)

    world.dictation.press()
    assert world.microphone.recording
    world.recognizer.loads.get(timeout=5)  # загружается, пока клавиша ещё зажата
    world.clock.seconds += 2
    world.dictation.release()

    assert world.inserter.next() == "После простоя."
    world.recognizer.unloads.get(timeout=5)


def test_recording_starts_while_model_is_still_loading(world):
    idle_world(world)
    world.recognizer.texts[1] = "Не потерялось."
    world.recognizer.unloads.get(timeout=5)
    world.recognizer.loaded.clear()

    world.hold()
    assert len(world.recordings()) == 1
    assert world.inserter.typed.empty()

    world.recognizer.loaded.set()
    assert world.inserter.next() == "Не потерялось."


def test_model_stays_during_long_recording(world):
    idle_world(world)
    world.recognizer.texts[1] = "Долго."

    world.tap()
    while not world.recognizer.unloads.empty():  # простой мог пройти ещё до нажатия
        world.recognizer.unloads.get()
    time.sleep(0.3)
    assert world.recognizer.unloads.empty()
    assert world.recognizer.in_memory

    world.dictation.press()
    world.dictation.release()
    assert world.inserter.next() == "Долго."
    world.recognizer.unloads.get(timeout=5)


def test_press_during_unload_reloads_model(world):
    idle_world(world)
    world.recognizer.texts[1] = "Успел."
    unloading, resume = threading.Event(), threading.Event()
    unload = world.recognizer.unload

    def slow_unload():
        unloading.set()
        assert resume.wait(5)
        unload()

    world.recognizer.unload = slow_unload
    assert unloading.wait(5)
    world.hold()
    resume.set()

    assert world.inserter.next() == "Успел."
    assert world.signals.errors.empty()


def test_without_idle_unload_model_stays(world):
    world.recognizer.texts[1] = "Тут."

    world.hold()
    world.inserter.next()
    time.sleep(0.1)

    assert world.recognizer.unloads.empty()


# Распознаватель и память


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, None),
        ("", None),
        ("  ", None),
        ("fp32", None),
        ("FP32", None),
        ("none", None),
        ("int8", "int8"),
        (" int8 ", "int8"),
    ],
)
def test_normalize_quantization(raw, expected):
    assert normalize_quantization(raw) == expected


def test_recognizer_defaults_to_int8_with_arena_shrinkage_and_trim(monkeypatch):
    import keepsilence.recognizer as recognizer_mod

    loaded_calls = []
    run_options_seen = []
    trims = []

    class FakeSession:
        def run(self, output_names, input_feed, run_options=None):
            run_options_seen.append(run_options)
            return output_names

    class FakeModel:
        def __init__(self):
            self.asr = type("Asr", (), {"_encoder": FakeSession()})()

        def recognize(self, part):
            self.asr._encoder.run(["encoded"], {"audio": part})
            return "Привет."

    def fake_load_model(name, **kwargs):
        loaded_calls.append((name, kwargs))
        return FakeModel()

    monkeypatch.setattr(recognizer_mod.onnx_asr, "load_model", fake_load_model)
    monkeypatch.setattr(recognizer_mod, "_trim_memory", lambda: trims.append(1))

    rec = GigaamRecognizer()
    rec.load()

    assert loaded_calls == [
        (
            DEFAULT_MODEL,
            {
                "quantization": DEFAULT_QUANTIZATION,
                "revision": DEFAULT_REVISION,
                "providers": ["CPUExecutionProvider"],
            },
        )
    ]
    assert len(trims) == 1

    rec._drafted = {b"chunk": "старое"}
    assert rec.recognize(b"\x01\x00" * 3200) == "Привет."
    assert rec._drafted == {}
    assert len(trims) == 2
    assert len(run_options_seen) == 1
    assert run_options_seen[0].get_run_config_entry("memory.enable_memory_arena_shrinkage") == "cpu:0"


def test_recognizer_allows_fp32_override(monkeypatch):
    import keepsilence.recognizer as recognizer_mod

    loaded_calls = []
    monkeypatch.setattr(
        recognizer_mod.onnx_asr,
        "load_model",
        lambda name, **kwargs: loaded_calls.append((name, kwargs)) or object(),
    )
    monkeypatch.setattr(recognizer_mod, "_trim_memory", lambda: None)

    rec = GigaamRecognizer(DEFAULT_MODEL, quantization="fp32")
    rec.load()

    assert loaded_calls[0][1]["quantization"] is None


def test_unload_frees_model_without_breaking_running_recognition(monkeypatch):
    import keepsilence.recognizer as recognizer_mod

    loads = []
    rec = GigaamRecognizer()

    class FakeModel:
        def recognize(self, part):
            rec.unload()  # выгрузка посреди распознавания
            return "Кусок."

    monkeypatch.setattr(recognizer_mod.onnx_asr, "load_model", lambda *a, **k: loads.append(1) or FakeModel())
    monkeypatch.setattr(recognizer_mod, "_trim_memory", lambda: None)
    rec.load()

    long_audio = b"\x01\x00" * 16000 * 40  # три отрезка
    assert rec.recognize(long_audio) == "Кусок. Кусок. Кусок."
    assert rec.draft(long_audio) == ""
    rec.load()
    assert len(loads) == 2

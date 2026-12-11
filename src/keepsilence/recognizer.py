"""Распознаватель: GigaAM через onnx-asr, на процессоре."""

import ctypes
import gc

import numpy as np
import onnx_asr
import onnxruntime as rt

from keepsilence.storage import SAMPLE_RATE

DEFAULT_MODEL = "gigaam-v4-e2e-rnnt"
DEFAULT_REVISION = "a1aca9f54f4e6bb5703836d8978548e2fdab1583"
DEFAULT_QUANTIZATION = "int8"

MIN_SAMPLES = SAMPLE_RATE // 10  # на более коротком звуке модель падает
MAX_SECONDS = 25  # на таких отрывках обучали модель
SEARCH_FROM_SECONDS = 12
PAUSE_SECONDS = 0.7


class GigaamRecognizer:
    def __init__(self, model: str = DEFAULT_MODEL, quantization: str | None = DEFAULT_QUANTIZATION):
        self._name = model
        self._quantization = normalize_quantization(quantization)
        self._model = None
        self._drafted: dict[bytes, str] = {}

    def load(self) -> None:
        if self._model is None:
            self._model = onnx_asr.load_model(
                self._name,
                quantization=self._quantization,
                revision=DEFAULT_REVISION if self._name == DEFAULT_MODEL else None,
                providers=["CPUExecutionProvider"],
            )
            _enable_arena_shrinkage(self._model)
            _trim_memory()

    def unload(self) -> None:
        """Отдаёт память модели. Идущее в другом потоке распознавание доработает на своей ссылке."""
        self._model = None
        self._drafted = {}
        gc.collect()  # сессия ссылается на себя через обёртку session.run
        _trim_memory()

    def recognize(self, audio: bytes) -> str:
        try:
            return " ".join(text for _, text in self._parts(audio, {}) if text)
        finally:
            self._drafted.clear()
            _trim_memory()

    def draft(self, audio: bytes) -> str:
        """То же для растущего звука одной Записи: готовые отрезки не распознаются заново.

        Места разреза не зависят от того, что дописано после 25 секунд, поэтому
        все отрезки, кроме последнего, при удлинении звука не меняются.
        """
        if self._model is None:
            return ""
        parts = self._parts(audio, self._drafted)
        self._drafted = dict(parts[:-1])
        return " ".join(text for _, text in parts if text)

    def _parts(self, audio: bytes, known: dict[bytes, str]) -> list[tuple[bytes, str]]:
        samples = np.frombuffer(audio[: len(audio) // 2 * 2], np.int16).astype(np.float32) / 32768
        model = self._model  # unload() во время распознавания не должен его сломать
        parts = []
        for part in split(samples):
            if len(part) < MIN_SAMPLES:
                continue
            key = part.tobytes()
            text = known[key] if key in known else model.recognize(part)
            parts.append((key, text))
        return parts


def split(samples: np.ndarray) -> list[np.ndarray]:
    """Режет звук длиннее 25 секунд посередине самого тихого места."""
    parts = []
    window = int(PAUSE_SECONDS * SAMPLE_RATE)
    while len(samples) > MAX_SECONDS * SAMPLE_RATE:
        start = SEARCH_FROM_SECONDS * SAMPLE_RATE
        energy = np.cumsum(samples[start : MAX_SECONDS * SAMPLE_RATE].astype(np.float64) ** 2)
        cut = start + int(np.argmin(energy[window:] - energy[:-window])) + window // 2
        parts.append(samples[:cut])
        samples = samples[cut:]
    return [*parts, samples]


def normalize_quantization(value: str | None) -> str | None:
    """Пустая строка, «none» и «fp32» отключают квантизацию (полные веса FP32)."""
    if value is None:
        return None
    cleaned = value.strip()
    return None if cleaned.lower() in ("", "none", "fp32") else cleaned


def _enable_arena_shrinkage(model) -> None:
    """Сжимает CPU-арену ONNX Runtime после каждого прогона энкодера, чтобы память не росла."""
    asr = getattr(model, "asr", model)
    session = getattr(asr, "_encoder", None) or getattr(asr, "_model", None)
    if session is None or not callable(getattr(session, "run", None)):
        return
    run = session.run

    def shrink_run(output_names, input_feed, run_options=None):
        if run_options is None:
            run_options = rt.RunOptions()
            run_options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        return run(output_names, input_feed, run_options)

    session.run = shrink_run


def _load_malloc_trim():
    try:
        fn = ctypes.CDLL("libc.so.6").malloc_trim
        fn.argtypes = [ctypes.c_size_t]
        fn.restype = ctypes.c_int
        return fn
    except (OSError, AttributeError):
        return None


_MALLOC_TRIM = _load_malloc_trim()


def _trim_memory() -> None:
    """Возвращает системе освобождённые страницы кучи glibc."""
    if _MALLOC_TRIM is not None:
        _MALLOC_TRIM(0)

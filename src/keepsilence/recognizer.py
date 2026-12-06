"""Распознаватель: GigaAM через onnx-asr, на процессоре."""

import numpy as np
import onnx_asr

from keepsilence.storage import SAMPLE_RATE

DEFAULT_MODEL = "gigaam-v4-e2e-rnnt"
DEFAULT_REVISION = "a1aca9f54f4e6bb5703836d8978548e2fdab1583"

MIN_SAMPLES = SAMPLE_RATE // 10  # на более коротком звуке модель падает
MAX_SECONDS = 25  # на таких отрывках обучали модель
SEARCH_FROM_SECONDS = 12
PAUSE_SECONDS = 0.7


class GigaamRecognizer:
    def __init__(self, model: str = DEFAULT_MODEL):
        self._name = model
        self._model = None
        self._drafted: dict[bytes, str] = {}

    def load(self) -> None:
        if self._model is None:
            self._model = onnx_asr.load_model(
                self._name,
                revision=DEFAULT_REVISION if self._name == DEFAULT_MODEL else None,
                providers=["CPUExecutionProvider"],
            )

    def recognize(self, audio: bytes) -> str:
        return " ".join(text for _, text in self._parts(audio, {}) if text)

    def draft(self, audio: bytes) -> str:
        """То же для растущего звука одной Записи: готовые отрезки не распознаются заново.

        Места разреза не зависят от того, что дописано после 25 секунд, поэтому
        все отрезки, кроме последнего, при удлинении звука не меняются.
        """
        parts = self._parts(audio, self._drafted)
        self._drafted = dict(parts[:-1])
        return " ".join(text for _, text in parts if text)

    def _parts(self, audio: bytes, known: dict[bytes, str]) -> list[tuple[bytes, str]]:
        samples = np.frombuffer(audio[: len(audio) // 2 * 2], np.int16).astype(np.float32) / 32768
        parts = []
        for part in split(samples):
            if len(part) < MIN_SAMPLES:
                continue
            key = part.tobytes()
            text = known[key] if key in known else self._model.recognize(part)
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

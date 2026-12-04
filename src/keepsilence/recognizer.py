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

    def load(self) -> None:
        if self._model is None:
            self._model = onnx_asr.load_model(
                self._name,
                revision=DEFAULT_REVISION if self._name == DEFAULT_MODEL else None,
                providers=["CPUExecutionProvider"],
            )

    def recognize(self, audio: bytes) -> str:
        samples = np.frombuffer(audio, np.int16).astype(np.float32) / 32768
        texts = [self._model.recognize(part) for part in split(samples) if len(part) >= MIN_SAMPLES]
        return " ".join(text for text in texts if text)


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

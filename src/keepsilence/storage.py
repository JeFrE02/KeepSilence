"""Записи и Расшифровки на диске. Ничего не удаляет и не перезаписывает чужое."""

import json
import wave
from datetime import datetime
from pathlib import Path

SAMPLE_RATE = 16_000


class Entry:
    """Файлы одной Диктовки: звук .wav и .json с текстом."""

    def __init__(self, folder: Path, started_at: datetime):
        self._folder = folder
        self._base = folder / started_at.strftime("%Y-%m-%d_%H-%M-%S.%f")
        self._started_at = started_at

    def save_recording(self, audio: bytes) -> None:
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._folder.chmod(0o700)
        with open(f"{self._base}.wav", "xb") as file, wave.open(file, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(audio)
        self.save_text(None, None, None)

    def save_text(self, text: str | None, raw_text: str | None, recognition_seconds: float | None) -> None:
        """text без Звуков-паразитов, raw_text как распознано."""
        data = {
            "started_at": self._started_at.isoformat(),
            "recognition_seconds": recognition_seconds,
            "text": text,
            "raw_text": raw_text,
        }
        Path(f"{self._base}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")

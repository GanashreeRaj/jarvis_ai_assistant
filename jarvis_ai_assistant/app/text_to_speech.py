"""Non-blocking text-to-speech using pyttsx3.

pyttsx3's engine is not thread-safe to call concurrently, so all speech runs
on one dedicated worker thread with a small queue; ``speak()`` returns
immediately and never blocks the GUI thread.
"""
from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from typing import Callable, Optional

logger = logging.getLogger(__name__)

try:
    import pyttsx3
    _TTS_IMPORT_ERROR: Optional[str] = None
except ImportError as exc:  # pragma: no cover
    pyttsx3 = None  # type: ignore[assignment]
    _TTS_IMPORT_ERROR = str(exc)


@dataclass(frozen=True)
class VoiceOption:
    id: str
    name: str


_SENTINEL = object()


class TextToSpeechEngine:
    """Queue-backed speech engine with start/stop callbacks for the GUI."""

    def __init__(
        self,
        rate: int = 175,
        volume: float = 1.0,
        voice_id: str = "",
        on_start: Optional[Callable[[], None]] = None,
        on_end: Optional[Callable[[], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.rate = rate
        self.volume = volume
        self.voice_id = voice_id
        self._on_start = on_start
        self._on_end = on_end
        self._on_error = on_error
        self._queue: "queue.Queue[object]" = queue.Queue()
        self._stop_flag = threading.Event()
        self._engine = None
        self.available = pyttsx3 is not None
        if not self.available:
            logger.warning("pyttsx3 not installed (%s); speech output disabled", _TTS_IMPORT_ERROR)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def unavailable_reason(self) -> str:
        return "" if self.available else f"pyttsx3 not installed ({_TTS_IMPORT_ERROR})"

    def list_voices(self) -> list[VoiceOption]:
        if not self.available:
            return []
        try:
            engine = pyttsx3.init()
            voices = [VoiceOption(v.id, v.name) for v in engine.getProperty("voices") or []]
            engine.stop()
            return voices
        except Exception:
            logger.exception("Could not list voices")
            return []

    def update_settings(self, rate: Optional[int] = None, volume: Optional[float] = None,
                         voice_id: Optional[str] = None) -> None:
        if rate is not None:
            self.rate = rate
        if volume is not None:
            self.volume = volume
        if voice_id is not None:
            self.voice_id = voice_id

    def speak(self, text: str) -> None:
        """Queue text to be spoken. Returns immediately."""
        text = text.strip()
        if not text or not self.available:
            return
        self._stop_flag.clear()
        self._queue.put(text)

    def stop(self) -> None:
        """Stop current speech and drop anything still queued."""
        self._stop_flag.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                logger.exception("Error stopping speech engine")

    def shutdown(self) -> None:
        self._stop_flag.set()
        self._queue.put(_SENTINEL)

    def _run(self) -> None:
        if not self.available:
            return
        try:
            self._engine = pyttsx3.init()
        except Exception:
            logger.exception("Failed to initialise text-to-speech engine")
            self.available = False
            return
        while True:
            item = self._queue.get()
            if item is _SENTINEL:
                break
            if self._stop_flag.is_set():
                continue
            text = str(item)
            try:
                self._engine.setProperty("rate", self.rate)
                self._engine.setProperty("volume", self.volume)
                if self.voice_id:
                    self._engine.setProperty("voice", self.voice_id)
                if self._on_start:
                    self._on_start()
                self._engine.say(text)
                self._engine.runAndWait()
            except Exception as exc:
                logger.exception("Speech playback failed")
                if self._on_error:
                    self._on_error(str(exc))
            finally:
                if self._on_end:
                    self._on_end()
        try:
            self._engine.stop()
        except Exception:
            pass

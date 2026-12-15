"""Microphone input and speech recognition.

Runs entirely on background threads (the caller supplies a thread/executor);
this module never touches the GUI. If ``speech_recognition``/``PyAudio`` are
missing or no microphone is present, ``is_available()`` returns False and the
application is expected to fall back to text input.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import speech_recognition as sr
    _SR_IMPORT_ERROR: Optional[str] = None
except ImportError as exc:  # pragma: no cover - exercised only when dep missing
    sr = None  # type: ignore[assignment]
    _SR_IMPORT_ERROR = str(exc)


class ListenStatus(str, Enum):
    OK = "ok"
    TIMEOUT = "timeout"
    UNKNOWN_VALUE = "unknown_value"
    REQUEST_ERROR = "request_error"
    NO_MICROPHONE = "no_microphone"
    NOT_AVAILABLE = "not_available"


@dataclass(frozen=True)
class ListenResult:
    status: ListenStatus
    text: str = ""
    message: str = ""


_STATUS_MESSAGES = {
    ListenStatus.TIMEOUT: "I didn't hear anything.",
    ListenStatus.UNKNOWN_VALUE: "Sorry, I couldn't understand that.",
    ListenStatus.REQUEST_ERROR: "Speech recognition service is unavailable right now.",
    ListenStatus.NO_MICROPHONE: "No microphone was found.",
    ListenStatus.NOT_AVAILABLE: "Voice input isn't available. Please install the microphone "
                                 "dependencies or use text input instead.",
}


class SpeechListener:
    """Wraps ``speech_recognition`` for one-shot phrase capture."""

    def __init__(self, language: str = "en-US", energy_threshold: int = 300) -> None:
        self.language = language
        self._recognizer: Optional["sr.Recognizer"] = None
        self._mic_index: Optional[int] = None
        if sr is not None:
            try:
                self._recognizer = sr.Recognizer()
                self._recognizer.energy_threshold = energy_threshold
                self._recognizer.dynamic_energy_threshold = True
                self._recognizer.pause_threshold = 0.8
            except Exception:
                logger.exception("Failed to initialise speech recognizer")
                self._recognizer = None

    def is_available(self) -> bool:
        if sr is None or self._recognizer is None:
            return False
        try:
            return len(sr.Microphone.list_microphone_names()) > 0
        except OSError:
            return False

    def unavailable_reason(self) -> str:
        if sr is None:
            return f"speech_recognition/PyAudio not installed ({_SR_IMPORT_ERROR})"
        if self._recognizer is None:
            return "speech recognizer failed to initialise"
        try:
            if not sr.Microphone.list_microphone_names():
                return "no microphone detected"
        except OSError as exc:
            return f"microphone error: {exc}"
        return ""

    def listen_once(self, timeout: float = 5.0, phrase_time_limit: float = 12.0) -> ListenResult:
        """Block (on a background thread) until a phrase is captured or times out."""
        if not self.is_available():
            reason = self.unavailable_reason()
            status = ListenStatus.NO_MICROPHONE if "microphone" in reason else ListenStatus.NOT_AVAILABLE
            return ListenResult(status, message=_STATUS_MESSAGES[status])
        try:
            with sr.Microphone(device_index=self._mic_index) as source:
                self._recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = self._recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
        except sr.WaitTimeoutError:
            return ListenResult(ListenStatus.TIMEOUT, message=_STATUS_MESSAGES[ListenStatus.TIMEOUT])
        except OSError as exc:
            logger.error("Microphone I/O error: %s", exc)
            return ListenResult(ListenStatus.NO_MICROPHONE, message=_STATUS_MESSAGES[ListenStatus.NO_MICROPHONE])

        try:
            text = self._recognizer.recognize_google(audio, language=self.language)
            return ListenResult(ListenStatus.OK, text=text.strip())
        except sr.UnknownValueError:
            return ListenResult(ListenStatus.UNKNOWN_VALUE, message=_STATUS_MESSAGES[ListenStatus.UNKNOWN_VALUE])
        except sr.RequestError as exc:
            logger.error("Speech recognition service error: %s", exc)
            return ListenResult(ListenStatus.REQUEST_ERROR, message=_STATUS_MESSAGES[ListenStatus.REQUEST_ERROR])

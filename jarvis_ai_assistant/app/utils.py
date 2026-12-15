"""Shared helpers: logging setup, secret redaction and small text utilities."""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_SECRET_PATTERNS = (
    re.compile(r"gsk_[A-Za-z0-9]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE),
    re.compile(r"\b(?:api[_ -]?key|secret|token|password)\s*(?:is|[:=])\s*\S+", re.IGNORECASE),
)
_SECRET_WORDS = re.compile(
    r"\b(?:api[ _-]?key|password|passcode|secret key|access token|private key)\b", re.IGNORECASE
)
_LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")


def redact_secrets(text: str) -> str:
    """Replace anything that looks like an API key/password with [REDACTED]."""
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def looks_like_secret(text: str) -> bool:
    """Return True if the text appears to contain a credential."""
    if redact_secrets(text) != text:
        return True
    return bool(_SECRET_WORDS.search(text) or _LONG_TOKEN.search(text))


class RedactingFormatter(logging.Formatter):
    """Log formatter that scrubs secrets from every line before it is written."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def setup_logging(log_dir: Path, level: int = logging.INFO) -> None:
    """Configure console + rotating file logging (safe to call more than once)."""
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        if getattr(handler, "_jarvis", False):
            root.removeHandler(handler)

    formatter = RedactingFormatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_dir / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
        )
    except OSError as exc:  # read-only folder etc. - fall back to console only
        print(f"Warning: file logging disabled ({exc})")

    for handler in handlers:
        handler.setFormatter(formatter)
        handler._jarvis = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def extract_after_wake_word(text: str, wake_word: str) -> Optional[str]:
    """Find the wake word in ``text``.

    Returns None when the wake word is absent, an empty string when only the
    wake word was said, otherwise the command that followed it.
    """
    wake_word = wake_word.strip()
    if not wake_word:
        return text.strip()
    match = re.search(rf"\b{re.escape(wake_word)}\b[\s,.:;!?\-]*", text, re.IGNORECASE)
    if not match:
        return None
    return text[match.end():].strip()


def clean_for_speech(text: str, max_chars: int = 700) -> str:
    """Strip markdown/URLs and shorten long replies so speech sounds natural."""
    text = re.sub(r"```.*?```", " (code omitted) ", text, flags=re.DOTALL)
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"[*_#`>~|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > max_chars // 2 else cut.rstrip() + "..."

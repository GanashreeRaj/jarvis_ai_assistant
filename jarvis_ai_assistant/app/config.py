"""Paths, environment loading and persistent (non-secret) settings."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
DB_PATH = DATA_DIR / "jarvis.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
ENV_PATH = PROJECT_ROOT / ".env"

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"
_PLACEHOLDER_KEY = "your_groq_api_key_here"


def load_environment() -> bool:
    """Load variables from .env. Returns True if the file exists (never raises)."""
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_PATH)
    except ImportError:
        logger.warning("python-dotenv is not installed; .env was not loaded")
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to load .env")
    return ENV_PATH.exists()


def get_api_key() -> str:
    """Return the Groq API key from the environment, or '' if missing/placeholder."""
    key = os.getenv("GROQ_API_KEY", "").strip().strip('"').strip("'")
    return "" if key == _PLACEHOLDER_KEY else key


@dataclass
class AppSettings:
    """User-adjustable, non-secret settings stored in data/settings.json."""

    assistant_name: str = "Jarvis"
    groq_model: str = DEFAULT_MODEL
    speech_rate: int = 175
    speech_volume: float = 1.0
    voice_id: str = ""
    wake_word_enabled: bool = True
    history_size: int = 10
    auto_speak: bool = True
    speech_language: str = "en-US"

    def validated(self) -> "AppSettings":
        """Return a copy with every value coerced into a safe range."""
        defaults = AppSettings()
        name = str(self.assistant_name).strip()[:30] or defaults.assistant_name
        model = str(self.groq_model).strip()[:100] or defaults.groq_model
        return AppSettings(
            assistant_name=name,
            groq_model=model,
            speech_rate=int(min(max(int(self.speech_rate), 80), 300)),
            speech_volume=float(min(max(float(self.speech_volume), 0.0), 1.0)),
            voice_id=str(self.voice_id or ""),
            wake_word_enabled=bool(self.wake_word_enabled),
            history_size=int(min(max(int(self.history_size), 0), 50)),
            auto_speak=bool(self.auto_speak),
            speech_language=str(self.speech_language).strip() or defaults.speech_language,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        """Build settings from a dict, ignoring unknown keys and bad values."""
        base = cls()
        for f in fields(cls):
            if f.name not in data:
                continue
            try:
                setattr(base, f.name, type(getattr(base, f.name))(data[f.name]))
            except (TypeError, ValueError):
                logger.warning("Ignoring invalid setting %s", f.name)
        try:
            return base.validated()
        except (TypeError, ValueError):
            return cls()


class SettingsStore:
    """Reads and writes AppSettings as JSON. Failures fall back to defaults."""

    def __init__(self, path: Path = SETTINGS_PATH) -> None:
        self.path = Path(path)

    def load(self) -> AppSettings:
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return AppSettings.from_dict(data)
        except (OSError, ValueError):
            logger.exception("Could not read settings; using defaults")
        return AppSettings()

    def save(self, settings: AppSettings) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
            tmp.replace(self.path)
            return True
        except OSError:
            logger.exception("Could not save settings")
            return False

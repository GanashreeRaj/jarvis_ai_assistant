"""LLM access layer. Providers are swappable: implement BaseLLMProvider."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Callable, Sequence

import requests

from app.config import GROQ_BASE_URL, AppSettings
from app.database import MemoryRecord
from app.personality import build_system_prompt

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """An LLM failure with a message that is safe to show/speak to the user."""

    def __init__(self, user_message: str, status: str = "ERROR") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.status = status


class BaseLLMProvider(ABC):
    """Interface every language-model backend must implement."""

    name = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """True if the provider has what it needs (e.g. an API key)."""

    @abstractmethod
    def generate(self, messages: list[dict[str, str]]) -> str:
        """Send chat messages and return the reply text. Raise LLMError on failure."""

    def check_status(self) -> tuple[str, str]:
        """Return (status_label, detail) without generating text."""
        return ("UNKNOWN", "")


class GroqProvider(BaseLLMProvider):
    """Groq's OpenAI-compatible chat completions API, called with ``requests``."""

    name = "groq"

    def __init__(
        self,
        api_key_getter: Callable[[], str],
        model_getter: Callable[[], str],
        base_url: str = GROQ_BASE_URL,
        timeout: tuple[float, float] = (5, 30),
        session: requests.Session | None = None,
    ) -> None:
        self._get_key = api_key_getter
        self._get_model = model_getter
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self._get_key())

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def generate(self, messages: list[dict[str, str]]) -> str:
        key = self._get_key()
        if not key:
            raise LLMError(
                "I can't use my language model because no Groq API key is configured. Add "
                "GROQ_API_KEY to the .env file and restart me. Approved commands still work.",
                "NO API KEY",
            )
        payload = {"model": self._get_model(), "messages": messages, "temperature": 0.6, "max_tokens": 500}
        try:
            response = self._session.post(
                f"{self._base_url}/chat/completions", headers=self._headers(key),
                json=payload, timeout=self._timeout,
            )
        except requests.exceptions.Timeout as exc:
            logger.error("Groq request timed out")
            raise LLMError("The AI service took too long to respond. Please try again.", "TIMEOUT") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error("Groq connection failed")
            raise LLMError(
                "I can't reach the internet, so my language model is offline. Approved commands "
                "such as the time and opening apps still work.", "OFFLINE") from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Groq request failed: %s", type(exc).__name__)
            raise LLMError("A network error interrupted my request. Please try again.", "ERROR") from exc
        return self._parse(response)

    def _parse(self, response: requests.Response) -> str:
        code = response.status_code
        if code == 200:
            try:
                text = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                logger.error("Unexpected Groq response format")
                raise LLMError("I received an unreadable response from the AI service.", "ERROR") from exc
            text = (text or "").strip()
            if not text:
                raise LLMError("The AI service returned an empty reply. Please try again.", "ERROR")
            return text

        detail = self._error_detail(response)
        logger.error("Groq API error %s: %s", code, detail)
        if code in (401, 403):
            raise LLMError("The Groq API key was rejected. Please check GROQ_API_KEY in your .env file.", "INVALID KEY")
        if code == 429:
            wait = response.headers.get("retry-after")
            hint = f" Try again in about {wait} seconds." if wait else " Please wait a moment and try again."
            raise LLMError("I've hit the AI service's rate limit." + hint, "RATE LIMITED")
        if code in (400, 404):
            raise LLMError(
                f"The AI service rejected the request ({detail}). If this mentions the model, "
                "change the model name in Settings.", "ERROR")
        if code == 413:
            raise LLMError("That request was too large for the AI service.", "ERROR")
        if code >= 500:
            raise LLMError("The AI service is having problems right now. Please try again shortly.", "ERROR")
        raise LLMError(f"The AI service returned an error ({code}).", "ERROR")

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            return str(response.json().get("error", {}).get("message", ""))[:200] or "no details"
        except (ValueError, AttributeError):
            return "no details"

    def check_status(self) -> tuple[str, str]:
        key = self._get_key()
        if not key:
            return ("NO API KEY", "GROQ_API_KEY is missing from .env")
        try:
            response = self._session.get(f"{self._base_url}/models", headers=self._headers(key), timeout=(5, 8))
        except requests.exceptions.RequestException:
            return ("OFFLINE", "Cannot reach the Groq API")
        if response.status_code == 200:
            return ("ONLINE", "Groq API reachable")
        if response.status_code in (401, 403):
            return ("INVALID KEY", "Groq rejected the API key")
        if response.status_code == 429:
            return ("RATE LIMITED", "Rate limit reached")
        return ("ERROR", f"Groq returned HTTP {response.status_code}")


class LLMService:
    """Builds efficient prompts (personality + memory + recent history) and calls a provider."""

    def __init__(self, provider: BaseLLMProvider, get_settings: Callable[[], AppSettings]) -> None:
        self.provider = provider
        self._get_settings = get_settings

    def is_configured(self) -> bool:
        return self.provider.is_configured()

    def check_status(self) -> tuple[str, str]:
        return self.provider.check_status()

    def build_messages(
        self, user_text: str, history: Sequence[dict[str, str]], memories: Sequence[MemoryRecord]
    ) -> list[dict[str, str]]:
        settings = self._get_settings()
        system = build_system_prompt(settings.assistant_name)
        if memories:
            system += "\n\nStored user memories (only use if relevant):\n" + "\n".join(
                f"- {m.content}" for m in memories)
        messages = [{"role": "system", "content": system}]
        messages.extend(history[-settings.history_size:] if settings.history_size > 0 else [])
        messages.append({"role": "user", "content": user_text})
        return messages

    def reply(self, user_text: str, history: Sequence[dict[str, str]],
              memories: Sequence[MemoryRecord]) -> str:
        """Return the assistant's reply text (raises LLMError)."""
        return self.provider.generate(self.build_messages(user_text, history, memories))

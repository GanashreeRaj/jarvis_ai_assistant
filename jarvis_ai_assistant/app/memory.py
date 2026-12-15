"""High-level memory API: conversation history + long-term user memories.

Every method is failure-tolerant: a broken database is logged and reported
through return values, never raised into the GUI.
"""
from __future__ import annotations

import logging
import re
from enum import Enum
from typing import Optional

from app.database import Database, DatabaseError, MemoryRecord
from app.utils import looks_like_secret, redact_secrets

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    "the and for you your are was were what who how why when where which that this these those "
    "with about from have has had can could would should will shall does did not but any all "
    "tell know remember said say told please jarvis me my mine our its his her they them there "
    "than then into out off over under again very just like".split()
)
_PERSONAL_HINT = re.compile(
    r"\b(?:my|me|i|i'm|i've|mine|recommend|suggest|should i|for me|favorite|favourite)\b", re.IGNORECASE
)


class SaveResult(str, Enum):
    SAVED = "saved"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"
    ERROR = "error"


def tokenize(text: str) -> list[str]:
    """Lower-case meaningful words (3+ letters, no stop-words)."""
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in _STOPWORDS]


def infer_category(text: str) -> str:
    """Very small heuristic used only to label memories."""
    lowered = text.lower()
    if re.search(r"\b(?:prefer|like|love|enjoy|favou?rite|hate|dislike)\b", lowered):
        return "preference"
    if re.search(r"\b(?:my name|call me|i live|i work|i am|i'm|my birthday)\b", lowered):
        return "profile"
    return "note"


_PRONOUNS = (
    (r"\bi'm\b", "you're"), (r"\bi am\b", "you are"), (r"\bi've\b", "you've"),
    (r"\bi'll\b", "you'll"), (r"\bi'd\b", "you'd"), (r"\bmyself\b", "yourself"),
    (r"\bmine\b", "yours"), (r"\bmy\b", "your"), (r"\bme\b", "you"), (r"\bi\b", "you"),
)


def to_second_person(text: str) -> str:
    """Turn 'I prefer Python' into 'you prefer Python' for spoken recall."""
    out = text
    for pattern, replacement in _PRONOUNS:
        out = re.sub(pattern, replacement, out, flags=re.IGNORECASE)
    return out


class MemoryManager:
    """Facade over :class:`Database` used by the rest of the application."""

    def __init__(self, database: Database) -> None:
        self.db = database
        self.available = True
        try:
            self.db.initialize()
        except DatabaseError:
            logger.exception("Database initialisation failed; memory disabled")
            self.available = False

    # ---- conversation history ------------------------------------------
    def save_message(self, role: str, content: str) -> bool:
        if not self.available or not content.strip():
            return False
        try:
            self.db.add_message(role, redact_secrets(content))
            return True
        except DatabaseError:
            logger.exception("Could not save message")
            return False

    def get_recent_messages(self, limit: int) -> list[dict[str, str]]:
        """Return [{'role','content'}, ...] oldest first, ready for the LLM."""
        if not self.available:
            return []
        try:
            return [
                {"role": m.role, "content": m.content}
                for m in self.db.get_recent_messages(limit)
                if m.role in ("user", "assistant")
            ]
        except DatabaseError:
            logger.exception("Could not read messages")
            return []

    def clear_messages(self) -> bool:
        return self._safe(self.db.clear_messages, "clear messages")

    # ---- long-term memory ----------------------------------------------
    def save_memory(self, content: str, category: Optional[str] = None) -> SaveResult:
        content = re.sub(r"\s+", " ", content).strip()
        if not content:
            return SaveResult.REJECTED
        if looks_like_secret(content):
            logger.warning("Refused to store a memory that looks like a secret")
            return SaveResult.REJECTED
        if not self.available:
            return SaveResult.ERROR
        try:
            inserted = self.db.add_memory(content[:500], category or infer_category(content))
            return SaveResult.SAVED if inserted else SaveResult.DUPLICATE
        except DatabaseError:
            logger.exception("Could not save memory")
            return SaveResult.ERROR

    def get_recent_memories(self, limit: int = 10) -> list[MemoryRecord]:
        if not self.available:
            return []
        try:
            return self.db.list_memories(limit)
        except DatabaseError:
            logger.exception("Could not read memories")
            return []

    def search_memory(self, query: str, limit: int = 5) -> list[MemoryRecord]:
        """Keyword search: best matches first; empty query returns newest."""
        tokens = tokenize(query)
        if not tokens:
            return self.get_recent_memories(limit)
        scored: list[tuple[int, MemoryRecord]] = []
        for record in self.get_recent_memories(500):
            text = record.content.lower()
            score = sum(1 for t in tokens if t in text)
            if score:
                scored.append((score, record))
        scored.sort(key=lambda pair: (-pair[0], -pair[1].id))
        return [record for _, record in scored[:limit]]

    def relevant_memories(self, query: str, limit: int = 5) -> list[MemoryRecord]:
        """Memories worth adding to an LLM prompt (keeps prompts small)."""
        found = self.search_memory(query, limit) if tokenize(query) else []
        if not found and _PERSONAL_HINT.search(query):
            found = self.get_recent_memories(3)
        return found

    def clear_memory(self) -> bool:
        return self._safe(self.db.clear_memories, "clear memories")

    def _safe(self, func, label: str) -> bool:
        if not self.available:
            return False
        try:
            func()
            return True
        except DatabaseError:
            logger.exception("Database operation failed: %s", label)
            return False

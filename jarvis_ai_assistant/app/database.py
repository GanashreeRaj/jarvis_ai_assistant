"""Low-level SQLite storage for chat history and long-term memories."""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    role       TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    content     TEXT NOT NULL,
    content_key TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL DEFAULT 'general',
    created_at  TEXT NOT NULL
);
"""


class DatabaseError(Exception):
    """Raised when a database operation fails."""


@dataclass(frozen=True)
class MessageRecord:
    id: int
    role: str
    content: str
    created_at: str


@dataclass(frozen=True)
class MemoryRecord:
    id: int
    content: str
    category: str
    created_at: str


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _key(content: str) -> str:
    return re.sub(r"\s+", " ", content.strip().lower())


class Database:
    """Thin, thread-safe wrapper around a SQLite file."""

    MAX_MESSAGES = 5000

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        try:
            conn = sqlite3.connect(self.path, timeout=10)
            conn.row_factory = sqlite3.Row
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open database: {exc}") from exc
        try:
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(str(exc)) from exc
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create the folder and tables if they do not exist yet."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DatabaseError(f"Cannot create data folder: {exc}") from exc
        with self._lock, self._connection() as conn:
            conn.executescript(_SCHEMA)
        logger.info("Database ready at %s", self.path)

    # ---- messages -------------------------------------------------------
    def add_message(self, role: str, content: str) -> None:
        with self._lock, self._connection() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, _now()),
            )
            conn.execute(
                "DELETE FROM messages WHERE id <= (SELECT MAX(id) FROM messages) - ?",
                (self.MAX_MESSAGES,),
            )

    def get_recent_messages(self, limit: int) -> list[MessageRecord]:
        """Return up to ``limit`` newest messages, oldest first."""
        if limit <= 0:
            return []
        with self._lock, self._connection() as conn:
            rows = conn.execute(
                "SELECT id, role, content, created_at FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [MessageRecord(r["id"], r["role"], r["content"], r["created_at"]) for r in reversed(rows)]

    def clear_messages(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM messages")

    def count_messages(self) -> int:
        with self._lock, self._connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0])

    # ---- memories -------------------------------------------------------
    def add_memory(self, content: str, category: str = "general") -> bool:
        """Insert a memory. Returns False if an identical one already exists."""
        with self._lock, self._connection() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO memories (content, content_key, category, created_at) "
                "VALUES (?, ?, ?, ?)",
                (content.strip(), _key(content), category, _now()),
            )
            return cur.rowcount > 0

    def list_memories(self, limit: int = 500) -> list[MemoryRecord]:
        """Newest memories first."""
        with self._lock, self._connection() as conn:
            rows = conn.execute(
                "SELECT id, content, category, created_at FROM memories ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [MemoryRecord(r["id"], r["content"], r["category"], r["created_at"]) for r in rows]

    def clear_memories(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM memories")

    def count_memories(self) -> int:
        with self._lock, self._connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])

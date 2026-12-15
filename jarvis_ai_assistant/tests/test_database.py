"""Tests for app.database: creation, messages, memories. No API key required."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from app.database import Database, DatabaseError


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    return database


def test_initialize_creates_file(tmp_path):
    database = Database(tmp_path / "sub" / "test.db")
    database.initialize()
    assert (tmp_path / "sub" / "test.db").exists()


def test_initialize_is_idempotent(db):
    db.initialize()
    db.initialize()  # should not raise


def test_add_and_get_recent_messages(db):
    db.add_message("user", "hello")
    db.add_message("assistant", "hi there")
    messages = db.get_recent_messages(10)
    assert [m.content for m in messages] == ["hello", "hi there"]
    assert messages[0].role == "user"
    assert messages[1].role == "assistant"


def test_get_recent_messages_respects_limit_and_order(db):
    for i in range(5):
        db.add_message("user", f"message {i}")
    messages = db.get_recent_messages(2)
    assert [m.content for m in messages] == ["message 3", "message 4"]


def test_get_recent_messages_zero_limit(db):
    db.add_message("user", "hello")
    assert db.get_recent_messages(0) == []


def test_clear_messages(db):
    db.add_message("user", "hello")
    db.clear_messages()
    assert db.get_recent_messages(10) == []
    assert db.count_messages() == 0


def test_count_messages(db):
    assert db.count_messages() == 0
    db.add_message("user", "a")
    db.add_message("assistant", "b")
    assert db.count_messages() == 2


def test_add_memory(db):
    inserted = db.add_memory("likes Python", "preference")
    assert inserted is True
    memories = db.list_memories()
    assert len(memories) == 1
    assert memories[0].content == "likes Python"
    assert memories[0].category == "preference"


def test_add_memory_duplicate_is_ignored(db):
    assert db.add_memory("likes Python") is True
    assert db.add_memory("likes Python") is False
    assert len(db.list_memories()) == 1


def test_add_memory_duplicate_case_insensitive(db):
    db.add_memory("Likes Python")
    assert db.add_memory("likes python") is False
    assert len(db.list_memories()) == 1


def test_list_memories_newest_first(db):
    db.add_memory("first")
    db.add_memory("second")
    memories = db.list_memories()
    assert [m.content for m in memories] == ["second", "first"]


def test_clear_memories(db):
    db.add_memory("something")
    db.clear_memories()
    assert db.list_memories() == []
    assert db.count_memories() == 0


def test_invalid_role_raises_database_error(db):
    with pytest.raises(DatabaseError):
        db.add_message("hacker", "bad role")


def test_message_history_is_capped(db, monkeypatch):
    monkeypatch.setattr(Database, "MAX_MESSAGES", 5)
    for i in range(10):
        db.add_message("user", f"m{i}")
    assert db.count_messages() == 5
    remaining = [m.content for m in db.get_recent_messages(10)]
    assert remaining == [f"m{i}" for i in range(5, 10)]
